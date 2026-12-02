"""Validación y preparación de imágenes (tarea 42) y lectura de QR (tarea 43)."""

import io
import struct
import zlib

import pytest
import zxingcpp
from PIL import Image

from analisis import qr
from analisis.imagen import (
    DEMASIADOS_PIXELES,
    MAX_BYTES,
    MUY_CHICA,
    MUY_GRANDE,
    NO_ES_IMAGEN,
    ImagenInvalida,
    formato_por_firma,
    preparar,
)


def imagen(formato="PNG", tamano=(400, 300), modo="RGB", color=(250, 250, 250), **opciones):
    salida = io.BytesIO()
    Image.new(modo, tamano, color).save(salida, format=formato, **opciones)
    return salida.getvalue()


def png_que_declara(ancho, alto):
    """Un PNG de pocos bytes cuya cabecera dice medir ancho × alto: una imagen bomba."""

    def bloque(tipo, datos):
        return (
            struct.pack(">I", len(datos)) + tipo + datos
            + struct.pack(">I", zlib.crc32(tipo + datos) & 0xFFFFFFFF)
        )

    cabecera = struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + bloque(b"IHDR", cabecera)
        + bloque(b"IDAT", zlib.compress(b"\x00" * 16)) + bloque(b"IEND", b"")
    )


def qr_png(texto, escala=8):
    codigo = zxingcpp.create_barcode(texto, zxingcpp.BarcodeFormat.QRCode)
    foto = Image.fromarray(codigo.to_image(scale=escala)).convert("RGB")
    lienzo = Image.new("RGB", (foto.width + 80, foto.height + 80), "white")
    lienzo.paste(foto, (40, 40))
    salida = io.BytesIO()
    lienzo.save(salida, format="PNG")
    return salida.getvalue()


@pytest.mark.parametrize("formato", ["PNG", "JPEG", "WEBP"])
def test_acepta_jpg_png_y_webp_por_su_firma(formato):
    lista = preparar(imagen(formato))
    assert lista.formato == formato
    assert lista.para_modelo.startswith(b"\xff\xd8\xff")


def test_rechaza_un_pdf_renombrado_como_png():
    pdf = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\ntrailer << >>\n%%EOF"
    with pytest.raises(ImagenInvalida, match=NO_ES_IMAGEN):
        preparar(pdf)


@pytest.mark.parametrize("datos", [
    b"GIF89a" + b"\x00" * 64,
    b"<svg xmlns='http://www.w3.org/2000/svg'></svg>",
    b"BM" + b"\x00" * 64,
    b"PK\x03\x04" + b"\x00" * 64,
])
def test_rechaza_formatos_que_no_son_jpg_png_ni_webp(datos):
    assert formato_por_firma(datos) is None
    with pytest.raises(ImagenInvalida):
        preparar(datos)


def test_rechaza_un_archivo_de_mas_de_5_mb():
    with pytest.raises(ImagenInvalida, match=MUY_GRANDE):
        preparar(b"\x89PNG\r\n\x1a\n" + b"\x00" * MAX_BYTES)


def test_rechaza_una_imagen_de_dimensiones_enormes_sin_decodificarla():
    bomba = png_que_declara(50_000, 50_000)
    assert len(bomba) < 200
    with pytest.raises(ImagenInvalida, match=DEMASIADOS_PIXELES):
        preparar(bomba)


def test_rechaza_una_imagen_demasiado_chica():
    with pytest.raises(ImagenInvalida, match=MUY_CHICA):
        preparar(imagen(tamano=(8, 8)))


def test_rechaza_una_imagen_cortada():
    entera = imagen("JPEG", tamano=(800, 600), color=(10, 120, 200))
    with pytest.raises(ImagenInvalida):
        preparar(entera[: len(entera) // 3])


def test_un_poliglota_se_lee_solo_como_imagen_y_la_copia_no_lo_arrastra():
    """Un PNG con un HTML pegado al final: la copia para el modelo es un JPEG nuevo."""
    poliglota = imagen() + b"<script>alert(1)</script>"
    lista = preparar(poliglota)
    assert b"<script>" not in lista.para_modelo


def test_la_copia_para_el_modelo_no_lleva_metadatos():
    exif = Image.Exif()
    exif[0x010F] = "Fabricante de prueba"
    exif[0x0110] = "Modelo de prueba"
    foto = imagen("JPEG", exif=exif.tobytes())
    assert b"Fabricante de prueba" in foto
    lista = preparar(foto)
    assert b"Fabricante de prueba" not in lista.para_modelo
    assert Image.open(io.BytesIO(lista.para_modelo)).getexif() == {}


def test_reduce_la_imagen_para_el_modelo():
    lista = preparar(imagen(tamano=(3000, 2000)))
    assert max(Image.open(io.BytesIO(lista.para_modelo)).size) == 1280
    assert max(lista.para_qr.size) == 2000


def test_una_captura_con_transparencia_se_lee_sobre_blanco():
    lista = preparar(imagen(modo="RGBA", color=(0, 0, 0, 0)))
    assert Image.open(io.BytesIO(lista.para_modelo)).getpixel((5, 5))[0] > 240


# --- Códigos QR -------------------------------------------------------------------------

PAGO = (
    "00020101021226300014PE.COM.EJEMPLO0108123456785204581253036045802PE"
    "5915BODEGA DON PEPE6004LIMA63041D3A"
)


def test_lee_un_qr_con_un_enlace():
    codigos = qr.leer_codigos(preparar(qr_png("https://ejemplo.pe/premio")).para_qr)
    assert codigos == (qr.CodigoQR(qr.ENLACE, "https://ejemplo.pe/premio"),)


def test_lee_un_qr_de_pago_con_el_comercio_y_la_ciudad():
    (codigo,) = qr.leer_codigos(preparar(qr_png(PAGO)).para_qr)
    assert codigo.tipo == qr.PAGO
    assert (codigo.comercio, codigo.ciudad) == ("BODEGA DON PEPE", "LIMA")


def test_un_qr_de_texto_no_es_un_enlace():
    (codigo,) = qr.leer_codigos(preparar(qr_png("Hola, nos vemos a las 5")).para_qr)
    assert codigo == qr.CodigoQR(qr.TEXTO, "Hola, nos vemos a las 5")


def test_una_imagen_sin_qr_no_trae_codigos():
    assert qr.leer_codigos(preparar(imagen()).para_qr) == ()


@pytest.mark.parametrize(("contenido", "tipo"), [
    ("https://ejemplo.pe", qr.ENLACE),
    ("HTTP://EJEMPLO.PE/A", qr.ENLACE),
    ("www.ejemplo.pe/oferta", qr.ENLACE),
    ("ejemplo.com.pe", qr.ENLACE),
    ("javascript:alert(1)", qr.TEXTO),
    ("intent://ejemplo#Intent;end", qr.TEXTO),
    ("WIFI:S:Casa;T:WPA;P:clave;;", qr.TEXTO),
    ("tel:+51987654321", qr.TEXTO),
    ("Precio S/ 12.50", qr.TEXTO),
    ("000201010211", qr.PAGO),
])
def test_clasifica_el_contenido_del_qr(contenido, tipo):
    assert qr.clasificar(contenido).tipo == tipo


def test_un_qr_de_pago_mal_formado_no_falla():
    assert qr.campos_emv("0002015999ABC") == {"00": "01"}
    assert qr.clasificar("000201xx").tipo == qr.PAGO


def test_el_contenido_del_qr_pierde_los_caracteres_invisibles():
    assert qr.clasificar("https://ejem​plo.pe\u0007/x").texto == "https://ejem plo.pe /x"
