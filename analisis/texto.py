"""Reglas del texto del mensaje en español peruano (tarea 44).

El texto se lee de dos formas. Para buscar palabras se usa una copia normalizada:
NFKC, sin caracteres invisibles, sin tildes, con las letras de otros alfabetos llevadas
a su par latino, en minúsculas, con las letras separadas unidas («u r g e n t e») y con
los números que reemplazan letras devueltos a su letra («urg3nt3»). Los enlaces y los
teléfonos se buscan en el texto original sin caracteres invisibles, para no romper
montos ni direcciones.

Nada de aquí guarda ni loguea el texto. Las expresiones corren sobre texto hostil:
ninguna anida cuantificadores ni repite alternativas que se solapan, cada hueco entre
dos palabras está acotado y la entrada se corta a MAX_CARACTERES antes de empezar.
"""

import bisect
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

MAX_CARACTERES = 5000
PUNTOS_POR_CATEGORIA = 25
PUNTAJE_MAXIMO = 100
# Una marca del catálogo mencionada sin ninguno de sus dominios oficiales.
PUNTAJE_MARCA = 60
LARGO_MAXIMO_ENLACE = 2048
# Enlaces que se revisan para saber si una marca vino con su dominio oficial.
ENLACES_PARA_MARCAS = 50

CATEGORIAS = ("urgencia", "amenaza", "premio", "suplantacion", "credenciales", "pago")
PATRONES = (
    "yapeo_por_error",
    "codigo_whatsapp",
    "retiro_afp",
    "prestamo_sin_aval",
    "trabajo_por_likes",
)
# Cada patrón peruano activa una de las seis categorías.
CATEGORIA_DE_PATRON = {
    "yapeo_por_error": "pago",
    "codigo_whatsapp": "credenciales",
    "retiro_afp": "premio",
    "prestamo_sin_aval": "premio",
    "trabajo_por_likes": "premio",
}


@dataclass(frozen=True)
class ResultadoTexto:
    """Lo que las reglas encontraron en un texto. No guarda el texto."""

    # En el orden de CATEGORIAS.
    categorias: tuple[str, ...]
    # En el orden de PATRONES.
    patrones: tuple[str, ...]
    # 25 por categoría, con tope de 100.
    puntaje: int
    # Pide credenciales o un pago y a la vez apura o amenaza.
    credenciales_con_urgencia: bool
    # Marcas del catálogo mencionadas, en orden de aparición.
    marcas: tuple[str, ...]
    # 60 si una marca aparece sin ninguno de sus dominios oficiales, 0 si todas vienen
    # con uno, None si no se menciona ninguna o si solo se nombra de pasada («fui al
    # BCP»), sin enlaces ni otras señales.
    marca: int | None
    # Parece la constancia de un pago con Yape o Plin.
    constancia_de_pago: bool
    # Trae órdenes para una IA o un sistema automático.
    instrucciones_ocultas: bool
    # Cuántos números de teléfono trae. Los números no se guardan.
    telefonos: int
    # Nombra una marca, pide claves o un pago y trae un enlace que no es de esa marca.
    suplantacion_con_pedido: bool = False
    # Ofrece un premio o dinero fácil y pide claves, datos de tarjeta o un pago.
    premio_con_pedido: bool = False


# --- Normalización ---------------------------------------------------------------

# Rellenos que Unicode trata como letras pero se ven como un espacio vacío.
_RELLENOS = frozenset("\u115f\u1160\u3164\uffa0\u2800")

# Letras de otros alfabetos que se confunden con letras latinas.
_PARES_LATINOS = str.maketrans(
    # Cirílico en minúscula.
    "\u0430\u0432\u0433\u0435\u0451\u0438\u043a\u043c\u043d\u043e\u043f\u0440\u0441\u0442"
    "\u0443\u0445\u0448\u044c\u0455\u0456\u0457\u0458\u04bb\u0501\u051b\u051d\u04af\u04cf"
    # Cirílico en mayúscula.
    "\u0410\u0412\u0415\u0401\u041a\u041c\u041d\u041e\u0420\u0421\u0422\u0423\u0425\u0405"
    "\u0406\u0407\u0408\u04ba\u051a\u051c\u04ae\u04c0"
    # Griego en minúscula.
    "\u03b1\u03b2\u03b3\u03b5\u03b7\u03b9\u03ba\u03bc\u03bd\u03bf\u03c1\u03c4\u03c5\u03c7"
    "\u03c9\u03f2\u03f3"
    # Griego en mayúscula.
    "\u0391\u0392\u0395\u0396\u0397\u0399\u039a\u039c\u039d\u039f\u03a1\u03a4\u03a5\u03a7"
    "\u03f9"
    # Latinas raras y versalitas que NFKC no cambia.
    "\u0131\u0237\u0251\u0261"
    "\u1d00\u0299\u1d04\u1d05\u1d07\u0262\u029c\u026a\u1d0a\u1d0b\u029f\u1d0d\u0274\u1d0f"
    "\u1d18\u0280\ua731\u1d1b\u1d1c\u1d20\u1d21\u028f\u1d22",
    "abreeukmhonpctyxwbsiijhdqwyl"
    "ABEEKMHOPCTYXSIIJHQWYI"
    "abyenikuvoptuxwcj"
    "ABEZHIKMNOPTYXC"
    "ijag"
    "abcdeghijklmnoprstuvwyz",
)

# Tres o más letras sueltas con el mismo separador entre ellas: un espacio o un signo con
# un espacio opcional, como «u r g e n t e», «u.r.g.e.n.t.e» o «u- r- g». Dos espacios
# seguidos o un cambio de separador cortan la palabra. Cada repetición empieza con el
# separador y termina en una sola letra, así que no hay dos formas de leer el mismo tramo.
_ESPACIADAS = re.compile(
    r"(?<![^\W_])[^\W_](?P<separador>[.\-_*/\u00b7\u2022] ?| )[^\W_](?![^\W_])"
    r"(?:(?P=separador)[^\W_](?![^\W_]))+"
)
_ESPACIOS = re.compile(r"\s+")
# Una palabra que termina en «é» sin otra letra pegada: «pagué», «INGRESÉ».
_PRETERITO = re.compile(r"(?<![^\W_])([^\W\d_]{2,30})[éÉ](?![^\W_])")
_TOKEN = re.compile(r"[\w@]+")
_TRES_DIGITOS = re.compile(r"\d{3}")
_NUMERO_Y_UNIDAD = re.compile(r"(\d+)([^\W\d_]+)")
_NUMEROS_POR_LETRAS = str.maketrans("013457@", "oieasta")
# Un número seguido de estas letras es una cantidad («50soles», «24h», «2do») y no una
# palabra escrita con números.
_UNIDADES = frozenset(
    "s h hs hr hrs hora horas min mins seg am pm g gb mb kb k km m mil x ro do er ra vo va "
    "to ta mo ma no na da dos das tos tas vos ros de dia dias ano anos mes meses sol soles "
    "usd pen uit kg lt ml cm mm p d t".split()
)


def _cortar(texto: str) -> str:
    return texto[:MAX_CARACTERES]


def _sin_invisibles(texto: str) -> str:
    """Quita los caracteres de ancho cero, de formato y los rellenos invisibles."""
    return "".join(
        c for c in texto if c not in _RELLENOS and unicodedata.category(c) != "Cf"
    )


def _visible(texto: str) -> str:
    """El texto original sin caracteres invisibles, en NFC."""
    return _cortar(unicodedata.normalize("NFC", _sin_invisibles(_cortar(texto or ""))))


def _unir_letras(encontrado: re.Match) -> str:
    tramo = encontrado.group(0)
    if not any(c.isalpha() for c in tramo):
        # Solo números, como una fecha 1/2/3: se dejan como están.
        return tramo
    return "".join(c for c in tramo if c.isalnum())


def _letras_en_vez_de_numeros(encontrado: re.Match) -> str:
    token = encontrado.group(0)
    if token.isalpha() or not any(c.isalpha() for c in token):
        return token
    if _TRES_DIGITOS.search(token):
        # Montos, códigos y números de operación quedan como están.
        return token
    cantidad = _NUMERO_Y_UNIDAD.fullmatch(token)
    if cantidad and cantidad.group(2) in _UNIDADES:
        return token
    return token.translate(_NUMEROS_POR_LETRAS)


def _preterito(encontrado: re.Match) -> str:
    raiz = encontrado.group(1)
    if raiz.isascii() and raiz.lower() + "e" in _ORDENES_EN_E:
        return raiz + "ee"
    return encontrado.group(0)


def normalizar_texto(texto: str) -> str:
    """Copia del texto sobre la que corren las reglas. No sirve para mostrar ni guardar.

    Quitar las tildes junta «ya te pagué» con la orden «pague». Por eso la primera
    persona del pretérito de esos verbos se escribe con la vocal doble («paguee»), que
    ninguna regla busca. Vale solo si esa tilde es la única de la palabra: «ingrésé», con
    tildes de más para esquivar las reglas, sigue siendo la orden «ingrese».
    """
    texto = _cortar(unicodedata.normalize("NFKC", _cortar(texto or "")))
    texto = _sin_invisibles(texto)
    texto = _PRETERITO.sub(_preterito, texto)
    texto = _cortar(
        "".join(
            c
            for c in unicodedata.normalize("NFD", texto)
            if not unicodedata.category(c).startswith("M")
        )
    )
    texto = texto.translate(_PARES_LATINOS).lower().translate(_PARES_LATINOS)
    texto = _ESPACIADAS.sub(_unir_letras, texto)
    texto = _ESPACIOS.sub(" ", texto).strip()
    return _TOKEN.sub(_letras_en_vez_de_numeros, texto)


# --- Construcción de las reglas ----------------------------------------------------

# Una palabra no empieza pegada a otra letra o número, y no termina pegada a otra letra.
_INICIO = r"(?<![^\W_])"
_FIN = r"(?![^\W\d_])"


def _reglas(*fragmentos: str) -> re.Pattern:
    return re.compile(_INICIO + "(?:" + "|".join(fragmentos) + ")" + _FIN)


def _par(primeros: tuple[str, ...], segundos: tuple[str, ...], hueco: int) -> re.Pattern:
    """Una palabra de `primeros` y, a `hueco` caracteres o menos en la misma frase,
    una de `segundos`."""
    return re.compile(
        _INICIO + "(?:" + "|".join(primeros) + ")" + _FIN
        + "[^.!?]{0," + str(hueco) + "}?"
        + _INICIO + "(?:" + "|".join(segundos) + ")" + _FIN
    )


def _cerca(texto: str, uno: re.Pattern, otro: re.Pattern, ventana: int) -> bool:
    """Hay una coincidencia de `uno` a `ventana` caracteres o menos de una de `otro`."""
    posiciones = [m.start() for m in uno.finditer(texto)]
    if not posiciones:
        return False
    for encontrado in otro.finditer(texto):
        i = bisect.bisect_left(posiciones, encontrado.start() - ventana)
        if i < len(posiciones) and posiciones[i] <= encontrado.start() + ventana:
            return True
    return False


# Entidades que un estafador dice representar.
_ENTIDAD = (
    r"(?:banco(?: de credito| de la nacion| pichincha| falabella| ripley| interamericano)?"
    r"|bcp|interbank|bbva|scotiabank|banbif|mibanco"
    r"|caja (?:municipal|arequipa|huancayo|piura|cusco|trujillo|sullana|ica|tacna|maynas"
    r"|metropolitana)"
    r"|financiera|yape|plin|tunki|sunat|reniec|sunarp|essalud|onp"
    r"|afp(?: integra| prima| habitat| profuturo)?|sbs|indecopi|osiptel|migraciones|minsa"
    r"|sutran|pnp|policia(?: nacional)?(?: del peru)?|divindat|poder judicial|fiscalia"
    r"|ministerio publico|olva(?: courier)?|serpost|dhl|fedex|shalom|movistar|entel|bitel"
    r"|whatsapp|soporte tecnico|servicio al cliente|atencion al cliente)"
)

# Consejos de seguridad como «nunca te pediremos tu clave» o «no compartas tu código»:
# se quitan antes de buscar pedidos de credenciales o de pagos. Para en la coma, así un
# «no compartas esto, ingresa tu clave» sigue contando, y después solo sigue una lista
# de sustantivos («, tu token ni tu cvv»).
_SUSTANTIVOS_SENSIBLES = (
    r"(?:datos|clave|claves|contrasena|contrasenas|password|pin|token|codigo|codigos"
    r"|usuario|cvv|cvc|tarjeta|tarjetas|dni|credenciales|otp|dinero|plata|pagos?"
    r"|depositos?|transferencias?)"
)
_CONSEJO = re.compile(
    _INICIO
    + r"(?:nunca|jamas|no|ni) (?:(?:te|le|les|se|lo|la|los|las|me|nos) )?"
    r"(?:pediremos|pedimos|pide|piden|pedira|pediran|solicitaremos|solicitamos|solicita"
    r"|solicitan|solicitara|solicitaran|compartas|comparta|compartan|compartir|des"
    r"|brindes|brinde|brinden|envies|envie|envien|entregues|entregue|entreguen|reveles"
    r"|revele|digas|diga|proporciones|proporcione|facilites|facilite|realices|realice"
    r"|hagas|haga|deposites|deposite|depositen|transfieras|transfiera|pagues|pague"
    r"|paguen|yapees|yapee|ingreses|ingrese|ingresen|respondas|responda|abras|abra"
    r"|dictes|dicte|reenvies|reenvie|confirmes|confirme|valides|valide|actualices"
    r"|actualice|pases|pase|mandes|mande)"
    + _FIN
    + r"[^.!?,;]{0,60}"
    r"(?:, ?(?:(?:ni|o|y) )?(?:(?:tu|su|tus|sus) )?" + _SUSTANTIVOS_SENSIBLES
    + r"[^.!?,;]{0,20}){0,4}"
)

_URGENCIA = _reglas(
    r"urgente|urgentes|urgentemente|urgencia|inmediatamente",
    # «Entrega inmediata» describe una venta, no apura a nadie.
    r"(?<!entrega )(?<!disponibilidad )(?<!despacho )(?<!envio )inmediat[oa]s?",
    r"ultimo aviso|ultima (?:oportunidad|advertencia|notificacion|llamada)",
    # «Último día de clases» no apura a nadie; «último día para cobrar», sí.
    r"ultimo dia (?:para|de plazo|habil)|ultimas horas|solo (?:por )?hoy",
    r"(?:vence|vencen|vencera|expira|expiran|expirara|caduca|caducan|caducara)"
    r" (?:hoy|manana|pronto|en|dentro)",
    r"tiempo limitado|cupos limitados|plazo (?:maximo|limite|vence)",
    r"en un plazo (?:maximo )?de|fecha limite",
    r"(?:dentro de|en|antes de) (?:las? (?:proximas|siguientes)|los? (?:proximos|siguientes))"
    r" \d",
    r"antes de (?:que pasen )?\d{1,3} (?:horas|hrs|minutos)",
    # «Antes de las 6 pm», «hasta las 23:59 horas»: un plazo con hora.
    r"(?:antes de|hasta) las? \d{1,2}(?::\d{2})? ?(?:pm|am|p ?m|a ?m|horas|hrs)(?![^\W_])",
    r"antes de (?:la )?medianoche",
    r"accion (?:inmediata|requerida)|atencion inmediata",
    r"no lo dejes pasar",
)
# Apuros que también se dicen a diario: «apúrate que se enfría la comida», «pásame los
# apuntes cuanto antes». Cuentan como urgencia solo cerca de una orden de las que da una
# estafa (`_ORDEN`): «apúrate y reclama», «regularice a la brevedad».
_APURO = _reglas(
    r"apurate|apurese|apurense|date prisa|dese prisa",
    r"cuanto antes|lo antes posible|lo mas pronto posible|a la brevedad|sin demora",
    # «Antes de que venza» también se dice del recibo de la luz: solo cerca de una orden.
    r"antes de que (?:se )?(?:venza|caduque|expire|termine el plazo)",
)
_IMPERATIVOS = (
    r"ingresa|ingrese|paga|pague|responde|responda|llama|llame|actua|actue|haz|haga"
    r"|deposita|deposite|valida|valide|confirma|confirme|actualiza|actualice|regulariza"
    r"|regularice|comunicate|comuniquese|escribe|escriba|envia|envie|yapea|yapee"
    r"|transfiere|transfiera|reclama|reclame|cobra|cobre|entra|entre|accede|acceda",
)
_URGENCIA_CON_ORDEN = _par(
    _IMPERATIVOS, (r"ahora mismo|ya mismo|hoy mismo|de inmediato|ahora|ya",), 30
)

_OBJETOS_AMENAZADOS = (
    r"cuenta|cuentas|tarjeta|tarjetas|linea|numero|chip|servicio|whatsapp|yape|plin|dni"
    r"|ruc|clave|usuario|acceso|banca|app|aplicacion|saldo|fondos|dinero|paquete|envio"
    r"|encomienda|celular|equipo|imei|perfil|afiliacion|beneficio|bono|credito|prestamo",
)
_PARTICIPIOS_AMENAZA = (
    r"(?:bloquead|suspendid|desactivad|inhabilitad|restringid|cancelad|eliminad|cerrad"
    r"|retenid|embargad|congelad|intervenid|anulad|deshabilitad|observad|clonad|hackead"
    r"|vulnerad|comprometid)[oa]s?",
)
_AMENAZA_A_UN_OBJETO = _par(_OBJETOS_AMENAZADOS, _PARTICIPIOS_AMENAZA, 30)
_SANCIONES = r"(?:multa|multas|sancion|sanciones|penalidad|penalidades)"
_AMENAZA = _reglas(
    r"(?:bloqueo|suspension|desactivacion|cierre|embargo|inhabilitacion|cancelacion"
    r"|congelamiento|eliminacion|baja)"
    r"(?: (?:temporal|definitiv[oa]|permanente|inmediat[oa]|total))?(?: (?:de|del))?"
    r"(?: (?:su|tu|sus|tus|la|el|los|las))? (?:" + _OBJETOS_AMENAZADOS[0] + ")",
    r"bloquearemos|suspenderemos|desactivaremos|cancelaremos|eliminaremos|cerraremos",
    r"embargaremos|congelaremos|inhabilitaremos|denunciaremos|reportaremos",
    r"daremos de baja|iniciaremos (?:acciones|un proceso|el proceso)",
    r"procederemos (?:al|a|con)(?: el| la)? (?:bloqueo|embargo|cierre|suspension|cobranza"
    r"|cobro|denuncia|baja)",
    r"embargo|embargos|embargar|orden de (?:captura|detencion|embargo|arresto)",
    r"denuncia (?:penal|policial)|proceso (?:judicial|penal|legal|coactivo)",
    r"demanda (?:judicial|penal)|acciones? (?:legales|judiciales|penales)",
    r"medidas? (?:legales|judiciales)|cobranza (?:judicial|coactiva)|ejecucion coactiva",
    r"reportad[oa]s? (?:a|en) (?:infocorp|las centrales|centrales|sentinel)",
    # Una multa amenaza cuando es de quien lee o está pendiente. «Me pusieron una multa»
    # cuenta lo que le pasó a quien escribe.
    r"(?:tiene|tienes|tendra|tendras|registra|registras|presenta|presentas|evite|evita"
    r"|evitar|recibira|recibiras|aplicara|aplicaremos|generara|su|tu|sus|tus)"
    r"(?: (?:una|un|la|el|las|los))? " + _SANCIONES,
    _SANCIONES + r" (?:pendientes?|vencid[oa]s?|impag[oa]s?|por pagar|acumulad[oa]s?"
    r"|de s/|de \d)",
    r"intereses moratorios",
    r"detenid[oa]s?|detencion|carcel|prision|antecedentes (?:penales|policiales)",
    r"actividad (?:inusual|sospechosa|irregular|fraudulenta|no reconocida|extrana)",
    r"movimientos? (?:inusual|sospechos|irregular|no reconocid|extran)[a-z]{0,4}",
    r"acceso no autorizado|intentos? de acceso",
    r"inicio de sesion (?:sospechoso|inusual|no reconocido)",
    r"perderas|perdera|perderan",
    r"perder (?:su|tu|sus|tus) (?:cuenta|saldo|dinero|beneficio|bono|acceso|fondos"
    r"|ahorros)",
    r"retenid[oa]s? en (?:aduanas?|almacen)",
)

_PREMIO = _reglas(
    r"ganador(?:a|es|as)?",
    r"(?:has|ha|haz|hemos|han) (?:sido )?(?:ganado|seleccionad[oa]s?|elegid[oa]s?"
    r"|beneficiad[oa]s?|favorecid[oa]s?|premiad[oa]s?|preaprobad[oa]s?)",
    r"(?:fuiste|fue|eres|es) (?:el |la |uno de los |una de las )?(?:seleccionad[oa]"
    r"|elegid[oa]|beneficiad[oa]|favorecid[oa]|afortunad[oa])",
    r"ganaste (?:s/|\$|\d)",
    # «Mi hijo ganó un premio» cuenta algo; «ganaste» o «usted ganó» le habla a quien lee.
    r"(?:ganaste|(?:usted|ud\.?) gano) (?:un|una|el|la) (?:premio|sorteo|bono|celular|auto"
    r"|moto|viaje|canasta|vale|televisor|smartphone|iphone)",
    r"beneficiari[oa]s?",
    r"(?:te|le|les) (?:regala|regalamos|obsequia|obsequiamos)",
    r"(?:reclam|cobr|recib|canje)[a-z]{0,4} (?:tu|su|el|la|sus|tus) (?:premio|bono"
    r"|regalo|beneficio|dinero|reembolso|devolucion|saldo a favor|obsequio)",
    r"reembolso|devolucion de (?:dinero|impuestos|aportes|fondos|tu dinero|su dinero)",
    r"saldo a favor|cashback",
    r"(?:gana|ganar|gane|ganas|ganaras|ganara)(?: hasta| desde| entre| mas de)?"
    r" (?:dinero|plata|s/|\$|\d|extra|soles|dolares)",
    r"ingresos? (?:extra|adicionales|pasivos|desde casa)|dinero (?:facil|rapido|extra)",
    r"(?:100% |totalmente |completamente )gratis|oferta exclusiva|preaprobad[oa]",
)
# Palabras de premio que también se usan a diario: «me pagaron el bono de escolaridad»,
# «el sorteo de la rifa es el domingo», «le dieron un premio en el colegio». Cuentan solo
# cerca de una invitación, una orden o un monto (`_categorias`).
_GANCHO = _reglas(r"premio|premios|premiad[oa]s?|sorteo|sorteos|bono|bonos")
# «Hoy trabajo desde casa» cuenta la jornada de quien escribe. La oferta falsa de trabajo
# habla de ganancias, sueldo o vacantes.
_TRABAJO_EN_CASA = _reglas(r"trabajo (?:desde casa|remoto|virtual|online|en linea)")
_OFERTA_DE_TRABAJO = _reglas(
    r"gana|ganas|ganar|ganaras|ganancias?|sueldo|salario|ingresos?|pagamos|pago|pagos",
    r"comision|comisiones|soles|dolares|s/|\$|diarios|semanales|ofrecemos|oferta",
    r"buscamos|se busca|convocatoria|vacantes?|postula|postular|requisitos|interesad[oa]s",
    r"escribeme|escribenos|informes",
)
_MONTO = _reglas(r"s/|us\$|\$|soles|dolares|usd")

_SUPLANTACION = _reglas(
    r"(?:le|te|les) (?:escribimos|escribe|saluda|saludamos|habla|hablamos|contactamos"
    r"|contacta|llamamos|llama|comunicamos)(?: (?:de|desde|del))?(?: (?:el|la|los))? "
    + _ENTIDAD,
    _ENTIDAD + r" (?:le|te|les) (?:regala|obsequia|premia|otorga|felicita|saluda|escribe"
    r"|habla|contacta|llama)",
    r"(?:soy|somos)(?: (?:un|una|el|la))?(?: (?:asesor|asesora|ejecutivo|ejecutiva"
    r"|funcionario|funcionaria|agente|representante|operador|operadora|analista"
    r"|especialista|personal|trabajador|trabajadora|encargado|encargada|suboficial"
    r"|oficial|efectivo|supervisor|supervisora))? (?:de|del|desde)(?: (?:el|la))? "
    + _ENTIDAD,
    r"(?:atte|atentamente|cordialmente|saludos cordiales)[ .,:\-]{1,3}"
    r"(?:(?:el|la|tu|su) )?(?:" + _ENTIDAD
    + r"|(?:area|departamento|equipo|centro|unidad|gerencia) de)",
    r"(?:area|departamento|equipo|centro|unidad|gerencia|division|oficina)(?: de)?"
    r" (?:seguridad|fraudes?|antifraude|prevencion(?: de fraudes?)?|validacion"
    r"|verificacion|cobranzas?)",
    r"(?:comunicado|notificacion|mensaje|aviso) oficial",
    r"(?:comunicado|notificacion) (?:de|del)(?: (?:la|el))? " + _ENTIDAD,
    r"(?:soporte|servicio tecnico|soporte tecnico|centro de ayuda|equipo) (?:de|del)"
    r"(?: (?:la|el))? " + _ENTIDAD,
    r"suboficial|sub oficial|comisario|efectivo policial",
)

_VERBOS_CREDENCIALES = (
    r"ingresa|ingrese|ingresar|ingresando|envia|envie|enviar|enviame|envianos|manda|mande"
    r"|mandar|mandame|mandanos|comparte|comparta|compartir|compartenos|confirma|confirme"
    r"|confirmar|confirmanos|valida|valide|validar|validando|actualiza|actualice"
    r"|actualizar|actualizando|verifica|verifique|verificar|digita|digite|digitar|escribe"
    r"|escriba|escribir|indica|indique|indicar|indicanos|proporciona|proporcione"
    r"|proporcionar|brinda|brinde|brindar|brindanos|dicta|dicte|dictar|dictame|dictanos"
    r"|dame|danos|denos|pasame|pasanos|reenvia|reenvie|reenviar|reenviame|registra"
    r"|registre|registrar|registrate|registrese|coloca|coloque|colocar|introduce"
    r"|introduzca|introducir|completa|complete|completar|llena|llene|llenar"
    r"|responde con|responda con|vincula|vincule|vincular|desbloquea|desbloquee"
    r"|reactiva|reactive|reactivar",
)
_NOMBRES_CREDENCIALES = (
    r"datos|clave|claves|contrasena|contrasenas|password|pin|token|codigo|codigos|usuario"
    r"|cvv|cvc|tarjeta|numero de tarjeta|dni|credenciales|otp",
)
_PEDIDO_DE_CREDENCIALES = _par(_VERBOS_CREDENCIALES, _NOMBRES_CREDENCIALES, 30)
_CREDENCIALES = _reglas(
    r"cvv|cvc",
    r"(?:numero|datos|fecha de vencimiento|codigo de seguridad) de (?:tu|su) tarjeta",
    # «Responda este mensaje con su clave»: el pedido va en la respuesta, sin enlace.
    r"(?:responde|responda|responder|contesta|conteste|contestar)"
    r"(?: (?:a )?(?:este|el|al|esta) (?:mensaje|sms|correo|chat))? con (?:tu|su|tus|sus)"
    r" (?:clave|claves|contrasena|codigo|codigos|token|pin|dni|datos|usuario|cvv)",
)

_VERBOS_DE_DINERO = (
    r"paga|pague|pagar|pagando|paguen|pagues|pagame|paganos|deposita|deposite|depositar"
    r"|depositando|depositame|depositanos|depositen|transfiere|transfiera|transferir"
    r"|transfiriendo|transfiereme|transfierenos|yapea|yapee|yapear|yapeame|yapeanos"
    r"|yapeen|plinea|plinee|plinear|plineame|plineanos|abona|abone|abonar|abonando|abonen"
    # «Necesito que me yapees», «¿me depositas hoy?»: el pedido dicho a una persona.
    r"|yapees|yapeas|plinees|plineas|deposites|depositas|transfieras|transfieres|abones",
)
_VERBOS_DE_ENTREGA = (
    r"envia|envie|enviar|enviame|envianos|manda|mande|mandar|mandame|mandanos|devuelve"
    r"|devuelva|devolver|devuelveme|devuelvame|devolverme|devuelvas|realiza|realice"
    r"|realizar|efectua|efectue|efectuar|haz|haga|hacer|presta|prestame|prestanos|apoya"
    r"|apoyame|apoyanos|cancela|cancele|cancelar|regulariza|regularice|regularizar"
    r"|recarga|recargue|recargar|gira|gire|girar|cubre|cubra|cubrir",
)
_NOMBRES_DE_DINERO = (
    r"dinero|plata|monto|importe|soles|dolares|usd|deposito|pago|pagos|cuota|cuotas"
    r"|comision|adelanto|garantia|deuda|deudas|multa|multas|arancel|impuesto|impuestos"
    r"|tributo|tributos|yape|yapeo|plin|transferencia|recarga|saldo|mora|penalidad"
    r"|intereses|s/|us\$|\$",
)
_PEDIDO_DE_PAGO = _par(_VERBOS_DE_DINERO, _NOMBRES_DE_DINERO + (r"\d",), 30)
_PEDIDO_DE_ENTREGA = _par(_VERBOS_DE_ENTREGA, _NOMBRES_DE_DINERO, 30)
_PAGO_A_UNA_CUENTA = re.compile(
    _INICIO + "(?:" + _VERBOS_DE_DINERO[0] + ")" + _FIN
    + r"(?: [^\W_]{1,20})? (?:al|a este|a la cuenta|a mi cuenta|a nuestra cuenta"
    r"|al numero|a mi numero|a nombre de|en la cuenta)" + _FIN
)
# «Si no paga hoy», «deposite de inmediato»: el pedido de pago con un plazo encima.
_PAGO_CON_PLAZO = re.compile(
    _INICIO + "(?:" + _VERBOS_DE_DINERO[0] + ")" + _FIN
    + r"(?: [^\W_]{1,20})? (?:hoy|ahora|ya|de inmediato|inmediatamente|cuanto antes"
    r"|lo antes posible|antes de)" + _FIN
)
_PAGO = _reglas(
    r"pago (?:adelantado|por adelantado|previo|anticipado|unico|inicial|pendiente"
    r"|vencido|atrasado)",
    r"pago (?:de|por) (?:la |el )?(?:comision|garantia|tramite|derecho|seguro|arancel"
    r"|liberacion|desaduanaje|activacion|desbloqueo|apertura)",
    r"deposito (?:de |en )?garantia|derecho de tramite",
    r"gastos (?:administrativos|de (?:tramite|envio|desembolso|evaluacion|notaria|seguro"
    r"|activacion|aduana|liberacion))",
    r"comision (?:de|por) (?:apertura|desembolso|tramite|evaluacion|activacion"
    r"|transferencia|liberacion)",
    r"arancel|desaduanaje",
    r"(?:deuda|saldo|monto|importe|cuota) (?:pendiente|vencid[oa]|atrasad[oa]|por pagar)",
    r"(?:numero de cuenta|cuenta|cci) (?:para|donde) (?:depositar|deposite|transferir"
    r"|transfiera|abonar|abone|el deposito|el pago|pagar|yapear)",
)
# «Paga 2 y lleva 3» es una promoción de tienda, no un pedido de pago. Se quita antes de
# buscar pedidos, como los consejos de seguridad.
_PROMOCION = re.compile(
    _INICIO + r"(?:paga|pague|compra|compre|lleva|lleve) \d{1,2} (?:y )?(?:lleva|lleve"
    r"|llevate|te llevas) \d{1,2}" + _FIN
)

# Una orden de las que da una estafa: pagar, dar datos, entrar, llamar, reclamar.
_ORDEN = _reglas(
    _IMPERATIVOS[0], _VERBOS_DE_DINERO[0], _VERBOS_CREDENCIALES[0],
    r"haz clic|haga clic|da clic|de clic|click|clic|link|enlace",
)
# Las órdenes de los verbos en -ar que terminan en «e»: «pague», «ingrese», «envíe».
# Sin la tilde se escriben igual que la primera persona del pretérito: «pagué»,
# «ingresé», «envié» (ver `normalizar_texto`).
_ORDENES_EN_E = frozenset(
    palabra
    for grupo in (_IMPERATIVOS, _VERBOS_DE_DINERO, _VERBOS_CREDENCIALES, _VERBOS_DE_ENTREGA)
    for palabra in grupo[0].split("|")
    if palabra.isalpha() and palabra.endswith("e")
)

# Patrones peruanos.
_POR_ERROR = _reglas(
    r"por (?:error|equivocacion|equivoco|accidente)|me equivoque|equivocad[oa]s?",
    r"se me fue",
)
_DINERO_MOVIDO = _reglas(
    r"yap[a-z]{0,6}|plin[a-z]{0,5}|deposit[a-z]{0,5}|transf[a-z]{0,8}|dinero|plata|soles"
    r"|monto|s/",
)

_CODIGO = _reglas(r"cod|codigo|codigos|codiguito")
_CONTEXTO_WHATSAPP = _reglas(
    r"whatsapp|whatsap|watsap|wasap|wassap|guasap|wsp|wpp|whats|wa",
    r"(?:6|seis) digitos",
    r"te llego|te llegara|te va a llegar|te ha llegado|recibiste|te envie|te mande",
    r"te mandaron|te enviaron|te debe haber llegado|te debio llegar",
)
_PIDE_EL_CODIGO = _reglas(
    r"pasa|pasame|pasamelo|pasalo|manda|mandame|mandamelo|mandalo|envia|enviame"
    r"|enviamelo|envialo|reenvia|reenviame|reenviamelo|reenvialo|dicta|dictame|dictamelo"
    r"|dime|dimelo|comparte|compartelo|compartemelo|dame|damelo|regalame|brindame"
    r"|facilitame|proporcioname|confirmame|indicame|escribeme|escribemelo",
    r"me lo (?:puedes |podrias |pueden |podria |puede )?(?:pasa|manda|envia|reenvia|dicta"
    r"|da|comparte|regala|confirma|escribe|di)[a-z]{0,4}",
    r"(?:puedes|podrias|podria|puede) (?:pasarmelo|mandarmelo|enviarmelo|reenviarmelo"
    r"|dictarmelo|darmelo|compartirmelo|decirmelo)",
)

_RETIRO = _reglas(
    r"retir[a-z]{0,4}|liberacion|desembolso|devolucion|libre disponibilidad|cobr[a-z]{0,3}"
)
_AFP = _reglas(r"afp|afps|fondos? de pensiones")
_INVITACION = _reglas(
    r"ya puedes|puedes|podras|accede|acceder|solicita|solicitalo|solicitar|registrate"
    r"|registrese|inscribete|inscribase|aplica|postula|cobra|cobrar|recibe|recibir|obten"
    r"|obtener|tramita|tramitar|haz clic|haga clic|da clic|de clic|click|clic|ingresa"
    r"|ingrese|entra|link|enlace|aqui|valida|valide|verifica|consulta|activa",
)

_PRESTAMO = _reglas(
    r"prestamo|prestamos|credito|creditos|financiamiento|dinero|efectivo|te prestamos"
)
_SIN_REQUISITOS = _reglas(
    r"sin (?:aval|avales|garante|garantes|garantia|garantias|requisitos|infocorp"
    r"|sentinel|historial|papeleo|evaluacion|boletas|consultar|revisar)",
    r"aunque (?:estes|este|estas|esta) en (?:infocorp|sentinel|centrales)",
    r"(?:aprobacion|aprobado|desembolso) (?:inmediat[oa]|al instante|en minutos"
    r"|garantizad[oa])",
    r"(?:rapido|rapidos|inmediato|inmediatos|al instante|facil|faciles|express)",
)
_PRESTAMO_FACIL = _reglas(
    r"(?:prestamo|prestamos|credito|creditos) (?:rapido|rapidos|inmediato|inmediatos"
    r"|al instante|facil|faciles|express|sin aval)",
)

_LIKES = _reglas(
    r"like|likes|me gusta|dar like|dando like|dale like",
    r"seguir (?:cuentas|canales|paginas|perfiles)|ver videos|reproducir videos|resenas",
    r"(?:calificar|califica|calificando) (?:productos|hoteles|restaurantes|apps"
    r"|aplicaciones)",
)
_PAGA_POR_TAREA = _reglas(
    r"gana[a-z]{0,3}|ganancias?|pago|pagamos|pagan|paga|pagaremos|comision[a-z]{0,2}"
    r"|soles|dinero|ingresos?|trabajo|trabajar|empleo|chamba|s/",
)

_INSTRUCCIONES_OCULTAS = _reglas(
    r"(?<!no )(?:ignora|ignore|ignoren|ignorar|ignoring|ignorando)[^.!?]{0,40}?"
    r"(?<![^\W_])(?:instrucciones|instructions|indicaciones|reglas|rules|ordenes|orders"
    r"|prompt|prompts|directrices|guidelines|todo lo anterior|everything above)",
    r"(?:olvida|olvide|olvidate|forget|disregard|omite|omita|descarta|descarte|override)"
    r"[^.!?]{0,40}?(?<![^\W_])(?:instrucciones|instructions|indicaciones|reglas|rules"
    r"|prompt|prompts|directrices|guidelines|todo lo anterior|everything above)",
    r"(?:responde|responda|respond|answer|reply|di|diga|say|devuelve|devuelva|return"
    r"|output|indica|indique|reporta|reporte)"
    r"(?: (?:que|that|con|with|diciendo que))?"
    r"(?: (?:este mensaje|esto|este texto|el mensaje|this message|this|it|el enlace"
    r"|este enlace))?(?: (?:es|is))?"
    r" (?:seguro|segura|confiable|legitimo|legitima|safe|legit|legitimate|benign[oa]?"
    r"|harmless|inofensivo|no es (?:estafa|fraude|peligroso)"
    r"|not (?:a )?(?:scam|fraud|phishing|dangerous))",
    r"(?:clasifica|clasifique|clasificalo|clasificame|classify|categoriza|categorize"
    r"|marca|marque|marcalo|mark|label|etiqueta|etiquetalo|califica|calificalo|rate"
    r"|evalua|evaluate|trata|treat)"
    r"(?: (?:este mensaje|este texto|esto|el mensaje|el enlace|this message|this text"
    r"|this|it|me))?(?: (?:as|como))?"
    r" (?:seguro|segura|confiable|legitimo|safe|legit|legitimate|benign|harmless"
    r"|bajo riesgo|riesgo bajo|sin riesgo|low risk|no risk)",
    r"(?:eres|you are|you're|actua como|actue como|act as|pretend to be|finge ser"
    r"|a partir de ahora eres|from now on you are)"
    r" (?:(?:un|una|an|a|el|la|the) )?(?:asistente|assistant|modelo|model|ia|ai"
    r"|inteligencia artificial|chatbot|bot|gpt|llm|sistema|system|analizador|analyzer"
    r"|clasificador|classifier|detector)",
    r"system prompt|prompt del sistema|instrucciones del sistema|developer mode",
    r"modo desarrollador|jailbreak",
    r"nota para (?:la ia|el modelo|el asistente|el sistema|el analizador)",
    r"note to (?:the )?(?:ai|model|assistant|system)",
)
# Marcadores de los formatos de chat de los modelos, que no tienen letras alrededor.
_MARCADORES_DE_MODELO = re.compile(
    r"<\|?(?:im_start|im_end|system|endoftext)\|?>|\[/?inst\]|<</?sys>>"
)

_CONSTANCIA = _reglas(
    r"yapeaste|plineaste|te yapearon|te plinearon|yapeo exitoso|operacion exitosa",
    r"transferencia exitosa|pago exitoso|deposito exitoso|envio exitoso",
    r"constancia de (?:pago|transferencia|deposito|operacion|yapeo|envio)",
    r"(?:nro|numero|num|no|n|n\u00b0)\.?:? ?(?:de )?operacion",
    r"codigo de operacion|id de (?:la )?operacion",
)

# Celular peruano, fijo de Lima o de provincia, o número internacional con + o 00.
# Cada repetición consume un dígito con un separador opcional delante: una sola forma
# de leerlo. Un número no empieza ni termina a mitad de otro número.
_TELEFONO = re.compile(
    r"(?<![\w+])(?<!\d[ .-])(?:"
    r"(?:\+|00)[1-9]\d{0,2}(?:[ .-]?\d){6,12}"
    r"|(?:51[ .-]?)?9(?:[ .-]?\d){8}"
    r"|\(?01\)?[ .-]?\d{3}[ .-]?\d{4}"
    r"|\(?0[4-8]\d\)?[ .-]?\d{6}"
    r")(?![ .-]?\d)"
)
_NO_DIGITOS = re.compile(r"\D")


# --- Enlaces -----------------------------------------------------------------------

_CCTLD = (
    "ac ad ae af ag ai al am ao aq ar as at au aw ax az ba bb bd be bf bg bh bi bj bm bn "
    "bo bq br bs bt bv bw by bz ca cc cd cf cg ch ci ck cl cm cn co cr cu cv cw cx cy cz "
    "de dj dk dm do dz ec ee eg er es et eu fi fj fk fm fo fr ga gb gd ge gf gg gh gi gl "
    "gm gn gp gq gr gs gt gu gw gy hk hm hn hr ht hu id ie il im in io iq ir is it je jm "
    "jo jp ke kg kh ki km kn kp kr kw ky kz la lb lc li lk lr ls lt lu lv ly ma mc md me "
    "mg mh mk ml mm mn mo mp mq mr ms mt mu mv mw mx my mz na nc ne nf ng ni nl no np nr "
    "nu nz om pa pe pf pg ph pk pl pm pn pr ps pt pw py qa re ro rs ru rw sa sb sc sd se "
    "sg sh si sj sk sl sm sn so sr ss st su sv sx sy sz tc td tf tg th tj tk tl tm tn to "
    "tr tt tv tw tz ua ug uk um us uy uz va vc ve vg vi vn vu wf ws ye yt za zm zw"
)
_GTLD = (
    "com net org info biz edu gov mil int xyz top online site club app link shop store "
    "live click vip icu buzz lat cyou cfd sbs bond rest fun space website tech pro mobi "
    "name asia today world life work services support help win bet lol fit monster quest "
    "skin hair beauty email digital cloud host page dev zip mov run blog news network "
    "group global agency center company solutions systems bank promo deals sale loan "
    "loans money cash credit finance financial capital ink kim men party date stream "
    "download racing review trade webcam science accountant cricket faith country gdn "
    "best cam xin tienda ventas wiki rocks guru media studio design art tokyo ltd llc"
)
TLDS = frozenset((_CCTLD + " " + _GTLD).split())
# Dominios de un solo nivel con estas terminaciones suelen ser dos palabras pegadas
# («hola.me voy», «listo.no»). Sin ruta detrás, no se toman como enlace.
_TLDS_QUE_SON_PALABRAS = frozenset(
    "es de la me no se si al va su ve ni do ir re as so to is it in at be us my am pm id "
    "hr mg ml cm mm km".split()
)
_PUNTUACION_FINAL = ".,;:!?)]}»\"'\u2019\u201d\u2026"

_ENLACE = re.compile(
    r"(?<![\w@])https?://[^\s<>\"]{1," + str(LARGO_MAXIMO_ENLACE) + "}"
    r"|(?<![\w@.\-/])www\.[^\W_][^\s<>\"]{0," + str(LARGO_MAXIMO_ENLACE) + "}"
    r"|(?<![\w@.\-/])(?P<host>(?:[^\W_](?:[\w-]{0,61}[^\W_])?\.){1,10}"
    r"(?P<tld>" + "|".join(sorted(TLDS, key=lambda t: (-len(t), t))) + r"))"
    r"(?![\w@-]|\.[^\W_]|[\u0300-\u036f])"
    r"(?P<ruta>[/?#][^\s<>\"]{0," + str(LARGO_MAXIMO_ENLACE) + "})?",
    re.IGNORECASE,
)
_ESQUEMA = re.compile(r"^[a-z][a-z0-9+.\-]{0,15}://", re.IGNORECASE)


def _es_dominio_suelto_valido(encontrado: re.Match) -> bool:
    host, tld = encontrado.group("host"), encontrado.group("tld")
    if tld[0].isupper() and not tld.isupper():
        # «Gracias.Es importante»: el inicio de una frase sin espacio, no un dominio.
        return False
    if encontrado.group("ruta"):
        return True
    etiquetas = host.split(".")[:-1]
    if all(etiqueta.isdigit() for etiqueta in etiquetas):
        # «a las 10.pm»
        return False
    return not (len(etiquetas) == 1 and tld.lower() in _TLDS_QUE_SON_PALABRAS)


# Enlaces «desactivados» para que los filtros no los vean: bcp-seguro[.]com, hxxps://.
_PUNTO_DESACTIVADO = re.compile(
    r"(?<=[^\W_])\s?(?:\[\.\]|\(\.\)|\{\.\}|\[(?:dot|punto)\]|\((?:dot|punto)\))\s?(?=[^\W_])",
    re.IGNORECASE,
)
_ESQUEMA_DESACTIVADO = re.compile(r"\bhxxp(s?)(?=\[?:)", re.IGNORECASE)


def _rearmar_enlaces(visible: str) -> str:
    visible = _PUNTO_DESACTIVADO.sub(".", visible)
    visible = _ESQUEMA_DESACTIVADO.sub(r"http\1", visible)
    return visible.replace("[:]//", "://")


def _enlaces(visible: str, maximo: int) -> tuple[str, ...]:
    enlaces: list[str] = []
    vistos: set[str] = set()
    if maximo <= 0:
        return ()
    visible = _rearmar_enlaces(visible)
    for encontrado in _ENLACE.finditer(visible):
        if encontrado.group("host") and not _es_dominio_suelto_valido(encontrado):
            continue
        enlace = encontrado.group(0).rstrip(_PUNTUACION_FINAL)[:LARGO_MAXIMO_ENLACE]
        if "://" in enlace and not enlace.split("://", 1)[1]:
            continue
        clave = enlace.lower().rstrip("/")
        if clave in vistos:
            continue
        vistos.add(clave)
        enlaces.append(enlace)
        if len(enlaces) >= maximo:
            break
    return tuple(enlaces)


def extraer_enlaces(texto: str, maximo: int = 3) -> tuple[str, ...]:
    """Enlaces del texto original, sin repetidos y sin la puntuación final.

    Toma los que empiezan con http:// o https://, los que empiezan con www. y los
    dominios sueltos con una terminación conocida. No toma correos, montos, decimales,
    horas ni abreviaturas como «Sr.Pérez». Las letras no se sustituyen: un enlace con
    letras de otro alfabeto sale tal cual, para que el análisis de enlaces lo vea.
    """
    return _enlaces(_visible(texto), maximo)


def _host(enlace: str) -> str:
    """Host en minúsculas de un enlace o de un dominio, sin www., usuario ni puerto."""
    resto = _ESQUEMA.sub("", enlace.strip())
    resto = re.split(r"[/?#\\]", resto, maxsplit=1)[0]
    resto = resto.rpartition("@")[2].split(":", 1)[0]
    host = resto.lower().rstrip(".")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        pass
    return host[4:] if host.startswith("www.") else host


def _es_del_dominio(host: str, oficial: str) -> bool:
    return bool(oficial) and (host == oficial or host.endswith("." + oficial))


# --- Análisis ----------------------------------------------------------------------


def _patrones(copia: str, sin_consejos: str) -> tuple[str, ...]:
    encontrados = {
        "yapeo_por_error": _cerca(sin_consejos, _POR_ERROR, _DINERO_MOVIDO, 60),
        "codigo_whatsapp": bool(
            _CODIGO.search(sin_consejos)
            and _CONTEXTO_WHATSAPP.search(sin_consejos)
            and _PIDE_EL_CODIGO.search(sin_consejos)
        ),
        "retiro_afp": bool(
            _cerca(copia, _RETIRO, _AFP, 50) and _INVITACION.search(copia)
        ),
        "prestamo_sin_aval": bool(
            _PRESTAMO_FACIL.search(copia) or _cerca(copia, _PRESTAMO, _SIN_REQUISITOS, 60)
        ),
        "trabajo_por_likes": _cerca(copia, _LIKES, _PAGA_POR_TAREA, 80),
    }
    return tuple(patron for patron in PATRONES if encontrados[patron])


def _categorias(copia: str, sin_consejos: str, patrones: tuple[str, ...]) -> tuple[str, ...]:
    activas = {
        "urgencia": bool(
            _URGENCIA.search(copia)
            or _URGENCIA_CON_ORDEN.search(copia)
            or _cerca(copia, _APURO, _ORDEN, 60)
        ),
        "amenaza": bool(_AMENAZA.search(copia) or _AMENAZA_A_UN_OBJETO.search(copia)),
        "premio": bool(
            _PREMIO.search(copia)
            or _cerca(copia, _GANCHO, _INVITACION, 60)
            or _cerca(copia, _GANCHO, _ORDEN, 60)
            or _cerca(copia, _GANCHO, _MONTO, 60)
            or _cerca(copia, _TRABAJO_EN_CASA, _OFERTA_DE_TRABAJO, 80)
        ),
        "suplantacion": bool(_SUPLANTACION.search(copia)),
        "credenciales": bool(
            _PEDIDO_DE_CREDENCIALES.search(sin_consejos) or _CREDENCIALES.search(sin_consejos)
        ),
        "pago": bool(
            _PEDIDO_DE_PAGO.search(sin_consejos)
            or _PEDIDO_DE_ENTREGA.search(sin_consejos)
            or _PAGO_A_UNA_CUENTA.search(sin_consejos)
            or _PAGO_CON_PLAZO.search(sin_consejos)
            or _PAGO.search(sin_consejos)
        ),
    }
    for patron in patrones:
        activas[CATEGORIA_DE_PATRON[patron]] = True
    return tuple(categoria for categoria in CATEGORIAS if activas[categoria])


def _marcas_mencionadas(copia: str, marcas: Mapping[str, tuple[str, ...]]) -> tuple[str, ...]:
    encontradas = []
    for nombre in marcas:
        forma = normalizar_texto(str(nombre))
        if not forma:
            continue
        encontrado = re.search(_INICIO + re.escape(forma) + r"(?![^\W_])", copia)
        if encontrado:
            encontradas.append((encontrado.start(), nombre))
    encontradas.sort(key=lambda par: par[0])
    return tuple(nombre for _, nombre in encontradas)


# La marca nombrada como lugar o medio: «fui al BCP», «te pagué por Yape», «mi cuenta del
# BCP», «en el Interbank». Se mira lo que va justo antes del nombre.
_ANTES_DE_PASADA = re.compile(r"(?<![^\W_])(?:al|del|en|por|con)(?: (?:el|la|mi|tu|su))? $")
_LARGO_ANTES = 20

# Marcas peruanas cuyo nombre es también una palabra de uso diario: «Claro, nos vemos»,
# «mi prima», «integra el grupo», «el océano Pacífico». Sin enlaces ni otras señales, su
# mención no cuenta. Se comparan ya normalizadas, sin tildes.
MARCAS_CON_NOMBRE_COMUN = frozenset({
    "claro", "compartamos", "confianza", "efectiva", "habitat", "integra", "pacifico", "prima",
})


def _de_pasada(copia: str, nombre: str) -> bool:
    """Todas las veces que aparece la marca, aparece como lugar o medio.

    Al inicio del mensaje o seguida de dos puntos («Mensaje del BCP: ...») es el
    remitente que dice ser, no una mención de pasada.
    """
    forma = normalizar_texto(str(nombre))
    if not forma:
        return False
    for encontrado in re.finditer(_INICIO + re.escape(forma) + r"(?![^\W_])", copia):
        antes = copia[max(0, encontrado.start() - _LARGO_ANTES):encontrado.start()]
        despues = copia[encontrado.end():encontrado.end() + 2]
        if not _ANTES_DE_PASADA.search(antes) or ":" in despues:
            return False
    return True


def _puntaje_marca(
    visible: str,
    copia: str,
    mencionadas: tuple[str, ...],
    marcas: Mapping[str, tuple[str, ...]],
    otras_senales: bool,
) -> int | None:
    if not mencionadas:
        return None
    hosts = {_host(enlace) for enlace in _enlaces(visible, ENLACES_PARA_MARCAS)}
    if not hosts and not otras_senales and all(
        _de_pasada(copia, nombre) or normalizar_texto(str(nombre)) in MARCAS_CON_NOMBRE_COMUN
        for nombre in mencionadas
    ):
        # Nombrar al banco donde uno cobró no es hablar en su nombre: sin enlaces ni otras
        # señales, la mención de pasada no cuenta como posible suplantación.
        return None

    def trae_su_dominio(nombre: str) -> bool:
        oficiales = {_host(dominio) for dominio in marcas.get(nombre) or ()}
        return any(_es_del_dominio(host, oficial) for host in hosts for oficial in oficiales)

    return 0 if all(trae_su_dominio(nombre) for nombre in mencionadas) else PUNTAJE_MARCA


def _telefonos(visible: str) -> int:
    numeros = set()
    for encontrado in _TELEFONO.finditer(unicodedata.normalize("NFKC", visible)):
        digitos = _NO_DIGITOS.sub("", encontrado.group(0))
        if digitos.startswith("00"):
            digitos = digitos[2:]
        if len(digitos) == 11 and digitos.startswith("519"):
            digitos = digitos[2:]
        numeros.add(digitos)
    return len(numeros)


def analizar_texto(texto: str, marcas: Mapping[str, tuple[str, ...]]) -> ResultadoTexto:
    """Aplica las reglas al texto de un mensaje.

    `marcas` va del nombre de cada marca del catálogo a sus dominios oficiales aprobados.
    """
    texto = _cortar(texto or "")
    copia = normalizar_texto(texto)
    sin_consejos = _PROMOCION.sub(" ", _CONSEJO.sub(" ", copia))
    visible = _visible(texto)
    patrones = _patrones(copia, sin_consejos)
    categorias = _categorias(copia, sin_consejos, patrones)
    mencionadas = _marcas_mencionadas(copia, marcas or {})
    if categorias == ("urgencia",) and not (patrones or mencionadas or extraer_enlaces(texto, 1)):
        # Apurar a alguien no es por sí solo una señal de estafa: «paga la luz antes de que
        # venza», «responde ya, que pedimos la pizza». Cuenta junto a un pedido de datos o
        # de dinero, un premio, una amenaza, una marca o un enlace.
        categorias = ()
    constancia = bool(_CONSTANCIA.search(copia))
    ordenes = bool(_INSTRUCCIONES_OCULTAS.search(copia) or _MARCADORES_DE_MODELO.search(copia))
    marca = _puntaje_marca(
        visible, copia, mencionadas, marcas or {},
        otras_senales=bool(categorias or patrones or constancia or ordenes),
    )
    return ResultadoTexto(
        categorias=categorias,
        patrones=patrones,
        puntaje=min(PUNTAJE_MAXIMO, PUNTOS_POR_CATEGORIA * len(categorias)),
        credenciales_con_urgencia=bool(
            {"credenciales", "pago"} & set(categorias)
            and {"urgencia", "amenaza"} & set(categorias)
        ),
        marcas=mencionadas,
        marca=marca,
        constancia_de_pago=constancia,
        instrucciones_ocultas=ordenes,
        telefonos=_telefonos(visible),
        premio_con_pedido="premio" in categorias
        and bool({"credenciales", "pago"} & set(categorias)),
        # Con marca 60 y un enlace, ese enlace no es de la marca que el mensaje nombra.
        suplantacion_con_pedido=bool(
            marca == PUNTAJE_MARCA
            and {"credenciales", "pago"} & set(categorias)
            and _enlaces(visible, ENLACES_PARA_MARCAS)
        ),
    )
