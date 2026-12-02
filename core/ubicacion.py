"""Departamento aproximado de una IP, con una base local. La IP no sale del proceso.

La base es core/datos/ip_departamento_pe.csv.gz, generada con scripts/generar_ip_departamento.py
desde «IP to City Lite» de DB-IP.com (CC BY 4.0). Solo trae rangos de Perú. Es aproximada: una
conexión móvil suele aparecer en Lima aunque la persona esté en otro departamento.

La IP solo vive en memoria durante la llamada: no se guarda ni se escribe en ningún registro.
"""
import gzip
import ipaddress
from bisect import bisect_right
from pathlib import Path
from threading import Lock

ARCHIVO = Path(__file__).resolve().parent / "datos" / "ip_departamento_pe.csv.gz"

_candado = Lock()
_tablas: dict[int, tuple[list[int], list[int], list[str]]] | None = None


def _cargar() -> dict[int, tuple[list[int], list[int], list[str]]]:
    """Lee el archivo una sola vez por proceso. Devuelve inicios, fines y nombres por versión."""
    global _tablas
    with _candado:
        if _tablas is None:
            tablas: dict[int, tuple[list[int], list[int], list[str]]] = {
                4: ([], [], []),
                6: ([], [], []),
            }
            with gzip.open(ARCHIVO, "rt", encoding="utf-8") as archivo:
                for linea in archivo:
                    version, inicio, fin, nombre = linea.rstrip("\n").split(",", 3)
                    inicios, fines, nombres = tablas[int(version)]
                    inicios.append(int(inicio))
                    fines.append(int(fin))
                    nombres.append(nombre)
            _tablas = tablas
        return _tablas


def departamento_de(ip: str) -> str:
    """El departamento aproximado de la IP, o "" si no es de Perú, es privada o no es válida."""
    try:
        direccion = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return ""
    if not direccion.is_global:
        return ""
    if direccion.version == 6 and direccion.ipv4_mapped:
        direccion = direccion.ipv4_mapped
    inicios, fines, nombres = (_tablas or _cargar())[direccion.version]
    numero = int(direccion)
    posicion = bisect_right(inicios, numero) - 1
    if posicion >= 0 and numero <= fines[posicion]:
        return nombres[posicion]
    return ""
