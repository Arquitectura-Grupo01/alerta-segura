"""Modelo del análisis, caché de resultados y orquestador, de punta a punta."""

import json
import re
import threading
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from django.core.cache import cache, caches
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from analisis import orquestador
from analisis.models import Analisis
from analisis.normalizacion import normalizar
from catalogo.models import DominioOficial, Marca
from core.models import InvalidacionDominio
from core.resultados import clave_de_resultado, leer_resultado
from inteligencia import fuentes as modulo_fuentes
from inteligencia.fuentes import MOTIVO_CUOTA, FalloDeFuente, Fuente
from motor import cache as cache_motor
from motor.cache import (
    descartar_resultado,
    guardar_resultado,
    invalidar_dominio,
    vigencia_segundos,
)
from motor.explicacion import OCUPADO, hace_cuanto
from motor.reputacion import huella
from motor.riesgo import VERSION_INICIAL, Nivel, Senales, calcular

pytestmark = pytest.mark.django_db

HORA = 3600
URL = "https://ejemplo.pe/confirmar?token=abc123"


class Contada(Fuente):
    """Fuente simulada que cuenta cuántas veces sale a consultar."""

    nombre = "contada"
    titulo = "Lista de prueba"

    def __init__(self, responder):
        super().__init__()
        self.responder = responder
        self.llamadas = 0

    def _consultar(self, url):
        self.llamadas += 1
        return self.responder(self)


@pytest.fixture
def fuente(monkeypatch):
    def poner(responder=lambda f: f.desconocido()):
        simulada = Contada(responder)
        monkeypatch.setattr(modulo_fuentes, "_FUENTES", [simulada])
        return simulada

    return poner


def analizar(client, enlace):
    return client.post(reverse("analizar"), {"enlace": enlace}, follow=True)


# --- Tarea 15: qué se guarda de cada análisis -------------------------------

def test_un_analisis_que_no_es_peligroso_guarda_en_el_registro_solo_el_dominio(client):
    analizar(client, URL)
    guardado = Analisis.objects.get()
    assert guardado.dominio == "ejemplo.pe"
    assert guardado.url == ""
    assert guardado.nivel < Nivel.PELIGROSO
    todo = " ".join(str(valor) for valor in vars(guardado).values())
    assert "abc123" not in todo and "confirmar" not in todo
    # La dirección completa va aparte, a la tabla que solo ve el administrador
    # (decisión del 2026-12-03; tests/test_consola_direcciones.py).
    assert guardado.direccion_recibida.url == URL


def test_un_analisis_peligroso_guarda_la_url_minima_y_su_huella(client, fuente):
    # La dirección completa puede llevar un token de la persona: se guarda con los valores
    # tapados y, aparte, la huella de la completa para confirmar esa dirección exacta.
    fuente(lambda f: f.deteccion())
    analizar(client, URL)
    guardado = Analisis.objects.get()
    assert guardado.nivel == Nivel.PELIGROSO
    assert guardado.url == "https://ejemplo.pe/confirmar?token=[DATO]"
    assert guardado.huella_url == huella(normalizar(URL).url)


def test_el_modelo_borra_la_url_de_un_resultado_leve_por_cualquier_camino():
    guardado = Analisis.objects.create(
        tipo_entrada="enlace", dominio="ejemplo.pe", url=URL, nivel=Nivel.TEN_CUIDADO,
        puntaje=10, cobertura=40, version_reglas="1",
    )
    guardado.refresh_from_db()
    assert guardado.url == ""


def test_cada_dato_de_las_estadisticas_tiene_su_campo(client, fuente):
    fuente(lambda f: f.deteccion())
    analizar(client, "http://192.0.2.10/verifica")
    guardado = Analisis.objects.get()
    assert guardado.tipo_entrada == "enlace"
    assert guardado.version_reglas == VERSION_INICIAL.numero
    assert guardado.senales["heuristicas"] == ["ip_como_dominio", "palabras_sospechosas"]
    assert guardado.pesos == {"fuentes": 40, "edad": 25, "heuristicas": 15, "marca": 10}
    assert "una_fuente_confirma" in guardado.reglas
    # De la fuente solo queda su estado, nunca su respuesta.
    assert guardado.fuentes == [
        {"fuente": "contada", "titulo": "Lista de prueba", "estado": "deteccion", "valor": 100}
    ]
    assert (guardado.desde_cache, guardado.departamento) == (False, "")
    assert isinstance(guardado.publico, uuid.UUID) and guardado.publico.version == 4


def test_el_modelo_no_tiene_campos_para_ip_texto_ni_imagenes():
    campos = {campo.name for campo in Analisis._meta.get_fields()}
    assert not campos & {"ip", "texto", "imagen", "captura", "mensaje", "usuario"}
    indices = {campo.name for campo in Analisis._meta.fields if campo.db_index}
    assert {"fecha", "tipo_entrada", "nivel", "dominio"} <= indices


def test_cargar_datos_demo_crea_analisis_ficticios_sin_url_en_los_leves():
    call_command("cargar_datos_demo", cantidad=40, verbosity=0)
    assert Analisis.objects.count() == 40
    assert not Analisis.objects.filter(nivel__lt=Nivel.PELIGROSO).exclude(url="").exists()
    assert all(a.dominio.endswith((".example", ".test")) for a in Analisis.objects.all())


# --- Tarea 24: vigencias ----------------------------------------------------

@pytest.mark.parametrize(("senales", "nivel", "horas"), [
    # Seguro.
    (Senales(heuristicas=(), edad_dias=800, marca=0, fuentes=0), Nivel.SEGURO, 6),
    # Sin información: Ten cuidado solo porque la cobertura no alcanza.
    (Senales(heuristicas=()), Nivel.TEN_CUIDADO, 6),
    # Web de 3 días sin otras señales: Ten cuidado solo por esa regla.
    (Senales(heuristicas=(), edad_dias=20, marca=0, fuentes=0), Nivel.TEN_CUIDADO, 6),
    # Ten cuidado por su puntaje.
    (Senales(heuristicas=("ip_como_dominio",), edad_dias=200, marca=0, fuentes=50),
     Nivel.TEN_CUIDADO, 24),
    # La web nueva que sube de nivel usa la vigencia de su nivel.
    (Senales(heuristicas=(), edad_dias=3, marca=0, fuentes=100, fuentes_con_deteccion=1),
     Nivel.PELIGROSO, 72),
    (Senales(fuentes=100, fuentes_con_deteccion=2), Nivel.PELIGRO_ALTO, 72),
])
def test_cada_nivel_tiene_su_vigencia(senales, nivel, horas):
    veredicto = calcular(senales)
    assert veredicto.nivel == nivel
    assert vigencia_segundos(veredicto) == horas * HORA


def _datos(veredicto, dominio="ejemplo.pe", origen=""):
    return {
        "nivel": int(veredicto.nivel), "puntaje": veredicto.puntaje,
        "cobertura": veredicto.cobertura, "reglas": list(veredicto.reglas),
        "version": veredicto.version, "senales": {}, "fuentes": [], "dominio": dominio,
        "dominio_origen": origen, "redirecciones": 0, "motivos": [], "acciones": [],
        "fecha": timezone.now().isoformat(),
    }


def test_el_resultado_se_guarda_con_la_vigencia_de_su_nivel(monkeypatch):
    vigencias = []
    resultados = caches["resultados"]
    monkeypatch.setattr(
        resultados, "set", lambda clave, valor, timeout=None: vigencias.append(timeout)
    )
    alto = calcular(Senales(fuentes=100, fuentes_con_deteccion=2))
    guardar_resultado(URL, alto, _datos(alto))
    assert vigencias == [72 * HORA]


def test_la_clave_no_revela_la_url_y_va_en_la_cache_de_resultados():
    veredicto = calcular(Senales())
    guardar_resultado(URL, veredicto, _datos(veredicto))
    clave = clave_de_resultado(URL, veredicto.version)
    assert re.fullmatch(r"resultado:[0-9a-f]{64}", clave)
    assert "ejemplo" not in clave and "abc123" not in clave
    assert caches["resultados"].get(clave)["dominio"] == "ejemplo.pe"
    # Aparte de la caché de los contadores del rate limit.
    assert cache.get(clave) is None


# --- Tarea 24: invalidación -------------------------------------------------

def test_otra_version_de_reglas_no_ve_los_resultados_de_la_anterior():
    veredicto = calcular(Senales())
    guardar_resultado(URL, veredicto, _datos(veredicto))
    assert leer_resultado(URL, veredicto.version) is not None
    assert leer_resultado(URL, "otra") is None


@pytest.mark.parametrize("invalidado", ["web-final.example", "acortador.example"])
def test_invalidar_un_dominio_deja_sin_efecto_todos_sus_resultados(invalidado):
    veredicto = calcular(Senales())
    datos = _datos(veredicto, dominio="web-final.example", origen="acortador.example")
    for ruta in ("a", "b"):
        guardar_resultado(f"https://acortador.example/{ruta}", veredicto, datos)
    guardar_resultado("https://otra.example/", veredicto, _datos(veredicto, "otra.example"))

    invalidar_dominio(invalidado)

    assert leer_resultado("https://acortador.example/a", veredicto.version) is None
    assert leer_resultado("https://acortador.example/b", veredicto.version) is None
    assert leer_resultado("https://otra.example/", veredicto.version) is not None


def test_el_contador_del_dominio_vive_en_una_tabla_y_sube_cada_vez():
    invalidar_dominio("ejemplo.pe")
    invalidar_dominio("ejemplo.pe")
    assert InvalidacionDominio.objects.get(dominio="ejemplo.pe").contador == 2
    # Vaciar las cachés no revive lo invalidado.
    cache.clear()
    caches["resultados"].clear()
    assert InvalidacionDominio.objects.get(dominio="ejemplo.pe").contador == 2


def test_un_resultado_guardado_despues_de_invalidar_vuelve_a_servir():
    veredicto = calcular(Senales())
    invalidar_dominio("ejemplo.pe")
    guardar_resultado(URL, veredicto, _datos(veredicto))
    assert leer_resultado(URL, veredicto.version) is not None


@pytest.mark.parametrize("entrada", ["texto", 7, [], {"nivel": 1}, None])
def test_una_entrada_danada_no_se_usa(entrada):
    caches["resultados"].set(clave_de_resultado(URL, "1"), entrada)
    assert leer_resultado(URL, "1") is None


def test_descartar_borra_la_entrada():
    veredicto = calcular(Senales())
    guardar_resultado(URL, veredicto, _datos(veredicto))
    descartar_resultado(URL, veredicto.version)
    assert leer_resultado(URL, veredicto.version) is None


# --- Tarea 25: de punta a punta ---------------------------------------------

def test_del_formulario_a_la_pagina_de_resultado_con_fuentes_simuladas(client, fuente):
    fuente(lambda f: f.deteccion())
    respuesta = client.post(reverse("analizar"), {"enlace": URL})
    guardado = Analisis.objects.get()
    # POST, redirect y GET: la dirección del resultado es un UUID y no lleva el enlace.
    assert respuesta.status_code == 302
    assert respuesta["Location"] == f"/resultado/{guardado.publico}/"
    assert "ejemplo" not in respuesta["Location"]

    pagina = client.get(respuesta["Location"])
    html = pagina.content.decode()
    assert pagina.status_code == 200
    assert pagina["Cache-Control"] == "no-store"
    assert 'id="resultado-nivel">Peligroso</h1>' in html
    assert "<li>Lista de prueba la tiene reportada como página falsa o peligrosa.</li>" in html
    assert "<b>Lista de prueba</b> <span>La tiene reportada</span>" in html
    assert ">Con evidencia</h4>" in html
    assert "<dt>Fecha del análisis" in html
    assert "Analizado hace" not in html


def test_la_segunda_consulta_sale_de_la_cache_con_cero_llamadas_externas(
    client, fuente, monkeypatch
):
    simulada = fuente(lambda f: f.deteccion())
    seguidos = []
    real = orquestador.seguir_enlace
    monkeypatch.setattr(
        orquestador, "seguir_enlace", lambda url: seguidos.append(url) or real(url)
    )

    primera = analizar(client, URL)
    # La misma dirección con parámetros de rastreo y otro orden de mayúsculas es la misma clave.
    segunda = analizar(client, "HTTPS://Ejemplo.pe/confirmar?token=abc123&utm_source=chat")

    assert (simulada.llamadas, len(seguidos)) == (1, 1)
    uno, dos = Analisis.objects.order_by("id")
    assert (uno.desde_cache, dos.desde_cache) == (False, True)
    assert uno.publico != dos.publico
    assert dos.fecha_analisis == uno.fecha_analisis
    assert (dos.nivel, dos.puntaje, dos.fuentes) == (uno.nivel, uno.puntaje, uno.fuentes)
    assert "Analizado hace menos de un minuto" in segunda.content.decode()
    assert "Analizado hace" not in primera.content.decode()
    motivos = re.compile(r'<ul class="motivos">(.*?)</ul>', re.S)
    assert motivos.search(primera.content.decode()).group(1) == motivos.search(
        segunda.content.decode()
    ).group(1)


def test_un_acierto_de_cache_tambien_pasa_por_el_rate_limit(client):
    for _ in range(30):
        assert client.post(reverse("analizar"), {"enlace": URL}).status_code == 302
    assert client.post(reverse("analizar"), {"enlace": URL}).status_code == 429
    assert Analisis.objects.filter(desde_cache=True).count() == 29


def test_tras_invalidar_el_dominio_se_analiza_de_nuevo(client, fuente):
    simulada = fuente()
    analizar(client, URL)
    invalidar_dominio("ejemplo.pe")
    analizar(client, URL)
    assert simulada.llamadas == 2
    assert not Analisis.objects.filter(desde_cache=True).exists()


def test_una_entrada_de_cache_alterada_se_descarta_y_se_recalcula(client, fuente):
    simulada = fuente()
    analizar(client, URL)
    enlace = normalizar(URL)
    clave = clave_de_resultado(enlace.url, VERSION_INICIAL.numero)
    entrada = caches["resultados"].get(clave)
    # Alguien cambia el nivel guardado: ya no coincide con sus señales.
    caches["resultados"].set(clave, {**entrada, "nivel": 0, "puntaje": 0})

    html = analizar(client, URL).content.decode()

    assert simulada.llamadas == 2
    assert ">Seguro</h1>" not in html
    assert caches["resultados"].get(clave)["nivel"] == entrada["nivel"]


def test_un_resultado_ajeno_no_se_puede_adivinar(client):
    analizar(client, URL)
    assert client.get(reverse("resultado", args=[uuid.uuid4()])).status_code == 404
    assert client.get("/resultado/1/").status_code == 404
    propio = reverse("resultado", args=[Analisis.objects.get().publico])
    assert client.post(propio).status_code == 405


def test_la_pagina_de_un_resultado_antiguo_dice_hace_cuanto_se_analizo(client):
    analizar(client, URL)
    analizar(client, URL)
    Analisis.objects.update(fecha_analisis=timezone.now() - timedelta(hours=3, minutes=5))
    guardado = Analisis.objects.get(desde_cache=True)
    html = client.get(reverse("resultado", args=[guardado.publico])).content.decode()
    assert ">Analizado hace 3 horas</p>" in html


@pytest.mark.parametrize(("segundos", "texto"), [
    (20, "hace menos de un minuto"), (60, "hace 1 minuto"), (59 * 60, "hace 59 minutos"),
    (3600, "hace 1 hora"), (23 * 3600, "hace 23 horas"), (24 * 3600, "hace 1 día"),
    (72 * 3600, "hace 3 días"),
])
def test_hace_cuanto(segundos, texto):
    assert hace_cuanto(segundos) == texto


def test_con_demasiados_analisis_a_la_vez_pide_esperar_sin_colgarse(client, monkeypatch):
    monkeypatch.setattr(orquestador, "_turnos", threading.BoundedSemaphore(1))
    monkeypatch.setattr(orquestador, "ESPERA_DE_TURNO_SEGUNDOS", 0.05)
    orquestador._turnos.acquire()
    respuesta = client.post(reverse("analizar"), {"enlace": URL})
    assert respuesta.status_code == 503
    assert respuesta["Retry-After"] == "10"
    assert OCUPADO in respuesta.content.decode()
    assert not Analisis.objects.exists()

    orquestador._turnos.release()
    assert client.post(reverse("analizar"), {"enlace": URL}).status_code == 302


def test_el_turno_se_devuelve_aunque_el_analisis_falle(monkeypatch):
    def romper(url):
        raise RuntimeError("fallo de prueba")

    monkeypatch.setattr(orquestador, "_turnos", threading.BoundedSemaphore(1))
    monkeypatch.setattr(orquestador, "seguir_enlace", romper)
    with pytest.raises(RuntimeError):
        orquestador.analizar_enlace(normalizar(URL))
    assert orquestador._turnos.acquire(blocking=False)


def test_solo_el_motor_escribe_en_la_cache_de_resultados():
    """Ningún otro módulo de la aplicación llama a set o delete sobre esa caché."""
    raiz = Path(cache_motor.__file__).resolve().parent.parent
    for app in ("analisis", "core", "inteligencia", "catalogo", "curacion"):
        for archivo in (raiz / app).rglob("*.py"):
            texto = archivo.read_text(encoding="utf-8")
            escribe = re.search(r'caches\[(CACHE|"resultados")\]\.(set|delete|clear)', texto)
            assert not escribe, archivo


# --- Lo que contó cada fuente ------------------------------------------------

DETALLE = {"motores_peligrosa": 9, "motores_total": 93, "amenazas": ["<b>Nombre</b>"]}


def test_el_detalle_de_la_fuente_se_ve_en_el_resultado_y_escapado(client, fuente):
    fuente(lambda f: f.deteccion(datos=DETALLE))
    html = analizar(client, "https://ejemplo.pe/confirmar").content.decode()
    assert "<li>9 de 93 antivirus la marcan como peligrosa.</li>" in html
    assert "&lt;b&gt;Nombre&lt;/b&gt;" in html and "<b>Nombre</b>" not in html


def test_el_detalle_de_la_fuente_no_llega_a_la_base_ni_a_la_cache_de_resultados(client, fuente):
    fuente(lambda f: f.deteccion(datos=DETALLE))
    analizar(client, "https://ejemplo.pe/confirmar")
    guardado = Analisis.objects.get()
    assert guardado.fuentes == [
        {"fuente": "contada", "titulo": "Lista de prueba", "estado": "deteccion", "valor": 100}
    ]
    assert "93" not in json.dumps([guardado.senales, guardado.fuentes, guardado.reglas])
    url = normalizar("https://ejemplo.pe/confirmar").url
    en_cache = leer_resultado(url, VERSION_INICIAL.numero)
    assert "motores_total" not in json.dumps(en_cache) and "Nombre" not in json.dumps(en_cache)


def test_un_resultado_de_la_cache_muestra_el_mismo_detalle(client, fuente):
    simulada = fuente(lambda f: f.deteccion(datos=DETALLE))
    analizar(client, "https://ejemplo.pe/confirmar")
    html = analizar(client, "https://ejemplo.pe/confirmar").content.decode()
    assert simulada.llamadas == 1
    assert "<li>9 de 93 antivirus la marcan como peligrosa.</li>" in html


def test_pasado_un_dia_el_detalle_ya_no_esta_y_el_resultado_se_ve_igual(client, fuente):
    fuente(lambda f: f.deteccion(datos=DETALLE))
    respuesta = analizar(client, "https://ejemplo.pe/confirmar")
    caches["tecnica"].clear()
    html = client.get(respuesta.request["PATH_INFO"]).content.decode()
    assert 'id="resultado-nivel">Peligroso</h1>' in html
    assert "<b>Lista de prueba</b> <span>La tiene reportada</span>" in html
    assert "antivirus" not in html and 'class="fuente-datos"' not in html


def test_sin_fuentes_consultadas_no_aparece_el_bloque_de_servicios(client):
    html = analizar(client, "https://ejemplo.pe/confirmar").content.decode()
    assert "Servicios de seguridad consultados" not in html


# --- Vigencia según la edad, edad de respaldo y catálogo ---------------------

def hace_dias(dias):
    return timezone.now() - timedelta(days=dias)


@pytest.fixture
def edad(monkeypatch):
    def poner(dias):
        monkeypatch.setattr(orquestador, "edad_en_dias", lambda dominios: dias)

    return poner


@pytest.mark.parametrize(("edad_dias", "dias_del_analisis", "nivel"), [
    # Una web antigua con un análisis limpio de hace 10 días sale Seguro.
    (4000, 10, Nivel.SEGURO),
    (4000, 29, Nivel.SEGURO),
    (4000, 31, Nivel.TEN_CUIDADO),
    # Con menos de un año, el análisis vale 7 días.
    (200, 6, Nivel.SEGURO),
    (200, 10, Nivel.TEN_CUIDADO),
    # Una web nueva nunca sale Seguro, ni con un análisis de hoy.
    (10, 0, Nivel.TEN_CUIDADO),
    # Sin edad conocida vale el plazo más corto: un día.
    (None, 2, Nivel.TEN_CUIDADO),
])
def test_un_analisis_limpio_vale_mas_tiempo_en_una_web_antigua(
    client, fuente, edad, edad_dias, dias_del_analisis, nivel
):
    edad(edad_dias)
    fuente(lambda f: f.sin_detecciones(hace_dias(dias_del_analisis)))
    analizar(client, "https://ejemplo.com/inicio")
    assert Analisis.objects.get().nivel == nivel


@pytest.mark.parametrize(("dias_del_analisis", "estado", "cubre"), [
    (6, "sin_detecciones", True),
    (10, "desconocido", False),
])
def test_un_analisis_fuera_de_su_plazo_queda_como_desconocido(
    client, fuente, edad, dias_del_analisis, estado, cubre
):
    edad(200)
    fuente(lambda f: f.sin_detecciones(hace_dias(dias_del_analisis)))
    analizar(client, "https://ejemplo.com/inicio")
    guardado = Analisis.objects.get()
    assert guardado.fuentes[0]["estado"] == estado
    assert (guardado.senales["fuentes"] == 0) is cubre


def test_sin_fecha_en_el_registro_vale_la_edad_que_dan_las_fuentes(client, fuente):
    fuente(lambda f: f.sin_detecciones(hace_dias(10), {"edad_web_dias": 3500}))
    analizar(client, "https://ejemplo.pe/inicio")
    guardado = Analisis.objects.get()
    assert guardado.senales["edad_dias"] == 3500
    assert guardado.nivel == Nivel.SEGURO


def test_la_edad_del_registro_manda_sobre_la_de_las_fuentes(client, fuente, edad):
    edad(12)
    fuente(lambda f: f.sin_detecciones(hace_dias(0), {"edad_web_dias": 3500}))
    analizar(client, "https://ejemplo.com/inicio")
    guardado = Analisis.objects.get()
    assert guardado.senales["edad_dias"] == 12
    assert guardado.nivel == Nivel.TEN_CUIDADO


@pytest.mark.parametrize("enlace", [
    "https://estafa.netlify.app/inicio",
    "http://192.0.2.10/inicio",
])
def test_en_un_alojamiento_compartido_no_valen_la_edad_ni_la_reputacion_de_la_web(
    client, monkeypatch, enlace
):
    vistas = []

    class ConWeb(Contada):
        usa_web = True

        def _consultar(self, url, web=""):
            vistas.append(web)
            return self.sin_detecciones(hace_dias(10), {"edad_web_dias": 3500})

    monkeypatch.setattr(modulo_fuentes, "_FUENTES", [ConWeb(None)])
    analizar(client, enlace)
    guardado = Analisis.objects.get()
    assert vistas == [""]
    assert guardado.senales["edad_dias"] is None
    # Nunca Seguro. La página de netlify.app la publicó cualquiera: sin evidencia queda
    # sin nivel, como contenido no verificado.
    assert guardado.nivel != Nivel.SEGURO
    if "netlify" in enlace:
        assert (guardado.estado, guardado.nivel) == ("insuficiente", None)
    else:
        assert guardado.nivel >= Nivel.TEN_CUIDADO


def test_la_fuente_recibe_la_web_cuando_tiene_reputacion_propia(client, monkeypatch):
    vistas = []

    class ConWeb(Contada):
        usa_web = True

        def _consultar(self, url, web=""):
            vistas.append(web)
            return self.desconocido()

    monkeypatch.setattr(modulo_fuentes, "_FUENTES", [ConWeb(None)])
    analizar(client, "https://www.ejemplo.pe/inicio")
    assert vistas == ["www.ejemplo.pe"]


def _oficial(dominio, estado=DominioOficial.Estado.APROBADO, activa=True):
    marca = Marca.objects.create(nombre=f"Marca de {dominio}", tipo=Marca.Tipo.BANCO, activa=activa)
    DominioOficial.objects.create(
        marca=marca, dominio=dominio, estado=estado,
        fuente_verificacion="https://registro.example/ficha",
    )


def test_sin_dominios_aprobados_la_marca_queda_sin_dato(client):
    _oficial("banco-de-prueba.pe", estado=DominioOficial.Estado.PENDIENTE)
    _oficial("otro-banco.pe", activa=False)
    analizar(client, "https://ejemplo.pe/inicio")
    guardado = Analisis.objects.get()
    assert guardado.senales["marca"] is None
    assert guardado.cobertura == pytest.approx(16.7)


def test_con_el_catalogo_la_marca_cuenta_para_la_cobertura(client):
    _oficial("banco-de-prueba.pe")
    analizar(client, "https://ejemplo.pe/inicio")
    guardado = Analisis.objects.get()
    assert guardado.senales["marca"] == 0
    # Heurísticas y marca: 25 de 90.
    assert guardado.cobertura == pytest.approx(27.8)


def test_una_web_que_imita_a_una_marca_del_catalogo_sube_de_nivel(client, edad):
    edad(5)
    _oficial("banco-de-prueba.pe")
    analizar(client, "https://banco-de-prueba.pe.sitio-falso.com/inicio")
    guardado = Analisis.objects.get()
    assert guardado.senales["marca"] == 100
    assert "suplantacion_en_web_nueva" in guardado.reglas
    assert guardado.nivel >= Nivel.PELIGROSO


# --- Un servicio sin cupo ------------------------------------------------------

def _sin_cupo(f):
    raise FalloDeFuente(MOTIVO_CUOTA)


def test_un_servicio_sin_cupo_lo_dice_el_resultado_y_no_dice_que_fallo(client, fuente):
    fuente(_sin_cupo)
    html = analizar(client, "https://ejemplo.pe/inicio").content.decode()
    assert "<b>Lista de prueba</b> <span>Llegó a su límite de consultas por ahora</span>" in html
    assert "Lista de prueba llegó a su límite de consultas. Vuelve a analizarla" in html
    assert "No pudimos consultar los servicios de seguridad." not in html
    assert Analisis.objects.get().fuentes == [{
        "fuente": "contada", "titulo": "Lista de prueba", "estado": "fallo", "valor": None,
        "motivo": "cuota_agotada",
    }]


def test_un_resultado_sin_cupo_se_guarda_solo_unos_minutos(client, fuente, monkeypatch):
    vigencias = []
    original = caches["resultados"].set
    monkeypatch.setattr(
        caches["resultados"], "set",
        lambda clave, valor, timeout: (vigencias.append(timeout), original(clave, valor, timeout)),
    )
    fuente(_sin_cupo)
    analizar(client, "https://ejemplo.pe/inicio")
    fuente(lambda f: f.desconocido())
    analizar(client, "https://ejemplo.pe/otra")
    assert vigencias == [cache_motor.VIGENCIA_INCOMPLETO, 6 * HORA]


def test_un_resultado_peligroso_sin_cupo_conserva_su_vigencia(monkeypatch):
    vigencias = []
    monkeypatch.setattr(
        caches["resultados"], "set", lambda clave, valor, timeout: vigencias.append(timeout)
    )
    veredicto = calcular(Senales(fuentes=100, fuentes_con_deteccion=1))
    guardar_resultado(URL, veredicto, _datos(veredicto), incompleto=True)
    assert vigencias == [72 * HORA]
