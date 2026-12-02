"""Agrupación de análisis en campañas (tarea 47).

Un análisis entra a una campaña solo si es Ten cuidado o superior y trae alguna pista para
agrupar: una huella de texto, un dominio con patrón de ruta o una marca suplantada. Un
Seguro nunca crea campañas. Se agrupa por huella parecida, por mismo dominio registrable o
por misma marca con el mismo patrón de ruta. Nada de esto guarda texto del ciudadano.

La búsqueda mira solo las campañas activas más recientes, no toda la tabla. El analista
fusiona y separa campañas desde la consola; ambas acciones piden justificación y quedan
en la auditoría.
"""
import logging
from collections import Counter

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F

from analisis.heuristicas import dominio_registrable
from analisis.huella import parecidos
from core.auditoria import registrar_evento
from core.models import TipoEvento
from motor.riesgo import Nivel

from .models import MAX_DOMINIOS_CAMPANA, Campana, ObservacionCampana
from .servicios import _exigir_permiso, _limpiar_motivo

registro = logging.getLogger(__name__)

# Cuántas campañas activas se comparan con cada análisis nuevo.
MAX_CANDIDATAS = 500
PERMISO = "curacion.change_campana"


def puede_agrupar(analisis) -> bool:
    """Seguro no crea campañas; el resto necesita alguna evidencia de agrupación.

    Un análisis sin nivel (un saludo, una foto sin relación, un dominio que no existe sin
    otra evidencia) tampoco: no hay nada sospechoso que agrupar.
    """
    if analisis.nivel is None or analisis.nivel < Nivel.TEN_CUIDADO:
        return False
    return bool(
        analisis.huella is not None
        or (analisis.dominio and analisis.patron_ruta)
        or analisis.marca_suplantada
    )


def _registrable(dominio):
    return dominio_registrable(dominio) if dominio else ""


def _es_de_la_campana(campana, analisis) -> bool:
    if parecidos(campana.huella, analisis.huella):
        return True
    registrable = _registrable(analisis.dominio)
    if registrable and any(_registrable(d) == registrable for d in campana.dominios):
        return True
    return bool(
        analisis.marca_suplantada
        and analisis.marca_suplantada == campana.marca
        and analisis.patron_ruta
        and analisis.patron_ruta == campana.patron_ruta
    )


def buscar(analisis):
    """La campaña activa más reciente a la que pertenece el análisis, o None."""
    candidatas = Campana.objects.activas().order_by("-ultima_observacion")[:MAX_CANDIDATAS]
    return next((c for c in candidatas if _es_de_la_campana(c, analisis)), None)


def _nombre(campana):
    base = campana.marca or (_registrable(campana.dominios[0]) if campana.dominios else "")
    return f"{base or 'Sin marca'} {campana.primera_observacion:%Y-%m} n.º {campana.pk}"[:80]


@transaction.atomic
def asignar(analisis):
    """Mete el análisis en una campaña existente o crea una. Devuelve la campaña o None."""
    if not puede_agrupar(analisis):
        return None
    if ObservacionCampana.objects.filter(analisis=analisis).exists():
        return None
    campana = buscar(analisis)
    if campana is None:
        campana = Campana.objects.create(
            marca=analisis.marca_suplantada,
            dominios=[analisis.dominio] if analisis.dominio else [],
            primera_observacion=analisis.fecha, ultima_observacion=analisis.fecha,
            volumen=1, huella=analisis.huella, patron_ruta=analisis.patron_ruta,
        )
        campana.nombre = _nombre(campana)
        campana.save(update_fields=["nombre"])
    else:
        _sumar(campana, analisis)
    ObservacionCampana.objects.create(campana=campana, analisis=analisis, fecha=analisis.fecha)
    return campana


def _sumar(campana, analisis):
    dominios = list(campana.dominios)
    if (
        analisis.dominio and analisis.dominio not in dominios
        and len(dominios) < MAX_DOMINIOS_CAMPANA
    ):
        dominios.append(analisis.dominio)
    campana.dominios = dominios
    campana.marca = campana.marca or analisis.marca_suplantada
    if campana.huella is None:
        campana.huella = analisis.huella
    campana.patron_ruta = campana.patron_ruta or analisis.patron_ruta
    campana.primera_observacion = min(campana.primera_observacion, analisis.fecha)
    campana.ultima_observacion = max(campana.ultima_observacion, analisis.fecha)
    campana.volumen = F("volumen") + 1
    campana.save()
    campana.refresh_from_db()


def al_guardar_analisis(sender, instance, created, raw=False, **kwargs):
    """Señal post_save de Analisis. Un fallo aquí nunca debe romper el análisis."""
    if raw or not created:
        return
    try:
        asignar(instance)
    except Exception:  # noqa: BLE001
        registro.exception("No se pudo agrupar el análisis %s en una campaña", instance.pk)


def _recalcular(campana):
    """Rehace los datos de la campaña a partir de sus observaciones."""
    analisis = [
        o.analisis for o in campana.observaciones.select_related("analisis").order_by("fecha")
    ]
    campana.volumen = len(analisis)
    if not analisis:
        campana.dominios = []
        campana.save()
        return
    fechas = [a.fecha for a in analisis]
    campana.primera_observacion, campana.ultima_observacion = min(fechas), max(fechas)
    dominios = list(dict.fromkeys(a.dominio for a in analisis if a.dominio))
    campana.dominios = dominios[:MAX_DOMINIOS_CAMPANA]
    marcas = Counter(a.marca_suplantada for a in analisis if a.marca_suplantada)
    campana.marca = marcas.most_common(1)[0][0] if marcas else ""
    huellas = [a.huella for a in analisis if a.huella is not None]
    if campana.huella is None or not any(parecidos(campana.huella, h) for h in huellas):
        campana.huella = huellas[0] if huellas else None
    patrones = [a.patron_ruta for a in analisis if a.patron_ruta]
    if campana.patron_ruta not in patrones:
        campana.patron_ruta = patrones[0] if patrones else ""
    campana.save()


def _auditar(usuario, justificacion, detalle, campana):
    try:
        registrar_evento(
            TipoEvento.DECISION_CURACION, usuario=usuario,
            objeto=f"curacion.Campana:{campana.pk}", motivo=justificacion, detalle=detalle,
        )
    except ValueError:
        raise ValidationError(
            "La justificación no puede llevar enlaces ni direcciones IP."
        ) from None


def fusionar(*, origen, destino, justificacion, usuario):
    """Pasa todas las observaciones de `origen` a `destino` y deja `origen` como fusionada."""
    _exigir_permiso(usuario, PERMISO)
    justificacion = _limpiar_motivo(justificacion)
    with transaction.atomic():
        origen = Campana.objects.select_for_update().get(pk=origen.pk)
        destino = Campana.objects.select_for_update().get(pk=destino.pk)
        if origen.pk == destino.pk:
            raise ValidationError("Elige una campaña distinta.")
        if origen.fusionada_en_id or destino.fusionada_en_id:
            raise ValidationError("Una campaña ya fusionada no se vuelve a fusionar.")
        movidas = origen.observaciones.update(campana=destino)
        _auditar(usuario, justificacion, {
            "accion": "fusionar_campanas", "origen": origen.pk, "destino": destino.pk,
            "observaciones": movidas,
        }, destino)
        origen.fusionada_en = destino
        _recalcular(origen)
        _recalcular(destino)
    return destino


def separar(*, campana, analisis_ids, justificacion, usuario):
    """Saca los análisis elegidos a una campaña nueva. Devuelve la campaña nueva."""
    _exigir_permiso(usuario, PERMISO)
    justificacion = _limpiar_motivo(justificacion)
    with transaction.atomic():
        campana = Campana.objects.select_for_update().get(pk=campana.pk)
        if campana.fusionada_en_id:
            raise ValidationError("Esta campaña ya se fusionó en otra.")
        elegidas = campana.observaciones.filter(analisis_id__in=list(analisis_ids))
        cantidad = elegidas.count()
        if not cantidad:
            raise ValidationError("Elige al menos un envío de esta campaña.")
        if cantidad >= campana.observaciones.count():
            raise ValidationError("Deja al menos un envío en la campaña original.")
        nueva = Campana.objects.create()
        elegidas.update(campana=nueva)
        _recalcular(campana)
        _recalcular(nueva)
        nueva.nombre = _nombre(nueva)
        nueva.save(update_fields=["nombre"])
        _auditar(usuario, justificacion, {
            "accion": "separar_campana", "origen": campana.pk, "destino": nueva.pk,
            "observaciones": cantidad,
        }, nueva)
    return nueva
