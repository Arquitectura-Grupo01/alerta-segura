"""Privacidad del recorrido de la guía personalizada y de lo que se guarda de un análisis.

Datos ficticios. Cada prueba busca un dato concreto en el lugar donde podría quedar.
"""

import io
import logging
import pickle
from io import StringIO

import pytest
from django.core.cache import caches
from django.core.files.uploadhandler import TemporaryFileUploadHandler
from django.core.management import call_command
from django.urls import reverse
from PIL import Image

from analisis import caso
from analisis import contenido as analisis_de_contenido
from analisis.imagen import ImagenInvalida
from analisis.models import Analisis
from analisis.normalizacion import normalizar_url
from core.enmascarado import url_para_guardar
from core.models import EventoAuditoria, TipoEvento
from inteligencia import fuentes as modulo_fuentes
from inteligencia.fuentes import Fuente
from motor.reputacion import huella
from motor.riesgo import Nivel

# Valor ficticio de baja entropía: uno que parezca una clave lo marca gitleaks.
CODIGO = "codigoficticio0042"
DNI = "45678912"
URL = f"https://ingreso-bancoficticio.example/u/{DNI}/clave?token={CODIGO}&correo=ana%40correo.example"


class Detecta(Fuente):
    nombre = "detecta"
    titulo = "Lista de prueba"

    def _consultar(self, url):
        return self.deteccion()


@pytest.fixture(autouse=True)
def limpiar_caches():
    for nombre in ("default", "tecnica", "resultados"):
        caches[nombre].clear()


# --- Dirección que se guarda --------------------------------------------------------------


@pytest.mark.parametrize("url, esperada", [
    ("https://ejemplo.pe/confirmar?token=abc123", "https://ejemplo.pe/confirmar?token=[DATO]"),
    (f"https://x.example/u/{DNI}/pago", "https://x.example/u/[DATO]/pago"),
    ("https://x.example/u/ana%40correo.example", "https://x.example/u/[DATO]"),
    (f"https://{DNI}.x.example/", "https://[DATO].x.example/"),
    ("https://x.example/c/9f8e7d6c5b4a3928170/ok", "https://x.example/c/[DATO]/ok"),
    ("https://x.example/2026/banca-por-internet/", "https://x.example/2026/banca-por-internet/"),
    ("https://x.example/a?%3Cscript%3E=1&id=2", "https://x.example/a?[DATO]&id=[DATO]"),
])
def test_la_direccion_se_guarda_en_su_forma_minima(url, esperada):
    assert url_para_guardar(url) == esperada


def test_la_forma_minima_no_conserva_usuario_ni_fragmento():
    assert url_para_guardar("https://ana:clave@x.example/a#token=1") == "https://x.example/a"
    assert url_para_guardar("no es una dirección") == ""


@pytest.mark.django_db
def test_un_analisis_peligroso_guarda_la_forma_minima_y_la_huella(client, monkeypatch):
    monkeypatch.setattr(modulo_fuentes, "_FUENTES", [Detecta()])
    client.post(reverse("analizar"), {"enlace": URL})
    analisis = Analisis.objects.get()
    assert analisis.nivel >= Nivel.PELIGROSO
    assert CODIGO not in analisis.url and DNI not in analisis.url and "ana" not in analisis.url
    assert analisis.huella_url == huella(normalizar_url(URL))
    fila = Analisis.objects.filter(pk=analisis.pk).values().get()
    assert not any(CODIGO in str(valor) or DNI in str(valor) for valor in fila.values())


@pytest.mark.django_db
def test_un_analisis_leve_no_guarda_ni_la_forma_minima_ni_la_huella():
    analisis = Analisis.objects.create(
        tipo_entrada="enlace", dominio="x.example", nivel=int(Nivel.TEN_CUIDADO), puntaje=0,
        cobertura=0, version_reglas="3", url="https://x.example/a", huella_url="f" * 64,
    )
    analisis.refresh_from_db()
    assert (analisis.url, analisis.huella_url) == ("", "")


@pytest.mark.django_db
def test_la_limpieza_de_direcciones_viejas_cuenta_primero_y_aplica_con_permiso():
    vieja = Analisis.objects.create(
        tipo_entrada="enlace", dominio="ingreso-bancoficticio.example",
        nivel=int(Nivel.PELIGROSO), puntaje=90, cobertura=1, version_reglas="3",
        url=normalizar_url(URL),
    )
    salida = StringIO()
    call_command("minimizar_urls", stdout=salida)
    vieja.refresh_from_db()
    assert "Cambiarían 1" in salida.getvalue() and CODIGO in vieja.url
    call_command("minimizar_urls", aplicar=True, stdout=StringIO())
    vieja.refresh_from_db()
    assert CODIGO not in vieja.url and DNI not in vieja.url
    assert vieja.huella_url == huella(normalizar_url(URL))
    assert vieja.nivel == Nivel.PELIGROSO
    assert EventoAuditoria.objects.filter(tipo=TipoEvento.PURGA_DATOS).count() == 1
    otra = StringIO()
    call_command("minimizar_urls", aplicar=True, stdout=otra)
    assert "Se cambiaron 0" in otra.getvalue()


# --- Imágenes: nada en disco, tampoco si falla -----------------------------------------------


def _png():
    salida = io.BytesIO()
    Image.new("RGB", (300, 200), "white").save(salida, format="PNG")
    salida.seek(0)
    salida.name = "captura.png"
    return salida


@pytest.mark.parametrize("falla", [None, ImagenInvalida("No se pudo leer."), TimeoutError])
@pytest.mark.django_db
def test_la_imagen_se_lee_en_memoria_y_no_deja_temporales(
    client, settings, tmp_path, monkeypatch, falla
):
    settings.FILE_UPLOAD_TEMP_DIR = str(tmp_path)
    settings.ALERTA_MODELO_URL = ""

    def a_disco(*args, **kwargs):
        raise AssertionError("La imagen se escribió en un archivo temporal")

    monkeypatch.setattr(TemporaryFileUploadHandler, "new_file", a_disco)
    if falla is not None:
        def fallar(datos, departamento=""):
            raise falla
        monkeypatch.setattr(analisis_de_contenido, "analizar_imagen", fallar)
    try:
        client.post(reverse("analizar_imagen"), {"imagen": _png()})
    except TimeoutError:
        pass
    assert list(tmp_path.iterdir()) == []


# --- La guía del caso no deja rastro -------------------------------------------------------


@pytest.mark.django_db
def test_la_guia_del_caso_no_deja_datos_en_logs_ni_en_caches(client, monkeypatch, caplog, settings):
    from analisis import redaccion

    monkeypatch.setattr(modulo_fuentes, "_FUENTES", [Detecta()])
    settings.ALERTA_MODELO_URL = "http://modelo.interno.example"
    settings.ALERTA_GUIA_IA = True
    monkeypatch.setattr(
        redaccion, "pedir_modelo",
        lambda cuerpo, segundos: {"message": {"content": "no es json"}},
    )
    caplog.set_level(logging.DEBUG)
    client.post(reverse("analizar"), {"enlace": URL})
    analisis = Analisis.objects.get()
    token = caso.firmar(caso.contexto_de(analisis))
    respuestas = {"contexto": token, "paso": "detalle", "hechos": ["clave", "pago"],
                  "equipo": "android", "medio": "yape", "cuando": "hoy", "puede_entrar": "no",
                  "afectada": "no-se"}
    client.post(reverse("guia_caso"), respuestas)
    client.post(reverse("guia_caso_redaccion"), respuestas)
    registros = caplog.text
    for dato in (CODIGO, DNI, token, str(analisis.publico)):
        assert dato not in registros
    for nombre in ("default", "tecnica", "resultados"):
        for valor in caches[nombre]._cache.values():
            crudo = pickle.dumps(valor) if not isinstance(valor, bytes) else valor
            assert CODIGO.encode() not in crudo and DNI.encode() not in crudo
            assert token.encode() not in crudo
