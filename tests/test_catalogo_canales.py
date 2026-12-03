"""Canales oficiales: solicitud, doble aprobación con TOTP, vencimiento y carga del catálogo."""

import json
from datetime import date, timedelta
from io import StringIO
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from django.utils import timezone
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

from catalogo import canales
from catalogo.management.commands import cargar_catalogo
from catalogo.models import (
    CanalOficial,
    DominioOficial,
    HistorialCanal,
    Marca,
)
from core.models import EventoAuditoria, TipoEvento
from core.roles import ADMINISTRADOR

HOY = timezone.localdate()
ARCHIVO = Path(__file__).resolve().parent.parent / "catalogo" / "datos" / "peru.json"


def _admin(nombre):
    cuenta = get_user_model().objects.create_user(username=nombre, password="x", is_staff=True)
    cuenta.groups.add(Group.objects.get_or_create(name=ADMINISTRADOR)[0])
    return cuenta


def _codigo(usuario):
    """Un código TOTP válido y sin usar: cada llamada corre el reloj del dispositivo un paso."""
    dispositivo, _ = TOTPDevice.objects.get_or_create(user=usuario, defaults={"confirmed": True})
    dispositivo.t0 -= dispositivo.step
    # Un intento fallido anterior frena el siguiente (django-otp): la prueba lo deja en cero.
    dispositivo.throttling_failure_count = 0
    dispositivo.throttling_failure_timestamp = None
    dispositivo.save(update_fields=["t0", "throttling_failure_count",
                                    "throttling_failure_timestamp"])
    return str(totp(dispositivo.bin_key, step=dispositivo.step, t0=dispositivo.t0,
                    digits=dispositivo.digits)).zfill(6)


@pytest.fixture
def admins(db):
    return _admin("solicita"), _admin("aprueba")


@pytest.fixture
def marca(db):
    marca = Marca.objects.create(nombre="Banco Ficticio", clave="banco-ficticio",
                                 tipo=Marca.Tipo.BANCO)
    DominioOficial.objects.create(
        marca=marca, dominio="bancoficticio.example", estado=DominioOficial.Estado.APROBADO,
        fuente_verificacion="https://registro.example/",
    )
    return marca


def _solicitar(marca, usuario, **extra):
    datos = {
        "marca_id": marca.pk, "tipo": CanalOficial.Tipo.TELEFONO, "valor": "(01) 555-0101",
        "finalidad": CanalOficial.Finalidad.BLOQUEO,
        "fuente_verificacion": "https://www.bancoficticio.example/canales",
        "fecha_verificacion": HOY, "usuario": usuario, "motivo": "Leído en su web",
        **extra,
    }
    return canales.solicitar_canal(**datos)


@pytest.mark.django_db
def test_un_canal_nuevo_queda_pendiente_y_no_se_muestra(marca, admins):
    canal = _solicitar(marca, admins[0])
    assert canal.estado == CanalOficial.Estado.PENDIENTE and not canal.activo
    assert canal.revisar_antes == HOY + timedelta(days=180)
    assert not CanalOficial.objects.vigentes().exists()
    assert HistorialCanal.objects.get().accion == HistorialCanal.Accion.SOLICITUD
    assert EventoAuditoria.objects.filter(tipo=TipoEvento.CAMBIO_CATALOGO).exists()


@pytest.mark.parametrize("fuente", [
    "http://www.bancoficticio.example/canales",
    "https://bancoficticio.example.otra-web.example/canales",
    "https://bancofictici0.example/canales",
    "https://foro.example/numero-del-banco",
])
@pytest.mark.django_db
def test_la_fuente_tiene_que_ser_la_web_oficial_o_un_registro_publico(marca, admins, fuente):
    with pytest.raises(ValidationError):
        _solicitar(marca, admins[0], fuente_verificacion=fuente)


@pytest.mark.django_db
def test_un_registro_publico_vale_como_fuente(marca, admins):
    canal = _solicitar(marca, admins[0], fuente_verificacion="https://www.gob.pe/entidad")
    assert canal.pk


@pytest.mark.django_db
def test_no_se_acepta_una_fecha_futura_ni_un_canal_repetido(marca, admins):
    with pytest.raises(ValidationError):
        _solicitar(marca, admins[0], fecha_verificacion=HOY + timedelta(days=1))
    _solicitar(marca, admins[0])
    with pytest.raises(ValidationError):
        _solicitar(marca, admins[0])


@pytest.mark.django_db
def test_quien_no_es_administrador_no_solicita(marca):
    cuenta = get_user_model().objects.create_user(username="analista", password="x", is_staff=True)
    with pytest.raises(PermissionError):
        _solicitar(marca, cuenta)


@pytest.mark.django_db(transaction=True)
def test_otro_administrador_lo_aprueba_con_su_totp(marca, admins):
    solicita, aprueba = admins
    canal = _solicitar(marca, solicita)
    with pytest.raises(PermissionError):
        canales.aprobar_canal(canal_id=canal.pk, usuario=solicita, codigo=_codigo(solicita),
                              motivo="Propio")
    _codigo(aprueba)  # registra su autenticador
    with pytest.raises(ValidationError):
        canales.aprobar_canal(canal_id=canal.pk, usuario=aprueba, codigo="000000", motivo="x")
    aprobado = canales.aprobar_canal(canal_id=canal.pk, usuario=aprueba,
                                     codigo=_codigo(aprueba), motivo="Revisado en su web")
    assert aprobado.estado == CanalOficial.Estado.APROBADO and aprobado.activo
    assert aprobado.aprobado_por == aprueba
    assert list(CanalOficial.objects.vigentes()) == [aprobado]
    assert [h.accion for h in HistorialCanal.objects.order_by("id")] == [
        HistorialCanal.Accion.SOLICITUD, HistorialCanal.Accion.APROBACION,
    ]


@pytest.mark.django_db(transaction=True)
def test_no_se_aprueba_si_la_web_de_la_fuente_no_esta_aprobada(admins):
    marca = Marca.objects.create(nombre="Caja Ficticia", clave="caja-ficticia",
                                 tipo=Marca.Tipo.CAJA)
    DominioOficial.objects.create(
        marca=marca, dominio="cajaficticia.example", estado=DominioOficial.Estado.PENDIENTE,
        fuente_verificacion="https://registro.example/", solicitado_por=admins[0],
    )
    canal = canales.solicitar_canal(
        marca_id=marca.pk, tipo="telefono", valor="(01) 555-0200", finalidad="soporte",
        fuente_verificacion="https://cajaficticia.example/contacto", fecha_verificacion=HOY,
        usuario=admins[0], motivo="Carga",
    )
    with pytest.raises(ValidationError):
        canales.aprobar_canal(canal_id=canal.pk, usuario=admins[1], codigo=_codigo(admins[1]),
                              motivo="x")
    # En lote, el dominio va primero: con él aprobado, el canal también pasa.
    canales.aprobar_lote(dominios=[marca.dominios_oficiales.get().pk], canales=[canal.pk],
                         usuario=admins[1], codigo=_codigo(admins[1]), motivo="Carga revisada")
    canal.refresh_from_db()
    assert canal.estado == CanalOficial.Estado.APROBADO


@pytest.mark.django_db(transaction=True)
def test_el_lote_no_aprueba_lo_propio_ni_deja_nada_a_medias(marca, admins):
    solicita, aprueba = admins
    propio = _solicitar(marca, aprueba, valor="(01) 555-0102")
    ajeno = _solicitar(marca, solicita, valor="(01) 555-0103")
    with pytest.raises(PermissionError):
        canales.aprobar_lote(canales=[ajeno.pk, propio.pk], usuario=aprueba,
                             codigo=_codigo(aprueba), motivo="Lote")
    assert not CanalOficial.objects.filter(estado=CanalOficial.Estado.APROBADO).exists()


@pytest.mark.django_db(transaction=True)
def test_retirar_y_volver_a_verificar(marca, admins):
    solicita, aprueba = admins
    canal = _solicitar(marca, solicita)
    canales.aprobar_canal(canal_id=canal.pk, usuario=aprueba, codigo=_codigo(aprueba), motivo="Ok")
    CanalOficial.objects.filter(pk=canal.pk).update(revisar_antes=HOY - timedelta(days=1))
    assert not CanalOficial.objects.vigentes().exists()
    assert canales.canales_vencidos([marca]) == {marca.pk: 1}
    canales.reverificar_canal(canal_id=canal.pk, fecha_verificacion=HOY,
                              fuente_verificacion="https://bancoficticio.example/canales",
                              usuario=solicita, codigo=_codigo(solicita), motivo="Releído")
    assert CanalOficial.objects.vigentes().count() == 1
    canales.retirar_canal(canal_id=canal.pk, usuario=solicita, motivo="Cambió el número")
    assert not CanalOficial.objects.vigentes().exists()
    acciones = list(HistorialCanal.objects.order_by("id").values_list("accion", flat=True))
    assert acciones[-2:] == [HistorialCanal.Accion.REVERIFICACION, HistorialCanal.Accion.RETIRO]


@pytest.mark.django_db
def test_un_canal_de_una_marca_inactiva_no_se_muestra(marca):
    CanalOficial.objects.create(
        marca=marca, tipo="telefono", valor="(01) 555-0101", finalidad="bloqueo",
        estado=CanalOficial.Estado.APROBADO, activo=True, revisar_antes=HOY,
        fuente_verificacion="https://bancoficticio.example/",
    )
    assert CanalOficial.objects.vigentes().count() == 1
    Marca.objects.filter(pk=marca.pk).update(activa=False)
    assert not CanalOficial.objects.vigentes().exists()


# --- Carga del catálogo -------------------------------------------------------------------


def _archivo(tmp_path, marcas):
    ruta = tmp_path / "catalogo.json"
    ruta.write_text(json.dumps({"version": "2026-12-03", "marcas": marcas}), encoding="utf-8")
    return ruta


MARCA_DE_PRUEBA = {
    "clave": "banco-ficticio", "nombre": "Banco Ficticio", "tipo": "banco",
    "supervision": "supervisada", "fuente_registro": "https://registro.example/miembros",
    "fecha_registro": "2026-12-03",
    "dominios": [{"dominio": "bancoficticio.example", "fuente": "https://registro.example/"}],
    "canales": [{"tipo": "telefono", "valor": "(01) 555-0101", "finalidad": "bloqueo",
                 "fuente": "https://www.bancoficticio.example/canales", "fecha": "2026-12-03"}],
}


@pytest.mark.django_db
def test_la_carga_se_puede_repetir_sin_duplicar_ni_aprobar(tmp_path, admins):
    ruta = _archivo(tmp_path, [MARCA_DE_PRUEBA])
    salida = StringIO()
    call_command("cargar_catalogo", solicitante="solicita", archivo=str(ruta), stdout=salida)
    assert "1 marcas nuevas" in salida.getvalue()
    marca = Marca.objects.get(clave="banco-ficticio")
    assert marca.supervision == Marca.Supervision.SUPERVISADA
    assert DominioOficial.objects.get().estado == DominioOficial.Estado.PENDIENTE
    assert CanalOficial.objects.get().estado == CanalOficial.Estado.PENDIENTE
    filas = (Marca.objects.count(), DominioOficial.objects.count(), CanalOficial.objects.count())
    segunda = StringIO()
    call_command("cargar_catalogo", solicitante="solicita", archivo=str(ruta), stdout=segunda)
    assert "0 marcas nuevas" in segunda.getvalue()
    assert "0 dominios y 0 canales" in segunda.getvalue()
    assert (Marca.objects.count(), DominioOficial.objects.count(),
            CanalOficial.objects.count()) == filas


@pytest.mark.django_db
def test_la_carga_reconoce_una_marca_existente_por_su_nombre(tmp_path, admins):
    Marca.objects.create(nombre="Banco Ficticio", tipo=Marca.Tipo.BANCO)
    call_command("cargar_catalogo", solicitante="solicita",
                 archivo=str(_archivo(tmp_path, [MARCA_DE_PRUEBA])), stdout=StringIO())
    assert Marca.objects.get().clave == "banco-ficticio"


@pytest.mark.django_db
def test_la_revision_no_guarda_nada(tmp_path, admins):
    salida = StringIO()
    call_command("cargar_catalogo", solicitante="solicita", revisar=True,
                 archivo=str(_archivo(tmp_path, [MARCA_DE_PRUEBA])), stdout=salida)
    assert salida.getvalue().startswith("Revisión, sin guardar")
    assert not Marca.objects.exists() and not CanalOficial.objects.exists()


@pytest.mark.parametrize("cambio", [
    {"canales": [{**MARCA_DE_PRUEBA["canales"][0], "fuente": "http://bancoficticio.example/"}]},
    {"canales": [{**MARCA_DE_PRUEBA["canales"][0], "fecha": ""}]},
    {"canales": [{**MARCA_DE_PRUEBA["canales"][0], "finalidad": "otra"}]},
    {"tipo": "secta"},
    {"dominios": [{"dominio": "no es un dominio", "fuente": "https://registro.example/"}]},
    {"campo_desconocido": 1},
])
@pytest.mark.django_db
def test_un_archivo_mal_armado_no_carga_nada(tmp_path, admins, cambio):
    with pytest.raises(CommandError):
        call_command("cargar_catalogo", solicitante="solicita",
                     archivo=str(_archivo(tmp_path, [{**MARCA_DE_PRUEBA, **cambio}])))
    assert not Marca.objects.exists()


@pytest.mark.django_db
def test_solo_un_administrador_firma_la_carga(tmp_path):
    get_user_model().objects.create_user(username="visita", password="x")
    with pytest.raises(CommandError):
        call_command("cargar_catalogo", solicitante="visita",
                     archivo=str(_archivo(tmp_path, [MARCA_DE_PRUEBA])))


def test_el_archivo_del_catalogo_esta_bien_armado_y_cubre_las_prioritarias():
    datos = cargar_catalogo.leer(ARCHIVO)
    por_clave = {marca["clave"]: marca for marca in datos["marcas"]}
    for clave in ("bcp", "interbank", "bbva", "scotiabank", "banco-de-la-nacion", "yape", "plin"):
        assert clave in por_clave, clave
    for clave in ("bcp", "interbank", "bbva", "scotiabank", "banco-de-la-nacion", "yape"):
        assert por_clave[clave]["canales"], clave
    # Lo que no se pudo leer en la fuente queda marcado como verificado a mano.
    for clave in ("bcp", "interbank", "bbva"):
        assert {c["metodo"] for c in por_clave[clave]["canales"]} == {"manual"}
    for marca in datos["marcas"]:
        for canal in marca.get("canales", []):
            assert date.fromisoformat(canal["fecha"]) <= date(2026, 12, 3)
            assert canal["fuente"].startswith("https://")
    bancos = [m for m in datos["marcas"]
              if m["tipo"] == "banco" and m["supervision"] == "supervisada"]
    # Los 20 del FSD más el Banco de la Nación, que figura en la página de la SBS.
    assert len(bancos) == 21
    assert por_clave["banco-de-la-nacion"]["fuente_registro"].startswith("https://www.sbs.gob.pe/")
    # Lo copiado a mano de la SBS queda marcado como manual y como atención, no como bloqueo.
    de_la_sbs = [c for m in datos["marcas"] for c in m.get("canales", [])
                 if c["fuente"].startswith("https://www.sbs.gob.pe/")]
    assert de_la_sbs and {(c["metodo"], c["finalidad"]) for c in de_la_sbs} == {
        ("manual", "soporte")
    }


def test_el_archivo_no_trae_correos_ni_canales_salientes():
    texto = ARCHIVO.read_text(encoding="utf-8")
    assert "@" not in texto
    assert "19896" not in texto and "993 119 896" not in texto


# --- Consola ------------------------------------------------------------------------------

RUTAS = ("catalogo_canaloficial_changelist", "catalogo_canaloficial_solicitar",
         "catalogo_canaloficial_lote")


@pytest.mark.parametrize("ruta", RUTAS)
@pytest.mark.django_db
def test_las_rutas_de_canales_de_la_consola_piden_sesion(client, ruta):
    assert client.get(reverse(f"admin:{ruta}")).status_code in (302, 403)


@pytest.mark.parametrize("ruta", ("aprobar", "rechazar", "retirar", "verificar"))
@pytest.mark.django_db
def test_las_acciones_sobre_un_canal_piden_sesion(client, marca, ruta):
    canal = CanalOficial.objects.create(
        marca=marca, tipo="telefono", valor="(01) 555-0101", finalidad="bloqueo",
        fuente_verificacion="https://bancoficticio.example/",
    )
    respuesta = client.get(reverse(f"admin:catalogo_canaloficial_{ruta}", args=[canal.pk]))
    assert respuesta.status_code in (302, 403)
