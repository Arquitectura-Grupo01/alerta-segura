"""Registro de las direcciones completas que se analizan (decisión del 2026-12-03).

Cada dirección distinta se guarda una sola vez en `Direccion` y los análisis la apuntan. Si
algo falla al guardarla, el análisis sigue sin ella: la dirección sirve para investigar
después y no es parte del resultado. Nunca se escribe en un log.
"""

import logging
from urllib.parse import urlsplit

from django.db import DatabaseError, transaction

from analisis.huella import patron_de_ruta
from analisis.models import LARGO_MAXIMO_DIRECCION, Direccion, huella_de_texto
from analisis.normalizacion import URLInvalida, normalizar

logger = logging.getLogger(__name__)


def datos_de(url: str) -> dict:
    """Dominio, patrón y huella normalizada de una dirección, sin conectarse a internet."""
    try:
        enlace = normalizar(url)
    except URLInvalida:
        try:
            dominio = (urlsplit(url).hostname or "").lower()
        except ValueError:
            dominio = ""
        return {"dominio": dominio[:255], "patron": "", "huella_normalizada": ""}
    return {
        "dominio": enlace.dominio,
        "patron": patron_de_ruta(enlace.ruta),
        "huella_normalizada": huella_de_texto(enlace.url),
    }


def registrar_direccion(url: str) -> Direccion | None:
    """La fila de `Direccion` de esa dirección exacta, creada si no existía. None si no hay."""
    if not url:
        return None
    texto = url[:LARGO_MAXIMO_DIRECCION]
    huella = huella_de_texto(texto)
    try:
        with transaction.atomic():
            direccion, _ = Direccion.objects.get_or_create(
                huella=huella,
                defaults={
                    "url": texto,
                    "recortada": len(url) > LARGO_MAXIMO_DIRECCION,
                    **datos_de(texto),
                },
            )
    except DatabaseError as error:
        logger.warning("No se guardó la dirección del análisis: %s", type(error).__name__)
        return None
    return direccion
