"""Explicación del resultado de una captura, un código QR o un texto (tareas 22, 42 a 44).

Los textos viven aquí, junto a los del enlace, para medir su legibilidad con el mismo test.
Recibe solo códigos y cantidades: nunca el texto ni la imagen. Lo que dijo el modelo
local se cuenta con frases propias por cada código, como una sospecha y no como una
prueba. Solo las reglas y las fuentes confirman.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from motor.explicacion import MAXIMO_MOTIVOS, MINIMO_MOTIVOS, MOTIVOS_REGLA
from motor.modalidades import POR_CLAVE
from motor.riesgo import Nivel, Veredicto

CAPTURA = "captura"
QR = "qr"
TEXTO = "texto"

NOMBRE_TIPO = MappingProxyType({
    CAPTURA: "Captura de pantalla",
    QR: "Código QR",
    TEXTO: "Texto del mensaje",
})
# Cómo se nombra el contenido dentro de una frase.
EL_CONTENIDO = MappingProxyType({CAPTURA: "la imagen", QR: "el código QR", TEXTO: "el mensaje"})

MOTIVO_CATEGORIA = MappingProxyType({
    "urgencia": "Te apura para que actúes ya, sin tiempo para pensarlo.",
    "amenaza": "Te amenaza con bloquear tu cuenta, cobrarte una multa o denunciarte.",
    "premio": "Te ofrece un premio, un bono o dinero fácil.",
    "suplantacion": "Dice venir de un banco, una entidad del Estado o una empresa conocida.",
    "credenciales": "Te pide claves, códigos o datos de tu cuenta.",
    "pago": "Te pide pagar, transferir o yapear.",
})
NOMBRE_CATEGORIA = MappingProxyType({
    "urgencia": "Apuro",
    "amenaza": "Amenaza",
    "premio": "Premio o dinero fácil",
    "suplantacion": "Dice ser una entidad",
    "credenciales": "Pide claves o códigos",
    "pago": "Pide un pago",
})
# Patrones peruanos de las reglas de texto con su modalidad de estafa frecuente.
MODALIDAD_DE_PATRON = MappingProxyType({
    "codigo_whatsapp": "codigo-de-whatsapp",
    "yapeo_por_error": "yapeo-por-error",
    "prestamo_sin_aval": "prestamo-o-trabajo-falso",
    "trabajo_por_likes": "prestamo-o-trabajo-falso",
    "retiro_afp": "premio-o-bono-falso",
})

# Lo que el modelo local puede marcar, contado con palabras propias.
INDICADOR = MappingProxyType({
    "pide_claves_o_codigos": "Pide claves o códigos",
    "pide_pago_o_tarjeta": "Pide un pago o los datos de una tarjeta",
    "urgencia_o_amenaza": "Apura o amenaza",
    "premio_o_regalo": "Ofrece un premio o dinero fácil",
    "remitente_sospechoso": "El remitente no parece de la entidad",
    "instrucciones_para_la_ia": "Trae órdenes para programas automáticos",
    "logo_o_marca": "Se ve el logo o el nombre de una marca",
    "aspecto_de_web_oficial": "Imita una web o app oficial",
    "comprobante_de_pago": "Muestra un comprobante de pago",
    "enlace_o_qr_visible": "Se ve un enlace o un código QR",
})
RIESGO_DEL_MODELO = MappingProxyType({
    "alto": "Ve señales claras de estafa",
    "medio": "Ve alguna señal de estafa",
    "bajo": "No ve señales de estafa",
    "no_se_puede_saber": "No puede juzgarlo",
})
ESTADO_DEL_MODELO = MappingProxyType({
    "ok": "Leyó la imagen",
    "apagado": "No está activo en este servidor",
    "ocupado": "Estaba ocupado con otra imagen",
    "tiempo_agotado": "Tardó demasiado y se cortó",
    "fallo": "No respondió",
    "respuesta_invalida": "Respondió fuera del formato y se descartó",
})

TITULAR = MappingProxyType({
    Nivel.SEGURO: "No encontramos señales de estafa en {contenido}.",
    Nivel.TEN_CUIDADO: "Tiene señales que suelen usar las estafas.",
    Nivel.PELIGROSO: "Tiene varias señales de estafa. No hagas lo que pide.",
    Nivel.PELIGRO_ALTO: "Tiene señales claras de estafa. No hagas lo que pide.",
})
TITULAR_SIN_HALLAZGOS = "No podemos confirmar que sea seguro."
TITULAR_SIN_LECTURA = "No pudimos leer la imagen."
TITULAR_PAGO = "Es un código QR para pagar. Revisa a quién le pagas."
TITULAR_QR_TEXTO = "El código QR no lleva a una web. Solo trae un texto."

MOTIVO_ENLACE = "El enlace {dominio} salió «{nivel}» en nuestro análisis."
MOTIVO_ENLACE_LIMPIO = "El enlace {dominio} no tiene señales de estafa."
MOTIVO_ENLACES_LIMPIOS = "Sus {cantidad} enlaces no tienen señales de estafa."
MOTIVO_SIN_ANALIZAR = "No pudimos revisar uno de sus enlaces. Inténtalo de nuevo en un rato."
MOTIVO_MARCA = "Nombra a {marcas}, pero no trae su web oficial."
MOTIVO_MARCA_OFICIAL = "Nombra a {marcas} y trae su web oficial."
MOTIVO_SIN_FRASES = "No encontramos frases que suelan usar las estafas."
MOTIVO_SIN_ENLACES = "No trae enlaces que podamos revisar, así que no podemos decir que sea seguro."
MOTIVO_SIN_TEXTO = "No encontramos texto legible en la imagen."
MOTIVO_MODELO_NO_LEYO = "No pudimos leer el texto de la imagen esta vez."
MOTIVO_MODELO_SOSPECHA = "La revisión automática de la imagen también ve señales de estafa."
MOTIVO_COMPROBANTE = "Una captura de un pago no prueba que el dinero llegó."
MOTIVO_PAGO = "Un código QR de pago puede estar pegado encima del verdadero."
MOTIVO_QR_TEXTO = "No lo revisamos porque no es un enlace ni un pago."
MOTIVO_GENERICO = MappingProxyType({
    Nivel.SEGURO: "Igual revisa que venga de quien dice antes de responder.",
    Nivel.TEN_CUIDADO: "Antes de responder, confirma con la entidad por su canal oficial.",
    Nivel.PELIGROSO: "Las estafas usan mensajes así para robar claves y dinero.",
    Nivel.PELIGRO_ALTO: "Las estafas usan mensajes así para robar claves y dinero.",
})

ACCIONES = MappingProxyType({
    Nivel.SEGURO: (
        "Si después te piden claves o un pago, confirma con la entidad por su canal oficial.",
    ),
    Nivel.TEN_CUIDADO: (
        "No respondas ni des datos hasta confirmar con la entidad por su canal oficial.",
        "No abras los enlaces del mensaje. Entra tú a la web o a la app oficial.",
        "Pregunta a quien te lo envió, por otro medio, si de verdad lo mandó.",
    ),
    Nivel.PELIGROSO: (
        "No respondas el mensaje ni abras sus enlaces.",
        "No des claves ni códigos, y no pagues lo que te pide.",
        "Avisa a quien te lo envió: puede que le hayan robado la cuenta.",
    ),
    Nivel.PELIGRO_ALTO: (
        "No respondas, no abras los enlaces y borra el mensaje.",
        "Bloquea el número o la cuenta que te lo envió.",
        "Si ya diste tus claves o pagaste, llama a tu banco con el número de tu tarjeta o de "
        "su app.",
    ),
})
ACCION_COMPROBANTE = "Mira en tu propia app de Yape, Plin o de tu banco si el dinero llegó."
ACCION_TELEFONO = (
    "No llames al número del mensaje. Busca el número oficial en tu tarjeta o en la app."
)
ACCION_PAGO = (
    "Antes de pagar, mira que el nombre que muestra tu app sea el del negocio. Si no, no pagues."
)
ACCION_PEGA_EL_TEXTO = "Copia el texto o el enlace del mensaje y pégalo aquí para revisarlo."
ACLARACION_SEGURO = "Es una orientación, no una garantía."


@dataclass(frozen=True)
class EnlaceVisto:
    dominio: str
    nivel: Nivel


@dataclass(frozen=True)
class Contenido:
    """Lo que se encontró en una captura, un QR o un texto. Solo códigos y cantidades."""

    tipo: str
    hay_texto: bool
    categorias: tuple[str, ...] = ()
    patrones: tuple[str, ...] = ()
    marcas: tuple[str, ...] = ()
    # 60 si nombra una marca sin su web oficial, 0 si la trae, None si no nombra ninguna.
    marca: int | None = None
    constancia_de_pago: bool = False
    telefonos: int = 0
    enlaces: tuple[EnlaceVisto, ...] = ()
    enlaces_sin_analizar: int = 0
    # Tipo de cada QR leído: enlace, pago o texto.
    qr: tuple[str, ...] = ()
    # Estado del modelo local ("ok", "apagado", ...) o vacío en un texto pegado.
    modelo: str = ""
    indicadores: tuple[str, ...] = ()
    riesgo_modelo: str = ""


@dataclass(frozen=True)
class ExplicacionContenido:
    titular: str
    motivos: tuple[str, ...]
    acciones: tuple[str, ...]
    aclaracion: str | None
    # (término, valor, explicación) de lo que se revisó.
    detalle: tuple[tuple[str, str, str], ...] = ()
    # (término, valor, explicación) de cómo se llegó al nivel.
    calculo: tuple[tuple[str, str, str], ...] = ()
    # (clave, frase) de la modalidad de estafa que sugieren las reglas.
    modalidad: tuple[str, str] | None = None
    indicadores: tuple[str, ...] = field(default=())
    # Palabra de la cabecera cuando el análisis no da nivel, como «Nada que analizar».
    # None si hay nivel: la cabecera muestra el nivel.
    etiqueta: str | None = None


def explicar_contenido(
    nivel: Nivel, contenido: Contenido, propio: Veredicto | None
) -> ExplicacionContenido:
    """Arma la explicación. `propio` es el veredicto del texto, sin sus enlaces."""
    motivos = _motivos(nivel, contenido, propio)
    return ExplicacionContenido(
        titular=_titular(nivel, contenido, propio),
        motivos=tuple(motivos[:MAXIMO_MOTIVOS]),
        acciones=_acciones(nivel, contenido),
        aclaracion=ACLARACION_SEGURO if nivel == Nivel.SEGURO else None,
        detalle=_detalle(contenido),
        calculo=_calculo(nivel, propio),
        modalidad=_modalidad(nivel, contenido),
        indicadores=tuple(
            INDICADOR[codigo] for codigo in contenido.indicadores if codigo in INDICADOR
        ),
    )


def _hallazgos(contenido: Contenido, propio: Veredicto | None) -> bool:
    peligrosos = any(enlace.nivel >= Nivel.TEN_CUIDADO for enlace in contenido.enlaces)
    reglas = bool(propio and set(propio.reglas) - {"cobertura_baja"})
    return bool(contenido.categorias or contenido.marca or peligrosos or reglas)


def _titular(nivel: Nivel, contenido: Contenido, propio: Veredicto | None) -> str:
    if "pago" in contenido.qr and not contenido.enlaces:
        return TITULAR_PAGO
    if contenido.qr == ("texto",) and not contenido.hay_texto:
        return TITULAR_QR_TEXTO
    if not contenido.hay_texto and not contenido.enlaces and contenido.tipo == CAPTURA:
        return TITULAR_SIN_LECTURA
    if nivel == Nivel.TEN_CUIDADO and not _hallazgos(contenido, propio):
        return TITULAR_SIN_HALLAZGOS
    return TITULAR[nivel].format(contenido=EL_CONTENIDO.get(contenido.tipo, "el mensaje"))


def _motivos(nivel: Nivel, contenido: Contenido, propio: Veredicto | None) -> list[str]:
    motivos: list[str] = []
    reglas = propio.reglas if propio else ()
    for regla in ("credenciales_con_urgencia", "instrucciones_ocultas"):
        if regla in reglas:
            motivos.append(MOTIVOS_REGLA[regla])
    riesgosos = sorted(
        (enlace for enlace in contenido.enlaces if enlace.nivel >= Nivel.TEN_CUIDADO),
        key=lambda enlace: -enlace.nivel,
    )
    for enlace in riesgosos[:2]:
        motivos.append(MOTIVO_ENLACE.format(dominio=enlace.dominio, nivel=enlace.nivel.texto))
    ya_contadas = {"credenciales", "pago", "urgencia", "amenaza"} if (
        "credenciales_con_urgencia" in reglas
    ) else set()
    for categoria in contenido.categorias:
        if categoria not in ya_contadas:
            motivos.append(MOTIVO_CATEGORIA[categoria])
    if contenido.marca == 60 and contenido.marcas:
        motivos.append(MOTIVO_MARCA.format(marcas=_enumerar(contenido.marcas)))
    if contenido.constancia_de_pago:
        motivos.append(MOTIVO_COMPROBANTE)
    if "pago" in contenido.qr:
        motivos.append(MOTIVO_PAGO)
    if contenido.qr == ("texto",) and not contenido.enlaces:
        motivos.append(MOTIVO_QR_TEXTO)
    if contenido.enlaces_sin_analizar:
        motivos.append(MOTIVO_SIN_ANALIZAR)
    if contenido.modelo == "ok" and contenido.riesgo_modelo in ("alto", "medio") and motivos:
        motivos.append(MOTIVO_MODELO_SOSPECHA)
    if contenido.tipo == CAPTURA and not contenido.hay_texto:
        motivos.append(MOTIVO_SIN_TEXTO if contenido.modelo == "ok" else MOTIVO_MODELO_NO_LEYO)
    if contenido.hay_texto and not contenido.categorias and not reglas_graves(reglas):
        motivos.append(MOTIVO_SIN_FRASES)
    limpios = [enlace for enlace in contenido.enlaces if enlace.nivel == Nivel.SEGURO]
    if len(limpios) == 1:
        motivos.append(MOTIVO_ENLACE_LIMPIO.format(dominio=limpios[0].dominio))
    elif limpios:
        motivos.append(MOTIVO_ENLACES_LIMPIOS.format(cantidad=len(limpios)))
    if contenido.marca == 0 and contenido.marcas:
        motivos.append(MOTIVO_MARCA_OFICIAL.format(marcas=_enumerar(contenido.marcas)))
    if not contenido.enlaces and not contenido.enlaces_sin_analizar and "pago" not in contenido.qr:
        motivos.append(MOTIVO_SIN_ENLACES)
    motivos = list(dict.fromkeys(motivos))
    while len(motivos) < MINIMO_MOTIVOS:
        relleno = MOTIVO_GENERICO[nivel]
        motivos.append(relleno if relleno not in motivos else _relleno_extra(motivos))
    return motivos


def reglas_graves(reglas: tuple[str, ...]) -> bool:
    return bool(set(reglas) - {"cobertura_baja"})


def _relleno_extra(motivos: list[str]) -> str:
    for texto in (*MOTIVO_GENERICO.values(), ACCION_PEGA_EL_TEXTO):
        if texto not in motivos:
            return texto
    raise AssertionError("sin relleno disponible")  # pragma: no cover


def _acciones(nivel: Nivel, contenido: Contenido) -> tuple[str, ...]:
    acciones = list(ACCIONES[nivel])
    extra = []
    if "pago" in contenido.qr:
        extra.append(ACCION_PAGO)
    if contenido.constancia_de_pago:
        extra.append(ACCION_COMPROBANTE)
    if contenido.telefonos:
        extra.append(ACCION_TELEFONO)
    if contenido.tipo == CAPTURA and not contenido.hay_texto and not contenido.enlaces:
        extra.append(ACCION_PEGA_EL_TEXTO)
    modalidad = _modalidad(nivel, contenido)
    if modalidad:
        extra.append(POR_CLAVE[modalidad[0]].accion)
    return tuple(dict.fromkeys([*extra, *acciones]))


def _modalidad(nivel: Nivel, contenido: Contenido) -> tuple[str, str] | None:
    """La modalidad que sugieren las reglas de texto. Solo desde Ten cuidado."""
    if nivel < Nivel.TEN_CUIDADO:
        return None
    for patron in contenido.patrones:
        clave = MODALIDAD_DE_PATRON.get(patron)
        if clave in POR_CLAVE:
            return clave, f"Se parece a la estafa «{POR_CLAVE[clave].titulo}»."
    return None


def _detalle(contenido: Contenido) -> tuple[tuple[str, str, str], ...]:
    filas = [("Qué revisamos", NOMBRE_TIPO.get(contenido.tipo, contenido.tipo),
              "Lo que subiste o pegaste para analizar.")]
    if contenido.tipo != TEXTO:
        filas.append((
            "Lectura de la imagen",
            ESTADO_DEL_MODELO.get(contenido.modelo, "No se usó"),
            "Un modelo de lenguaje que corre en nuestro servidor lee el texto de la imagen.",
        ))
        if contenido.modelo == "ok":
            filas.append((
                "Opinión de la revisión automática",
                RIESGO_DEL_MODELO.get(contenido.riesgo_modelo, "No puede juzgarlo"),
                "Es una sospecha. Suma 10 puntos como máximo y nunca baja el nivel.",
            ))
    filas.append((
        "Frases de estafa",
        ", ".join(NOMBRE_CATEGORIA[c] for c in contenido.categorias) or "Ninguna",
        "Frases que buscamos con reglas propias en el texto.",
    ))
    filas.append((
        "Marcas nombradas",
        _enumerar(contenido.marcas) if contenido.marcas else "Ninguna",
        "Bancos, tiendas o entidades de nuestro catálogo que aparecen en el texto.",
    ))
    filas.append((
        "Enlaces revisados",
        str(len(contenido.enlaces)),
        "Cada enlace pasa por el mismo análisis que uno pegado. Revisamos hasta 3.",
    ))
    if contenido.qr:
        filas.append((
            "Códigos QR leídos",
            str(len(contenido.qr)),
            "Los lee una biblioteca especializada, no el modelo.",
        ))
    if contenido.telefonos:
        filas.append((
            "Números de teléfono",
            str(contenido.telefonos),
            "No los guardamos ni los consultamos.",
        ))
    return tuple(filas)


def _calculo(nivel: Nivel, propio: Veredicto | None) -> tuple[tuple[str, str, str], ...]:
    filas = [(
        "Nivel final",
        nivel.texto,
        "El más alto entre el del texto y el de cada enlace.",
    )]
    if propio is not None:
        filas += [
            ("Puntaje del texto", f"{propio.puntaje} de 100",
             "Sale de las frases de estafa y de las marcas nombradas."),
            ("Aporte de la revisión automática", f"{propio.aporte_modelo} puntos",
             "Como máximo 10. No baja el nivel ni cuenta como prueba."),
            ("Versión de reglas", propio.version, "Las reglas con las que se calculó."),
        ]
    return tuple(filas)


def _enumerar(textos: tuple[str, ...]) -> str:
    if len(textos) == 1:
        return textos[0]
    return ", ".join(textos[:-1]) + " y " + textos[-1]


def nombres_de_indicadores() -> Mapping[str, str]:
    return INDICADOR
