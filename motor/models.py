"""Base de reputación propia: lo que Alerta Segura sabe de una web por sus propios medios.

Guarda solo señales propias: las heurísticas de la dirección, la fecha de registro que
da el registro público (RDAP), si imita a una marca del catálogo, si un analista confirmó
el fraude y cuántos reportes recibió. Nada de lo que responde una fuente externa entra
aquí, ni siquiera el nivel, que se calcula con ellas: sus términos lo prohíben y esta
base es el activo de datos del proyecto.

Un reporte ciudadano solo suma a su contador. El motor de riesgo no lee los contadores,
así que ningún reporte cambia un nivel.

Aquí también viven las versiones de reglas del motor de riesgo (`VersionReglas`).
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class Reputacion(models.Model):
    """Señales propias acumuladas de una web o de una dirección exacta."""

    class Tipo(models.TextChoices):
        DOMINIO = "dominio", "Web"
        URL = "url", "Dirección exacta"

    tipo = models.CharField(max_length=7, choices=Tipo.choices)
    # El dominio, o el SHA-256 de la dirección normalizada: la dirección puede traer el
    # token de una víctima y no se guarda en claro.
    clave = models.CharField(max_length=253)
    dominio = models.CharField(max_length=253, db_index=True)
    primera_vez = models.DateTimeField(default=timezone.now)
    ultima_vez = models.DateTimeField(default=timezone.now)
    analisis = models.PositiveIntegerField(default=0)
    # Códigos de `analisis.heuristicas` vistos alguna vez.
    heuristicas = models.JSONField(default=list)
    # Fecha de registro según RDAP. Nunca la que informa una fuente externa.
    registrado = models.DateField(null=True, blank=True)
    # El valor más alto de suplantación de marca visto, de 0 a 100.
    marca = models.PositiveSmallIntegerField(null=True, blank=True)
    confirmado_por_analista = models.BooleanField(default=False)
    reportes_estafa = models.PositiveIntegerField(default=0)
    reportes_legitimo = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "reputación"
        verbose_name_plural = "reputación propia"
        constraints = [
            models.UniqueConstraint(fields=["tipo", "clave"], name="reputacion_unica"),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} {self.dominio}"


class VersionAplicada(ValidationError):
    """Se intentó cambiar o borrar una versión de reglas que ya se aplicó."""


# Lo que decide un veredicto. Una versión aplicada no cambia ninguno de estos campos:
# los análisis guardados se vuelven a calcular con ellos.
CAMPOS_DE_REGLAS = (
    "numero", "pesos", "puntos_heuristicas", "umbrales", "aplicables", "cobertura_minima",
    "aporte_maximo_modelo", "suplantacion_minima", "dias_web_nueva", "vigencia_analisis",
)


class VersionReglasQuerySet(models.QuerySet):
    """Cierra los atajos que cambiarían una versión aplicada sin pasar por save()."""

    def update(self, **kwargs):
        # Solo `activa` cambia en bloque: al aplicar una versión, la anterior se apaga.
        if set(kwargs) - {"activa"}:
            raise VersionAplicada("Las versiones de reglas se cambian una por una.")
        return super().update(**kwargs)

    def delete(self):
        if self.filter(aplicada_en__isnull=False).exists():
            raise VersionAplicada("Una versión aplicada no se borra.")
        return super().delete()


class VersionReglas(models.Model):
    """Una versión de pesos, umbrales y pisos del motor de riesgo (tareas 21 y 46).

    Los valores van como JSON y se validan al cargarlos (`motor.versiones`). La versión
    inicial está en `motor.riesgo.VERSION_INICIAL` y se carga con `cargar_reglas`; las
    calibradas viven solo aquí, porque el repo es público y no conviene mostrar los
    umbrales exactos. Una versión aplicada no se edita: se crea otra.
    """

    numero = models.CharField(max_length=20, unique=True)
    # Peso de cada categoría de señales, de 0 a 100. Suman 100.
    pesos = models.JSONField()
    # Puntos de cada grupo de heurísticas de la dirección.
    puntos_heuristicas = models.JSONField()
    # Lista de [límite superior del puntaje, nivel], de menor a mayor.
    umbrales = models.JSONField()
    # Categorías que cuentan para cada tipo de entrada.
    aplicables = models.JSONField()
    cobertura_minima = models.PositiveSmallIntegerField()
    aporte_maximo_modelo = models.PositiveSmallIntegerField()
    suplantacion_minima = models.PositiveSmallIntegerField()
    dias_web_nueva = models.PositiveSmallIntegerField()
    # Lista de [edad menor que estos días o null, horas que vale un análisis sin hallazgos].
    vigencia_analisis = models.JSONField()
    # PROTECT: las cuentas internas se desactivan, no se borran.
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
        related_name="+",
    )
    creada_en = models.DateTimeField(default=timezone.now, editable=False)
    activa = models.BooleanField(default=False)
    # Vacía mientras es candidata. Una vez aplicada, sus reglas no cambian.
    aplicada_en = models.DateTimeField(null=True, blank=True)
    motivo = models.CharField(max_length=200, blank=True)

    objects = VersionReglasQuerySet.as_manager()

    class Meta:
        verbose_name = "versión de reglas"
        verbose_name_plural = "versiones de reglas"
        ordering = ["-creada_en", "-id"]
        constraints = [
            # A lo sumo una activa: la base lo impide aunque dos administradores apliquen
            # a la vez.
            models.UniqueConstraint(
                fields=["activa"], condition=models.Q(activa=True), name="una_version_activa",
            ),
        ]

    def __str__(self):
        return f"Versión {self.numero}"

    @property
    def aplicada(self) -> bool:
        return self.aplicada_en is not None

    def save(self, *args, **kwargs):
        if not self._state.adding:
            guardada = type(self).objects.filter(pk=self.pk).first()
            if guardada is not None and guardada.aplicada and any(
                getattr(guardada, campo) != getattr(self, campo) for campo in CAMPOS_DE_REGLAS
            ):
                raise VersionAplicada("Una versión aplicada no se edita: crea otra.")
            if guardada is not None and guardada.aplicada and not self.aplicada:
                raise VersionAplicada("Una versión aplicada no vuelve a ser candidata.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.aplicada:
            raise VersionAplicada("Una versión aplicada no se borra.")
        return super().delete(*args, **kwargs)
