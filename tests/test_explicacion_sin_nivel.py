"""Explicación de un contenido sin nivel y de los titulares que cuentan lo encontrado.

Sin nivel la explicación es corta: etiqueta neutra, titular, uno o dos motivos y al menos
una acción, sin porcentajes ni cálculo. Con nivel siguen siendo de 3 a 5 motivos.
"""

import re

import pytest

from motor.contenido import (
    CAPTURA,
    QR,
    TEXTO,
    Contenido,
    EnlaceVisto,
    explicar_contenido,
)
from motor.estado import Estado
from motor.explicacion import MAXIMO_MOTIVOS, MINIMO_MOTIVOS, terminos_prohibidos
from motor.legibilidad import INDICE_MINIMO, indice
from motor.riesgo import Nivel, Senales, calcular

FOTO = Contenido(tipo=CAPTURA, hay_texto=False, modelo="ok", tipo_imagen="foto_sin_texto")
MEME = Contenido(tipo=CAPTURA, hay_texto=True, modelo="ok", tipo_imagen="meme_o_decorativa")
CHAT = Contenido(tipo=CAPTURA, hay_texto=True, modelo="ok", tipo_imagen="mensaje_o_chat")
MENSAJE = Contenido(tipo=TEXTO, hay_texto=True)
MENSAJE_REVISADO = Contenido(tipo=TEXTO, hay_texto=True, modelo="ok", riesgo_modelo="bajo")
ILEGIBLE = Contenido(tipo=CAPTURA, hay_texto=False, modelo="ok", tipo_imagen="ilegible")
QR_ILEGIBLE = Contenido(tipo=CAPTURA, hay_texto=False, modelo="ok", tipo_imagen="codigo_qr")
SIN_MODELO = {
    falla: Contenido(tipo=CAPTURA, hay_texto=False, modelo=falla)
    for falla in ("apagado", "ocupado", "tiempo_agotado", "fallo", "respuesta_invalida")
}


def con_enlace(tipo, estado):
    return Contenido(
        tipo=tipo, hay_texto=tipo != QR, qr=("enlace",) if tipo == QR else (),
        enlaces=(EnlaceVisto("no-existe.example", None, estado),),
    )


SIN_NIVEL = [
    (FOTO, Estado.IRRELEVANTE),
    (MEME, Estado.IRRELEVANTE),
    (CHAT, Estado.IRRELEVANTE),
    (MENSAJE, Estado.IRRELEVANTE),
    (MENSAJE_REVISADO, Estado.IRRELEVANTE),
    (ILEGIBLE, Estado.INSUFICIENTE),
    (QR_ILEGIBLE, Estado.INSUFICIENTE),
    *((contenido, Estado.INSUFICIENTE) for contenido in SIN_MODELO.values()),
    *(
        (con_enlace(tipo, estado), estado)
        for tipo in (CAPTURA, QR, TEXTO)
        for estado in (Estado.NO_ENCONTRADO, Estado.NO_DISPONIBLE, Estado.INACCESIBLE,
                       Estado.INSUFICIENTE)
    ),
]


@pytest.mark.parametrize(("contenido", "estado"), SIN_NIVEL)
def test_sin_nivel_la_explicacion_es_corta_y_se_lee_con_facilidad(contenido, estado):
    explicacion = explicar_contenido(None, contenido, None, estado)
    assert 1 <= len(explicacion.motivos) <= 2
    assert explicacion.acciones
    assert explicacion.calculo == ()
    assert explicacion.modalidad is None
    texto = " ".join([explicacion.titular, *explicacion.motivos, *explicacion.acciones])
    assert indice(texto) >= INDICE_MINIMO, texto
    assert terminos_prohibidos(texto) == [], texto
    assert "%" not in texto
    assert "—" not in texto and "–" not in texto
    # Nunca dice que sea seguro ni nombra un nivel de riesgo.
    for palabra in ("Seguro", "Ten cuidado", "Peligroso", "Peligro alto"):
        assert palabra not in texto


def test_una_foto_sin_relacion_dice_que_no_hay_nada_que_analizar():
    explicacion = explicar_contenido(None, FOTO, None, Estado.IRRELEVANTE)
    assert explicacion.titular == (
        "Esta imagen no contiene elementos relevantes para realizar un análisis de posibles "
        "fraudes."
    )
    # La etiqueta la pone el estado: «Nada que analizar».
    assert explicacion.etiqueta is None
    assert any("pégalo aquí" in accion for accion in explicacion.acciones)


@pytest.mark.parametrize(
    ("contenido", "donde"), [(MENSAJE, "este mensaje"), (CHAT, "esta captura")]
)
def test_un_mensaje_sin_hallazgos_no_garantiza_que_sea_confiable(contenido, donde):
    explicacion = explicar_contenido(None, contenido, None, Estado.IRRELEVANTE)
    assert explicacion.titular == (
        f"No se identificaron elementos relacionados con posibles fraudes en {donde}."
    )
    assert explicacion.etiqueta == "Sin hallazgos"
    assert "no garantiza" in explicacion.aclaracion
    assert any("datos o dinero" in accion for accion in explicacion.acciones)


def test_el_meme_y_el_chat_tienen_mensajes_distintos():
    meme = explicar_contenido(None, MEME, None, Estado.IRRELEVANTE)
    chat = explicar_contenido(None, CHAT, None, Estado.IRRELEVANTE)
    assert meme.titular != chat.titular


def test_ilegible_pide_una_captura_mas_nitida_o_pegar_el_texto():
    explicacion = explicar_contenido(None, ILEGIBLE, None, Estado.INSUFICIENTE)
    assert explicacion.titular == "No pudimos leer la imagen con claridad."
    assert any("nítida" in accion for accion in explicacion.acciones)
    assert any("pégalo aquí" in accion for accion in explicacion.acciones)


@pytest.mark.parametrize("contenido", SIN_MODELO.values())
def test_sin_el_modelo_dice_que_no_pudo_revisar_la_imagen(contenido):
    explicacion = explicar_contenido(None, contenido, None, Estado.INSUFICIENTE)
    assert explicacion.titular == "No pudimos revisar la imagen esta vez."


def test_un_qr_hacia_un_dominio_inexistente_lo_dice():
    explicacion = explicar_contenido(
        None, con_enlace(QR, Estado.NO_ENCONTRADO), None, Estado.NO_ENCONTRADO
    )
    assert explicacion.titular == "El código QR lleva a una web que no existe."


# --- Con nivel: titulares que cuentan lo encontrado ----------------------------------------


def nivel_y_veredicto(contenido, aporte=0):
    cats = contenido.categorias
    propio = None
    if contenido.hay_texto:
        propio = calcular(Senales(
            tipo_entrada=contenido.tipo,
            ingenieria_social=min(100, 25 * len(cats)),
            marca=contenido.marca,
            credenciales_con_urgencia=bool({"credenciales", "pago"} & set(cats))
            and bool({"urgencia", "amenaza"} & set(cats)),
        ), aporte_modelo=aporte)
    niveles = [enlace.nivel for enlace in contenido.enlaces if enlace.nivel is not None]
    if propio is not None:
        niveles.append(propio.nivel)
    return max(niveles, default=Nivel.TEN_CUIDADO), propio


CON_NIVEL = {
    "datos con prisa": (
        Contenido(tipo=TEXTO, hay_texto=True, categorias=("urgencia", "credenciales")),
        "El mensaje te pide tus datos y que actúes rápido.",
    ),
    "pago con prisa": (
        Contenido(tipo=CAPTURA, hay_texto=True, categorias=("amenaza", "pago"), modelo="ok"),
        "El mensaje de la captura te pide un pago y que actúes rápido.",
    ),
    "formulario": (
        Contenido(
            tipo=CAPTURA, hay_texto=True, categorias=("credenciales",), modelo="ok",
            indicadores=("pide_claves_o_codigos", "logo_o_marca", "aspecto_de_web_oficial"),
            marcas=("BCP",), marca=60,
        ),
        "La captura parece mostrar un formulario que pide tus claves",
    ),
    "qr que imita": (
        Contenido(tipo=QR, hay_texto=False, qr=("enlace",),
                  enlaces=(EnlaceVisto("bcp-premios.example", Nivel.PELIGRO_ALTO, "completo",
                                       "BCP"),)),
        "El código QR lleva a una página que parece imitar a BCP.",
    ),
    "qr riesgoso": (
        Contenido(tipo=QR, hay_texto=False, qr=("enlace",),
                  enlaces=(EnlaceVisto("premio.example", Nivel.PELIGROSO),)),
        "El código QR lleva a una página con señales de estafa.",
    ),
    "sospecha del modelo": (
        Contenido(tipo=TEXTO, hay_texto=True, modelo="ok", riesgo_modelo="alto",
                  indicadores=("pide_pago_o_tarjeta",)),
        "Nuestra revisión automática ve posibles señales de estafa en el mensaje.",
    ),
    "solo lo visual": (
        Contenido(tipo=CAPTURA, hay_texto=False, modelo="ok", tipo_imagen="pagina_o_app",
                  indicadores=("logo_o_marca", "aspecto_de_web_oficial")),
        "La imagen tiene elementos que usan las estafas, pero no pudimos leer su texto.",
    ),
    "enlace inexistente con evidencia": (
        Contenido(tipo=TEXTO, hay_texto=True, categorias=("urgencia", "credenciales"),
                  enlaces=(EnlaceVisto("no-existe.example", None, "no_encontrado"),)),
        "El mensaje te pide tus datos y que actúes rápido.",
    ),
}


@pytest.mark.parametrize("caso", CON_NIVEL)
def test_con_nivel_el_titular_cuenta_lo_que_se_encontro(caso):
    contenido, titular = CON_NIVEL[caso]
    nivel, propio = nivel_y_veredicto(contenido, aporte=10 if contenido.indicadores else 0)
    explicacion = explicar_contenido(nivel, contenido, propio, Estado.COMPLETO)
    assert explicacion.titular.startswith(titular)
    assert MINIMO_MOTIVOS <= len(explicacion.motivos) <= MAXIMO_MOTIVOS
    assert len(set(explicacion.motivos)) == len(explicacion.motivos)
    assert explicacion.acciones
    texto = " ".join([explicacion.titular, *explicacion.motivos, *explicacion.acciones])
    assert indice(texto) >= INDICE_MINIMO, texto
    assert terminos_prohibidos(texto) == [], texto
    assert not re.search(r"\d+ ?%", texto)


def test_las_sospechas_del_modelo_se_cuentan_como_sospechas():
    contenido, _ = CON_NIVEL["sospecha del modelo"]
    nivel, propio = nivel_y_veredicto(contenido, aporte=10)
    motivos = " ".join(explicar_contenido(nivel, contenido, propio).motivos)
    assert "sospecha que pide un pago" in motivos
    assert "No es una prueba" in motivos


def test_un_enlace_sin_nivel_aparece_entre_los_motivos():
    contenido, _ = CON_NIVEL["enlace inexistente con evidencia"]
    nivel, propio = nivel_y_veredicto(contenido)
    assert "La web no-existe.example no existe." in explicar_contenido(
        nivel, contenido, propio
    ).motivos
