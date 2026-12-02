"""Explicación del resultado de una captura, un QR o un texto (tareas 22 y 42 a 44)."""

import itertools

import pytest

from motor.contenido import (
    ACCIONES,
    CAPTURA,
    INDICADOR,
    MOTIVO_CATEGORIA,
    QR,
    TEXTO,
    Contenido,
    EnlaceVisto,
    explicar_contenido,
)
from motor.explicacion import MAXIMO_MOTIVOS, MINIMO_MOTIVOS, terminos_prohibidos
from motor.legibilidad import INDICE_MINIMO, indice
from motor.riesgo import Nivel, Senales, calcular, nivel_de_contenido


def combinaciones():
    """Contenidos representativos de cada tipo, con y sin hallazgos."""
    categorias = [(), ("urgencia", "credenciales"), ("premio",), ("suplantacion", "pago"),
                  ("amenaza", "pago", "urgencia", "credenciales")]
    enlaces = [(), (EnlaceVisto("ejemplo.pe", Nivel.SEGURO),),
               (EnlaceVisto("falso.example", Nivel.PELIGROSO),
                EnlaceVisto("ejemplo.pe", Nivel.SEGURO))]
    extras = [
        {},
        {"marcas": ("BCP",), "marca": 60},
        {"marcas": ("BCP",), "marca": 0},
        {"constancia_de_pago": True, "patrones": ("yapeo_por_error",)},
        {"telefonos": 2, "patrones": ("codigo_whatsapp",)},
        {"enlaces_sin_analizar": 1},
    ]
    for tipo, cats, enl, extra in itertools.product((CAPTURA, TEXTO), categorias, enlaces, extras):
        modelo = {"modelo": "ok", "riesgo_modelo": "alto", "indicadores": ("logo_o_marca",)} \
            if tipo == CAPTURA else {}
        yield Contenido(tipo=tipo, hay_texto=True, categorias=cats, enlaces=enl, **extra, **modelo)
    yield Contenido(tipo=CAPTURA, hay_texto=False, modelo="apagado")
    yield Contenido(tipo=CAPTURA, hay_texto=False, modelo="ok", riesgo_modelo="no_se_puede_saber")
    yield Contenido(tipo=CAPTURA, hay_texto=False, modelo="tiempo_agotado")
    yield Contenido(tipo=QR, hay_texto=False, qr=("pago",))
    yield Contenido(tipo=QR, hay_texto=False, qr=("texto",))
    yield Contenido(tipo=QR, hay_texto=False, qr=("enlace",),
                    enlaces=(EnlaceVisto("ejemplo.pe", Nivel.TEN_CUIDADO),))


def veredicto_de(contenido):
    propio = None
    if contenido.hay_texto:
        cats = contenido.categorias
        propio = calcular(Senales(
            tipo_entrada=contenido.tipo,
            ingenieria_social=min(100, 25 * len(cats)),
            marca=contenido.marca,
            credenciales_con_urgencia=bool({"credenciales", "pago"} & set(cats))
            and bool({"urgencia", "amenaza"} & set(cats)),
        ))
    enlaces = tuple((enlace.nivel, 0) for enlace in contenido.enlaces)
    if propio is None:
        nivel = max([Nivel.TEN_CUIDADO, *(nivel for nivel, _ in enlaces)])
    else:
        nivel = nivel_de_contenido(propio, enlaces)[0]
    return nivel, propio


CASOS = list(combinaciones())


@pytest.mark.parametrize("contenido", CASOS)
def test_cada_resultado_tiene_de_3_a_5_motivos_y_una_accion(contenido):
    nivel, propio = veredicto_de(contenido)
    explicacion = explicar_contenido(nivel, contenido, propio)
    assert MINIMO_MOTIVOS <= len(explicacion.motivos) <= MAXIMO_MOTIVOS
    assert len(set(explicacion.motivos)) == len(explicacion.motivos)
    assert explicacion.acciones


@pytest.mark.parametrize("contenido", CASOS)
def test_cada_resultado_se_lee_con_facilidad_y_sin_jerga(contenido):
    nivel, propio = veredicto_de(contenido)
    explicacion = explicar_contenido(nivel, contenido, propio)
    texto = " ".join([explicacion.titular, *explicacion.motivos, *explicacion.acciones])
    assert indice(texto) >= INDICE_MINIMO, texto
    assert terminos_prohibidos(texto) == [], texto
    assert "—" not in texto and "–" not in texto


def test_seguro_aclara_que_orienta_y_no_garantiza():
    contenido = Contenido(
        tipo=TEXTO, hay_texto=True, marcas=("BCP",), marca=0,
        enlaces=(EnlaceVisto("viabcp.com", Nivel.SEGURO),),
    )
    nivel, propio = veredicto_de(contenido)
    assert nivel == Nivel.SEGURO
    explicacion = explicar_contenido(nivel, contenido, propio)
    assert explicacion.aclaracion
    assert "100" not in " ".join(explicacion.motivos)


def test_el_enlace_peligroso_va_entre_los_primeros_motivos():
    contenido = Contenido(
        tipo=TEXTO, hay_texto=True, categorias=("premio",),
        enlaces=(EnlaceVisto("falso.example", Nivel.PELIGRO_ALTO),),
    )
    nivel, propio = veredicto_de(contenido)
    explicacion = explicar_contenido(nivel, contenido, propio)
    assert nivel == Nivel.PELIGRO_ALTO
    assert "falso.example" in explicacion.motivos[0]


def test_un_qr_de_pago_pide_revisar_el_nombre_antes_de_pagar():
    contenido = Contenido(tipo=QR, hay_texto=False, qr=("pago",))
    explicacion = explicar_contenido(Nivel.TEN_CUIDADO, contenido, None)
    assert explicacion.titular.startswith("Es un código QR para pagar")
    assert any("nombre" in accion for accion in explicacion.acciones)


def test_una_constancia_de_pago_manda_a_revisar_la_app():
    contenido = Contenido(tipo=CAPTURA, hay_texto=True, constancia_de_pago=True,
                          categorias=("pago",), patrones=("yapeo_por_error",))
    nivel, propio = veredicto_de(contenido)
    explicacion = explicar_contenido(nivel, contenido, propio)
    assert any("propia app" in accion for accion in explicacion.acciones)
    assert explicacion.modalidad[0] == "yapeo-por-error"


def test_la_opinion_del_modelo_nunca_es_el_unico_motivo():
    """Sin otros hallazgos, que el modelo sospeche no se cuenta como motivo."""
    contenido = Contenido(tipo=CAPTURA, hay_texto=True, modelo="ok", riesgo_modelo="alto")
    nivel, propio = veredicto_de(contenido)
    explicacion = explicar_contenido(nivel, contenido, propio)
    assert not any("revisión automática" in motivo for motivo in explicacion.motivos)


def test_todo_texto_fijo_pasa_la_lista_de_terminos():
    textos = [*MOTIVO_CATEGORIA.values(), *INDICADOR.values()]
    textos += [accion for acciones in ACCIONES.values() for accion in acciones]
    for texto in textos:
        assert terminos_prohibidos(texto) == [], texto
