"""Lectura de la página donde termina un enlace, sin ejecutar su JavaScript.

Solo busca lo que delata una página falsa: un campo de contraseña, campos de tarjeta, un
formulario que envía lo escrito a otra web y el nombre de una marca del catálogo en el
título, los encabezados, el texto alternativo de las imágenes o las etiquetas del
formulario. Lee el HTML que `analisis.destino` dejó en memoria, con tope de tamaño y de
etiquetas, y devuelve solo códigos y nombres del catálogo. Nada de la página se guarda.
"""

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from analisis.heuristicas import dominio_registrable, palabras, separar_dominio, sin_tildes

MAX_CARACTERES = 512 * 1024
MAX_ETIQUETAS = 5000
# Texto que se junta para buscar marcas. Un título, unos encabezados y un formulario caben.
MAX_TEXTO = 20_000
MAX_ATRIBUTO = 200
# Una página que nombra más marcas es una lista o una pasarela de pago, no una imitación.
MAXIMO_MARCAS = 2
# Con nombres de 1 o 2 letras casi cualquier texto coincidiría, como en las heurísticas.
MINIMO_LETRAS_MARCA = 3

# Lo que se vio en la página. Son los códigos que se guardan.
PIDE_CONTRASENA = "pide_contrasena"
PIDE_TARJETA = "pide_tarjeta"
ENVIA_A_OTRA_WEB = "envia_a_otra_web"
NOMBRA_MARCA = "nombra_marca"
NOMBRA_VARIAS_MARCAS = "nombra_varias_marcas"
# La página era más grande de lo que se lee: lo de más abajo no se revisó.
LECTURA_PARCIAL = "lectura_parcial"
CODIGOS = (
    PIDE_CONTRASENA, PIDE_TARJETA, ENVIA_A_OTRA_WEB, NOMBRA_MARCA, NOMBRA_VARIAS_MARCAS,
    LECTURA_PARCIAL,
)

# Nombres de campo que piden la clave aunque no sean de tipo password, como el de una
# clave de 6 cifras en un campo numérico. Se comparan sin signos ni mayúsculas.
NOMBRES_DE_CLAVE = frozenset({
    "clave", "clavedeinternet", "claveinternet", "clavesecreta", "contrasena", "passwd",
    "password", "pin", "pwd",
})
# Trozos que delatan un campo de tarjeta en su nombre, su id, su etiqueta o su ayuda.
# Se buscan en el texto sin signos ni espacios: «card-number» queda «cardnumber».
TROZOS_DE_TARJETA = (
    "cardnumber", "ccnumber", "cccsc", "ccexp", "codigodeseguridad", "codigoseguridad",
    "cvc", "cvv", "expdate", "expirydate", "fechadevencimiento", "fechavencimiento",
    "nrotarjeta", "numerodetarjeta", "numerotarjeta", "numtarjeta", "securitycode",
    "vencimiento",
)

# Lo que no describe a la página misma: el pie con los logos de medios de pago, el menú
# de navegación y las barras laterales.
REGIONES_AJENAS = frozenset({"footer", "nav", "aside"})
# Su contenido no se ve en la página.
INERTES = frozenset({"script", "style", "template", "noscript"})
ENCABEZADOS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
ETIQUETAS_DE_FORMULARIO = frozenset({"label", "legend", "button"})
# Etiquetas que nunca se cierran: no abren ninguna región.
VACIAS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
    "track", "wbr",
})

# No retrocede: tarda lo mismo con texto hostil.
_NO_ALFANUMERICO = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class RevisionPagina:
    """Lo que se vio en la página, en códigos, y las marcas del catálogo que nombra."""

    codigos: tuple[str, ...] = ()
    # Nombres del catálogo, en el orden en que aparecen. Nunca texto de la página.
    marcas: tuple[str, ...] = ()

    @property
    def pide_datos(self) -> bool:
        """Pide una contraseña o los datos de una tarjeta."""
        return PIDE_CONTRASENA in self.codigos or PIDE_TARJETA in self.codigos

    @property
    def marca_que_imita(self) -> str:
        """La marca que la página dice ser. Vacía si no nombra ninguna o nombra demasiadas."""
        if 1 <= len(self.marcas) <= MAXIMO_MARCAS:
            return self.marcas[0]
        return ""


def terminos_de_marcas(dominios_oficiales: Mapping[str, str]) -> dict[str, tuple[str, ...]]:
    """{marca: frases que la nombran} desde {dominio oficial: marca} del catálogo.

    Cada marca se reconoce por su nombre y por el nombre principal de cada dominio
    oficial, como «bcp» para «bcp.com.pe». Las frases van en palabras sin tildes ni
    mayúsculas, unidas por un espacio.
    """
    terminos: dict[str, set[str]] = {}
    for dominio, nombre in dominios_oficiales.items():
        candidatos = {nombre, separar_dominio(dominio)[0].rsplit(".", 1)[-1]}
        for candidato in candidatos:
            frase = " ".join(palabras(candidato))
            if len(frase.replace(" ", "")) >= MINIMO_LETRAS_MARCA:
                terminos.setdefault(nombre, set()).add(frase)
    return {nombre: tuple(sorted(frases)) for nombre, frases in terminos.items()}


def revisar_pagina(
    html: str, url: str, marcas: Mapping[str, Iterable[str]] | None = None
) -> RevisionPagina:
    """Revisa el HTML de la página final sin ejecutar nada.

    `url` es la dirección de la página, para saber a qué web envía su formulario.
    `marcas` viene de `terminos_de_marcas`. Tolera HTML roto y se detiene en
    MAX_ETIQUETAS: lo que no alcanzó a leer deja el código LECTURA_PARCIAL.
    """
    lector = _Lector(url)
    try:
        lector.feed(html[:MAX_CARACTERES])
        lector.close()
    except _Basta:
        lector.parcial = True
    except AssertionError:
        # html.parser lanza AssertionError con algunas declaraciones mal formadas, como
        # «<![x[». Lo leído hasta ahí sirve igual.
        lector.parcial = True
    if len(html) > MAX_CARACTERES:
        lector.parcial = True

    nombradas = _marcas_nombradas(" ".join(lector.textos), marcas or {})
    codigos = []
    if lector.contrasena:
        codigos.append(PIDE_CONTRASENA)
    if lector.tarjeta or _tiene_trozo_de_tarjeta(lector.etiquetas):
        codigos.append(PIDE_TARJETA)
    if lector.otra_web:
        codigos.append(ENVIA_A_OTRA_WEB)
    if nombradas:
        codigos.append(NOMBRA_VARIAS_MARCAS if len(nombradas) > MAXIMO_MARCAS else NOMBRA_MARCA)
    if lector.parcial:
        codigos.append(LECTURA_PARCIAL)
    return RevisionPagina(tuple(codigos), tuple(nombradas))


def _compacto(texto: str) -> str:
    """El texto sin signos, espacios, tildes ni mayúsculas: «Card-Number» da «cardnumber»."""
    return _NO_ALFANUMERICO.sub("", sin_tildes(texto[:MAX_ATRIBUTO].lower()))


def _tiene_trozo_de_tarjeta(textos: Iterable[str]) -> bool:
    return any(trozo in _compacto(texto) for texto in textos for trozo in TROZOS_DE_TARJETA)


def _marcas_nombradas(texto: str, marcas: Mapping[str, Iterable[str]]) -> list[str]:
    """Marcas cuyo nombre aparece como palabra completa, en orden de aparición."""
    unido = f" {' '.join(palabras(texto))} "
    posiciones = []
    for nombre, frases in marcas.items():
        encontradas = [unido.find(f" {frase} ") for frase in frases if frase]
        encontradas = [posicion for posicion in encontradas if posicion >= 0]
        if encontradas:
            posiciones.append((min(encontradas), nombre))
    return [nombre for _, nombre in sorted(posiciones)]


class _Basta(Exception):
    pass


class _Lector(HTMLParser):
    """Recorre las etiquetas una vez y anota solo lo que sirve para revisar la página.

    Lleva la cuenta de las etiquetas abiertas por nombre para saber en qué región está
    cada texto sin recorrer la pila: con HTML hostil de miles de etiquetas sin cerrar,
    cada evento cuesta lo mismo.
    """

    def __init__(self, url: str):
        super().__init__(convert_charrefs=True)
        self.url = url
        self.etiquetas_vistas = 0
        self.textos: list[str] = []
        self.largo_texto = 0
        # Texto de las etiquetas, los nombres y las ayudas de los campos, para la tarjeta.
        self.etiquetas: list[str] = []
        self.contrasena = False
        self.tarjeta = False
        self.otra_web = False
        self.parcial = False
        self._abiertas: list[str] = []
        self._cuenta: Counter[str] = Counter()

    # Contexto

    def _dentro(self, nombres: frozenset[str]) -> bool:
        return any(self._cuenta[nombre] for nombre in nombres)

    def _guardar(self, texto: str) -> None:
        texto = texto.strip()
        if not texto or self.largo_texto >= MAX_TEXTO:
            return
        texto = texto[: MAX_TEXTO - self.largo_texto]
        self.textos.append(texto)
        self.largo_texto += len(texto) + 1

    def _anotar_etiqueta(self, texto: str) -> None:
        if texto and len(self.etiquetas) < MAX_ETIQUETAS:
            self.etiquetas.append(texto[:MAX_ATRIBUTO])

    # Eventos de html.parser

    def handle_starttag(self, tag, attrs):
        self._leer_etiqueta(tag, attrs)
        if tag not in VACIAS:
            self._abiertas.append(tag)
            self._cuenta[tag] += 1

    def handle_startendtag(self, tag, attrs):
        # <input ... /> y similares: se leen igual, pero no abren ninguna región.
        self._leer_etiqueta(tag, attrs)

    def handle_endtag(self, tag):
        # El HTML roto puede cerrar lo que nunca abrió o dejar abiertas las de adentro.
        if not self._cuenta[tag]:
            return
        while self._abiertas:
            cerrada = self._abiertas.pop()
            self._cuenta[cerrada] -= 1
            if cerrada == tag:
                break

    def handle_data(self, data):
        if not self._abiertas or self._dentro(INERTES):
            return
        if self._cuenta["title"]:
            self._guardar(data)
            return
        if self._dentro(REGIONES_AJENAS):
            return
        if self._dentro(ENCABEZADOS):
            self._guardar(data)
        if self._dentro(ETIQUETAS_DE_FORMULARIO):
            self._guardar(data)
            self._anotar_etiqueta(data)

    def _leer_etiqueta(self, tag, attrs) -> None:
        self.etiquetas_vistas += 1
        if self.etiquetas_vistas > MAX_ETIQUETAS:
            raise _Basta
        if self._dentro(INERTES):
            return
        atributos = {nombre: (valor or "")[:MAX_ATRIBUTO] for nombre, valor in attrs}
        if tag == "input":
            self._campo(atributos)
        elif tag in ("select", "textarea"):
            self._ayudas(atributos)
        elif tag == "form":
            self._formulario(atributos.get("action", ""))
        elif tag == "img" and not self._dentro(REGIONES_AJENAS):
            self._guardar(atributos.get("alt", ""))

    # Lo que se anota

    def _campo(self, atributos: dict[str, str]) -> None:
        tipo = atributos.get("type", "text").strip().lower()
        nombres = {_compacto(atributos.get("name", "")), _compacto(atributos.get("id", ""))}
        if tipo == "password" or (
            tipo in ("text", "tel", "number", "") and nombres & NOMBRES_DE_CLAVE
        ):
            self.contrasena = True
        if atributos.get("autocomplete", "").strip().lower().startswith("cc-"):
            self.tarjeta = True
        self._ayudas(atributos)
        if tipo in ("submit", "button"):
            self._guardar(atributos.get("value", ""))

    def _ayudas(self, atributos: dict[str, str]) -> None:
        """Nombre, id y textos de ayuda de un campo: delatan una tarjeta y nombran marcas."""
        for clave in ("name", "id", "autocomplete", "placeholder", "aria-label"):
            self._anotar_etiqueta(atributos.get(clave, ""))
        if not self._dentro(REGIONES_AJENAS):
            for clave in ("placeholder", "aria-label"):
                self._guardar(atributos.get(clave, ""))

    def _formulario(self, accion: str) -> None:
        accion = accion.strip()
        if not accion or accion.startswith("#"):
            return
        try:
            destino = urlsplit(urljoin(self.url, accion))
            propio = urlsplit(self.url).hostname or ""
        except ValueError:
            return
        if destino.scheme not in ("http", "https") or not destino.hostname:
            return
        if dominio_registrable(destino.hostname) != dominio_registrable(propio):
            self.otra_web = True
