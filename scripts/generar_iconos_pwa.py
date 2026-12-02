"""Genera los íconos de la app instalable en static/img/ con Pillow.

Dibuja el triángulo de alerta del sprite de templates/base.html (símbolo i-peligroso) en
blanco sobre el fondo del sitio (#0A141B). Uso: python scripts/generar_iconos_pwa.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

FONDO = (10, 20, 27)
TRAZO = (244, 246, 247)
SALIDA = Path(__file__).resolve().parent.parent / "static" / "img"
AMPLIACION = 4


def dibujar(tamano: int, zona_segura: float) -> Image.Image:
    """Ícono cuadrado. `zona_segura` es la parte del lado que ocupa el dibujo: los
    maskable la reducen porque el sistema recorta los bordes."""
    lado = tamano * AMPLIACION
    imagen = Image.new("RGB", (lado, lado), FONDO)
    pincel = ImageDraw.Draw(imagen)
    # El sprite usa una cuadrícula de 24: el triángulo va de (12, 3.5) a (21.5, 20) y (2.5, 20).
    escala = lado * zona_segura / 24
    origen = lado * (1 - zona_segura) / 2

    def punto(x, y):
        return (origen + x * escala, origen + y * escala)

    grosor = max(1, round(1.7 * escala))
    vertices = [punto(12, 3.5), punto(21.5, 20), punto(2.5, 20), punto(12, 3.5)]
    pincel.line(vertices, fill=TRAZO, width=grosor, joint="curve")
    for v in vertices[:3]:
        radio = grosor / 2
        pincel.ellipse((v[0] - radio, v[1] - radio, v[0] + radio, v[1] + radio), fill=TRAZO)
    pincel.line([punto(12, 10), punto(12, 14.5)], fill=TRAZO, width=grosor)
    punto_base = punto(12, 17.6)
    radio = grosor * 0.62
    pincel.ellipse((punto_base[0] - radio, punto_base[1] - radio,
                    punto_base[0] + radio, punto_base[1] + radio), fill=TRAZO)
    return imagen.resize((tamano, tamano), Image.LANCZOS)


if __name__ == "__main__":
    for nombre, tamano, zona in (
        ("icono-192.png", 192, 0.62),
        ("icono-512.png", 512, 0.62),
        ("icono-maskable-512.png", 512, 0.5),
    ):
        dibujar(tamano, zona).save(SALIDA / nombre, optimize=True)
        print("listo", nombre)
