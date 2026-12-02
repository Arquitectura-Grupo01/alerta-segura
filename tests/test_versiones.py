"""Versiones de reglas en la base (tarea 21) y su calibración desde la consola (tarea 46)."""

from dataclasses import asdict, replace
from types import MappingProxyType

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

from analisis import orquestador
from analisis.models import Analisis
from analisis.simulacion import senales_recientes
from core.cuentas import crear_cuenta_interna
from core.models import EventoAuditoria, TipoEvento
from core.roles import ADMINISTRADOR, ANALISTA
from motor import versiones
from motor.formularios import PESOS, PUNTOS, FormularioVersion, valores_de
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


# --- Tarea 46: consola, simulación y aplicación -----------------------------

CLAVE = "clave-de-prueba-larga"
MOTIVO = "Calibración con el set de regresión"
# Las señales de la dirección pesan más: un enlace con IP y palabras sospechosas, en una
# web antigua y sin detecciones, pasa de Seguro a Ten cuidado.
PESOS_NUEVOS = {"peso_fuentes": 10, "peso_edad": 10, "peso_heuristicas": 60,
                "peso_marca": 10, "peso_ingenieria_social": 10}
SENALES_QUE_SUBEN = Senales(
    heuristicas=("ip_como_dominio", "palabras_sospechosas"), edad_dias=4000, marca=0, fuentes=0,
)


def consola_de(nombre, rol=ADMINISTRADOR):
    cuenta, dispositivo, _ = crear_cuenta_interna(nombre, CLAVE, rol)
    consola = Client()
    consola.force_login(cuenta)
    sesion = consola.session
    sesion[DEVICE_ID_SESSION_KEY] = dispositivo.persistent_id
    sesion.save()
    consola.cuenta = cuenta
    consola.dispositivo = dispositivo
    return consola


def codigo(dispositivo):
    dispositivo.refresh_from_db()
    return str(totp(dispositivo.bin_key, step=dispositivo.step, t0=dispositivo.t0,
                    digits=dispositivo.digits)).zfill(dispositivo.digits)


def formulario(reglas=VERSION_INICIAL, **cambios):
    return {**valores_de(reglas), "motivo": MOTIVO, **cambios}


def guardar_analisis(senales, **campos):
    veredicto = calcular(senales)
    datos = {
        "tipo_entrada": senales.tipo_entrada, "dominio": "web-de-prueba.example",
        "nivel": int(veredicto.nivel), "puntaje": veredicto.puntaje,
        "cobertura": veredicto.cobertura, "version_reglas": veredicto.version,
        "senales": asdict(senales),
    }
    return Analisis.objects.create(**{**datos, **campos})


def rutas(pk):
    return [
        reverse("admin:motor_versionreglas_changelist"),
        reverse("admin:motor_versionreglas_nueva"),
        reverse("admin:motor_versionreglas_change", args=[pk]),
        reverse("admin:motor_versionreglas_editar", args=[pk]),
        reverse("admin:motor_versionreglas_aplicar", args=[pk]),
        reverse("admin:motor_versionreglas_simular", args=[pk]),
    ]


def test_el_formulario_nombra_todas_las_senales_y_heuristicas():
    assert {clave for clave, _ in PESOS} == set(versiones.CATEGORIAS)
    assert {clave for clave, _ in PUNTOS} == set(versiones.GRUPOS)


def test_el_formulario_arma_la_version_con_los_cambios():
    enviado = FormularioVersion(formulario(**PESOS_NUEVOS), base=VERSION_INICIAL)
    assert enviado.is_valid(), enviado.errors
    reglas = enviado.cleaned_data["reglas"]
    assert reglas.pesos["heuristicas"] == 60
    assert reglas.umbrales == VERSION_INICIAL.umbrales
    # Lo que la consola no cambia se copia de la base: tipos de contenido incluidos.
    assert reglas.aplicables == VERSION_INICIAL.aplicables
    assert reglas.vigencia_analisis == VERSION_INICIAL.vigencia_analisis


@pytest.mark.parametrize("cambios", [
    {"peso_fuentes": 50},
    {"peso_fuentes": -10, "peso_edad": 75},
    {"peso_fuentes": "cuarenta"},
    {"umbral_cuidado": 10},
    {"umbral_peligroso": 100},
    {"cobertura_minima": 60},
    {"dias_web_nueva": 7},
    {"aporte_maximo_modelo": 11},
    {"puntos_ip": 101},
    {"motivo": ""},
])
def test_el_formulario_rechaza_valores_invalidos(cambios):
    assert not FormularioVersion(formulario(**cambios), base=VERSION_INICIAL).is_valid()


def test_simular_cuenta_los_cambios_de_nivel_en_cada_direccion():
    candidata = replace(VERSION_INICIAL, numero="4", umbrales=UMBRALES_ALTOS)
    guardadas = [
        # 60 puntos: Peligroso con la inicial y Ten cuidado con la candidata.
        asdict(Senales(heuristicas=("ip_como_dominio", "palabras_sospechosas"))),
        asdict(Senales(fuentes=100, fuentes_con_deteccion=1)),
        # Un análisis viejo con un campo que ya no existe se lee igual.
        {**asdict(Senales(heuristicas=("acortador",))), "campo_retirado": True},
        # Uno que ya no se puede leer no se cuenta.
        {"heuristicas": ["senal_desconocida"]},
    ]
    resultado = versiones.simular(candidata, VERSION_INICIAL, guardadas)
    assert (resultado.total, resultado.omitidos) == (3, 1)
    assert (resultado.cambian, resultado.suben, resultado.bajan) == (1, 0, 1)
    assert resultado.cambios == ((Nivel.PELIGROSO, Nivel.TEN_CUIDADO, 1),)
    assert resultado.antes == (0, 1, 2, 0) and resultado.despues == (0, 2, 1, 0)
    assert versiones.simular(candidata, candidata, guardadas).cambian == 0


@pytest.mark.django_db
def test_las_rutas_de_reglas_sin_sesion_dan_302_o_403(client):
    fila = guardar_version("4", aplicada=False)
    for ruta in rutas(fila.pk):
        for metodo in (client.get, client.post):
            assert metodo(ruta).status_code in (302, 403), ruta


@pytest.mark.django_db
def test_un_analista_no_abre_las_reglas():
    fila = guardar_version("4", aplicada=False)
    analista = consola_de("ana-reglas", ANALISTA)
    for ruta in rutas(fila.pk):
        assert analista.get(ruta).status_code == 403, ruta
    datos = formulario(**PESOS_NUEVOS)
    assert analista.post(reverse("admin:motor_versionreglas_nueva"), datos).status_code == 403
    assert VersionReglas.objects.count() == 1
    with pytest.raises(PermissionError):
        versiones.crear_candidata(usuario=analista.cuenta, reglas=VERSION_INICIAL, motivo=MOTIVO)


@pytest.mark.django_db
def test_un_administrador_crea_una_candidata_a_partir_de_la_activa():
    admin = consola_de("admin-reglas")
    assert admin.get(reverse("admin:motor_versionreglas_nueva")).status_code == 200
    respuesta = admin.post(reverse("admin:motor_versionreglas_nueva"), formulario(**PESOS_NUEVOS))
    assert respuesta.status_code == 302
    candidata = VersionReglas.objects.get(numero="4")
    assert (candidata.activa, candidata.aplicada, candidata.autor) == (False, False, admin.cuenta)
    assert candidata.pesos["heuristicas"] == 60 and candidata.motivo == MOTIVO
    assert candidata.aplicables == versiones.a_campos(VERSION_INICIAL)["aplicables"]
    # La versión inicial quedó guardada como activa y sigue en uso hasta aplicar.
    assert VersionReglas.objects.get(activa=True).numero == VERSION_INICIAL.numero
    assert versiones.version_activa() == VERSION_INICIAL
    evento = EventoAuditoria.objects.get(usuario=admin.cuenta)
    assert (evento.tipo, evento.detalle) == (
        TipoEvento.CAMBIO_REGLAS, {"accion": "creacion", "numero": "4"},
    )

    ficha = admin.get(respuesta["Location"]).content.decode()
    assert reverse("admin:motor_versionreglas_aplicar", args=[candidata.pk]) in ficha
    assert "Señales de la dirección" in ficha


@pytest.mark.django_db
def test_un_formulario_invalido_no_guarda_nada():
    admin = consola_de("admin-reglas")
    respuesta = admin.post(reverse("admin:motor_versionreglas_nueva"),
                           formulario(peso_fuentes=90))
    assert respuesta.status_code == 200
    assert "Los pesos deben sumar 100." in respuesta.content.decode()
    assert not VersionReglas.objects.exists()
    assert not EventoAuditoria.objects.filter(tipo=TipoEvento.CAMBIO_REGLAS).exists()


@pytest.mark.django_db
def test_una_candidata_se_edita_y_una_aplicada_no():
    admin = consola_de("admin-reglas")
    candidata = guardar_version("4", aplicada=False)
    editar = reverse("admin:motor_versionreglas_editar", args=[candidata.pk])
    assert admin.post(editar, formulario(cobertura_minima=80)).status_code == 302
    candidata.refresh_from_db()
    assert candidata.cobertura_minima == 80

    aplicada = guardar_version("5")
    editar = reverse("admin:motor_versionreglas_editar", args=[aplicada.pk])
    assert admin.post(editar, formulario(cobertura_minima=90)).status_code == 302
    aplicada.refresh_from_db()
    assert aplicada.cobertura_minima == VERSION_INICIAL.cobertura_minima
    with pytest.raises(VersionAplicada):
        versiones.editar_candidata(version_id=aplicada.pk, usuario=admin.cuenta,
                                   reglas=VERSION_INICIAL, motivo=MOTIVO)
    ficha = admin.get(reverse("admin:motor_versionreglas_change", args=[aplicada.pk]))
    assert editar not in ficha.content.decode()


@pytest.mark.django_db
def test_la_simulacion_no_escribe_nada():
    admin = consola_de("admin-reglas")
    guardar_analisis(SENALES_QUE_SUBEN)
    guardar_analisis(Senales(fuentes=100, fuentes_con_deteccion=1))
    # Una captura no entra: su nivel también depende de sus enlaces, que ya son filas
    # de tipo enlace.
    guardar_analisis(Senales(tipo_entrada="captura", marca=60))
    candidata = guardar_version("4", aplicada=False, pesos=MappingProxyType(
        {"fuentes": 10, "edad": 10, "heuristicas": 60, "marca": 10, "ingenieria_social": 10}
    ))
    antes = (Analisis.objects.count(), VersionReglas.objects.count(),
             EventoAuditoria.objects.count())

    with CaptureQueriesContext(connection) as consultas:
        resultado = versiones.simular(
            versiones.a_reglas(candidata), versiones.leer_activa(), senales_recientes(),
        )
    sentencias = [c["sql"].lstrip().upper() for c in consultas.captured_queries]
    assert sentencias and all(sql.startswith("SELECT") for sql in sentencias)
    assert (resultado.total, resultado.suben, resultado.bajan) == (2, 1, 0)

    simular = reverse("admin:motor_versionreglas_simular", args=[candidata.pk])
    pagina = admin.get(simular)
    html = pagina.content.decode()
    assert pagina.status_code == 200
    assert "<dt>Cambiarían de nivel</dt><dd>1</dd>" in html
    assert "<dt>Análisis recalculados</dt><dd>2" in html
    assert admin.post(simular).status_code == 405
    assert antes == (Analisis.objects.count(), VersionReglas.objects.count(),
                     EventoAuditoria.objects.count())
    candidata.refresh_from_db()
    assert (candidata.activa, candidata.aplicada) == (False, False)


@pytest.mark.django_db
def test_la_simulacion_usa_los_ultimos_200_enlaces_con_senales():
    for _ in range(versiones.MAXIMO_SIMULACION + 5):
        guardar_analisis(Senales(heuristicas=("acortador",)))
    # El más reciente no guardó sus señales.
    sin_senales = guardar_analisis(Senales(heuristicas=("acortador",)))
    Analisis.objects.filter(pk=sin_senales.pk).update(senales={})
    assert len(senales_recientes()) == versiones.MAXIMO_SIMULACION
    assert {} not in senales_recientes()


@pytest.mark.django_db(transaction=True)
def test_aplicar_exige_un_codigo_valido_y_queda_auditado():
    admin = consola_de("admin-reglas")
    call_command("cargar_reglas", verbosity=0)
    candidata = guardar_version("4", aplicada=False, cobertura_minima=80)
    aplicar = reverse("admin:motor_versionreglas_aplicar", args=[candidata.pk])

    malo = "000000" if codigo(admin.dispositivo) != "000000" else "111111"
    respuesta = admin.post(aplicar, {"codigo": malo, "motivo": MOTIVO})
    assert "inválido" in respuesta.content.decode()
    assert admin.post(aplicar, {"codigo": "", "motivo": MOTIVO}).status_code == 200
    candidata.refresh_from_db()
    assert (candidata.activa, candidata.aplicada) == (False, False)
    assert not EventoAuditoria.objects.filter(usuario=admin.cuenta).exists()

    # Tras un fallo, django-otp hace esperar antes de aceptar otro código.
    TOTPDevice.objects.filter(pk=admin.dispositivo.pk).update(
        throttling_failure_count=0, throttling_failure_timestamp=None,
    )
    respuesta = admin.post(aplicar, {"codigo": codigo(admin.dispositivo), "motivo": MOTIVO})
    assert respuesta.status_code == 302
    candidata.refresh_from_db()
    assert candidata.activa and candidata.aplicada
    activas = VersionReglas.objects.filter(activa=True).values_list("numero", flat=True)
    assert list(activas) == ["4"]
    evento = EventoAuditoria.objects.get(usuario=admin.cuenta)
    assert (evento.tipo, evento.motivo) == (TipoEvento.CAMBIO_REGLAS, MOTIVO)
    assert evento.detalle == {"accion": "aplicacion", "numero": "4",
                              "anterior": VERSION_INICIAL.numero}
    # En este mismo proceso, sin esperar a que venza la memoria.
    assert versiones.version_activa().cobertura_minima == 80
    # No se aplica de nuevo.
    assert admin.get(aplicar).status_code == 302
    with pytest.raises(VersionAplicada):
        versiones.aplicar(version_id=candidata.pk, usuario=admin.cuenta,
                          codigo=codigo(admin.dispositivo), motivo=MOTIVO)


@pytest.mark.django_db(transaction=True)
def test_cambiar_un_peso_simular_y_aplicar_deja_atras_la_cache_anterior(client, monkeypatch):
    """Terminada cuando de la tarea 46."""
    call_command("cargar_reglas", verbosity=0)
    seguidos = []
    real = orquestador.seguir_enlace
    monkeypatch.setattr(
        orquestador, "seguir_enlace", lambda url: seguidos.append(url) or real(url)
    )
    primero, segundo = analizar(client), analizar(client)
    assert (primero.desde_cache, segundo.desde_cache, len(seguidos)) == (False, True, 1)
    guardar_analisis(SENALES_QUE_SUBEN)

    # Un administrador cambia un peso y simula sobre los análisis guardados.
    admin = consola_de("admin-reglas")
    admin.post(reverse("admin:motor_versionreglas_nueva"), formulario(**PESOS_NUEVOS))
    candidata = VersionReglas.objects.get(aplicada_en__isnull=True)
    simular = reverse("admin:motor_versionreglas_simular", args=[candidata.pk])
    html = admin.get(simular).content.decode()
    assert "<dt>Análisis recalculados</dt><dd>3" in html
    assert "<dt>Subirían</dt><dd>1<span" in html
    assert Analisis.objects.count() == 3

    # La aplica con su código.
    respuesta = admin.post(
        reverse("admin:motor_versionreglas_aplicar", args=[candidata.pk]),
        {"codigo": codigo(admin.dispositivo), "motivo": MOTIVO},
    )
    assert respuesta.status_code == 302

    # La siguiente consulta del mismo enlace no usa la caché anterior: se analiza de nuevo.
    tercero = analizar(client)
    assert (tercero.desde_cache, tercero.version_reglas, len(seguidos)) == (
        False, candidata.numero, 2,
    )
    assert tercero.pesos == {"fuentes": 10, "edad": 10, "heuristicas": 60, "marca": 10}
    # La que sigue ya sale de la caché de la versión nueva.
    assert analizar(client).desde_cache
