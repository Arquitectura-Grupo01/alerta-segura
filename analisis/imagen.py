"""Imágenes que sube la persona: validación y preparación (tareas 42 y 43).

La imagen nunca se guarda (AGENTS.md): se lee en memoria, se valida por su firma y no por
la extensión, se abre con un tope de píxeles contra las imágenes bomba y se vuelve a
codificar reducida y sin metadatos (la ubicación de una foto viaja en el EXIF) antes de
llegar al modelo local. Lo que sale de aquí ya no tiene nada del archivo original.
"""

import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 5 * 1024 * 1024
# 40 megapíxeles: más que la foto de cualquier celular. Un PNG de 50 KB puede declarar
# 50 000 × 50 000 píxeles y ocupar gigas al abrirse.
MAX_PIXELES = 40_000_000
LADO_MINIMO = 16
# Lado mayor de la copia que lee el modelo. Más grande no mejora la lectura y alarga cada
# análisis; Qwen3-VL trabaja en bloques de 32 píxeles.
LADO_MODELO = 1280
# Lado mayor para buscar códigos QR: uno chico en una captura grande necesita detalle.
LADO_QR = 2000
CALIDAD_JPEG = 88

FORMATOS = ("JPEG", "PNG", "WEBP")
_FIRMAS = (
    (b"\xff\xd8\xff", "JPEG"),
    (b"\x89PNG\r\n\x1a\n", "PNG"),
)

# Pillow avisa desde MAX_IMAGE_PIXELS y falla desde el doble. El tope propio se revisa
# antes de decodificar, así que este solo es una segunda barrera.
Image.MAX_IMAGE_PIXELS = MAX_PIXELES


class ImagenInvalida(Exception):
    """La imagen no se puede analizar. El mensaje está escrito para la persona."""


@dataclass(frozen=True)
class ImagenLista:
    formato: str
    ancho: int
    alto: int
    # Copia para el modelo: JPEG reducido, sin metadatos.
    para_modelo: bytes
    # Copia en escala de grises para buscar códigos QR.
    para_qr: Image.Image


NO_ES_IMAGEN = "El archivo no es una imagen JPG, PNG o WEBP. Sube una captura o una foto."
MUY_GRANDE = "La imagen pesa más de 5 MB. Sube una captura de pantalla, que pesa menos."
DEMASIADOS_PIXELES = "La imagen es demasiado grande. Sube una captura de pantalla."
MUY_CHICA = "La imagen es demasiado chica para leerla."
DANADA = "No pudimos abrir la imagen. Puede estar dañada. Prueba con otra captura."
VACIA = "Elige una imagen para analizar."


def formato_por_firma(datos: bytes) -> str | None:
    """JPEG, PNG o WEBP según los primeros bytes. None si no es ninguno."""
    for firma, formato in _FIRMAS:
        if datos.startswith(firma):
            return formato
    if len(datos) >= 12 and datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "WEBP"
    return None


def preparar(datos: bytes) -> ImagenLista:
    """Valida la imagen y devuelve sus copias para el modelo y para leer QR."""
    if not datos:
        raise ImagenInvalida(VACIA)
    if len(datos) > MAX_BYTES:
        raise ImagenInvalida(MUY_GRANDE)
    formato = formato_por_firma(datos)
    if formato is None:
        raise ImagenInvalida(NO_ES_IMAGEN)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            imagen = Image.open(io.BytesIO(datos), formats=[formato])
            # El tamaño sale de la cabecera: se revisa antes de decodificar los píxeles.
            ancho, alto = imagen.size
            if ancho * alto > MAX_PIXELES:
                raise ImagenInvalida(DEMASIADOS_PIXELES)
            if min(ancho, alto) < LADO_MINIMO:
                raise ImagenInvalida(MUY_CHICA)
            # Una imagen animada se analiza por su primer cuadro.
            imagen.seek(0)
            imagen.load()
            imagen = ImageOps.exif_transpose(imagen)
            imagen = _a_rgb(imagen)
    except ImagenInvalida:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImagenInvalida(DEMASIADOS_PIXELES) from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, EOFError):
        raise ImagenInvalida(DANADA) from None
    return ImagenLista(
        formato=formato,
        ancho=imagen.width,
        alto=imagen.height,
        para_modelo=_jpeg_reducido(imagen, LADO_MODELO),
        para_qr=_reducida(imagen, LADO_QR).convert("L"),
    )


def _a_rgb(imagen: Image.Image) -> Image.Image:
    """RGB sobre fondo blanco: una captura con transparencia se lee como se ve."""
    if imagen.mode in ("RGBA", "LA") or (imagen.mode == "P" and "transparency" in imagen.info):
        con_alfa = imagen.convert("RGBA")
        fondo = Image.new("RGB", con_alfa.size, (255, 255, 255))
        fondo.paste(con_alfa, mask=con_alfa.getchannel("A"))
        return fondo
    return imagen.convert("RGB")


def _reducida(imagen: Image.Image, lado: int) -> Image.Image:
    if max(imagen.size) <= lado:
        return imagen
    copia = imagen.copy()
    copia.thumbnail((lado, lado), Image.Resampling.LANCZOS)
    return copia


def _jpeg_reducido(imagen: Image.Image, lado: int) -> bytes:
    salida = io.BytesIO()
    # Sin exif ni icc_profile: la copia no lleva metadatos del archivo original.
    _reducida(imagen, lado).save(salida, format="JPEG", quality=CALIDAD_JPEG, optimize=True)
    return salida.getvalue()
