"""Resumen del catálogo para la consola: lo que está vigente, lo pendiente y lo que vence."""

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from catalogo.models import CanalOficial, DominioOficial, Marca

DIAS_AVISO = 30


def resumen() -> dict:
    hoy = timezone.localdate()
    aprobado = CanalOficial.Estado.APROBADO
    canales = CanalOficial.objects.aggregate(
        vigentes=Count("id", filter=Q(estado=aprobado, revisar_antes__gte=hoy)),
        pendientes=Count("id", filter=Q(estado=CanalOficial.Estado.PENDIENTE)),
        vencidos=Count("id", filter=Q(estado=aprobado, revisar_antes__lt=hoy)),
        por_vencer=Count("id", filter=Q(estado=aprobado, revisar_antes__gte=hoy,
                                        revisar_antes__lt=hoy + timedelta(days=DIAS_AVISO))),
    )
    dominios = DominioOficial.objects.aggregate(
        aprobados=Count("id", filter=Q(estado=DominioOficial.Estado.APROBADO)),
        pendientes=Count("id", filter=Q(estado=DominioOficial.Estado.PENDIENTE)),
    )
    marcas = (
        Marca.objects.filter(activa=True).annotate(
            dominios=Count("dominios_oficiales", filter=Q(
                dominios_oficiales__estado=DominioOficial.Estado.APROBADO),
                           distinct=True),
            canales=Count("canales_oficiales", filter=Q(
                canales_oficiales__estado=aprobado, canales_oficiales__revisar_antes__gte=hoy),
                distinct=True),
        ).order_by("nombre")
    )
    return {
        "marcas": list(marcas),
        "marcas_activas": Marca.objects.filter(activa=True).count(),
        "marcas_sin_canal": sum(1 for m in marcas if not m.canales),
        "canales": canales,
        "dominios": dominios,
        "pendientes_canal": list(CanalOficial.objects.filter(
            estado=CanalOficial.Estado.PENDIENTE).select_related("marca", "solicitado_por")
            .order_by("marca__nombre")[:20]),
        "pendientes_dominio": list(DominioOficial.objects.filter(
            estado=DominioOficial.Estado.PENDIENTE).select_related("marca")
            .order_by("marca__nombre")[:20]),
        "por_vencer": list(CanalOficial.objects.filter(
            estado=aprobado, revisar_antes__lt=hoy + timedelta(days=DIAS_AVISO))
            .select_related("marca").order_by("revisar_antes")[:20]),
        "hoy": hoy,
    }
