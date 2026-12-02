"""Versiones de reglas en la base (tarea 21) y su calibración desde la consola (tarea 46)."""

from dataclasses import replace
from types import MappingProxyType

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import DatabaseError, IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from analisis.models import Analisis
from core.models import EventoAuditoria, TipoEvento
from motor import versiones
from motor.models import VersionAplicada, VersionReglas
from motor.riesgo import VERSION_INICIAL, Nivel, Senales, calcular

ENLACE = "http://192.0.2.10/verifica"
# Sin fuentes que respondan ni edad: solo cuentan las heurísticas, IP (40) y palabras (20).
# Con la versión inicial el puntaje 60 da Peligroso; con UMBRALES_ALTOS, Ten cuidado.
UMBRALES_ALTOS = (
    (30, Nivel.SEGURO), (70, Nivel.TEN_CUIDADO), (90, Nivel.PELIGROSO), (100, Nivel.PELIGRO_ALTO),
)

SENALES_DE_PRUEBA = [
    Senales(),
    Senales(heuristicas=("acortador",)),
    Senales(heuristicas=("ip_como_dominio", "palabras_sospechosas"), edad_dias=3, marca=100),
    Senales(heuristicas=(), edad_dias=4000, marca=0, fuentes=0),
    Senales(fuentes=100, fuentes_con_deteccion=1, edad_dias=200),
    Senales(fuentes=100, fuentes_con_deteccion=2),
    Senales(fuentes=50, fuentes_en_duda=True, edad_dias=20),
    Senales(tipo_entrada="texto", ingenieria_social=75, credenciales_con_urgencia=True),
    Senales(tipo_entrada="captura", marca=60, ingenieria_social=25),
]


def guardar_version(numero, *, activa=False, aplicada=True, **cambios):
    """Guarda en la base una copia de la versión inicial con otro número y estos cambios."""
    reglas = replace(VERSION_INICIAL, numero=numero, **cambios)
    return VersionReglas.objects.create(
        **versiones.a_campos(reglas), activa=activa,
        aplicada_en=timezone.now() if aplicada else None,
    )


def analizar(client, enlace=ENLACE):
    client.post(reverse("analizar"), {"enlace": enlace})
    return Analisis.objects.order_by("-id").first()


# --- Tarea 21: conversión y validación --------------------------------------

def test_la_version_inicial_es_valida():
    versiones.validar(VERSION_INICIAL)


@pytest.mark.django_db
def test_una_version_guardada_en_la_base_da_los_mismos_resultados():
    fila = VersionReglas.objects.create(**versiones.a_campos(VERSION_INICIAL))
    fila.refresh_from_db()
    leida = versiones.a_reglas(fila)
    assert leida == VERSION_INICIAL
    for senales in SENALES_DE_PRUEBA:
        assert calcular(senales, leida) == calcular(senales, VERSION_INICIAL)


@pytest.mark.parametrize(("campo", "valor"), [
    ("pesos", {"fuentes": 40}),
    ("pesos", {"fuentes": "40", "edad": 25, "heuristicas": 15, "marca": 10,
               "ingenieria_social": 10}),
    ("pesos", {"fuentes": True, "edad": 25, "heuristicas": 15, "marca": 10,
               "ingenieria_social": 10}),
    ("pesos", {"fuentes": 50, "edad": 25, "heuristicas": 15, "marca": 10,
               "ingenieria_social": 10}),
    ("puntos_heuristicas", {"ip": 40}),
    ("umbrales", [[20, 0], [50, 1], [80, 2]]),
    ("umbrales", [[20, 0], [50, 1], [80, 2], [100, 7]]),
    ("umbrales", [[50, 0], [20, 1], [80, 2], [100, 3]]),
    ("umbrales", "20,50,80,100"),
    ("aplicables", {"enlace": ["fuentes"]}),
    ("aplicables", {**{t: ["marca"] for t in ("captura", "qr", "texto")}, "enlace": ["otra"]}),
    ("vigencia_analisis", [[30, 24], [365, 168]]),
    ("vigencia_analisis", [[None, 0]]),
    ("cobertura_minima", 60),
    ("dias_web_nueva", 7),
    ("aporte_maximo_modelo", 20),
])
@pytest.mark.django_db
def test_una_version_danada_en_la_base_no_se_usa(campo, valor):
    # Alguien cambia la fila por fuera de la consola.
    fila = guardar_version("9", activa=True, aplicada=False)
    setattr(fila, campo, valor)
    fila.save()
    fila.refresh_from_db()
    with pytest.raises(ValidationError):
        versiones.a_reglas(fila)
    assert versiones.version_activa() is VERSION_INICIAL
    assert versiones.version("9") is VERSION_INICIAL


@pytest.mark.parametrize("cambios", [
    {"cobertura_minima": 69},
    {"dias_web_nueva": 29},
    {"aporte_maximo_modelo": 11},
    {"suplantacion_minima": 0},
    {"pesos": MappingProxyType({**VERSION_INICIAL.pesos, "fuentes": 41})},
    # Un enlace sin peso en ninguna de sus señales.
    {"pesos": MappingProxyType({"fuentes": 0, "edad": 0, "heuristicas": 0, "marca": 0,
                                "ingenieria_social": 100})},
    {"umbrales": ((20, Nivel.SEGURO), (20, Nivel.TEN_CUIDADO), (80, Nivel.PELIGROSO),
                  (100, Nivel.PELIGRO_ALTO))},
    {"umbrales": ((20, Nivel.SEGURO), (50, Nivel.TEN_CUIDADO), (80, Nivel.PELIGROSO),
                  (90, Nivel.PELIGRO_ALTO))},
])
def test_ninguna_version_afloja_los_pisos_de_los_requisitos(cambios):
    with pytest.raises(ValidationError):
        versiones.validar(replace(VERSION_INICIAL, **cambios))


# --- Tarea 21: lectura de la base -------------------------------------------

@pytest.mark.django_db
def test_sin_versiones_en_la_base_vale_la_inicial():
    assert versiones.version_activa() is VERSION_INICIAL
    assert versiones.version(VERSION_INICIAL.numero) is VERSION_INICIAL
    # Las versiones 1 y 2 son anteriores a la tabla.
    assert versiones.version("1") is VERSION_INICIAL


@pytest.mark.django_db
def test_si_la_base_falla_vale_la_inicial(monkeypatch):
    guardar_version("4", activa=True, cobertura_minima=80)

    def falla(*args, **kwargs):
        raise DatabaseError("sin conexión")

    monkeypatch.setattr(VersionReglas.objects, "filter", falla)
    assert versiones.version_activa() is VERSION_INICIAL
    assert versiones.version("4") is VERSION_INICIAL
    monkeypatch.undo()
    # El fallo no queda en memoria: apenas la base responde, vale la versión activa.
    assert versiones.version_activa().numero == "4"


@pytest.mark.django_db
def test_la_version_activa_queda_en_memoria_unos_segundos(monkeypatch, django_assert_num_queries):
    reloj = [1000.0]
    monkeypatch.setattr(versiones.time, "monotonic", lambda: reloj[0])
    guardar_version("4", activa=True, cobertura_minima=80)
    with django_assert_num_queries(1):
        assert versiones.version_activa().cobertura_minima == 80
        assert versiones.version_activa().cobertura_minima == 80
    reloj[0] += versiones.SEGUNDOS_EN_MEMORIA
    with django_assert_num_queries(1):
        versiones.version_activa()


@pytest.mark.django_db
def test_una_version_aplicada_se_lee_una_sola_vez(django_assert_num_queries):
    guardar_version("4", cobertura_minima=80)
    with django_assert_num_queries(1):
        assert versiones.version("4").cobertura_minima == 80
        assert versiones.version("4").cobertura_minima == 80


@pytest.mark.django_db
def test_solo_una_version_activa():
    guardar_version("4", activa=True)
    with pytest.raises(IntegrityError), transaction.atomic():
        guardar_version("5", activa=True)
    assert VersionReglas.objects.filter(activa=True).count() == 1


@pytest.mark.django_db
def test_el_numero_de_version_no_se_repite():
    guardar_version("4")
    with pytest.raises(IntegrityError), transaction.atomic():
        guardar_version("4", aplicada=False)


@pytest.mark.django_db
def test_una_version_aplicada_no_se_edita_ni_se_borra():
    fila = guardar_version("4")
    fila.pesos = {**fila.pesos, "fuentes": 45, "edad": 20}
    with pytest.raises(VersionAplicada):
        fila.save()
    with pytest.raises(VersionAplicada):
        VersionReglas.objects.filter(pk=fila.pk).update(cobertura_minima=90)
    with pytest.raises(VersionAplicada):
        fila.delete()
    with pytest.raises(VersionAplicada):
        VersionReglas.objects.all().delete()
    fila.refresh_from_db()
    assert fila.pesos["fuentes"] == VERSION_INICIAL.pesos["fuentes"]
    # Encenderla o apagarla no cambia sus reglas.
    fila.activa = True
    fila.save()


@pytest.mark.django_db
def test_una_candidata_se_edita_hasta_que_se_aplica():
    fila = guardar_version("4", aplicada=False)
    fila.cobertura_minima = 90
    fila.save()
    fila.refresh_from_db()
    assert fila.cobertura_minima == 90


# --- Tarea 21: carga de la versión inicial ----------------------------------

@pytest.mark.django_db
def test_cargar_reglas_deja_activa_la_version_inicial_y_es_idempotente():
    call_command("cargar_reglas", verbosity=0)
    call_command("cargar_reglas", verbosity=0)
    fila = VersionReglas.objects.get()
    assert (fila.numero, fila.activa, fila.aplicada) == (VERSION_INICIAL.numero, True, True)
    assert versiones.a_reglas(fila) == VERSION_INICIAL
    assert versiones.version_activa() == VERSION_INICIAL
    evento = EventoAuditoria.objects.get(tipo=TipoEvento.CAMBIO_REGLAS)
    assert evento.detalle == {"accion": "carga_inicial", "numero": VERSION_INICIAL.numero}


@pytest.mark.django_db
def test_cargar_reglas_no_reemplaza_una_version_calibrada():
    guardar_version("4", activa=True, cobertura_minima=80)
    call_command("cargar_reglas", verbosity=0)
    assert list(VersionReglas.objects.values_list("numero", "activa")) == [("4", True)]
    assert versiones.version_activa().cobertura_minima == 80


# --- Tarea 21: reproducibilidad con la versión de la base -------------------

@pytest.mark.django_db
def test_un_analisis_nuevo_usa_la_version_activa_de_la_base(client):
    guardar_version("4", activa=True, umbrales=UMBRALES_ALTOS)
    guardado = analizar(client)
    assert guardado.version_reglas == "4"
    assert guardado.nivel == Nivel.TEN_CUIDADO
    assert guardado.pesos == {"fuentes": 40, "edad": 25, "heuristicas": 15, "marca": 10}


@pytest.mark.django_db
def test_un_analisis_guardado_se_muestra_con_la_version_que_uso(client):
    cuatro = guardar_version("4", activa=True, umbrales=UMBRALES_ALTOS)
    guardado = analizar(client)
    # Se aplica otra versión: el resultado guardado no cambia de nivel al volver a verlo.
    VersionReglas.objects.filter(pk=cuatro.pk).update(activa=False)
    guardar_version("5", activa=True)
    versiones.olvidar()

    pagina = client.get(reverse("resultado", args=[guardado.publico])).content.decode()
    assert 'id="resultado-nivel">Ten cuidado</h1>' in pagina
    senales = Senales(**{**guardado.senales, "heuristicas": tuple(guardado.senales["heuristicas"])})
    assert calcular(senales, versiones.version("4")).puntaje == guardado.puntaje

    # La siguiente consulta del mismo enlace se calcula con la versión 5.
    nuevo = analizar(client)
    assert (nuevo.version_reglas, nuevo.nivel, nuevo.desde_cache) == ("5", Nivel.PELIGROSO, False)
