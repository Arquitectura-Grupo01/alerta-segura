"""Huella de los archivos que lee Tailwind para armar static/consola/consola.css.

El CSS compilado se guarda en el repo con esta huella en su primera línea. Si alguien cambia
una plantilla o el CSS de entrada y no vuelve a compilar, tests/test_consola_estilos.py falla.
Se normalizan los fines de línea para que Windows y el CI den la misma huella.

    python -m consola.estilos.huella      # imprime la huella actual
"""

import hashlib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
FUENTES = (
    ("consola/estilos", "entrada.css"),
    ("templates/consola", "*.html"),
    ("templates/admin", "*.html"),
    ("static/consola/js", "*.js"),
)
SALIDA = RAIZ / "static" / "consola" / "consola.css"


def archivos() -> list[Path]:
    encontrados = []
    for carpeta, patron in FUENTES:
        encontrados.extend((RAIZ / carpeta).rglob(patron))
    return sorted(encontrados, key=lambda ruta: ruta.relative_to(RAIZ).as_posix())


def huella() -> str:
    calculo = hashlib.sha256()
    for ruta in archivos():
        calculo.update(ruta.relative_to(RAIZ).as_posix().encode())
        calculo.update(b"\0")
        calculo.update(ruta.read_bytes().replace(b"\r\n", b"\n"))
        calculo.update(b"\0")
    return calculo.hexdigest()


def huella_guardada() -> str:
    """La huella de la primera línea del CSS compilado, o vacío si no hay."""
    if not SALIDA.exists():
        return ""
    primera = SALIDA.read_text(encoding="utf-8").split("\n", 1)[0]
    marca = "fuentes: "
    return primera.split(marca, 1)[1].split(" ", 1)[0] if marca in primera else ""


if __name__ == "__main__":
    print(huella())
