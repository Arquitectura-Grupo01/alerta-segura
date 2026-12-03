"""Registro de cada análisis.

Cada dato que las estadísticas van a filtrar tiene su propio campo: lo que queda dentro
de un JSON no se puede agrupar después sin migrar. No se guarda la IP, el texto que pegó
la persona ni una imagen, y de cada fuente externa solo su estado, nunca su respuesta.

Desde el 2026-12-03 la dirección completa de cada enlace se guarda en `Direccion`, de
cualquier nivel, y solo la ve un administrador (docs/decisiones.md). La forma mínima de
`Analisis.url` sigue igual: es la que usan la curación, las campañas y las exportaciones
normales.
"""

import hashlib
import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone

from motor.estado import NOMBRE_ESTADO, Estado
from motor.riesgo import Nivel

# Clase CSS e ícono de un resultado sin nivel: no usa ningún color de riesgo.
NIVEL_NEUTRO = "neutro"
# Una dirección más larga se guarda cortada y lo dice `Direccion.recortada`. El enlace que
# pega la persona no pasa de 2048 caracteres; el destino de una redirección puede ser mayor.
LARGO_MAXIMO_DIRECCION = 8192
PERMISO_DIRECCION = "analisis.ver_direccion_completa"


def huella_de_texto(texto: str) -> str:
    """SHA-256 del texto exacto. Igual que `motor.reputacion.huella`, sin importar de motor."""
    return hashlib.sha256(texto.encode("utf-8", "surrogatepass")).hexdigest()


class Direccion(models.Model):
    """Una dirección exacta, guardada una sola vez aunque llegue muchas veces.

    Es la que pegó la persona o salió de una captura, un QR o un texto (la recibida), o la
    web donde terminó el enlace después de las redirecciones (la final). Se guarda completa,
    con sus parámetros, porque puede traer el token o el DNI de una víctima: solo la ve quien
    tiene el permiso `ver_direccion_completa` de `Analisis`, que es del administrador. Se
    muestra como texto, nunca como enlace. Se borra con el último análisis que la usa
    (`curacion.retencion`).
    """

    # SHA-256 del texto guardado: identifica la dirección exacta.
    huella = models.CharField(max_length=64, unique=True)
    url = models.TextField()
    recortada = models.BooleanField(default=False)
    # Host en minúsculas, sin puerto, para filtrar sin leer la dirección.
    dominio = models.CharField(max_length=255, db_index=True)
    # Forma de la ruta sin tramos que identifiquen a alguien (`analisis.huella.patron_de_ruta`).
    patron = models.CharField(max_length=120, blank=True)
    # Huella de la forma normalizada (sin fragmento, usuario ni parámetros de rastreo), la
    # misma que `Analisis.huella_url` y la clave de la caché. Junta las direcciones que solo
    # difieren en eso.
    huella_normalizada = models.CharField(max_length=64, blank=True, db_index=True)
    creada = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "dirección"
        verbose_name_plural = "direcciones"

    def __str__(self):
        return self.dominio


class Analisis(models.Model):
    class Tipo(models.TextChoices):
        ENLACE = "enlace", "Enlace"
        CAPTURA = "captura", "Captura"
        QR = "qr", "Código QR"
        TEXTO = "texto", "Texto"

    # Identificador de la página de resultado. Es aleatorio para que nadie adivine el de otro.
    publico = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    # Cuándo se hizo la consulta.
    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    # Cuándo se calculó el resultado. Es anterior a `fecha` si vino de la caché.
    fecha_analisis = models.DateTimeField(default=timezone.now)
    tipo_entrada = models.CharField(max_length=10, choices=Tipo.choices, db_index=True)
    # Web donde termina el enlace.
    dominio = models.CharField(max_length=255, db_index=True)
    # Web del enlace que pegó la persona, si el destino está en otra.
    dominio_origen = models.CharField(max_length=255, blank=True)
    # Redirecciones seguidas; vacío si no se pudo llegar al destino.
    redirecciones = models.PositiveSmallIntegerField(null=True, blank=True)
    # Solo con Peligroso o Peligro alto, y en su forma mínima (`core.enmascarado.
    # url_para_guardar`): los valores de los parámetros y los tramos que parecen datos de
    # una persona quedan como [DATO]. El análisis usó la dirección completa.
    url = models.CharField(max_length=2100, blank=True)
    # SHA-256 de la dirección completa (`motor.reputacion.huella`), con la misma regla que
    # `url`. Con ella la curación confirma la dirección exacta sin guardarla.
    huella_url = models.CharField(max_length=64, blank=True)
    # Vacío cuando el análisis no permite dar un nivel: una entrada sin relación con
    # estafas, un dominio que no existe o una página que no responde, sin evidencia de
    # riesgo (`motor.estado.nivel_visible`). Las estadísticas de riesgo no lo cuentan.
    nivel = models.PositiveSmallIntegerField(
        "veredicto", choices=[(nivel.value, nivel.texto) for nivel in Nivel], db_index=True,
        null=True, blank=True,
    )
    # Qué se pudo analizar, con los códigos de `motor.estado.Estado`.
    estado = models.CharField(
        max_length=16, choices=[(estado.value, NOMBRE_ESTADO[estado]) for estado in Estado],
        default=Estado.COMPLETO.value, db_index=True,
    )
    puntaje = models.PositiveSmallIntegerField()
    cobertura = models.FloatField()
    version_reglas = models.CharField(max_length=20)
    senales = models.JSONField(default=dict)
    pesos = models.JSONField(default=dict)
    reglas = models.JSONField(default=list)
    # Una entrada por fuente consultada: nombre, título y estado.
    fuentes = models.JSONField(default=list)
    # Nombre de la marca del catálogo que imita, si imita a una.
    marca_suplantada = models.CharField(max_length=100, blank=True)
    # Clave de `motor.modalidades` que sugieren las palabras de la dirección. Es una pista.
    modalidad = models.CharField(max_length=40, blank=True)
    desde_cache = models.BooleanField(default=False)
    # Queda vacío hasta el registro estadístico.
    departamento = models.CharField(max_length=40, blank=True)
    # Captura, QR o texto del que salió este enlace. Vacío en un enlace pegado.
    origen = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE, related_name="enlaces"
    )
    # Huella del texto ya enmascarado (`analisis.huella.simhash`), para agrupar campañas
    # sin guardar el texto. Vacía en un enlace.
    huella = models.BigIntegerField(null=True, blank=True, db_index=True)
    # Forma de la ruta del enlace sin tramos que identifiquen a alguien. Como la URL, solo
    # con Peligroso o Peligro alto: sirve para agrupar campañas.
    patron_ruta = models.CharField(max_length=120, blank=True)
    # Solo códigos, nunca el texto ni la imagen. De una captura, un QR o un texto: las
    # categorías encontradas, el estado del modelo local y el tipo de QR. De un enlace:
    # cómo terminó el intento de abrirlo, la plataforma y lo que se vio en la página.
    contenido = models.JSONField(default=dict, blank=True)
    # La dirección completa que se analizó y la de destino (ver `Direccion`). Vacías en una
    # captura, un QR o un texto, que guardan sus enlaces como filas propias, y en los
    # análisis anteriores al 2026-12-03.
    direccion_recibida = models.ForeignKey(
        Direccion, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    direccion_final = models.ForeignKey(
        Direccion, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )

    class Meta:
        verbose_name = "análisis"
        verbose_name_plural = "análisis"
        ordering = ["-fecha"]
        permissions = [
            ("ver_direccion_completa", "Puede ver la dirección completa de un enlace"),
        ]
        indexes = [
            # Las consultas de la persona (sin origen) por fecha: el total, la serie por día
            # y la comparación de períodos de la consola leen solo estas filas.
            models.Index(
                fields=["fecha"], name="analisis_consulta_fecha",
                condition=Q(origen__isnull=True),
            ),
            # El explorador y cada sección de la consola filtran por tipo y período.
            models.Index(fields=["tipo_entrada", "fecha"], name="analisis_tipo_fecha"),
            # Entidades suplantadas por período, sin recorrer las filas sin marca.
            models.Index(
                fields=["marca_suplantada", "fecha"], name="analisis_marca_fecha",
                condition=~Q(marca_suplantada=""),
            ),
        ]

    def __str__(self):
        return f"{self.dominio} ({self.get_nivel_display() or self.estado})"

    @property
    def nivel_clave(self) -> str:
        """Nombre corto del nivel para clases CSS e íconos, como `Nivel.clave`."""
        return Nivel(self.nivel).clave if self.nivel is not None else NIVEL_NEUTRO

    def save(self, *args, **kwargs):
        # La regla vive en el modelo para que ningún camino guarde la URL de un resultado leve.
        if self.nivel is None or self.nivel < Nivel.PELIGROSO:
            self.url = ""
            self.huella_url = ""
            self.patron_ruta = ""
        super().save(*args, **kwargs)
