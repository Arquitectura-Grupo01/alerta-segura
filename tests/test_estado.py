"""Estado del análisis, independiente del nivel de riesgo (motor.estado)."""

from dataclasses import asdict

import pytest
from django.urls import reverse

from analisis.models import Analisis
from curacion import estadisticas
from curacion.campanas import puede_agrupar
from motor import estado as e
from motor.estado import Estado, estado_de_enlace, nivel_por_evidencia, nivel_visible
from motor.riesgo import Nivel, Senales, calcular

SIN_DATOS = Senales(tipo_entrada="enlace", heuristicas=(), marca=0)
# Imita a una marca en una web de 3 días: Peligroso por evidencia, aunque falten fuentes.
IMITA_EN_WEB_NUEVA = Senales(
    tipo_entrada="enlace", heuristicas=("dominio_parecido",), marca=100, edad_dias=3,
)


@pytest.mark.parametrize(
    ("acceso", "esperado"),
    [
        (e.ACCESIBLE, Estado.COMPLETO),
        (e.DOMINIO_INEXISTENTE, Estado.NO_ENCONTRADO),
        (e.SIN_DIRECCION, Estado.NO_DISPONIBLE),
        (e.PAGINA_NO_ENCONTRADA, Estado.NO_DISPONIBLE),
        (e.PAGINA_ELIMINADA, Estado.NO_DISPONIBLE),
        (e.DNS_TEMPORAL, Estado.INACCESIBLE),
        (e.ERROR_TLS, Estado.INACCESIBLE),
        (e.TIEMPO_AGOTADO, Estado.INACCESIBLE),
        (e.ACCESO_RESTRINGIDO, Estado.INACCESIBLE),
        (e.ERROR_DEL_SERVIDOR, Estado.INACCESIBLE),
        (e.SIN_CONEXION, Estado.INACCESIBLE),
        (e.DESTINO_BLOQUEADO, Estado.INACCESIBLE),
        (e.DEMASIADAS_REDIRECCIONES, Estado.INACCESIBLE),
    ],
)
def test_cada_acceso_da_su_estado(acceso, esperado):
    assert estado_de_enlace(acceso, contenido_de_terceros=False, incompleto=False) == esperado


def test_un_fallo_pasajero_del_dns_no_se_confunde_con_un_dominio_inexistente():
    temporal = estado_de_enlace(e.DNS_TEMPORAL, contenido_de_terceros=False, incompleto=False)
    inexistente = estado_de_enlace(
        e.DOMINIO_INEXISTENTE, contenido_de_terceros=False, incompleto=False
    )
    assert temporal == Estado.INACCESIBLE
    assert inexistente == Estado.NO_ENCONTRADO


def test_un_acceso_desconocido_nunca_cuenta_como_completo():
    assert estado_de_enlace("otro", contenido_de_terceros=False, incompleto=False) == (
        Estado.INACCESIBLE
    )


def test_el_contenido_de_terceros_accesible_queda_insuficiente():
    # Que la web sea de Telegram no dice nada del grupo al que lleva el enlace.
    assert estado_de_enlace(e.ACCESIBLE, contenido_de_terceros=True, incompleto=False) == (
        Estado.INSUFICIENTE
    )


def test_una_fuente_que_no_respondio_deja_el_estado_parcial():
    assert estado_de_enlace(e.ACCESIBLE, contenido_de_terceros=False, incompleto=True) == (
        Estado.PARCIAL
    )


def test_la_poca_informacion_no_es_evidencia_de_riesgo():
    veredicto = calcular(SIN_DATOS)
    assert veredicto.nivel == Nivel.TEN_CUIDADO
    assert veredicto.reglas == ("cobertura_baja",)
    assert nivel_por_evidencia(veredicto) == Nivel.SEGURO


def test_sin_evidencia_un_dominio_inexistente_no_recibe_nivel():
    assert nivel_visible(Estado.NO_ENCONTRADO, calcular(SIN_DATOS)) is None


@pytest.mark.parametrize("estado", [Estado.COMPLETO, Estado.PARCIAL])
def test_con_estado_completo_o_parcial_vale_el_nivel_del_motor(estado):
    # Una web que sí se abrió y de la que falta información sigue en Ten cuidado.
    assert nivel_visible(estado, calcular(SIN_DATOS)) == Nivel.TEN_CUIDADO


@pytest.mark.parametrize(
    "estado", [Estado.NO_ENCONTRADO, Estado.NO_DISPONIBLE, Estado.INACCESIBLE, Estado.INSUFICIENTE]
)
def test_la_evidencia_de_riesgo_se_conserva_aunque_no_se_pueda_abrir(estado):
    veredicto = calcular(IMITA_EN_WEB_NUEVA)
    assert veredicto.nivel >= Nivel.PELIGROSO
    assert nivel_visible(estado, veredicto) == veredicto.nivel


def test_sin_veredicto_no_hay_nivel():
    assert nivel_visible(Estado.IRRELEVANTE, None) is None


def test_cada_estado_tiene_nombre_y_etiqueta():
    assert set(e.NOMBRE_ESTADO) == set(Estado)
    assert set(e.ETIQUETA) == set(Estado)


def test_los_accesos_pasajeros_tienen_estado():
    assert e.ACCESOS_PASAJEROS <= set(e.ESTADO_DE_ACCESO)


# --- Lo que guarda y lo que cuenta cada análisis sin nivel -----------------------------


def _sin_nivel(**campos):
    datos = {
        "tipo_entrada": Analisis.Tipo.ENLACE, "dominio": "no-existe.example", "nivel": None,
        "estado": Estado.NO_ENCONTRADO, "puntaje": 0, "cobertura": 16.7, "version_reglas": "3",
        "senales": asdict(SIN_DATOS) | {"heuristicas": []}, "reglas": ["cobertura_baja"],
    }
    return Analisis.objects.create(**(datos | campos))


@pytest.mark.django_db
def test_un_analisis_sin_nivel_no_guarda_la_url():
    analisis = _sin_nivel(url="https://no-existe.example/token-personal")
    analisis.refresh_from_db()
    assert analisis.url == ""
    assert analisis.nivel_clave == "neutro"


@pytest.mark.django_db
def test_un_analisis_sin_nivel_no_crea_campanas():
    analisis = _sin_nivel(tipo_entrada=Analisis.Tipo.TEXTO, dominio="", huella=123456)
    assert not puede_agrupar(analisis)


@pytest.mark.django_db
def test_las_estadisticas_de_riesgo_no_cuentan_los_analisis_sin_nivel():
    _sin_nivel()
    _sin_nivel(estado=Estado.IRRELEVANTE, tipo_entrada=Analisis.Tipo.TEXTO, dominio="")
    Analisis.objects.create(
        tipo_entrada=Analisis.Tipo.ENLACE, dominio="malo.example", nivel=Nivel.PELIGROSO,
        puntaje=70, cobertura=90, version_reglas="3", senales={},
    )
    resumen = estadisticas.resumen(Analisis.objects.all())
    assert resumen["total"] == 3
    assert resumen["evaluados"] == 1
    assert resumen["sin_nivel"] == 2
    # El único con nivel es Peligroso: 100 % de los evaluados, no 33 % del total.
    assert resumen["porcentaje_riesgosos"] == 100
    assert resumen["puntaje_promedio"] == 70
    assert {fila["estado"] for fila in resumen["sin_nivel_por_estado"]} == {
        "no_encontrado", "irrelevante",
    }
    dominios = [fila["dominio"] for fila in estadisticas.top_dominios(Analisis.objects.all())]
    assert dominios == ["malo.example"]


@pytest.mark.django_db
def test_el_resultado_sin_nivel_no_muestra_un_nivel_de_riesgo(client):
    analisis = _sin_nivel()
    respuesta = client.get(reverse("resultado", args=[analisis.publico]))
    html = respuesta.content.decode()
    assert respuesta.status_code == 200
    assert 'class="resultado resultado-principal nivel-neutro"' in html
    assert 'id="resultado-nivel">Dominio no encontrado</h1>' in html
    # Ni color de nivel, ni la guía para quien ya hizo clic, ni el aviso a un familiar.
    for texto in ("nivel-cuidado", "#i-cuidado", "ya-hice-clic", "Avisar a un familiar"):
        assert texto not in html



def test_un_texto_que_suplanta_y_pide_un_pago_es_peligroso():
    from motor.riesgo import Nivel, Senales, calcular

    veredicto = calcular(
        Senales(tipo_entrada="texto", marca=60, ingenieria_social=25, suplantacion_con_pedido=True)
    )
    assert "suplantacion_con_pedido" in veredicto.reglas
    assert veredicto.nivel >= Nivel.PELIGROSO
