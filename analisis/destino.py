"""Seguimiento de un enlace hasta la web donde termina, sin abrirlo en el equipo de la persona.

Las redirecciones HTTP las sigue `core.net.pedir_url`, que valida cada salto. Aquí se
suman las que pide la página misma con `<meta http-equiv="refresh">` o con la cabecera
`Refresh`, que el navegador también sigue. Cada una cuenta como un salto más dentro de
`MAX_REDIRECCIONES`, y todas comparten el plazo total de una solicitud.

El resultado dice también cómo terminó el intento, con los códigos de acceso de
`motor.estado`: un nombre que no existe, una página 404 o un certificado inválido no son
lo mismo, y el resultado lo explica distinto. El HTML de la página final queda solo en
memoria, para `analisis.pagina`. Nunca se guarda.
"""

import re
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlsplit

from analisis.heuristicas import es_acortador
from core.net import (
    DNS_NO_EXISTE,
    DNS_SIN_DIRECCION,
    DNS_TEMPORAL,
    ESQUEMAS_PERMITIDOS,
    MAX_REDIRECCIONES,
    PLAZO_TOTAL_SEGUNDOS,
    RESULTADO_BLOQUEADO,
    RESULTADO_DEMASIADAS_REDIRECCIONES,
    RESULTADO_ERROR_DE_RED,
    RESULTADO_ERROR_TLS,
    RESULTADO_NO_RESUELVE,
    RESULTADO_OK,
    RESULTADO_RESPUESTA_GRANDE,
    RESULTADO_TIEMPO_AGOTADO,
    pedir_url,
)
from motor import estado

# Con estos resultados la página llegó: una de más de 2 MB también es un destino.
RESULTADOS_CON_PAGINA = frozenset({RESULTADO_OK, RESULTADO_RESPUESTA_GRANDE})

# Lo que se lee de la página final para revisarla. Un formulario de una página falsa está
# muy por debajo de este tope.
MAX_BYTES_HTML = 512 * 1024

# Resultados en los que el destino tiene nombre, pero no respondió. Una red privada o un
# bucle de redirecciones no se analizan como destino.
RESULTADOS_CON_DESTINO_INTENTADO = frozenset({
    RESULTADO_NO_RESUELVE, RESULTADO_TIEMPO_AGOTADO, RESULTADO_ERROR_DE_RED, RESULTADO_ERROR_TLS,
})

# Cómo terminó el intento cuando no llegó ninguna respuesta.
ACCESO_POR_RESULTADO = {
    RESULTADO_ERROR_TLS: estado.ERROR_TLS,
    RESULTADO_TIEMPO_AGOTADO: estado.TIEMPO_AGOTADO,
    RESULTADO_ERROR_DE_RED: estado.SIN_CONEXION,
    RESULTADO_BLOQUEADO: estado.DESTINO_BLOQUEADO,
    RESULTADO_DEMASIADAS_REDIRECCIONES: estado.DEMASIADAS_REDIRECCIONES,
}
ACCESO_POR_DNS = {
    DNS_NO_EXISTE: estado.DOMINIO_INEXISTENTE,
    DNS_SIN_DIRECCION: estado.SIN_DIRECCION,
    DNS_TEMPORAL: estado.DNS_TEMPORAL,
}

# Valor de un refresco según el estándar HTML: segundos de espera, un separador y la URL,
# con «url=» opcional. «5» solo, sin URL, recarga la misma página.
REFRESCO = re.compile(
    r"\s*[0-9.]+(?:\s*[;,]\s*|\s+)(?:url\s*=\s*)?(?P<url>.*)",
    re.IGNORECASE | re.DOTALL,
)


@dataclass(frozen=True)
class Destino:
    """A dónde llevó el enlace."""

    # Resultado de la última petición, con los códigos de `core.net`.
    resultado: str
    # URL donde termina el enlace; vacía si no se pudo llegar.
    url: str = ""
    # Redirecciones seguidas, las de la página incluidas.
    saltos: int = 0
    # Código HTTP de la última respuesta; None si no llegó ninguna.
    codigo_http: int | None = None
    # Cómo terminó el intento, con los códigos de acceso de `motor.estado`. Si falta, se
    # deduce del resultado y del código HTTP.
    acceso: str = ""
    # HTML de la página final, solo con 200 y text/html, recortado a MAX_BYTES_HTML. Vive
    # en memoria mientras dura el análisis: no se compara, no se imprime y no se guarda.
    html: str = field(default="", repr=False, compare=False)
    # Si no se pudo llegar, la última dirección que se intentó y que tiene nombre: después
    # de un acortador es el destino que anunció. Vacía en los demás casos.
    intentada: str = field(default="", compare=False)

    def __post_init__(self):
        if not self.acceso:
            object.__setattr__(self, "acceso", acceso_de(self.resultado, self.codigo_http))


def acceso_de(resultado: str, codigo_http: int | None = None, motivo: str = "") -> str:
    """El código de acceso de `motor.estado` para lo que devolvió `core.net.pedir_url`.

    Una respuesta 2xx es accesible, también una de más de 2 MB. 404 y 410 son una página
    que no está; los demás 4xx, un acceso restringido; los 5xx, un error del servidor. Un
    nombre que no resuelve se separa por su motivo: que no exista no es lo mismo que una
    falla pasajera del DNS. Un resultado que no se conoce nunca cuenta como accesible.
    """
    if resultado in RESULTADOS_CON_PAGINA:
        return _acceso_por_codigo(codigo_http)
    if resultado == RESULTADO_NO_RESUELVE:
        return ACCESO_POR_DNS.get(motivo, estado.DNS_TEMPORAL)
    return ACCESO_POR_RESULTADO.get(resultado, estado.SIN_CONEXION)


def _acceso_por_codigo(codigo: int | None) -> str:
    # Sin código o con 1xx y 3xx sin Location, el navegador muestra lo que llegó.
    if codigo is None or codigo < 400:
        return estado.ACCESIBLE
    if codigo == 404:
        return estado.PAGINA_NO_ENCONTRADA
    if codigo == 410:
        return estado.PAGINA_ELIMINADA
    if codigo < 500:
        # 401, 403, 451 y el resto de los 4xx: la web no deja ver la página.
        return estado.ACCESO_RESTRINGIDO
    return estado.ERROR_DEL_SERVIDOR


def seguir_enlace(url: str) -> Destino:
    """Sigue las redirecciones de `url` hasta la página final, con un máximo de 3 saltos."""
    limite = time.monotonic() + PLAZO_TOTAL_SEGUNDOS
    saltos = 0
    actual = url
    while True:
        restante = min(limite - time.monotonic(), PLAZO_TOTAL_SEGUNDOS)
        if restante <= 0:
            return Destino(RESULTADO_TIEMPO_AGOTADO, saltos=saltos)
        respuesta = pedir_url(
            actual,
            max_redirecciones=MAX_REDIRECCIONES - saltos,
            plazo_segundos=restante,
        )
        saltos += respuesta.saltos
        if respuesta.resultado not in RESULTADOS_CON_PAGINA:
            con_nombre = respuesta.resultado in RESULTADOS_CON_DESTINO_INTENTADO
            return Destino(
                respuesta.resultado,
                saltos=saltos,
                acceso=acceso_de(respuesta.resultado, motivo=respuesta.motivo),
                intentada=respuesta.url_intentada if con_nombre else "",
            )
        siguiente = _url_del_refresco(respuesta)
        if siguiente is None:
            return _final(respuesta, saltos)
        if saltos == MAX_REDIRECCIONES:
            return Destino(RESULTADO_DEMASIADAS_REDIRECCIONES, saltos=saltos)
        saltos += 1
        actual = siguiente


def _final(respuesta, saltos: int) -> Destino:
    """La página donde terminó el enlace.

    Si quien responde sin redirigir es un acortador, su página es un aviso o una vista
    previa y no el destino: no se lee, y el resultado dice que no se vio a dónde lleva.
    Un error del acortador, como su 404, se informa como cualquier otro.
    """
    acceso = acceso_de(respuesta.resultado, respuesta.codigo_http)
    if acceso == estado.ACCESIBLE and es_acortador(urlsplit(respuesta.url_final).hostname or ""):
        return Destino(
            respuesta.resultado,
            url=respuesta.url_final,
            saltos=saltos,
            codigo_http=respuesta.codigo_http,
            acceso=estado.ACORTADOR_SIN_DESTINO,
        )
    return Destino(
        respuesta.resultado,
        url=respuesta.url_final,
        saltos=saltos,
        codigo_http=respuesta.codigo_http,
        html=_html_de(respuesta),
    )


def _html_de(respuesta) -> str:
    """El HTML de una página 200, recortado, para revisarlo en memoria. Vacío si no es HTML."""
    tipo = respuesta.encabezados.get("content-type", "text/html").lower()
    if respuesta.codigo_http != 200 or "html" not in tipo:
        return ""
    return _decodificar(respuesta.cuerpo[:MAX_BYTES_HTML], tipo)


def _decodificar(cuerpo: bytes, tipo: str) -> str:
    """Texto del cuerpo con el charset de Content-Type; UTF-8 si falta o no se conoce."""
    juego = "utf-8"
    for parametro in tipo.split(";")[1:]:
        nombre, _, valor = parametro.partition("=")
        if nombre.strip() == "charset" and valor.strip(" \"'"):
            juego = valor.strip(" \"'")
    try:
        return cuerpo.decode(juego, errors="replace")
    except (LookupError, ValueError):
        # Un charset que no existe o que no es de texto, como «hex» o «idna».
        return cuerpo.decode("utf-8", errors="replace")


def _url_del_refresco(respuesta) -> str | None:
    """URL absoluta a la que manda el refresco de la página, o None si no manda a otra."""
    valor = respuesta.encabezados.get("refresh")
    tipo = respuesta.encabezados.get("content-type", "text/html").lower()
    if valor is None and "html" in tipo:
        valor = _buscar_meta_refresco(respuesta.cuerpo.decode("utf-8", errors="replace"))
    coincidencia = REFRESCO.match(valor or "")
    if coincidencia is None:
        return None
    destino = coincidencia.group("url")
    if destino[:1] in ("'", '"'):
        destino = destino[1:].split(destino[0], 1)[0]
    destino = destino.strip()
    if not destino:
        return None
    try:
        siguiente = urljoin(respuesta.url_final, destino)
        esquema = urlsplit(siguiente).scheme
    except ValueError:
        return None
    # El navegador no sigue un refresco a javascript: o data:. Ir a la misma página es recargarla.
    if esquema not in ESQUEMAS_PERMITIDOS:
        return None
    if urldefrag(siguiente).url == urldefrag(respuesta.url_final).url:
        return None
    return siguiente


class _Encontrado(Exception):
    pass


class _LectorDeRefresco(HTMLParser):
    """Busca el primer `<meta http-equiv="refresh">`, que es el único que sigue el navegador."""

    # Con JavaScript activo, el navegador no aplica lo que va dentro de estas etiquetas.
    INERTES = frozenset({"noscript", "template"})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.contenido = None
        self._inertes = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.INERTES:
            self._inertes += 1
            return
        atributos = {nombre: valor or "" for nombre, valor in attrs}
        es_refresco = atributos.get("http-equiv", "").strip().lower() == "refresh"
        if tag == "meta" and not self._inertes and es_refresco and "content" in atributos:
            self.contenido = atributos["content"]
            raise _Encontrado

    def handle_endtag(self, tag):
        if tag in self.INERTES and self._inertes:
            self._inertes -= 1


def _buscar_meta_refresco(html: str) -> str | None:
    lector = _LectorDeRefresco()
    try:
        lector.feed(html)
        lector.close()
    except _Encontrado:
        return lector.contenido
    except AssertionError:
        # html.parser lanza AssertionError con algunas declaraciones mal formadas, como
        # «<![x[». Una página así no debe tumbar el análisis.
        return None
    return None
