"""Guía de respuesta: junta lo que escribe cada módulo de contenido y lo valida."""

from core.guia import celular, computadora, comunes
from core.guia.modelo import Accion, Canal, Situacion, problemas

_MODULOS = (comunes, computadora, celular)

SITUACIONES: tuple[Situacion, ...] = tuple(
    sorted((s for m in _MODULOS for s in m.SITUACIONES), key=lambda s: s.orden)
)
ACCIONES: dict[str, Accion] = {a.id: a for m in _MODULOS for a in m.ACCIONES}
CANALES: tuple[Canal, ...] = comunes.CANALES
SITIOS: frozenset[str] = frozenset().union(*(m.SITIOS for m in _MODULOS))


def errores() -> list[str]:
    """Lo que está mal armado en la guía; la prueba exige que salga vacío."""
    repetidas = sum(len(m.ACCIONES) for m in _MODULOS) - len(ACCIONES)
    extra = [f"{repetidas} acciones con id repetido"] if repetidas else []
    return extra + problemas(SITUACIONES, ACCIONES, CANALES, SITIOS)
