"""Consola: cifras, períodos, filtros y explorador (docs/consola-metricas.md).

Reemplaza las pruebas del panel anterior (tarea 53). Las reglas que se prueban aquí:
- una consulta es una fila sin origen; los enlaces de una captura, un QR o un texto se
  cuentan aparte, y los totales coinciden entre el resumen, el explorador y el CSV;
- los días son de Lima y un período en curso se compara hasta la misma hora;
- lo que no tiene nivel aparece aparte, por estado, y no baja los porcentajes de riesgo;
- con pocos datos el cambio se da en unidades y sin base no hay porcentaje.
"""

import csv
import io
from dataclasses import asdict
from datetime import date, datetime, timedelta
from datetime import timezone as tz

import pytest
from django.urls import reverse
from django.utils import timezone

from analisis.models import Analisis
from consola import filtros, graficos, metricas
from consola.filtros import Filtros
from consola.periodo import LIMA, Cambio, Periodo, porcentaje
from core.cuentas import crear_cuenta_interna
from core.roles import ADMINISTRADOR, ANALISTA
from curacion.models import Campana, ObservacionCampana, ReporteDesacuerdo
from motor.riesgo import VERSION_INICIAL, Nivel, Senales

pytestmark = pytest.mark.django_db

CLAVE = "clave-de-prueba-larga"
HOY = date(2026, 11, 20)
PERIODO = Filtros(desde=HOY - timedelta(days=6), hasta=HOY)
MEDIODIA = datetime(2026, 11, 20, 17, tzinfo=tz.utc)
DESPUES = datetime(2026, 12, 1, tzinfo=tz.utc)


def analisis(dominio="ejemplo.pe", nivel=Nivel.TEN_CUIDADO, fecha=None, **extra):
    senales = {**asdict(Senales(fuentes=0, edad_dias=4000, marca=0)), "heuristicas": []}
    datos = {
        "tipo_entrada": Analisis.Tipo.ENLACE, "dominio": dominio, "nivel": nivel,
        "puntaje": 30, "cobertura": 90, "version_reglas": VERSION_INICIAL.numero,
        "senales": senales, "fecha": fecha or MEDIODIA,
    }
    datos.update(extra)
    return Analisis.objects.create(**datos)


def captura_con_enlaces(*niveles, fecha=None, nivel=Nivel.PELIGROSO, marca=""):
    padre = analisis("", nivel, fecha=fecha, tipo_entrada=Analisis.Tipo.CAPTURA,
                     marca_suplantada=marca)
    for posicion, nivel_hijo in enumerate(niveles):
        analisis(f"enlace{posicion}.example", nivel_hijo, fecha=fecha, origen=padre)
    return padre


@pytest.fixture
def analista(ingresar_consola):
    cuenta, _, _ = crear_cuenta_interna("ana-consola", CLAVE, ANALISTA)
    return ingresar_consola(cuenta)


@pytest.fixture
def administrador(ingresar_consola):
    cuenta, _, _ = crear_cuenta_interna("admin-consola", CLAVE, ADMINISTRADOR)
    return ingresar_consola(cuenta)


# --- Unidad de conteo ---------------------------------------------------------------------


def test_los_enlaces_de_una_captura_no_cuentan_como_consultas():
    captura_con_enlaces(Nivel.SEGURO, Nivel.PELIGROSO, Nivel.TEN_CUIDADO)
    analisis("pegado.example")
    datos = metricas.resumen(PERIODO, ahora=DESPUES)
    assert datos["actual"]["consultas"] == 2
    assert datos["actual"]["derivados"] == 3
    assert datos["actual"]["enlaces"] == 4
    assert sum(fila["cantidad"] for fila in datos["por_tipo"]) == 2


def test_el_total_coincide_en_resumen_explorador_grafico_y_csv(administrador):
    captura_con_enlaces(Nivel.SEGURO, Nivel.PELIGROSO)
    analisis("a.example", None, estado="irrelevante")
    analisis("b.example", Nivel.PELIGRO_ALTO, fecha=MEDIODIA - timedelta(days=2))
    parametros = {"desde": PERIODO.desde.isoformat(), "hasta": PERIODO.hasta.isoformat()}
    resumen = metricas.resumen(PERIODO, ahora=DESPUES)
    explorador = administrador.get(reverse("admin:consola_explorador"), parametros)
    descarga = administrador.get(reverse("admin:consola_csv"), parametros)
    filas = [f for f in csv.reader(io.StringIO(b"".join(descarga.streaming_content)
                                                  .decode("utf-8-sig")))
             if f and not f[0].startswith("#")][1:]
    total_por_dia = sum(dia["total"] for dia in resumen["dias"])
    por_nivel = sum(r["cantidad"] for r in resumen["resultados"]) + resumen["actual"]["sin_nivel"]
    assert resumen["actual"]["consultas"] == 3
    assert explorador.context["pagina"].paginator.count == 3
    assert len(filas) == 3
    assert total_por_dia == por_nivel == 3


def test_sin_nivel_va_aparte_y_no_baja_el_porcentaje_de_riesgo():
    analisis(nivel=Nivel.PELIGROSO)
    analisis(nivel=Nivel.SEGURO)
    analisis(nivel=None, estado="no_encontrado")
    analisis(nivel=None, estado="no_encontrado")
    datos = metricas.resumen(PERIODO, ahora=DESPUES)
    assert datos["actual"]["con_nivel"] == 2
    assert datos["porcentaje_riesgo"] == 50.0
    assert datos["sin_nivel"] == [{
        "estado": "no_encontrado", "texto": "Dominio inexistente", "cantidad": 2,
        "porcentaje": 50.0, "enlace": PERIODO.enlace(nivel="sin", estado="no_encontrado"),
    }]


def test_sin_datos_no_hay_porcentaje():
    datos = metricas.resumen(PERIODO, ahora=DESPUES)
    assert datos["actual"]["consultas"] == 0
    assert datos["porcentaje_riesgo"] is None
    assert porcentaje(0, 0) is None


def test_una_entidad_cuenta_una_vez_por_consulta():
    padre = captura_con_enlaces(marca="BCP")
    analisis("bcp-falso.example", Nivel.PELIGROSO, origen=padre, marca_suplantada="BCP")
    analisis("bcp-otro.example", Nivel.PELIGROSO, marca_suplantada="BCP")
    filas = metricas.entidades(PERIODO.con(origen="todos"), ahora=DESPUES)
    assert [(f["marca_suplantada"], f["consultas"]) for f in filas] == [("BCP", 2)]


# --- Fechas y comparaciones ---------------------------------------------------------------


def test_los_dias_se_cuentan_en_hora_de_lima():
    # 02:00 UTC del 20 es todavía el 19 en Lima.
    analisis(fecha=datetime(2026, 11, 20, 2, tzinfo=tz.utc))
    dias = {d["dia"]: d["total"] for d in metricas.resumen(PERIODO, ahora=DESPUES)["dias"]}
    assert dias[date(2026, 11, 19)] == 1
    assert dias[date(2026, 11, 20)] == 0


def test_el_periodo_va_de_medianoche_a_medianoche_de_lima():
    periodo = Periodo(date(2026, 11, 20), date(2026, 11, 20))
    assert periodo.inicio == datetime(2026, 11, 20, 5, tzinfo=tz.utc)
    assert periodo.fin == datetime(2026, 11, 21, 5, tzinfo=tz.utc)


def test_un_periodo_en_curso_se_compara_hasta_la_misma_hora():
    ahora = datetime(2026, 11, 20, 15, tzinfo=LIMA)
    # Ayer a las 16:00, después de la hora de hoy: no entra en la comparación.
    analisis(fecha=datetime(2026, 11, 19, 16, tzinfo=LIMA))
    analisis(fecha=datetime(2026, 11, 19, 10, tzinfo=LIMA))
    analisis(fecha=datetime(2026, 11, 20, 9, tzinfo=LIMA))
    hoy = Filtros(desde=date(2026, 11, 20), hasta=date(2026, 11, 20))
    datos = metricas.resumen(hoy, ahora=ahora)
    assert datos["incompleto"]
    assert (datos["actual"]["consultas"], datos["anterior"]["consultas"]) == (1, 1)


def test_con_pocos_datos_el_cambio_se_da_en_unidades():
    assert Cambio(5, 2).porcentaje is None
    assert Cambio(5, 2).texto == "+3 (de 2 a 5)"
    assert Cambio(60, 40).texto == "+50 % (de 40 a 60)"
    assert Cambio(3, 0).texto == "sin datos en el período anterior"
    assert not Cambio(3, 0).comparable


def test_un_salto_de_volumen_se_marca_y_un_dia_normal_no():
    for numero in range(7):
        for _ in range(4):
            analisis(fecha=datetime(2026, 11, 10 + numero, 12, tzinfo=LIMA))
    for _ in range(30):
        analisis(fecha=datetime(2026, 11, 17, 12, tzinfo=LIMA))
    for _ in range(4):
        analisis(fecha=datetime(2026, 11, 18, 12, tzinfo=LIMA))
    saltos = metricas.saltos_de_volumen(
        Filtros(desde=date(2026, 11, 17), hasta=date(2026, 11, 18)), ahora=DESPUES)
    assert [(s["dia"], s["sentido"]) for s in saltos] == [(date(2026, 11, 17), "sube")]


# --- Filtros y explorador -----------------------------------------------------------------


@pytest.mark.parametrize("texto", [
    "ejemplo' OR '1'='1", "'; DROP TABLE analisis_analisis; --", "%", "_", "\\", '"',
])
def test_un_filtro_con_comillas_no_rompe_la_consulta(administrador, texto):
    analisis("ejemplo.pe", fecha=timezone.now())
    respuesta = administrador.get(reverse("admin:consola_explorador"), {"q": texto})
    assert respuesta.status_code == 200
    assert respuesta.context["pagina"].paginator.count == 0
    assert Analisis.objects.count() == 1


def test_un_periodo_invalido_muestra_el_error_y_usa_30_dias(administrador):
    respuesta = administrador.get(reverse("admin:consola_explorador"),
                                  {"desde": "2026-11-20", "hasta": "2026-11-01"})
    assert respuesta.status_code == 200
    assert "La fecha inicial es posterior a la final." in respuesta.content.decode()
    assert respuesta.context["filtros"].periodo.dias == 30


def test_filtros_combinados_por_nivel_estado_senal_fuente_y_origen():
    padre = captura_con_enlaces(Nivel.PELIGROSO)
    con_senal = analisis("a.example", Nivel.PELIGROSO,
                         senales={"heuristicas": ["acortador"]}, reglas=["una_fuente_confirma"],
                         fuentes=[{"fuente": "vt", "titulo": "VirusTotal", "estado": "deteccion",
                                   "valor": 100}])
    analisis("b.example", None, estado="no_encontrado")
    base = Analisis.objects.all()

    def ids(**cambios):
        return set(filtros.aplicar(base, PERIODO.con(**cambios)).values_list("id", flat=True))

    assert ids(nivel="sin", estado="no_encontrado") == {base.get(dominio="b.example").pk}
    assert ids(senal="h:acortador") == {con_senal.pk}
    assert ids(senal="r:una_fuente_confirma") == {con_senal.pk}
    assert ids(fuente="VirusTotal", fuente_estado="deteccion") == {con_senal.pk}
    assert ids(origen="derivados") == set(padre.enlaces.values_list("id", flat=True))
    assert ids(padre=padre.pk, origen="todos") == set(padre.enlaces.values_list("id", flat=True))
    assert len(ids(origen="todos")) == 4


def test_el_departamento_filtra_el_resumen_y_el_explorador(administrador):
    for _ in range(5):
        analisis(departamento="Tacna", fecha=timezone.now())
    analisis(departamento="Cusco", fecha=timezone.now())
    respuesta = administrador.get(reverse("admin:consola_explorador"), {"departamento": "Tacna"})
    assert respuesta.context["pagina"].paginator.count == 5
    resumen = administrador.get(reverse("admin:index"), {"departamento": "Cusco"})
    assert resumen.context["datos"]["actual"]["consultas"] == 1
    # Un departamento que no es de la lista no filtra nada a escondidas: el formulario lo
    # rechaza y quedan los valores por defecto.
    otro = administrador.get(reverse("admin:consola_explorador"), {"departamento": "x' OR 1=1"})
    assert otro.context["pagina"].paginator.count == 6


def test_el_explorador_ordena_por_nivel_con_los_sin_nivel_al_final(administrador):
    analisis("a.example", None, estado="irrelevante", fecha=timezone.now())
    analisis("b.example", Nivel.PELIGRO_ALTO, fecha=timezone.now())
    analisis("c.example", Nivel.SEGURO, fecha=timezone.now())
    respuesta = administrador.get(reverse("admin:consola_explorador"), {"orden": "-nivel"})
    assert [f["a"].dominio for f in respuesta.context["filas"]] == [
        "b.example", "c.example", "a.example"]


def test_el_explorador_pagina_en_el_servidor(administrador):
    for _ in range(30):
        analisis(fecha=timezone.now())
    respuesta = administrador.get(reverse("admin:consola_explorador"),
                                  {"por_pagina": 25, "pagina": 2})
    assert respuesta.context["pagina"].number == 2
    assert len(respuesta.context["filas"]) == 5


def test_la_campana_filtra_sus_analisis():
    uno, otro = analisis("a.example"), analisis("b.example")
    campana = Campana.objects.create(nombre="Prueba", volumen=1)
    ObservacionCampana.objects.create(campana=campana, analisis=uno)
    assert list(filtros.aplicar(Analisis.objects.all(), PERIODO.con(campana=campana.pk))
                ) == [uno]
    assert otro.pk not in filtros.aplicar(Analisis.objects.all(), PERIODO.con(
        campana=campana.pk)).values_list("id", flat=True)


def test_los_enlaces_de_un_grafico_conservan_los_filtros():
    filtros_ = PERIODO.con(tipo="texto", marca="BCP")
    dias = metricas.por_dia(Analisis.objects.none(), filtros_.periodo, por_nivel=True)
    grafico = graficos.linea(dias, enlace=lambda dia: filtros_.enlace(desde=dia, hasta=dia))
    enlace = grafico["zonas"][0]["enlace"]
    assert "tipo=texto" in enlace and "marca=BCP" in enlace
    assert f"desde={PERIODO.desde.isoformat()}" in enlace


def test_los_graficos_usan_punto_decimal_aunque_la_pagina_este_en_espanol():
    dias = [{"dia": HOY, "total": 3, "niveles": [1, 1, 1, 0], "sin_nivel": 0,
             "anterior": 1, "dia_anterior": HOY}]
    apiladas = graficos.apiladas(dias)
    alturas = [t["alto"] for b in apiladas["barras"] for t in b["tramos"]]
    assert all("," not in valor for valor in alturas)
    assert graficos.num(33.3333) == "33.333"
    assert graficos.techo(7) == 10 and graficos.techo(0) == 1


# --- Secciones ----------------------------------------------------------------------------


def test_por_departamento_oculta_los_grupos_de_menos_de_5():
    for _ in range(5):
        analisis(departamento="Lima")
    for _ in range(4):
        analisis(departamento="Tacna")
    analisis(departamento="Moquegua")
    regiones = metricas.por_departamento(Analisis.objects.all())
    assert regiones["visibles"] == [{"departamento": "Lima", "cantidad": 5}]
    assert (regiones["ocultos"], regiones["grupos_ocultos"]) == (5, 2)


def test_el_resumen_no_muestra_las_regiones_pequenas(administrador):
    for _ in range(3):
        analisis(departamento="Tacna", fecha=timezone.now())
    html = administrador.get(reverse("admin:index")).content.decode()
    # Tacna figura en la lista del filtro, nunca como fila de la tabla.
    assert ">Tacna</a></td>" not in html and "<td>Tacna</td>" not in html
    assert "1 grupo con menos de 5, ocultos" in html


def test_qr_cuenta_codigos_aparte_de_las_consultas():
    analisis("", Nivel.PELIGROSO, tipo_entrada=Analisis.Tipo.QR,
             contenido={"qr": ["enlace"]})
    analisis("", Nivel.TEN_CUIDADO, tipo_entrada=Analisis.Tipo.CAPTURA,
             contenido={"qr": ["pago", "enlace"], "qr_abre_app": False})
    analisis("", None, estado="irrelevante", tipo_entrada=Analisis.Tipo.CAPTURA,
             contenido={"qr": []})
    datos = metricas.qr(PERIODO)
    assert (datos["consultas"], datos["capturas_con_qr"], datos["codigos"]) == (1, 1, 3)
    assert datos["pagos"] == 1 and datos["varios"] == 1


def test_capturas_cuentan_el_modelo_sin_guardar_la_imagen():
    for estado, segundos in (("ok", 2.0), ("ok", 4.0), ("tiempo_agotado", 40.0)):
        analisis("", Nivel.TEN_CUIDADO, tipo_entrada=Analisis.Tipo.CAPTURA,
                 contenido={"modelo": {"estado": estado, "segundos": segundos,
                                       "tipo": "mensaje_o_chat", "indicadores": []}})
    datos = metricas.capturas(PERIODO)
    assert datos["modelo"]["pedidos"] == 3
    assert datos["modelo"]["ok"] == 2
    assert datos["modelo"]["mediana"] == 3.0


def test_textos_cuentan_categorias_sin_el_texto():
    analisis("", Nivel.PELIGROSO, tipo_entrada=Analisis.Tipo.TEXTO,
             contenido={"categorias": ["urgencia", "credenciales"], "patrones": [],
                        "marcas": ["BCP"]})
    analisis("", Nivel.TEN_CUIDADO, tipo_entrada=Analisis.Tipo.TEXTO,
             contenido={"categorias": ["urgencia"], "patrones": ["yapeo_por_error"]})
    datos = metricas.textos(PERIODO)
    assert [(c["codigo"], c["cantidad"]) for c in datos["categorias"]] == [
        ("urgencia", 2), ("credenciales", 1)]
    assert datos["patrones"][0]["texto"] == "Yapeo por error"


def test_amenazas_distingue_reportes_de_decisiones():
    uno = analisis()
    ReporteDesacuerdo.objects.create(analisis=uno, tipo="era_estafa", fecha=MEDIODIA)
    ReporteDesacuerdo.objects.create(
        analisis=uno, tipo="era_legitimo", fecha=MEDIODIA, estado="resuelto",
        decision="falso_positivo", resuelto_en=MEDIODIA)
    datos = metricas.amenazas(PERIODO, ahora=DESPUES)
    assert datos["reportes"]["total"] == 2
    assert {d["decision"]: d["cantidad"] for d in datos["decisiones"]}["falso_positivo"] == 1
    assert not datos["decisiones_suficientes"]


def test_todas_las_secciones_responden_con_datos_y_sin_datos(administrador):
    rutas = ("admin:index", "admin:consola_explorador", "admin:consola_direcciones",
             "admin:consola_qr", "admin:consola_capturas", "admin:consola_textos",
             "admin:consola_guia", "admin:consola_amenazas", "admin:consola_operacion",
             "admin:consola_catalogo", "admin:consola_auditoria", "admin:consola_tecnico",
             "admin:consola_informe")
    for ruta in rutas:
        assert administrador.get(reverse(ruta)).status_code == 200, ruta
    captura_con_enlaces(Nivel.SEGURO, fecha=timezone.now())
    for ruta in rutas:
        respuesta = administrador.get(reverse(ruta), {"rango": "7"})
        assert respuesta.status_code == 200, ruta
        assert "no-store" in respuesta["Cache-Control"]


def test_el_resumen_usa_pocas_consultas_aunque_haya_muchas_filas(
        administrador, django_assert_max_num_queries):
    for _ in range(40):
        captura_con_enlaces(Nivel.SEGURO, Nivel.PELIGROSO, fecha=timezone.now())
    with django_assert_max_num_queries(40):
        assert administrador.get(reverse("admin:index")).status_code == 200


def test_abrir_la_consola_no_llama_a_fuentes_ni_al_modelo(administrador, monkeypatch):
    from analisis import modelo
    from core import net
    from inteligencia import fuentes

    def prohibido(*args, **kwargs):
        raise AssertionError("La consola no debe salir a internet ni llamar al modelo")

    monkeypatch.setattr(fuentes, "consultar_fuentes", prohibido)
    monkeypatch.setattr(net, "pedir_url", prohibido)
    monkeypatch.setattr(net, "pedir_modelo", prohibido)
    monkeypatch.setattr(modelo, "revisar_imagen", prohibido)
    captura_con_enlaces(Nivel.SEGURO, fecha=timezone.now())
    for ruta in ("admin:index", "admin:consola_operacion", "admin:consola_guia",
                 "admin:consola_capturas", "admin:consola_direcciones"):
        assert administrador.get(reverse(ruta)).status_code == 200
