"""Escritura de la caché de resultados. Ningún otro módulo escribe en ella.

Un reporte ciudadano nunca pasa por aquí. Tampoco se guardan textos, imágenes ni
teléfonos: de una captura o un QR solo se guarda el resultado de cada URL extraída.
"""

from django.core.cache import caches
from django.db.models import F

from core.models import InvalidacionDominio
from core.resultados import CACHE, clave_de_resultado, contadores_de
from motor.estado import ACCESOS_PASAJEROS, Estado, nivel_visible
from motor.riesgo import Nivel, Veredicto
from motor.versiones import version_activa

HORA = 60 * 60
VIGENCIA_SEGUNDOS = {
    Nivel.SEGURO: 6 * HORA,
    Nivel.TEN_CUIDADO: 24 * HORA,
    Nivel.PELIGROSO: 72 * HORA,
    Nivel.PELIGRO_ALTO: 72 * HORA,
}
# Sin información, o Ten cuidado solo por ser una web nueva: se revisa pronto otra vez.
VIGENCIA_SIN_INFORMACION = 6 * HORA
# El cupo por minuto de un servicio se repone enseguida.
VIGENCIA_INCOMPLETO = 2 * 60
# Sin nivel visible, cuánto vale lo que se pudo saber. Un dominio que no existe puede
# registrarse en cualquier momento; una web que no respondió puede volver en minutos.
VIGENCIA_SIN_NIVEL = {
    Estado.NO_ENCONTRADO: HORA,
    Estado.NO_DISPONIBLE: 6 * HORA,
    Estado.INSUFICIENTE: 6 * HORA,
    Estado.INACCESIBLE: VIGENCIA_INCOMPLETO,
}


def vigencia_segundos(veredicto: Veredicto, estado: str | None = None, acceso: str = "") -> int:
    """Cuánto vive un resultado en la caché, según `docs/requisitos.md`.

    Un Ten cuidado que el puntaje no alcanzaba, y que salió solo por un piso como web
    nueva o poca información, dura 6 h. Si el nivel es mayor, usa la vigencia de ese nivel.
    Si el estado (`motor.estado`) no deja mostrar un nivel, la vigencia sale del estado, y
    un acceso pasajero, como un tiempo agotado, vale solo unos minutos.
    """
    if estado is not None and nivel_visible(estado, veredicto) is None:
        if acceso in ACCESOS_PASAJEROS:
            return VIGENCIA_INCOMPLETO
        return VIGENCIA_SIN_NIVEL.get(Estado(estado), VIGENCIA_SIN_INFORMACION)
    solo_por_piso = veredicto.nivel_puntaje < veredicto.nivel == Nivel.TEN_CUIDADO
    return VIGENCIA_SIN_INFORMACION if solo_por_piso else VIGENCIA_SEGUNDOS[veredicto.nivel]


def guardar_resultado(
    url: str, veredicto: Veredicto, datos: dict, incompleto: bool = False
) -> None:
    """Guarda `datos` con la vigencia del nivel y los contadores vigentes de sus dominios.

    `incompleto` es un resultado al que le faltó un servicio que se quedó sin cupo. Si no
    es peligroso, se guarda solo unos minutos: al reintentar se analiza de nuevo. Lo mismo
    vale para un acceso pasajero. El estado y el acceso salen de `datos["estado"]` y
    `datos["contenido"]["acceso"]`, los mismos que se guardan.
    """
    dominios = (datos["dominio"], datos["dominio_origen"])
    entrada = {**datos, "contadores": contadores_de(dominios)}
    estado = datos.get("estado")
    acceso = (datos.get("contenido") or {}).get("acceso", "")
    segundos = vigencia_segundos(veredicto, estado, acceso)
    nivel = nivel_visible(estado, veredicto) if estado is not None else veredicto.nivel
    pasajero = acceso in ACCESOS_PASAJEROS
    if (incompleto or pasajero) and (nivel is None or nivel < Nivel.PELIGROSO):
        segundos = min(segundos, VIGENCIA_INCOMPLETO)
    caches[CACHE].set(clave_de_resultado(url, veredicto.version), entrada, timeout=segundos)


def descartar_resultado(url: str, version: str) -> None:
    """Borra una entrada dañada para que se calcule de nuevo."""
    caches[CACHE].delete(clave_de_resultado(url, version))


def invalidar_url(url: str) -> None:
    """Borra el resultado guardado de una URL normalizada con la versión de reglas vigente.

    La siguiente consulta de esa URL se analiza de nuevo. Las demás URLs de la web siguen
    en la caché; para dejarlas a todas sin efecto está `invalidar_dominio`.
    """
    caches[CACHE].delete(clave_de_resultado(url, version_activa().numero))


def invalidar_dominio(dominio: str) -> None:
    """Deja sin efecto todos los resultados guardados de un dominio.

    La usan la invalidación manual de la curación y las decisiones de la cola de curación
    (`motor.reputacion.marcar_confirmado`).
    """
    _, creado = InvalidacionDominio.objects.get_or_create(dominio=dominio, defaults={"contador": 1})
    if not creado:
        InvalidacionDominio.objects.filter(dominio=dominio).update(contador=F("contador") + 1)
