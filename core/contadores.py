"""Contadores diarios de eventos sin identificadores (core.models.ContadorDiario).

Sirven para medir lo que no queda en `Analisis`: si se abre la guía del caso, de dónde salió
su redacción, cuánto tardan las respuestas y cuántos 429 se dan. Cada llamada suma 1 al
total del día de Lima. Los eventos y sus valores son una lista cerrada: un valor fuera de
ella levanta ValueError, para que nadie guarde aquí texto de la persona.

Si la base falla, el evento no se cuenta y la solicitud sigue: medir nunca rompe el
servicio. Varias solicitudes a la vez suman sin perder cuentas (UPDATE con F()).
"""

import logging

from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from .models import ContadorDiario

logger = logging.getLogger(__name__)

TRAMOS_SEGUNDOS = ((1, "0-1 s"), (3, "1-3 s"), (8, "3-8 s"), (15, "8-15 s"), (30, "15-30 s"))
MAS_DE_30 = "30 s o más"
TRAMOS = tuple(nombre for _, nombre in TRAMOS_SEGUNDOS) + (MAS_DE_30,)

# Evento: valores que admite. Un conjunto vacío admite solo "".
EVENTOS: dict[str, frozenset[str]] = {
    # Guía del caso (analisis/vistas_caso.py).
    "guia_apertura": frozenset({"clic", "datos", "pago"}),
    "guia_contexto_vencido": frozenset(),
    "guia_respuestas_invalidas": frozenset(),
    "guia_detalle": frozenset(),
    "guia_plan": frozenset({"sospecha", "exposicion", "compromiso"}),
    "guia_plan_canal": frozenset({"con_canal", "sin_canal", "sin_contacto"}),
    "guia_redaccion": frozenset({"modelo", "modelo_cache", "reglas"}),
    "guia_redaccion_motivo": frozenset({
        "apagado", "en_curso", "dormido", "ocupado", "presupuesto", "tiempo_agotado", "fallo",
        "respuesta_invalida",
    }),
    "guia_redaccion_tiempo": frozenset(TRAMOS),
    # Tiempo de servidor de cada análisis, por tipo (analisis/views.py).
    "tiempo_enlace": frozenset(TRAMOS),
    "tiempo_enlace_cache": frozenset(TRAMOS),
    "tiempo_imagen": frozenset(TRAMOS),
    "tiempo_texto": frozenset(TRAMOS),
    # Análisis que no se pudieron hacer porque el proceso estaba ocupado (503).
    "analisis_ocupado": frozenset(),
    # Respuestas 429 del rate limit, por política (core/entrada.py).
    "limite_429": frozenset(POLITICAS := {"analisis", "reportes", "ingreso", "guia", "guia_ia"}),
}


def tramo(segundos: float) -> str:
    """El tramo de tiempo de una duración en segundos."""
    for tope, nombre in TRAMOS_SEGUNDOS:
        if segundos < tope:
            return nombre
    return MAS_DE_30


def sumar(evento: str, valor: str = "", cantidad: int = 1) -> None:
    """Suma `cantidad` al contador de hoy. ValueError si el evento o el valor no existen."""
    permitidos = EVENTOS.get(evento)
    if permitidos is None:
        raise ValueError(f"evento desconocido: {evento!r}")
    if valor and valor not in permitidos:
        raise ValueError(f"valor no permitido para {evento}")
    dia = timezone.localdate()
    try:
        with transaction.atomic():
            filas = ContadorDiario.objects.filter(dia=dia, evento=evento, valor=valor)
            if filas.update(cantidad=F("cantidad") + cantidad):
                return
            try:
                with transaction.atomic():
                    ContadorDiario.objects.create(
                        dia=dia, evento=evento, valor=valor, cantidad=cantidad,
                    )
            except IntegrityError:
                # Otro proceso lo creó entre el UPDATE y el INSERT.
                filas.update(cantidad=F("cantidad") + cantidad)
    except DatabaseError as error:
        logger.warning("No se contó el evento %s: %s", evento, type(error).__name__)
