"""Explicación del resultado de una captura, un código QR o un texto (tareas 22, 42 a 44).

Los textos viven aquí, junto a los del enlace, para medir su legibilidad con el mismo test.
Recibe solo códigos y cantidades: nunca el texto ni la imagen. Lo que dijo el modelo
local se cuenta con frases propias por cada código, como una sospecha y no como una
prueba. Solo las reglas y las fuentes confirman.

Sin nivel (`motor.estado`) la explicación es corta: una etiqueta neutra, un titular, uno o
dos motivos y una acción útil, sin porcentajes ni cálculo. Con nivel tiene de 3 a 5
motivos, como la de un enlace.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from motor import estado as acc
from motor.estado import Estado
from motor.explicacion import (
    ACCESOS_OFICIAL_SIN_REVISAR,
    ACCION_OFICIAL_SIN_REVISAR,
    ETIQUETA_OFICIAL_SIN_REVISAR,
    ETIQUETA_TERCEROS,
    MAXIMO_MOTIVOS,
    MINIMO_MOTIVOS,
    MOTIVOS_REGLA,
    NOMBRE_RECURSO,
    OFICIAL_NO_DEJA_ENTRAR,
    REPUTACION_NO_GARANTIZA,
    WEB_OFICIAL,
    RecursoAjeno,
)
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
ESTADO_DEL_MODELO_TEXTO = MappingProxyType({
    **ESTADO_DEL_MODELO,
    "ok": "Revisó el mensaje",
    "ocupado": "Estaba ocupado con otro pedido",
})
# Qué muestra la imagen, según el modelo (`analisis.modelo.TIPOS_DE_IMAGEN`).
TIPO_DE_IMAGEN = MappingProxyType({
    "mensaje_o_chat": "Un mensaje o un chat",
    "pagina_o_app": "Una página web o una app",
    "correo": "Un correo",
    "comprobante": "Un comprobante de pago",
    "codigo_qr": "Un código QR",
    "anuncio": "Un anuncio",
    "documento": "Un documento",
    "foto_sin_texto": "Una foto sin texto que leer",
    "meme_o_decorativa": "Un meme o una imagen de adorno",
    "ilegible": "No se puede leer",
})
TIPOS_SIN_RELACION = frozenset({"foto_sin_texto", "meme_o_decorativa"})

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
# Titulares que cuentan lo que se encontró, cuando la evidencia lo sostiene.
TITULAR_DATOS_CON_PRISA = (
    "{El_mensaje} te pide tus datos y que actúes rápido. Las estafas suelen hacer eso."
)
TITULAR_PAGO_CON_PRISA = (
    "{El_mensaje} te pide un pago y que actúes rápido. Las estafas suelen hacer eso."
)
TITULAR_FORMULARIO = (
    "La captura parece mostrar un formulario que pide tus claves con el logo o el nombre de "
    "una entidad."
)
TITULAR_QR_IMITA = "El código QR lleva a una página que parece imitar a {marca}."
TITULAR_QR_RIESGO = "El código QR lleva a una página con señales de estafa."
TITULAR_SOSPECHA = "Nuestra revisión automática ve posibles señales de estafa en {contenido}."
TITULAR_VISUAL = "La imagen tiene elementos que usan las estafas, pero no pudimos leer su texto."
EL_MENSAJE = MappingProxyType({
    CAPTURA: "El mensaje de la captura", QR: "El mensaje", TEXTO: "El mensaje",
})

# Sin nivel: lo que se pudo analizar y qué hacer.
ETIQUETA_SIN_HALLAZGOS = "Sin hallazgos"
TITULAR_IRRELEVANTE = (
    "Esta imagen no contiene elementos relevantes para realizar un análisis de posibles "
    "fraudes."
)
MOTIVO_IRRELEVANTE = (
    "No vimos un mensaje, un enlace ni un código QR. Parece una foto, un meme o un adorno."
)
ACCION_IRRELEVANTE = "Si te llegó con un mensaje o un enlace, pégalo aquí y lo vemos."
TITULAR_MENSAJE_SIN_HALLAZGOS = (
    "No se identificaron elementos relacionados con posibles fraudes en {este}."
)
ESTE = MappingProxyType({CAPTURA: "esta captura", QR: "este código", TEXTO: "este mensaje"})
ACLARACION_SIN_HALLAZGOS = "Esto no garantiza que sea confiable."
# Solo se usan sin ninguna categoría de las reglas: ni urgencia ni amenaza.
MOTIVO_MENSAJE_SIN_HALLAZGOS = (
    "No pide claves ni dinero. No te apura ni te amenaza. No trae enlaces."
)
MOTIVO_CAPTURA_SIN_HALLAZGOS = (
    "Leímos su texto. No pide claves ni dinero. No te apura ni te amenaza."
)
MOTIVO_MODELO_TAMPOCO = "La lectura automática no vio nada raro."
ACCION_SIN_HALLAZGOS = "Si luego te piden datos o dinero, revísalo de nuevo antes de responder."
TITULAR_ILEGIBLE = "No pudimos leer la imagen con claridad."
MOTIVO_ILEGIBLE = "Se ve borrosa, oscura, cortada o muy chica."
MOTIVO_QR_ILEGIBLE = "Se ve un enlace o un código QR, pero no lo pudimos leer."
MOTIVO_TEXTO_ILEGIBLE = "No alcanzamos a leer su texto."
ACCION_ILEGIBLE = "Sube una captura más nítida y completa."
TITULAR_SIN_MODELO = "No pudimos revisar la imagen esta vez."
MOTIVO_SIN_MODELO = MappingProxyType({
    "apagado": "Nuestro lector de imágenes no está activo, y la imagen no trae un código QR.",
    "ocupado": "Nuestro lector de imágenes estaba ocupado, y la imagen no trae un código QR.",
})
MOTIVO_SIN_MODELO_FALLA = (
    "Nuestro lector de imágenes no respondió bien, y la imagen no trae un código QR."
)
ACCION_REINTENTAR = "Inténtalo de nuevo en unos minutos."
# Cuando el contenido no tiene nivel porque su enlace no se pudo abrir.
EL_ENLACE = MappingProxyType({
    CAPTURA: "el enlace de la imagen", QR: "el código QR", TEXTO: "el enlace del mensaje",
})
TITULAR_ENLACE_SIN_NIVEL = MappingProxyType({
    Estado.NO_ENCONTRADO: "{El_enlace} lleva a una web que no existe.",
    Estado.NO_DISPONIBLE: "{El_enlace} lleva a una página que ya no está disponible.",
    Estado.INACCESIBLE: "No pudimos abrir la web a la que lleva {el_enlace}.",
    Estado.INSUFICIENTE: "{El_enlace} lleva a un contenido que no podemos revisar.",
})
MOTIVO_ESTADO_ENLACE = MappingProxyType({
    Estado.NO_ENCONTRADO: "Ese nombre de web no está registrado o ya lo dieron de baja.",
    Estado.NO_DISPONIBLE: "La web existe, pero esa página no está o la retiraron.",
    Estado.INACCESIBLE: "La web no respondió o no nos dejó entrar.",
    Estado.INSUFICIENTE: "Es un grupo o un archivo que publicó otra persona.",
})
# Un enlace a lo que publicó alguien en una plataforma conocida, como un video de YouTube
# o un grupo de Telegram. Se dice igual que cuando la persona pega el enlace.
TITULAR_ENLACE_DE_TERCEROS = (
    "{El_enlace} lleva a {recurso} de {plataforma}, pero no pudimos revisar su contenido."
)
MOTIVO_SIN_OTRAS_SENALES = "No vimos otras señales de estafa en {contenido}."
ACCION_ENLACE_SIN_NIVEL = "Si te pide datos o un pago, confirma antes por el canal oficial."
# Un enlace sin nivel dentro de un contenido que sí lo tiene.
MOTIVO_ENLACE_SIN_NIVEL = MappingProxyType({
    Estado.NO_ENCONTRADO: "La web {dominio} no existe.",
    Estado.NO_DISPONIBLE: "La página de {dominio} ya no está disponible.",
    Estado.INACCESIBLE: "No pudimos abrir {dominio}.",
    Estado.INSUFICIENTE: "No podemos revisar lo que hay en {dominio}.",
})

MOTIVO_ENLACE = "El enlace {dominio} salió «{nivel}» en nuestro análisis."
MOTIVO_ENLACE_LIMPIO = "El enlace {dominio} no tiene señales de estafa."
MOTIVO_ENLACES_LIMPIOS = "Sus {cantidad} enlaces no tienen señales de estafa."
MOTIVO_SIN_ANALIZAR = "No pudimos revisar uno de sus enlaces. Inténtalo de nuevo en un rato."
MOTIVO_MARCA = "Nombra a {marcas}, pero no trae su web oficial."
MOTIVO_MARCA_OFICIAL = "Nombra a {marcas} y trae su web oficial."
# Con nivel, un enlace limpio u oficial es un gancho: las estafas ponen uno real para que
# la persona confíe. Nunca se presenta como una buena noticia.
MOTIVO_OFICIAL_EN_ESTAFA = (
    "El enlace es de la web oficial de {marcas}, pero el peligro está en lo que te pide el "
    "mensaje."
)
MOTIVO_LIMPIO_EN_ESTAFA = "Que el enlace {dominio} no esté reportado no hace confiable al mensaje."
MOTIVO_SIN_FRASES = "No encontramos frases que suelan usar las estafas."
MOTIVO_SIN_ENLACES = "No trae enlaces que podamos revisar, así que no podemos decir que sea seguro."
MOTIVO_SIN_TEXTO = "No encontramos texto legible en la imagen."
MOTIVO_MODELO_NO_LEYO = "No pudimos leer el texto de la imagen esta vez."
# Por tipo: False para una imagen, True para un mensaje pegado.
MOTIVO_MODELO_SOSPECHA = MappingProxyType({
    False: "La revisión automática de la imagen también ve señales de estafa.",
    True: "La revisión automática del mensaje también ve señales de estafa.",
})
MOTIVO_SOSPECHAS = "La revisión automática sospecha que {sospechas}. No es una prueba."
MOTIVO_COMPROBANTE = "Una captura de un pago no prueba que el dinero llegó."
MOTIVO_PAGO = "Un código QR de pago puede estar pegado encima del verdadero."
# Antes de 2026-12-02 el texto de un QR no pasaba por las reglas: los resultados guardados
# entonces no tienen texto revisado.
MOTIVO_QR_TEXTO = "No lo revisamos porque no es un enlace ni un pago."
MOTIVO_QR_TEXTO_REVISADO = "No lleva a una web. Revisamos su texto como el de un mensaje."
MOTIVO_QR_ABRE_APP = (
    "Abre otra app del celular, por ejemplo para pagar, llamar o conectarse a una red. Eso no "
    "lo podemos revisar."
)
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
    # None si el análisis del enlace no da nivel, como un dominio que no existe.
    nivel: Nivel | None
    # Código de `motor.estado.Estado`.
    estado: str = Estado.COMPLETO.value
    # La marca que imita, si imita a una del catálogo.
    marca: str = ""
    # Lo que abre en una plataforma conocida, si lo publicó un tercero.
    recurso: RecursoAjeno | None = None
    # La marca del catálogo cuya web oficial es `dominio`, y cómo terminó el intento de abrirla.
    oficial: str = ""
    acceso: str = ""


@dataclass(frozen=True)
class Contenido:
    """Lo que se encontró en una captura, un QR o un texto. Solo códigos y cantidades."""

    tipo: str
    hay_texto: bool
    categorias: tuple[str, ...] = ()
    patrones: tuple[str, ...] = ()
    marcas: tuple[str, ...] = ()
    # 60 si nombra una marca sin su web oficial, 0 si la trae, None si no nombra ninguna o
    # si solo la nombra de pasada.
    marca: int | None = None
    constancia_de_pago: bool = False
    telefonos: int = 0
    enlaces: tuple[EnlaceVisto, ...] = ()
    enlaces_sin_analizar: int = 0
    # Tipo de cada QR leído: enlace, pago o texto.
    qr: tuple[str, ...] = ()
    # Algún QR de texto abre otra app, como bitcoin:, WIFI: o tel:.
    qr_abre_app: bool = False
    # Estado del modelo local ("ok", "apagado", ...) o vacío si no se le consultó.
    modelo: str = ""
    indicadores: tuple[str, ...] = ()
    riesgo_modelo: str = ""
    # Qué muestra la imagen según el modelo, o vacío.
    tipo_imagen: str = ""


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
    nivel: Nivel | None,
    contenido: Contenido,
    propio: Veredicto | None,
    estado: Estado | str = Estado.COMPLETO,
) -> ExplicacionContenido:
    """Arma la explicación. `propio` es el veredicto del texto, sin sus enlaces.

    `nivel` None: el análisis no da nivel y `estado` dice por qué.
    """
    if nivel is None:
        return _sin_nivel(contenido, Estado(estado))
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


def _oficial_sin_revisar(contenido: Contenido) -> EnlaceVisto | None:
    """El único enlace del contenido, si es una web oficial que no dejó entrar o no respondió."""
    if len(contenido.enlaces) != 1:
        return None
    enlace = contenido.enlaces[0]
    if (
        enlace.oficial
        and enlace.recurso is None
        and enlace.estado == Estado.INACCESIBLE
        and enlace.acceso in ACCESOS_OFICIAL_SIN_REVISAR
    ):
        return enlace
    return None


def _sin_nivel(contenido: Contenido, estado: Estado) -> ExplicacionContenido:
    """Explicación corta de un contenido sin nivel: qué pasó y qué puede hacer la persona."""
    tipo = contenido.tipo
    etiqueta = None
    aclaracion = None
    if estado is Estado.IRRELEVANTE and tipo == CAPTURA and not _captura_con_texto(contenido):
        titular, motivos, acciones = (
            TITULAR_IRRELEVANTE, [MOTIVO_IRRELEVANTE], [ACCION_IRRELEVANTE]
        )
    elif estado is Estado.IRRELEVANTE:
        etiqueta = ETIQUETA_SIN_HALLAZGOS
        aclaracion = ACLARACION_SIN_HALLAZGOS
        titular = TITULAR_MENSAJE_SIN_HALLAZGOS.format(este=ESTE.get(tipo, "este mensaje"))
        motivos = [
            MOTIVO_CAPTURA_SIN_HALLAZGOS if tipo == CAPTURA else MOTIVO_MENSAJE_SIN_HALLAZGOS
        ]
        if tipo == TEXTO and contenido.modelo == "ok":
            motivos.append(MOTIVO_MODELO_TAMPOCO)
        acciones = [ACCION_SIN_HALLAZGOS]
    elif estado is Estado.INSUFICIENTE and not contenido.enlaces and contenido.modelo != "ok":
        titular = TITULAR_SIN_MODELO
        motivos = [MOTIVO_SIN_MODELO.get(contenido.modelo, MOTIVO_SIN_MODELO_FALLA)]
        acciones = [ACCION_REINTENTAR, ACCION_PEGA_EL_TEXTO]
    elif estado is Estado.INSUFICIENTE and not contenido.enlaces:
        titular = TITULAR_ILEGIBLE
        motivos = [_motivo_ilegible(contenido)]
        acciones = [ACCION_ILEGIBLE, ACCION_PEGA_EL_TEXTO]
    else:
        # El contenido no tiene nivel porque su enlace no se pudo abrir ni revisar.
        clave = estado if estado in TITULAR_ENLACE_SIN_NIVEL else Estado.INACCESIBLE
        el_enlace = EL_ENLACE.get(tipo, "el enlace")
        mayuscula = el_enlace[0].upper() + el_enlace[1:]
        titular = TITULAR_ENLACE_SIN_NIVEL[clave].format(El_enlace=mayuscula, el_enlace=el_enlace)
        motivo = MOTIVO_ESTADO_ENLACE[clave]
        recurso = _recurso_de_terceros(contenido) if clave is Estado.INSUFICIENTE else None
        if recurso is not None:
            etiqueta = ETIQUETA_TERCEROS
            titular = TITULAR_ENLACE_DE_TERCEROS.format(
                El_enlace=mayuscula, recurso=NOMBRE_RECURSO[recurso.tipo][0],
                plataforma=recurso.plataforma,
            )
            motivo = REPUTACION_NO_GARANTIZA.format(plataforma=recurso.plataforma)
        motivos = [
            motivo,
            MOTIVO_SIN_OTRAS_SENALES.format(contenido=EL_CONTENIDO.get(tipo, "el mensaje")),
        ]
        acciones = [ACCION_ENLACE_SIN_NIVEL]
        if clave is Estado.INACCESIBLE:
            acciones.append(ACCION_REINTENTAR)
        oficial = _oficial_sin_revisar(contenido) if clave is Estado.INACCESIBLE else None
        if oficial is not None:
            # La web oficial de una marca que no deja entrar a nuestro servidor: se dice cuál
            # es, sin dar nivel, y reintentar no sirve.
            etiqueta = ETIQUETA_OFICIAL_SIN_REVISAR
            no_entro = (
                OFICIAL_NO_DEJA_ENTRAR.format(marca=oficial.oficial)
                if oficial.acceso == acc.ACCESO_RESTRINGIDO
                else motivo
            )
            motivos = [
                WEB_OFICIAL.format(dominio=oficial.dominio, marca=oficial.oficial),
                no_entro,
                motivos[1],
            ]
            acciones = [
                ACCION_OFICIAL_SIN_REVISAR.format(dominio=oficial.dominio, marca=oficial.oficial)
            ]
    return ExplicacionContenido(
        titular=titular,
        motivos=tuple(motivos),
        acciones=tuple(acciones),
        aclaracion=aclaracion,
        detalle=_detalle(contenido),
        etiqueta=etiqueta,
    )


def _recurso_de_terceros(contenido: Contenido) -> RecursoAjeno | None:
    """El recurso de terceros de un enlace sin nivel, si se sabe en qué plataforma está."""
    return next(
        (
            enlace.recurso for enlace in contenido.enlaces
            if enlace.nivel is None and enlace.recurso is not None
            and enlace.recurso.tipo in NOMBRE_RECURSO
        ),
        None,
    )


def _captura_con_texto(contenido: Contenido) -> bool:
    """Una captura de un chat o de una página, no una foto ni un adorno."""
    if contenido.tipo_imagen in TIPOS_SIN_RELACION:
        return False
    return contenido.hay_texto or contenido.tipo_imagen in TIPO_DE_IMAGEN


def _motivo_ilegible(contenido: Contenido) -> str:
    if contenido.tipo_imagen == "ilegible":
        return MOTIVO_ILEGIBLE
    if contenido.tipo_imagen == "codigo_qr" or "enlace_o_qr_visible" in contenido.indicadores:
        return MOTIVO_QR_ILEGIBLE
    return MOTIVO_TEXTO_ILEGIBLE


def _riesgosos(contenido: Contenido) -> list[EnlaceVisto]:
    """Enlaces desde Ten cuidado, del más grave al más leve."""
    return sorted(
        (
            enlace for enlace in contenido.enlaces
            if enlace.nivel is not None and enlace.nivel >= Nivel.TEN_CUIDADO
        ),
        key=lambda enlace: -enlace.nivel,
    )


def _sospechas(contenido: Contenido) -> tuple[str, ...]:
    """Lo que marcó el modelo y cuenta como sospecha. Un enlace visible no lo es."""
    return tuple(
        codigo for codigo in contenido.indicadores
        if codigo in INDICADOR and codigo != "enlace_o_qr_visible"
    )


def _hallazgos(contenido: Contenido, propio: Veredicto | None) -> bool:
    reglas = bool(propio and set(propio.reglas) - {"cobertura_baja"})
    return bool(contenido.categorias or contenido.marca or _riesgosos(contenido) or reglas)


def _titular(nivel: Nivel, contenido: Contenido, propio: Veredicto | None) -> str:
    nombre = EL_CONTENIDO.get(contenido.tipo, "el mensaje")
    categorias = set(contenido.categorias)
    con_prisa = bool(categorias & {"urgencia", "amenaza"})
    sospechas = set(_sospechas(contenido))
    riesgosos = _riesgosos(contenido)
    if "pago" in contenido.qr and not contenido.enlaces:
        return TITULAR_PAGO
    if contenido.qr == ("texto",) and not contenido.hay_texto:
        return TITULAR_QR_TEXTO
    if contenido.tipo == QR and riesgosos and riesgosos[0].nivel >= Nivel.PELIGROSO:
        if riesgosos[0].marca:
            return TITULAR_QR_IMITA.format(marca=riesgosos[0].marca)
        return TITULAR_QR_RIESGO
    if (
        contenido.tipo == CAPTURA
        and "aspecto_de_web_oficial" in sospechas
        and ("pide_claves_o_codigos" in sospechas or "credenciales" in categorias)
        and ("logo_o_marca" in sospechas or contenido.marcas)
    ):
        # Lo visual es una sospecha del modelo: por eso «parece».
        return TITULAR_FORMULARIO
    el_mensaje = EL_MENSAJE.get(contenido.tipo, "El mensaje")
    if con_prisa and "credenciales" in categorias:
        return TITULAR_DATOS_CON_PRISA.format(El_mensaje=el_mensaje)
    if con_prisa and "pago" in categorias:
        return TITULAR_PAGO_CON_PRISA.format(El_mensaje=el_mensaje)
    if not contenido.hay_texto and not contenido.enlaces and contenido.tipo == CAPTURA:
        return TITULAR_VISUAL if sospechas else TITULAR_SIN_LECTURA
    if nivel == Nivel.TEN_CUIDADO and not _hallazgos(contenido, propio):
        return TITULAR_SOSPECHA.format(contenido=nombre) if sospechas else TITULAR_SIN_HALLAZGOS
    return TITULAR[nivel].format(contenido=nombre)


def _motivos(nivel: Nivel, contenido: Contenido, propio: Veredicto | None) -> list[str]:
    motivos: list[str] = []
    reglas = propio.reglas if propio else ()
    for regla in (
        "suplantacion_con_pedido", "premio_con_pedido", "credenciales_con_urgencia",
        "instrucciones_ocultas",
    ):
        if regla in reglas:
            motivos.append(MOTIVOS_REGLA[regla])
    for enlace in _riesgosos(contenido)[:2]:
        motivos.append(MOTIVO_ENLACE.format(dominio=enlace.dominio, nivel=enlace.nivel.texto))
    ya_contadas = {"credenciales", "pago", "urgencia", "amenaza"} if (
        "credenciales_con_urgencia" in reglas
    ) else set()
    if "suplantacion_con_pedido" in reglas:
        # El motivo de la regla ya dice que pide claves o un pago.
        ya_contadas |= {"credenciales", "pago"}
    if "premio_con_pedido" in reglas:
        ya_contadas |= {"premio", "credenciales", "pago"}
    for categoria in contenido.categorias:
        if categoria not in ya_contadas:
            motivos.append(MOTIVO_CATEGORIA[categoria])
    if contenido.marca == 60 and contenido.marcas and "suplantacion_con_pedido" not in reglas:
        motivos.append(MOTIVO_MARCA.format(marcas=_enumerar(contenido.marcas)))
    if contenido.constancia_de_pago:
        motivos.append(MOTIVO_COMPROBANTE)
    if "pago" in contenido.qr:
        motivos.append(MOTIVO_PAGO)
    if contenido.qr_abre_app:
        motivos.append(MOTIVO_QR_ABRE_APP)
    elif contenido.qr == ("texto",) and not contenido.enlaces:
        motivos.append(MOTIVO_QR_TEXTO_REVISADO if contenido.hay_texto else MOTIVO_QR_TEXTO)
    if contenido.enlaces_sin_analizar:
        motivos.append(MOTIVO_SIN_ANALIZAR)
    for enlace in contenido.enlaces:
        if enlace.nivel is None and Estado(enlace.estado) in MOTIVO_ENLACE_SIN_NIVEL:
            motivos.append(
                MOTIVO_ENLACE_SIN_NIVEL[Estado(enlace.estado)].format(dominio=enlace.dominio)
            )
    sospechas = _sospechas(contenido)
    if sospechas:
        motivos.append(MOTIVO_SOSPECHAS.format(
            sospechas=_enumerar(tuple(INDICADOR[codigo].lower() for codigo in sospechas[:3]))
        ))
    elif (
        contenido.modelo == "ok"
        and contenido.riesgo_modelo in ("alto", "medio")
        and motivos
        # Frente a un QR la opinión del modelo no cuenta: no lee el código.
        and contenido.tipo != QR
    ):
        motivos.append(MOTIVO_MODELO_SOSPECHA[contenido.tipo == TEXTO])
    if contenido.tipo == CAPTURA and not contenido.hay_texto:
        motivos.append(MOTIVO_SIN_TEXTO if contenido.modelo == "ok" else MOTIVO_MODELO_NO_LEYO)
    if contenido.hay_texto and not contenido.categorias and not reglas_graves(reglas):
        motivos.append(MOTIVO_SIN_FRASES)
    limpios = [enlace for enlace in contenido.enlaces if enlace.nivel == Nivel.SEGURO]
    oficial = contenido.marca == 0 and bool(contenido.marcas)
    if nivel >= Nivel.TEN_CUIDADO and oficial:
        motivos.append(MOTIVO_OFICIAL_EN_ESTAFA.format(marcas=_enumerar(contenido.marcas)))
    elif nivel >= Nivel.TEN_CUIDADO and limpios:
        motivos.append(MOTIVO_LIMPIO_EN_ESTAFA.format(dominio=limpios[0].dominio))
    else:
        if len(limpios) == 1:
            motivos.append(MOTIVO_ENLACE_LIMPIO.format(dominio=limpios[0].dominio))
        elif limpios:
            motivos.append(MOTIVO_ENLACES_LIMPIOS.format(cantidad=len(limpios)))
        if oficial:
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
        if contenido.tipo_imagen in TIPO_DE_IMAGEN:
            filas.append((
                "Qué muestra la imagen",
                TIPO_DE_IMAGEN[contenido.tipo_imagen],
                "Lo dice la revisión automática. Nunca descarta un QR, un enlace ni lo que "
                "encontraron nuestras reglas.",
            ))
        if contenido.modelo == "ok":
            filas.append((
                "Opinión de la revisión automática",
                RIESGO_DEL_MODELO.get(contenido.riesgo_modelo, "No puede juzgarlo"),
                "Es una sospecha. Suma 10 puntos como máximo y nunca baja el nivel.",
            ))
    elif contenido.modelo:
        filas.append((
            "Revisión automática del mensaje",
            ESTADO_DEL_MODELO_TEXTO.get(contenido.modelo, "No se usó"),
            "Solo si nuestras reglas no encontraron nada. Cada sospecha debe citar el mensaje.",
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
