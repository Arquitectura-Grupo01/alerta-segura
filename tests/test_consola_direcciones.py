"""Direcciones completas (decisión del 2026-12-03), permisos de la consola y contadores.

- Cada enlace analizado guarda la dirección recibida y la final, de cualquier nivel, una
  sola vez por dirección exacta. La forma mínima de `Analisis.url` no cambia.
- Solo la ve quien tiene `analisis.ver_direccion_completa` (el administrador). Ni la tabla
  normal ni el CSV normal la traen, y nunca se muestra como un enlace que se abra.
- La purga borra las direcciones que ya no usa ningún análisis.
- Los contadores diarios guardan solo totales de una lista cerrada.
"""

import logging
import pickle
from dataclasses import asdict
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from analisis import orquestador
from analisis.direcciones import registrar_direccion
from analisis.models import LARGO_MAXIMO_DIRECCION, Analisis, Direccion
from analisis.normalizacion import normalizar
from core import contadores
from core.cuentas import crear_cuenta_interna
from core.models import ContadorDiario
from core.roles import ADMINISTRADOR, ANALISTA
from curacion import retencion
from motor.reputacion import huella
from motor.riesgo import VERSION_INICIAL, Nivel, Senales

pytestmark = pytest.mark.django_db

CLAVE = "clave-de-prueba-larga"
CON_TOKEN = "https://banco-falso.example/verificar/45678912/clave?token=Xa91kLm2&utm_source=wa#paso2"
SEGURA = "https://www.ejemplo.pe/noticias?id=55&fbclid=abc"


@pytest.fixture
def analista(ingresar_consola):
    cuenta, _, _ = crear_cuenta_interna("ana-dir", CLAVE, ANALISTA)
    return ingresar_consola(cuenta)


@pytest.fixture
def administrador(client, ingresar_consola):
    cuenta, _, _ = crear_cuenta_interna("admin-dir", CLAVE, ADMINISTRADOR)
    return ingresar_consola(cuenta)


def analizar(enlace):
    return orquestador.analizar_enlace(normalizar(enlace))


def con_direccion(url, nivel=Nivel.SEGURO, **extra):
    senales = {**asdict(Senales(fuentes=0, edad_dias=4000, marca=0)), "heuristicas": []}
    return Analisis.objects.create(
        tipo_entrada=Analisis.Tipo.ENLACE, dominio="ejemplo.pe", nivel=nivel, puntaje=10,
        cobertura=90, version_reglas=VERSION_INICIAL.numero, senales=senales,
        direccion_recibida=registrar_direccion(url), fecha=timezone.now(), **extra,
    )


# --- Qué se guarda ------------------------------------------------------------------------


def test_se_guarda_la_direccion_completa_de_cualquier_nivel():
    analisis = analizar(SEGURA)
    assert analisis.nivel != Nivel.PELIGROSO
    assert analisis.direccion_recibida.url == SEGURA
    # La forma mínima y la huella de `Analisis` siguen siendo solo para Peligroso o más.
    assert analisis.url == "" and analisis.huella_url == ""


def test_la_recibida_conserva_fragmento_y_parametros_de_rastreo():
    analisis = analizar(CON_TOKEN)
    direccion = analisis.direccion_recibida
    assert direccion.url == CON_TOKEN
    assert direccion.patron == "/verificar/{n}/clave"
    assert direccion.dominio == "banco-falso.example"
    # La huella normalizada es la misma que usan la caché y la curación.
    assert direccion.huella_normalizada == huella(normalizar(CON_TOKEN).url)
    # El destino final es la página donde terminó, sin el fragmento que el navegador no envía.
    assert analisis.direccion_final.url == normalizar(CON_TOKEN).url_con_parametros


def test_una_direccion_repetida_se_guarda_una_vez():
    primero, segundo = analizar(CON_TOKEN), analizar(CON_TOKEN)
    assert segundo.desde_cache
    assert primero.direccion_recibida_id == segundo.direccion_recibida_id
    assert Direccion.objects.filter(url=CON_TOKEN).count() == 1


def test_una_direccion_muy_larga_se_guarda_cortada_y_lo_dice():
    larga = "https://ejemplo.pe/" + "a" * (LARGO_MAXIMO_DIRECCION + 100)
    direccion = registrar_direccion(larga)
    assert direccion.recortada
    assert len(direccion.url) == LARGO_MAXIMO_DIRECCION


def test_la_direccion_no_llega_a_los_logs(caplog):
    with caplog.at_level(logging.DEBUG):
        analizar(CON_TOKEN)
    assert "Xa91kLm2" not in caplog.text
    assert "45678912" not in caplog.text


# --- Quién la ve --------------------------------------------------------------------------


def test_el_administrador_ve_la_direccion_completa_y_no_es_un_enlace(administrador):
    analisis = analizar(CON_TOKEN)
    html = administrador.get(reverse("admin:consola_detalle", args=[analisis.pk])
                             ).content.decode()
    assert "Xa91kLm2" in html
    assert 'href="https://banco-falso.example' not in html
    # La forma mínima también está, para comparar.
    assert "/verificar/[DATO]/clave?token=[DATO]" in html


def test_el_analista_no_ve_la_direccion_completa(analista):
    analisis = analizar(CON_TOKEN)
    detalle = analista.get(reverse("admin:consola_detalle", args=[analisis.pk])).content.decode()
    assert "Xa91kLm2" not in detalle
    assert "Solo la ve una cuenta con el permiso" in detalle
    direcciones = analista.get(reverse("admin:consola_direcciones")).content.decode()
    assert "Xa91kLm2" not in direcciones
    # Buscar por un tramo de la dirección no la revela: el analista no busca en ella.
    busqueda = analista.get(reverse("admin:consola_explorador"), {"q": "Xa91kLm2"})
    assert busqueda.context["pagina"].paginator.count == 0


def test_el_administrador_busca_por_un_tramo_de_la_direccion(administrador):
    analisis = analizar(CON_TOKEN)
    respuesta = administrador.get(reverse("admin:consola_explorador"), {"q": "Xa91kLm2"})
    assert [f["a"].pk for f in respuesta.context["filas"]] == [analisis.pk]


def test_la_tabla_del_explorador_muestra_la_forma_minima(administrador):
    analizar(CON_TOKEN)
    html = administrador.get(reverse("admin:consola_explorador")).content.decode()
    assert "Xa91kLm2" not in html
    assert "token=[DATO]" in html


def test_la_direccion_exacta_agrupa_sus_consultas(administrador):
    uno = con_direccion(CON_TOKEN)
    con_direccion(CON_TOKEN)
    con_direccion(CON_TOKEN.replace("45678912", "11112222"))
    respuesta = administrador.get(reverse("admin:consola_direcciones"))
    totales = respuesta.context["datos"]["totales"]
    assert (totales["enlaces"], totales["exactas"]) == (3, 2)
    # Las dos direcciones distintas comparten patrón: la campaña cambia el número.
    patrones = respuesta.context["datos"]["patrones"]
    assert patrones[0]["cantidad"] == 3 and patrones[0]["exactas"] == 2
    filtradas = administrador.get(reverse("admin:consola_explorador"), {
        "direccion": uno.direccion_recibida_id, "origen": "todos"})
    assert filtradas.context["pagina"].paginator.count == 2


def test_la_curacion_confirma_la_direccion_de_un_resultado_leve(administrador):
    from curacion import servicios
    from curacion.models import ReporteDesacuerdo
    from motor.models import Reputacion

    analisis = analizar(SEGURA)
    ReporteDesacuerdo.objects.create(analisis=analisis, tipo="era_estafa")
    usuario = crear_cuenta_interna("otro-admin", CLAVE, ADMINISTRADOR)[0]
    servicios.resolver_caso(dominio=analisis.dominio, decision="confirmar",
                            solo_direcciones=True, justificacion="Confirmado", usuario=usuario)
    confirmada = Reputacion.objects.get(tipo=Reputacion.Tipo.URL,
                                        clave=huella(normalizar(SEGURA).url))
    assert confirmada.confirmado_por_analista


# --- Permisos de las rutas nuevas ---------------------------------------------------------

RUTAS = ("admin:index", "admin:consola_explorador", "admin:consola_direcciones",
         "admin:consola_qr", "admin:consola_capturas", "admin:consola_textos",
         "admin:consola_guia", "admin:consola_amenazas", "admin:consola_operacion",
         "admin:consola_informe", "admin:consola_csv", "admin:consola_xlsx")
SOLO_ADMINISTRADOR = ("admin:consola_catalogo", "admin:consola_auditoria", "admin:consola_tecnico")


def test_sin_sesion_las_rutas_nuevas_van_al_ingreso(client):
    for ruta in (*RUTAS, *SOLO_ADMINISTRADOR):
        assert client.get(reverse(ruta)).status_code == 302, ruta
    assert client.get(reverse("admin:consola_detalle", args=[1])).status_code == 302


def test_una_cuenta_sin_rol_no_abre_nada(django_user_model, ingresar_consola):
    sin_rol = django_user_model.objects.create_user("sin-rol", password=CLAVE, is_staff=True)
    consola = ingresar_consola(sin_rol)
    analisis = con_direccion(SEGURA)
    for ruta in (*RUTAS, *SOLO_ADMINISTRADOR):
        assert consola.get(reverse(ruta)).status_code == 403, ruta
    assert consola.get(reverse("admin:consola_detalle", args=[analisis.pk])).status_code == 403


def test_el_analista_no_abre_catalogo_auditoria_ni_administracion_tecnica(analista):
    for ruta in SOLO_ADMINISTRADOR:
        assert analista.get(reverse(ruta)).status_code == 403, ruta
    menu = analista.get(reverse("admin:index")).content.decode()
    assert reverse("admin:consola_auditoria") not in menu


def test_el_menu_marca_la_pagina_actual(administrador):
    html = administrador.get(reverse("admin:consola_qr")).content.decode()
    assert f'href="{reverse("admin:consola_qr")}" aria-current="page"' in html


# --- Retención ----------------------------------------------------------------------------


def test_la_purga_borra_las_direcciones_que_ya_no_se_usan():
    viejo = con_direccion(CON_TOKEN)
    Analisis.objects.filter(pk=viejo.pk).update(fecha=timezone.now() - timedelta(days=400))
    vigente = con_direccion(SEGURA)
    assert retencion.contar(timezone.now())["direcciones"] == 1
    totales = retencion.purgar(timezone.now())
    assert totales["analisis"] == 1 and totales["direcciones"] == 1
    assert list(Direccion.objects.values_list("pk", flat=True)) == [vigente.direccion_recibida_id]


# --- Contadores ---------------------------------------------------------------------------


def test_un_contador_suma_por_dia_y_valor():
    contadores.sumar("guia_apertura", "pago")
    contadores.sumar("guia_apertura", "pago")
    contadores.sumar("guia_apertura", "clic")
    filas = dict(ContadorDiario.objects.values_list("valor", "cantidad"))
    assert filas == {"pago": 2, "clic": 1}


@pytest.mark.parametrize("evento,valor", [
    ("no_existe", ""), ("guia_apertura", "texto libre de la persona"), ("limite_429", "1.2.3.4"),
])
def test_un_contador_solo_acepta_valores_de_su_lista(evento, valor):
    with pytest.raises(ValueError):
        contadores.sumar(evento, valor)
    assert not ContadorDiario.objects.exists()


def test_cada_politica_del_limite_tiene_su_contador():
    from core import entrada

    politicas = {valor.nombre for valor in vars(entrada).values()
                 if isinstance(valor, entrada.Politica)}
    assert politicas == contadores.POLITICAS


def test_la_guia_cuenta_sin_guardar_las_respuestas():
    """Los contadores de la guía solo tienen códigos de la lista: nunca una respuesta."""
    for evento in ("guia_apertura", "guia_plan", "guia_plan_canal", "guia_redaccion"):
        assert all(len(valor) <= 20 and valor.replace("_", "").isalnum()
                   for valor in contadores.EVENTOS[evento])


def test_la_direccion_final_no_entra_a_la_cache_de_resultados():
    from django.core.cache import caches

    analizar(CON_TOKEN)
    guardado = caches["resultados"]._cache.values()
    assert guardado
    for valor in guardado:
        crudo = valor if isinstance(valor, bytes) else pickle.dumps(valor)
        assert b"Xa91kLm2" not in crudo and b"45678912" not in crudo
    segundo = analizar(CON_TOKEN)
    assert segundo.desde_cache
    assert segundo.direccion_final.url.endswith("token=Xa91kLm2&utm_source=wa")


def test_los_tramos_de_tiempo():
    assert [contadores.tramo(s) for s in (0.2, 2, 7.9, 9, 20, 31)] == [
        "0-1 s", "1-3 s", "3-8 s", "8-15 s", "15-30 s", "30 s o más"]


def test_un_429_se_cuenta_por_politica(client):
    for _ in range(31):
        respuesta = client.post(reverse("analizar"), {"enlace": "notiene"})
    assert respuesta.status_code == 429
    assert ContadorDiario.objects.get(evento="limite_429").valor == "analisis"


def test_el_tiempo_de_cada_analisis_se_cuenta_por_tramo(client):
    client.post(reverse("analizar"), {"enlace": SEGURA})
    client.post(reverse("analizar"), {"enlace": SEGURA})
    eventos = dict(ContadorDiario.objects.values_list("evento", "cantidad"))
    assert eventos == {"tiempo_enlace": 1, "tiempo_enlace_cache": 1}


def test_la_seccion_de_la_guia_dice_cuando_todavia_no_se_media(administrador):
    html = administrador.get(reverse("admin:consola_guia")).content.decode()
    assert "Todavía no se medía en este período" in html
    contadores.sumar("guia_apertura", "clic")
    html = administrador.get(reverse("admin:consola_guia")).content.decode()
    assert "Todavía no se medía" not in html
