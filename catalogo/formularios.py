"""Formularios de la consola del catálogo. Las reglas de fondo viven en servicios.py."""
from django import forms
from django.utils import timezone

from .models import CanalOficial, DominioOficial, Marca

MAX_MOTIVO = 200


def _motivo():
    return forms.CharField(
        label="Motivo", max_length=MAX_MOTIVO, widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Queda en el historial y en la auditoría. Sin enlaces, IP ni datos personales.",
    )


class FormularioMarcaNueva(forms.Form):
    nombre = forms.CharField(label="Nombre", max_length=150)
    tipo = forms.ChoiceField(label="Tipo", choices=Marca.Tipo.choices)
    motivo = _motivo()


class FormularioMarca(forms.Form):
    nombre = forms.CharField(label="Nombre", max_length=150)
    tipo = forms.ChoiceField(label="Tipo", choices=Marca.Tipo.choices)
    activa = forms.BooleanField(label="Activa", required=False)
    motivo = _motivo()


class FormularioMotivo(forms.Form):
    motivo = _motivo()


class FormularioSolicitudDominio(forms.Form):
    marca = forms.ModelChoiceField(label="Marca", queryset=Marca.objects.order_by("nombre"))
    dominio = forms.CharField(
        label="Dominio oficial", max_length=253,
        help_text="Solo el dominio, sin https:// ni rutas. Por ejemplo, ejemplo.com.pe.",
    )
    fuente_verificacion = forms.URLField(
        label="Dónde lo verificaste", max_length=500, assume_scheme="https",
        help_text="La página de la propia entidad que muestra este dominio.",
    )
    motivo = _motivo()


class FormularioReemplazo(forms.Form):
    dominio_nuevo = forms.CharField(label="Dominio nuevo", max_length=253)
    fuente_verificacion = forms.URLField(
        label="Dónde lo verificaste", max_length=500, assume_scheme="https",
    )
    motivo = _motivo()


def _codigo():
    return forms.RegexField(
        label="Código de tu autenticador", regex=r"^\d{6}$", max_length=6,
        error_messages={"invalid": "Escribe los 6 dígitos del autenticador."},
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
    )


class FormularioCanal(forms.Form):
    marca = forms.ModelChoiceField(label="Marca", queryset=Marca.objects.order_by("nombre"))
    tipo = forms.ChoiceField(label="Tipo", choices=CanalOficial.Tipo.choices)
    valor = forms.CharField(
        label="Número, app o dirección", max_length=500,
        help_text="Cópialo tal como aparece en la fuente.",
    )
    finalidad = forms.ChoiceField(label="Para qué sirve", choices=CanalOficial.Finalidad.choices)
    etiqueta = forms.CharField(label="Nombre del canal", max_length=120, required=False)
    alcance = forms.CharField(label="Alcance", max_length=80, required=False,
                              help_text="Solo si la fuente lo dice: Lima, Provincias.")
    disponibilidad = forms.CharField(label="Horario", max_length=200, required=False,
                                     help_text="Solo si la fuente lo dice.")
    restricciones = forms.CharField(label="Restricciones", max_length=300, required=False,
                                    help_text="Por ejemplo: solo mensajes, opción 1.")
    fuente_verificacion = forms.URLField(
        label="Página exacta donde lo leíste", max_length=500, assume_scheme="https",
        help_text="Debe estar en una web oficial de la marca o en gob.pe.",
    )
    fecha_verificacion = forms.DateField(
        label="Fecha en que lo leíste", initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    metodo = forms.ChoiceField(label="Cómo se verificó", choices=CanalOficial.Metodo.choices)
    motivo = _motivo()


class FormularioReverificacion(forms.Form):
    fuente_verificacion = forms.URLField(
        label="Página exacta donde lo volviste a leer", max_length=500, assume_scheme="https",
    )
    fecha_verificacion = forms.DateField(
        label="Fecha en que lo leíste", initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    codigo = _codigo()
    motivo = _motivo()


class FormularioLote(forms.Form):
    """Las solicitudes pendientes que el administrador puede aprobar: las que pidió otro."""

    dominios = forms.ModelMultipleChoiceField(
        label="Dominios", required=False, widget=forms.CheckboxSelectMultiple,
        queryset=DominioOficial.objects.none(),
    )
    canales = forms.ModelMultipleChoiceField(
        label="Canales", required=False, widget=forms.CheckboxSelectMultiple,
        queryset=CanalOficial.objects.none(),
    )
    codigo = _codigo()
    motivo = _motivo()

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["dominios"].queryset = DominioOficial.objects.filter(
            estado=DominioOficial.Estado.PENDIENTE
        ).exclude(solicitado_por=usuario).select_related("marca").order_by("marca__nombre")
        self.fields["canales"].queryset = CanalOficial.objects.filter(
            estado=CanalOficial.Estado.PENDIENTE
        ).exclude(solicitado_por=usuario).select_related("marca").order_by("marca__nombre")
        self.fields["dominios"].label_from_instance = lambda d: f"{d.marca.nombre}: {d.dominio}"
        self.fields["canales"].label_from_instance = (
            lambda c: f"{c.marca.nombre}: {c.valor} ({c.get_finalidad_display()}), "
                      f"fuente {c.fuente_verificacion}"
        )


class FormularioAprobacion(forms.Form):
    codigo = forms.RegexField(
        label="Código de tu autenticador", regex=r"^\d{6}$", max_length=6,
        error_messages={"invalid": "Escribe los 6 dígitos del autenticador."},
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
        help_text="Aprobar un dominio oficial pide el código otra vez. Si acabas de "
                  "ingresar, espera a que la app muestre un código nuevo.",
    )
    motivo = _motivo()

