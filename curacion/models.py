"""Modelos de curación."""

from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from analisis.models import Analisis


class Resolucion(models.Model):
    """Cómo se resolvió un pendiente en la cola de curación (curacion/servicios.py).

    Queda vacío mientras está pendiente. La justificación se guarda enmascarada.
    """

    decision = models.CharField(max_length=20, blank=True)
    justificacion = models.CharField(max_length=200, blank=True)
    # PROTECT, como la auditoría: las cuentas internas se desactivan, no se borran.
    resuelto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
        related_name="+",
    )
    resuelto_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True


class ReporteDesacuerdo(Resolucion):
    """Lo que una persona dice de un resultado: si era una estafa o si era legítimo.

    Se asocia al análisis y nunca a quien lo envía: no guarda IP, texto libre ni ningún
    identificador. Entra pendiente a la cola de curación y no toca el veredicto, la
    reputación ni la caché, aunque lleguen cientos iguales: así un bot no puede hacer
    pasar una estafa por segura.
    """

    class Tipo(models.TextChoices):
        ERA_ESTAFA = "era_estafa", "Sí era estafa"
        ERA_LEGITIMO = "era_legitimo", "Era legítimo"

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        RESUELTO = "resuelto", "Resuelto"

    # Sin el análisis, el reporte no dice nada: se borra con él.
    analisis = models.ForeignKey(Analisis, on_delete=models.CASCADE, related_name="reportes")
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    fecha = models.DateTimeField(default=timezone.now)

    class Meta(Resolucion.Meta):
        verbose_name = "reporte de desacuerdo"
        verbose_name_plural = "reportes de desacuerdo"
        ordering = ["-fecha"]
        # La cola de curación lee los pendientes por fecha.
        indexes = [models.Index(fields=["estado", "fecha"], name="reporte_estado_fecha")]

    def __str__(self):
        return f"{self.get_tipo_display()} sobre {self.analisis}"


class SolicitudRevision(Resolucion):
    """Pedido del dueño de una web que cree que la marcamos por error.

    Entra pendiente a la misma cola que los reportes de desacuerdo y, como ellos, no
    cambia ningún veredicto por sí solo. No guarda quién lo envía: el mensaje se guarda
    con correos, teléfonos, DNI, cuentas y montos enmascarados.
    """

    MAX_MENSAJE = 1000

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        RESUELTO = "resuelto", "Resuelto"

    dominio = models.CharField(max_length=253)
    mensaje = models.TextField(max_length=MAX_MENSAJE * 2)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    fecha = models.DateTimeField(default=timezone.now)

    class Meta(Resolucion.Meta):
        verbose_name = "pedido de revisión"
        verbose_name_plural = "pedidos de revisión"
        ordering = ["-fecha"]
        indexes = [models.Index(fields=["estado", "fecha"], name="solicitud_estado_fecha")]

    def __str__(self):
        return f"Revisión de {self.dominio}"


# Una campaña sin observaciones en este tiempo figura como inactiva (tarea 47).
DIAS_INACTIVA = 30
MAX_DOMINIOS_CAMPANA = 20


class CampanaQuerySet(models.QuerySet):
    def activas(self, ahora=None):
        """Las que no se fusionaron y vieron un envío en los últimos 30 días."""
        limite = (ahora or timezone.now()) - timedelta(days=DIAS_INACTIVA)
        return self.filter(fusionada_en__isnull=True, ultima_observacion__gte=limite)


class Campana(models.Model):
    """Envíos parecidos que parecen de una misma estafa (curacion/campanas.py).

    No guarda texto: agrupa por huella, dominio, patrón de ruta y marca. El estado
    inactiva no se guarda; se calcula al leer, porque no hay tareas programadas.
    """

    class Estado(models.TextChoices):
        ACTIVA = "activa", "Activa"
        INACTIVA = "inactiva", "Inactiva"
        FUSIONADA = "fusionada", "Fusionada"

    nombre = models.CharField(max_length=80, blank=True)
    marca = models.CharField("marca afectada", max_length=100, blank=True)
    dominios = models.JSONField(default=list, blank=True)
    primera_observacion = models.DateTimeField(default=timezone.now)
    ultima_observacion = models.DateTimeField(default=timezone.now, db_index=True)
    volumen = models.PositiveIntegerField(default=0)
    huella = models.BigIntegerField("huella representativa", null=True, blank=True)
    patron_ruta = models.CharField(max_length=120, blank=True)
    fusionada_en = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="fusionadas",
    )

    objects = CampanaQuerySet.as_manager()

    class Meta:
        verbose_name = "campaña"
        verbose_name_plural = "campañas"
        ordering = ["-ultima_observacion"]

    def __str__(self):
        return self.nombre or f"Campaña {self.pk}"

    def estado_en(self, ahora=None):
        if self.fusionada_en_id is not None:
            return self.Estado.FUSIONADA
        limite = (ahora or timezone.now()) - timedelta(days=DIAS_INACTIVA)
        return self.Estado.ACTIVA if self.ultima_observacion >= limite else self.Estado.INACTIVA

    @property
    def estado(self):
        return self.estado_en()

    @property
    def activa(self):
        return self.estado == self.Estado.ACTIVA


class ObservacionCampana(models.Model):
    """Un análisis dentro de una campaña. Un análisis pertenece a una sola."""

    campana = models.ForeignKey(Campana, on_delete=models.CASCADE, related_name="observaciones")
    analisis = models.OneToOneField(
        Analisis, on_delete=models.CASCADE, related_name="observacion_campana",
    )
    fecha = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "observación de campaña"
        verbose_name_plural = "observaciones de campaña"
        ordering = ["fecha"]

    def __str__(self):
        return f"{self.analisis} en {self.campana}"
