"""Modelos del catálogo de marcas y canales oficiales."""

from datetime import date, datetime, timedelta

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

# Un canal oficial se vuelve a revisar a los 180 días de verificado. Pasada esa fecha deja
# de mostrarse como confirmado: un número de atención cambia sin aviso y uno viejo puede
# terminar en manos de otro.
DIAS_DE_VIGENCIA_CANAL = 180

validar_dominio = RegexValidator(
    regex=r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$",
    message="Ingresa un dominio válido, sin https:// ni rutas.",
)


class Marca(models.Model):
    class Tipo(models.TextChoices):
        BANCO = "banco", "Banco"
        BILLETERA = "billetera", "Billetera digital"
        CAJA = "caja", "Caja municipal o rural"
        FINANCIERA = "financiera", "Financiera"
        FINTECH = "fintech", "Fintech o empresa de pagos"
        AFP = "afp", "AFP"
        ESTADO = "estado", "Entidad pública"
        SERVICIO = "servicio", "Empresa de servicios"
        GREMIO = "gremio", "Gremio o línea compartida"
        OTRO = "otro", "Otro"

    class Supervision(models.TextChoices):
        # Figura en un directorio oficial de entidades supervisadas, leído en
        # `fuente_registro` el día `fecha_registro`.
        SUPERVISADA = "supervisada", "Figura en un directorio oficial de supervisadas"
        NO_VERIFICADA = "no_verificada", "Supervisión no verificada"
        NO_APLICA = "no_aplica", "No es una entidad financiera"

    nombre = models.CharField(max_length=150, unique=True)
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    activa = models.BooleanField(default=True)
    creada_en = models.DateTimeField(default=timezone.now)
    # Identificador estable para la guía, el modelo de lenguaje y la carga del catálogo. El
    # nombre puede cambiar; la clave no. Vacía en las marcas anteriores a la guía.
    clave = models.SlugField(max_length=60, unique=True, null=True, blank=True)
    supervision = models.CharField(
        max_length=15, choices=Supervision.choices, default=Supervision.NO_VERIFICADA,
    )
    fuente_registro = models.URLField(max_length=500, blank=True)
    fecha_registro = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "marca"
        verbose_name_plural = "marcas"

    def __str__(self):
        return self.nombre


class DominioOficial(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de aprobación"
        APROBADO = "aprobado", "Aprobado"
        RECHAZADO = "rechazado", "Rechazado"
        RETIRADO = "retirado", "Retirado"

    marca = models.ForeignKey(
        Marca,
        on_delete=models.PROTECT,
        related_name="dominios_oficiales",
    )
    dominio = models.CharField(
        max_length=253,
        unique=True,
        validators=[validar_dominio],
    )
    fuente_verificacion = models.URLField(max_length=500)
    fecha_verificacion = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(
        max_length=15,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )
    creado_en = models.DateTimeField(default=timezone.now)

    solicitado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="dominios_solicitados",
        null=True,
        blank=True,
    )

    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="dominios_aprobados",
        null=True,
        blank=True,
    )

    aprobado_en = models.DateTimeField(
        null=True,
        blank=True,
    )

    reemplaza_a = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="solicitudes_reemplazo",
        null=True,
        blank=True,
        help_text="Dominio oficial anterior que será reemplazado.",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["reemplaza_a"],
                condition=models.Q(
                    estado="pendiente",
                    reemplaza_a__isnull=False,
                ),
                name="unico_reemplazo_pendiente",
            ),
        ]

    def __str__(self):
        return self.dominio


class CanalQuerySet(models.QuerySet):
    def vigentes(self, hoy=None):
        """Los que se muestran como confirmados: aprobados, activos y sin vencer."""
        hoy = hoy or timezone.localdate()
        return self.filter(
            estado=CanalOficial.Estado.APROBADO, activo=True, marca__activa=True,
            revisar_antes__gte=hoy,
        )


class CanalOficial(models.Model):
    """Un teléfono, WhatsApp, app o web de una marca, con su finalidad y su fuente.

    Lo muestra la guía y el resultado, nunca el modelo de lenguaje: el modelo no escribe
    números ni enlaces. Un canal nuevo queda pendiente hasta que otro administrador lo
    apruebe con su TOTP (catalogo/servicios.py), y deja de mostrarse en `revisar_antes`.
    """

    class Tipo(models.TextChoices):
        WEB = "web", "Sitio web"
        APP = "app", "Aplicación móvil"
        TELEFONO = "telefono", "Teléfono"
        WHATSAPP = "whatsapp", "WhatsApp"
        REPORTE = "reporte", "Canal para reportar fraude"

    class Finalidad(models.TextChoices):
        FRAUDE = "fraude", "Reportar un fraude u operación no reconocida"
        BLOQUEO = "bloqueo", "Bloquear tarjetas, cuentas o accesos"
        SOPORTE = "soporte", "Atención y consultas"
        RECLAMO = "reclamo", "Reclamos"

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de aprobación"
        APROBADO = "aprobado", "Aprobado"
        RECHAZADO = "rechazado", "Rechazado"
        RETIRADO = "retirado", "Retirado"

    class Metodo(models.TextChoices):
        # Quién leyó el dato en la fuente. Ninguno se publica sin la aprobación de un segundo
        # administrador.
        LECTURA = "lectura", "Leído en la fuente oficial por el equipo de desarrollo"
        MANUAL = "manual", "Verificado a mano por una persona del equipo"

    marca = models.ForeignKey(
        Marca,
        on_delete=models.PROTECT,
        related_name="canales_oficiales",
    )
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    valor = models.CharField(max_length=500)
    fuente_verificacion = models.URLField(max_length=500)
    fecha_verificacion = models.DateTimeField(null=True, blank=True)
    # Lo mantienen los servicios: True solo mientras el canal está aprobado.
    activo = models.BooleanField(default=False)
    finalidad = models.CharField(
        max_length=10, choices=Finalidad.choices, default=Finalidad.SOPORTE,
    )
    # Lo que ve la persona junto al número, por ejemplo «Banca por teléfono».
    etiqueta = models.CharField(max_length=120, blank=True)
    # Solo lo que dice la fuente: «Lima», «Provincias», «24 horas», «solo mensajes».
    alcance = models.CharField(max_length=80, blank=True)
    disponibilidad = models.CharField(max_length=200, blank=True)
    restricciones = models.CharField(max_length=300, blank=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    metodo = models.CharField(max_length=10, choices=Metodo.choices, default=Metodo.LECTURA)
    revisar_antes = models.DateField(null=True, blank=True)
    solicitado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="canales_solicitados",
        null=True, blank=True,
    )
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="canales_aprobados",
        null=True, blank=True,
    )
    aprobado_en = models.DateTimeField(null=True, blank=True)

    objects = CanalQuerySet.as_manager()

    class Meta:
        ordering = ["marca", "finalidad", "tipo"]
        verbose_name = "canal oficial"
        verbose_name_plural = "canales oficiales"
        constraints = [
            # La carga del catálogo se puede repetir sin duplicar canales.
            models.UniqueConstraint(
                fields=["marca", "tipo", "valor", "finalidad"], name="canal_unico",
            ),
        ]

    def __str__(self):
        return f"{self.marca.nombre} - {self.get_tipo_display()}"

    @property
    def vencido(self) -> bool:
        return self.revisar_antes is None or self.revisar_antes < timezone.localdate()

    @staticmethod
    def vence_desde(fecha) -> date:
        """La fecha de revisión de un dato verificado en `fecha` (fecha o fecha y hora)."""
        dia = timezone.localdate(fecha) if isinstance(fecha, datetime) else fecha
        return dia + timedelta(days=DIAS_DE_VIGENCIA_CANAL)


class HistorialCanal(models.Model):
    """Estado anterior de un canal oficial, antes de cada cambio."""

    class Accion(models.TextChoices):
        SOLICITUD = "solicitud", "Solicitud"
        APROBACION = "aprobacion", "Aprobación"
        RECHAZO = "rechazo", "Rechazo"
        RETIRO = "retiro", "Retiro"
        REVERIFICACION = "reverificacion", "Nueva verificación"

    canal = models.ForeignKey(CanalOficial, on_delete=models.PROTECT, related_name="historial")
    valor = models.CharField(max_length=500)
    finalidad = models.CharField(max_length=10, choices=CanalOficial.Finalidad.choices)
    estado = models.CharField(max_length=10, choices=CanalOficial.Estado.choices)
    fuente_verificacion = models.URLField(max_length=500)
    fecha_verificacion = models.DateTimeField(null=True, blank=True)
    revisar_antes = models.DateField(null=True, blank=True)
    accion = models.CharField(max_length=15, choices=Accion.choices)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+",
    )
    fecha = models.DateTimeField(default=timezone.now)
    motivo = models.CharField(max_length=200)

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "historial de canal"
        verbose_name_plural = "historial de canales"

    def __str__(self):
        return f"{self.valor} - {self.accion}"


class VarianteObservada(models.Model):
    marca = models.ForeignKey(
        Marca,
        on_delete=models.PROTECT,
        related_name="variantes_observadas",
    )
    dominio = models.CharField(
        max_length=253,
        unique=True,
        validators=[validar_dominio],
    )
    primera_observacion = models.DateTimeField(default=timezone.now)
    confirmada = models.BooleanField(default=False)

    class Meta:
        ordering = ["-primera_observacion"]
        verbose_name = "variante observada"
        verbose_name_plural = "variantes observadas"

    def __str__(self):
        return self.dominio


"Historial de cambios de marcas y dominios oficiales, para auditoría y trazabilidad."


class HistorialMarca(models.Model):
    """Conserva una versión anterior de una marca."""

    class Accion(models.TextChoices):
        CREACION = "creacion", "Creación"
        MODIFICACION = "modificacion", "Modificación"
        RESTAURACION = "restauracion", "Restauración"

    marca = models.ForeignKey(
        Marca,
        on_delete=models.PROTECT,
        related_name="historial",
    )
    nombre = models.CharField(max_length=150)
    tipo = models.CharField(max_length=20, choices=Marca.Tipo.choices)
    activa = models.BooleanField()
    # Datos de registro anteriores; vacíos en el historial previo a la guía personalizada.
    clave = models.CharField(max_length=60, blank=True)
    supervision = models.CharField(max_length=15, blank=True)
    fuente_registro = models.URLField(max_length=500, blank=True)

    accion = models.CharField(
        max_length=15,
        choices=Accion.choices,
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    fecha = models.DateTimeField(default=timezone.now)
    motivo = models.CharField(max_length=200)

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "historial de marca"
        verbose_name_plural = "historial de marcas"

    def __str__(self):
        return f"{self.marca.nombre} - {self.accion}"


class HistorialDominio(models.Model):
    """Conserva el estado anterior de un dominio oficial."""

    class Accion(models.TextChoices):
        MODIFICACION = "modificacion", "Modificación"
        RESTAURACION = "restauracion", "Restauración"
        APROBACION = "aprobacion", "Aprobación"
        RECHAZO = "rechazo", "Rechazo"

    dominio_oficial = models.ForeignKey(
        DominioOficial,
        on_delete=models.PROTECT,
        related_name="historial",
    )

    dominio = models.CharField(max_length=253)
    fuente_verificacion = models.URLField(max_length=500)
    fecha_verificacion = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(
        max_length=15,
        choices=DominioOficial.Estado.choices,
    )

    solicitado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    aprobado_en = models.DateTimeField(null=True, blank=True)

    accion = models.CharField(
        max_length=15,
        choices=Accion.choices,
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    fecha = models.DateTimeField(default=timezone.now)
    motivo = models.CharField(max_length=200)

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "historial de dominio"
        verbose_name_plural = "historial de dominios"

    def __str__(self):
        return f"{self.dominio} - {self.accion}"
