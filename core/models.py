from django.conf import settings
from django.db import models
from django.utils import timezone


class EventoInmutable(Exception):
    """Se intentó editar o borrar un evento de auditoría, que es de solo agregar."""


class TipoEvento(models.TextChoices):
    INICIO_SESION = "inicio_sesion", "Inicio de sesión"
    FALLO_SESION = "fallo_sesion", "Fallo de inicio de sesión"
    BLOQUEO_CUENTA = "bloqueo_cuenta", "Bloqueo de cuenta"
    CAMBIO_CUENTA = "cambio_cuenta", "Cambio de cuenta interna"
    CAMBIO_CATALOGO = "cambio_catalogo", "Cambio de catálogo"
    CAMBIO_REGLAS = "cambio_reglas", "Cambio de reglas"
    DECISION_CURACION = "decision_curacion", "Decisión de curación"
    INVALIDACION = "invalidacion", "Invalidación"
    FALLO_FUENTE = "fallo_fuente", "Fallo de una fuente externa"
    DESTINO_BLOQUEADO = "destino_bloqueado", "Destino bloqueado por anti-SSRF"
    ALERTA_SEGURIDAD = "alerta_seguridad", "Alerta de seguridad"
    PURGA_DATOS = "purga_datos", "Purga de datos vencidos"
    EXPORTACION = "exportacion", "Exportación de datos"


class EventoQuerySet(models.QuerySet):
    """Cierra los atajos que se saltan save() y delete() de la instancia."""

    def update(self, **kwargs):
        raise EventoInmutable("Los eventos de auditoría no se editan.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise EventoInmutable("Los eventos de auditoría no se editan.")

    def bulk_create(self, objs, *args, **kwargs):
        # update_conflicts convierte el INSERT en un UPSERT que edita eventos existentes.
        if kwargs.get("update_conflicts"):
            raise EventoInmutable("Los eventos de auditoría no se editan.")
        return super().bulk_create(objs, *args, **kwargs)

    def delete(self):
        raise EventoInmutable("Los eventos de auditoría no se borran.")

    def purgar_lote(self, antes_de, lote) -> int:
        """Borra hasta `lote` eventos anteriores a `antes_de` y devuelve cuántos borró.

        Es la única vía para borrar eventos, y la usa solo la purga por vencimiento de
        core/retencion.py, que deja su propio evento. Ninguna vista la llama.
        """
        vencidos = self.filter(fecha__lt=antes_de).order_by("fecha", "id")
        ids = list(vencidos.values_list("pk", flat=True)[:lote])
        if not ids:
            return 0
        # Borrado directo en SQL, sin pasar por delete(), que está cerrado a propósito.
        vencidos = models.QuerySet(model=self.model, using=self.db).filter(pk__in=ids)
        return vencidos._raw_delete(using=self.db)


class EventoAuditoria(models.Model):
    """Registro de solo agregar de lo que pasó en la plataforma.

    Nunca guarda la IP del ciudadano, textos ni URLs completas. Los eventos se
    crean con core.auditoria.registrar_evento, que valida esos campos.
    """

    fecha = models.DateTimeField(default=timezone.now, editable=False, db_index=True)
    tipo = models.CharField(max_length=30, choices=TipoEvento.choices, db_index=True)
    # PROTECT: borrar o anular la cuenta cambiaría eventos ya escritos. Las cuentas
    # internas se desactivan, no se borran.
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
        related_name="+",
    )
    # Qué se tocó, por ejemplo "catalogo.Dominio:42". Solo un identificador.
    objeto = models.CharField(max_length=100, blank=True)
    motivo = models.CharField(max_length=200, blank=True)
    detalle = models.JSONField(default=dict, blank=True)

    objects = EventoQuerySet.as_manager()

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "evento de auditoría"
        verbose_name_plural = "eventos de auditoría"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise EventoInmutable("Los eventos de auditoría no se editan.")
        # Sin force_insert, un objeto nuevo con el id de un evento existente haría un
        # UPDATE y lo sobrescribiría. Así falla por id duplicado.
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise EventoInmutable("Los eventos de auditoría no se borran.")

    def __str__(self):
        return f"{self.fecha:%Y-%m-%d %H:%M} {self.tipo}"


class InvalidacionDominio(models.Model):
    """Cuántas veces se invalidaron los resultados guardados de un dominio.

    Cada resultado de la caché anota el contador de sus dominios al guardarse. Subirlo
    deja sin efecto todos los resultados de ese dominio sin recorrer la caché. Va en una
    tabla y no en la caché: si el contador volviera a cero, porque venció o porque la
    tabla de caché borró filas, reaparecerían los resultados invalidados.
    """

    dominio = models.CharField(max_length=255, unique=True)
    contador = models.PositiveIntegerField(default=0)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "invalidación de dominio"
        verbose_name_plural = "invalidaciones de dominio"

    def __str__(self):
        return f"{self.dominio}: {self.contador}"


class ContadorDiario(models.Model):
    """Cuántas veces pasó algo en un día de Lima, para lo que no deja otra huella.

    Lo usan la guía del caso, los tiempos de respuesta y los 429 (core/contadores.py). Solo
    guarda totales: ni quién, ni qué respondió, ni un identificador que una un evento con
    otro. `evento` y `valor` salen de una lista cerrada, nunca de lo que mandó la persona.
    """

    dia = models.DateField()
    evento = models.CharField(max_length=40)
    valor = models.CharField(max_length=40, blank=True, default="")
    cantidad = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "contador diario"
        verbose_name_plural = "contadores diarios"
        constraints = [
            models.UniqueConstraint(fields=["dia", "evento", "valor"], name="contador_unico"),
        ]
        indexes = [models.Index(fields=["evento", "dia"], name="contador_evento_dia")]

    def __str__(self):
        return f"{self.dia} {self.evento} {self.valor}: {self.cantidad}"
