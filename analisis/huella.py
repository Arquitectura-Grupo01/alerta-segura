"""Huellas para agrupar envíos parecidos sin guardar lo que mandó la persona (tarea 47).

`simhash` resume un texto en 64 bits: dos mensajes casi iguales dan huellas que difieren
en pocos bits, y de la huella no se puede recuperar el texto. Se calcula sobre el texto ya
enmascarado, así un DNI o un monto distinto no separa dos mensajes de la misma campaña.

`patron_de_ruta` deja la forma de la ruta de una dirección sin los tramos que pueden ser
el token de una víctima: `/pe/login/8f3a9c2e1b` queda como `/pe/login/{x}`.
"""

import hashlib
import re
import unicodedata

from core.enmascarado import enmascarar

BITS = 64
# Palabras seguidas que forman cada pieza de la huella.
PALABRAS_POR_PIEZA = 3
# Dos huellas a esta distancia o menos son del mismo mensaje con cambios menores. Dos
# textos sin relación difieren en unos 32 bits; un mensaje corto con dos o tres palabras
# cambiadas, en menos de 12.
DISTANCIA_PARECIDOS = 12

MAXIMO_TRAMOS = 4
MAXIMO_TRAMO = 20
LARGO_MAXIMO_PATRON = 120

_PALABRA = re.compile(r"[a-z0-9\[\]]+")
_DIGITOS = re.compile(r"[0-9]+")
_TRAMO_SEGURO = re.compile(r"[a-z-]+")


def simhash(texto: str) -> int | None:
    """Huella de 64 bits del texto, con signo para caber en un BigIntegerField.

    None si el texto no tiene palabras.
    """
    palabras = _PALABRA.findall(_normalizar(enmascarar(texto or "")))
    if not palabras:
        return None
    largo = min(PALABRAS_POR_PIEZA, len(palabras))
    piezas = {
        " ".join(palabras[inicio:inicio + largo])
        for inicio in range(len(palabras) - largo + 1)
    }
    votos = [0] * BITS
    for pieza in piezas:
        valor = int.from_bytes(
            hashlib.blake2b(pieza.encode(), digest_size=BITS // 8).digest(), "big"
        )
        for bit in range(BITS):
            votos[bit] += 1 if valor >> bit & 1 else -1
    huella = sum(1 << bit for bit in range(BITS) if votos[bit] > 0)
    return huella - (1 << BITS) if huella >= 1 << (BITS - 1) else huella


def distancia(una: int, otra: int) -> int:
    """Bits en que difieren dos huellas."""
    return ((una ^ otra) & ((1 << BITS) - 1)).bit_count()


def parecidos(una: int | None, otra: int | None) -> bool:
    return una is not None and otra is not None and distancia(una, otra) <= DISTANCIA_PARECIDOS


def patron_de_ruta(ruta: str) -> str:
    """La forma de la ruta, sin números ni tramos que puedan identificar a alguien."""
    tramos = [tramo for tramo in (ruta or "").lower().split("/") if tramo][:MAXIMO_TRAMOS]
    forma = []
    for tramo in tramos:
        if _TRAMO_SEGURO.fullmatch(tramo) and len(tramo) <= MAXIMO_TRAMO:
            forma.append(tramo)
        elif _DIGITOS.fullmatch(tramo):
            forma.append("{n}")
        else:
            forma.append("{x}")
    return ("/" + "/".join(forma))[:LARGO_MAXIMO_PATRON] if forma else ""


def _normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto.lower())
    return "".join(letra for letra in sin_tildes if not unicodedata.combining(letra))
