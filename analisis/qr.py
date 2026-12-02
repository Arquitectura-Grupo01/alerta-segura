"""Lectura de códigos QR de una imagen (tarea 43).

La decodificación la hace zxing-cpp, una biblioteca especializada; el modelo de lenguaje
nunca lee un QR, porque podría inventar su contenido. Un QR puede traer un enlace, los
datos de un pago con el formato EMVCo que usan Yape, Plin y los bancos (empieza con
«000201»), o un texto cualquiera.
"""

import re
import unicodedata
from dataclasses import dataclass

import zxingcpp
from PIL import Image

MAXIMO_CODIGOS = 3
LARGO_MAXIMO = 2048

ENLACE = "enlace"
PAGO = "pago"
TEXTO = "texto"

# Campos del estándar EMVCo para pagos con QR que se muestran a la persona.
CAMPO_COMERCIO = "59"
CAMPO_CIUDAD = "60"
INICIO_PAGO = "000201"

_ESPACIOS = re.compile(r"\s+")
_ESQUEMA = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)
_DOMINIO = re.compile(
    r"^(?:www\.)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}(?:[:/?#]\S*)?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CodigoQR:
    tipo: str
    # Lo que trae el QR, sin caracteres de control. Se muestra como texto, nunca como enlace.
    texto: str
    # Solo en un QR de pago: nombre del comercio y ciudad, para compararlos con la app.
    comercio: str = ""
    ciudad: str = ""


def leer_codigos(imagen: Image.Image) -> tuple[CodigoQR, ...]:
    """Los QR legibles de la imagen, sin repetir y como máximo MAXIMO_CODIGOS."""
    try:
        resultados = zxingcpp.read_barcodes(
            imagen, formats=(zxingcpp.BarcodeFormat.QRCode, zxingcpp.BarcodeFormat.MicroQRCode)
        )
    except (ValueError, RuntimeError):
        return ()
    vistos: list[str] = []
    for resultado in resultados:
        texto = _limpio(resultado.text)
        if texto and texto not in vistos:
            vistos.append(texto)
        if len(vistos) == MAXIMO_CODIGOS:
            break
    return tuple(clasificar(texto) for texto in vistos)


def clasificar(texto: str) -> CodigoQR:
    """Decide si el contenido es un enlace, un pago o un texto."""
    texto = _limpio(texto)
    if texto.startswith(INICIO_PAGO):
        campos = campos_emv(texto)
        return CodigoQR(
            PAGO, texto, campos.get(CAMPO_COMERCIO, ""), campos.get(CAMPO_CIUDAD, "")
        )
    if _ESQUEMA.match(texto):
        esquema = texto.split(":", 1)[0].lower()
        return CodigoQR(ENLACE if esquema in ("http", "https") else TEXTO, texto)
    if _DOMINIO.match(texto):
        return CodigoQR(ENLACE, texto)
    return CodigoQR(TEXTO, texto)


def campos_emv(texto: str) -> dict[str, str]:
    """Campos de primer nivel de un QR EMVCo: dos dígitos de id, dos de largo y el valor.

    Un QR mal formado devuelve los campos leídos hasta el error, sin fallar.
    """
    campos: dict[str, str] = {}
    posicion = 0
    while posicion + 4 <= len(texto):
        identificador, largo = texto[posicion:posicion + 2], texto[posicion + 2:posicion + 4]
        if not (identificador.isdigit() and largo.isdigit()):
            break
        fin = posicion + 4 + int(largo)
        if fin > len(texto):
            break
        campos.setdefault(identificador, texto[posicion + 4:fin].strip())
        posicion = fin
    return campos


def _limpio(texto: str) -> str:
    """Sin caracteres de control ni invisibles, que podrían esconder parte del contenido."""
    visibles = "".join(
        " " if unicodedata.category(letra) in ("Cc", "Cf") else letra
        for letra in (texto or "")[:LARGO_MAXIMO]
    )
    return _ESPACIOS.sub(" ", visibles).strip()
