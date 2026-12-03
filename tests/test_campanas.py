"""Tarea 47: agrupación en campañas, estado inactiva, fusión y separación."""
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from analisis.huella import simhash
from analisis.models import Analisis
from core.cuentas import crear_cuenta_interna
from core.models import EventoAuditoria, TipoEvento
from core.roles import ANALISTA
from curacion import campanas
from curacion.models import Campana, ObservacionCampana
from motor.riesgo import Nivel

pytestmark = pytest.mark.django_db

MENSAJE = (
    "Estimado cliente, su cuenta fue bloqueada por seguridad. Ingrese hoy a la web para "
    "validar sus datos y evitar la suspensión definitiva de su tarjeta."
)
JUSTIFICACION = "Son la misma estafa de la tarjeta bloqueada"


def crear(dominio="uno.example", nivel=Nivel.PELIGROSO, **campos):
    datos = {
        "tipo_entrada": "texto", "dominio": dominio, "nivel": nivel, "puntaje": 70,
        "cobertura": 1.0, "version_reglas": "v1",
    }
    return Analisis.objects.create(**{**datos, **campos})


@pytest.fixture
def analista(ingresar_consola):
    cuenta, _, _ = crear_cuenta_interna("ana-campanas", "clave-de-prueba-larga", ANALISTA)
    return cuenta, ingresar_consola(cuenta)


def test_dos_mensajes_casi_iguales_con_dominios_distintos_quedan_en_una_campana():
    otro = MENSAJE.replace("Estimado cliente", "Estimada clienta").replace("hoy", "ahora")
    crear("uno.example", huella=simhash(MENSAJE))
    crear("otro.example", huella=simhash(otro))
    campana = Campana.objects.get()
    assert campana.volumen == 2
    assert campana.dominios == ["uno.example", "otro.example"]
    assert ObservacionCampana.objects.filter(campana=campana).count() == 2


def test_mensajes_distintos_crean_campanas_distintas():
    crear("uno.example", huella=simhash(MENSAJE))
    crear("otro.example", huella=simhash("Hola, confirmo la reunión del jueves en Miraflores."))
    assert Campana.objects.count() == 2


def test_mismo_dominio_registrable_es_la_misma_campana():
    crear("login.banco-falso.example", patron_ruta="/a")
    crear("pagos.banco-falso.example", patron_ruta="/b")
    assert Campana.objects.count() == 1


def test_misma_marca_y_mismo_patron_de_ruta_es_la_misma_campana():
    crear("uno.example", marca_suplantada="Banco Ficticio", patron_ruta="/pe/login/{x}")
    crear("otro.test", marca_suplantada="Banco Ficticio", patron_ruta="/pe/login/{x}")
    crear("tercero.test", marca_suplantada="Banco Ficticio", patron_ruta="/otro")
    assert Campana.objects.count() == 2


def test_seguro_nunca_crea_campana():
    crear(nivel=Nivel.SEGURO, huella=simhash(MENSAJE), marca_suplantada="Banco Ficticio")
    assert not Campana.objects.exists()


def test_sin_evidencia_de_agrupacion_no_hay_campana():
    crear(nivel=Nivel.TEN_CUIDADO)
    assert not Campana.objects.exists()


def test_una_campana_sin_observaciones_en_31_dias_figura_inactiva():
    crear(huella=simhash(MENSAJE), fecha=timezone.now() - timedelta(days=31))
    crear("otro.example", huella=simhash("Gane un premio, responda hoy mismo con su clave."))
    vieja, reciente = Campana.objects.order_by("ultima_observacion")
    assert vieja.estado == Campana.Estado.INACTIVA
    assert reciente.estado == Campana.Estado.ACTIVA
    assert list(Campana.objects.activas()) == [reciente]


def test_un_analisis_nuevo_no_entra_a_una_campana_inactiva():
    crear(huella=simhash(MENSAJE), fecha=timezone.now() - timedelta(days=31))
    crear("otro.example", huella=simhash(MENSAJE))
    assert Campana.objects.count() == 2


def test_fusionar_exige_justificacion_y_queda_auditado(analista):
    cuenta, _ = analista
    crear("uno.example", huella=simhash(MENSAJE))
    crear("otro.example", huella=simhash("Gane un premio, responda hoy mismo con su clave."))
    origen, destino = Campana.objects.order_by("id")
    with pytest.raises(ValidationError):
        campanas.fusionar(origen=origen, destino=destino, justificacion=" ", usuario=cuenta)
    assert not EventoAuditoria.objects.filter(tipo=TipoEvento.DECISION_CURACION).exists()
    campanas.fusionar(
        origen=origen, destino=destino, justificacion=JUSTIFICACION, usuario=cuenta,
    )
    origen.refresh_from_db()
    destino.refresh_from_db()
    assert origen.fusionada_en == destino
    assert origen.estado == Campana.Estado.FUSIONADA
    assert destino.volumen == 2
    evento = EventoAuditoria.objects.get(tipo=TipoEvento.DECISION_CURACION)
    assert evento.usuario == cuenta
    assert evento.detalle["accion"] == "fusionar_campanas"


def test_separar_exige_justificacion_y_queda_auditado(analista):
    cuenta, _ = analista
    uno = crear("uno.example", huella=simhash(MENSAJE))
    otro = crear("otro.example", huella=simhash(MENSAJE))
    campana = Campana.objects.get()
    with pytest.raises(ValidationError):
        campanas.separar(campana=campana, analisis_ids=[otro.pk], justificacion="", usuario=cuenta)
    nueva = campanas.separar(
        campana=campana, analisis_ids=[otro.pk], justificacion=JUSTIFICACION, usuario=cuenta,
    )
    campana.refresh_from_db()
    assert (campana.volumen, nueva.volumen) == (1, 1)
    assert campana.dominios == [uno.dominio]
    assert nueva.dominios == [otro.dominio]
    assert ObservacionCampana.objects.get(analisis=otro).campana == nueva
    evento = EventoAuditoria.objects.get(tipo=TipoEvento.DECISION_CURACION)
    assert evento.detalle["accion"] == "separar_campana"


def test_separar_no_deja_vacia_la_campana_original(analista):
    cuenta, _ = analista
    crear(huella=simhash(MENSAJE))
    campana = Campana.objects.get()
    with pytest.raises(ValidationError):
        campanas.separar(
            campana=campana, analisis_ids=[Analisis.objects.get().pk],
            justificacion=JUSTIFICACION, usuario=cuenta,
        )


def test_fusionar_sin_permiso_se_niega(django_user_model):
    cuenta = django_user_model.objects.create_user("sin-rol", password="x", is_staff=True)
    crear("uno.example", huella=simhash(MENSAJE))
    crear("otro.example", huella=simhash("Gane un premio, responda hoy mismo con su clave."))
    origen, destino = Campana.objects.order_by("id")
    with pytest.raises(PermissionDenied):
        campanas.fusionar(origen=origen, destino=destino, justificacion="x", usuario=cuenta)


def test_la_consola_lista_y_fusiona_campanas(analista):
    _, cliente = analista
    crear("uno.example", huella=simhash(MENSAJE))
    crear("otro.example", huella=simhash("Gane un premio, responda hoy mismo con su clave."))
    origen, destino = Campana.objects.order_by("id")
    lista = cliente.get(reverse("admin:curacion_campana_changelist"))
    assert lista.status_code == 200
    assert "Activa" in lista.content.decode()
    ruta = reverse("admin:curacion_campana_fusionar", args=[origen.pk])
    sin = cliente.post(ruta, {"destino": destino.pk, "justificacion": ""})
    assert sin.status_code == 200
    origen.refresh_from_db()
    assert origen.fusionada_en_id is None
    ok = cliente.post(ruta, {"destino": destino.pk, "justificacion": JUSTIFICACION})
    assert ok.status_code == 302
    origen.refresh_from_db()
    assert origen.fusionada_en == destino


def test_las_vistas_de_campanas_sin_sesion_dan_302_o_403(client):
    campana = Campana.objects.create(nombre="x")
    rutas = [
        reverse("admin:curacion_campana_changelist"),
        reverse("admin:curacion_campana_fusionar", args=[campana.pk]),
        reverse("admin:curacion_campana_separar", args=[campana.pk]),
    ]
    for ruta in rutas:
        for metodo in (client.get, client.post):
            assert metodo(ruta).status_code in (302, 403), ruta


def test_el_panel_cuenta_solo_las_campanas_activas(analista):
    from consola.metricas import pendientes

    crear(huella=simhash(MENSAJE))
    vieja = crear("otra.example", huella=simhash("Ganaste un bono del Estado, cóbralo hoy"))
    Campana.objects.filter(observaciones__analisis=vieja).update(
        ultima_observacion=timezone.now() - timedelta(days=31)
    )
    assert pendientes()["campanas_activas"] == 1
    _, cliente = analista
    respuesta = cliente.get(reverse("admin:index"))
    assert respuesta.context["actuales"]["pendientes"]["campanas_activas"] == 1
