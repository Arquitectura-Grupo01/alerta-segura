"""Formularios de la consola de curación. La validación de fondo vive en servicios.py."""
from django import forms

from analisis.models import Analisis
from analisis.normalizacion import LARGO_MAXIMO
from core.auditoria import MAX_LARGO_MOTIVO

from .models import Campana, ObservacionCampana
from .servicios import Alcance, Decision


class FormularioInvalidacion(forms.Form):
    alcance = forms.ChoiceField(
        label="Qué invalidar", choices=Alcance.choices, initial=Alcance.DOMINIO,
        widget=forms.RadioSelect,
    )
    valor = forms.CharField(
        label="Enlace o dominio", max_length=LARGO_MAXIMO,
        widget=forms.TextInput(attrs={"spellcheck": "false", "autocomplete": "off"}),
    )
    motivo = forms.CharField(
        label="Motivo", max_length=MAX_LARGO_MOTIVO,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Queda en la auditoría. Sin enlaces, IP ni datos personales.",
    )


class FormularioDecision(forms.Form):
    decision = forms.ChoiceField(
        label="Decisión", choices=Decision.choices, widget=forms.RadioSelect,
    )
    solo_direcciones = forms.BooleanField(
        label="Aplicar solo a las direcciones reportadas, no a toda la web",
        required=False,
        help_text="Para alojamientos compartidos. Los análisis anteriores al 3 de diciembre "
                  "de 2026 tienen dirección solo si eran Peligroso o superiores.",
    )
    justificacion = forms.CharField(
        label="Justificación", max_length=MAX_LARGO_MOTIVO,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Queda en la auditoría. Sin enlaces, IP ni datos personales.",
    )


class _FormularioCampana(forms.Form):
    justificacion = forms.CharField(
        label="Justificación", max_length=MAX_LARGO_MOTIVO,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Queda en la auditoría. Sin enlaces, IP ni datos personales.",
    )

    def __init__(self, *args, campana, **kwargs):
        super().__init__(*args, **kwargs)
        self.campana = campana


class FormularioFusion(_FormularioCampana):
    destino = forms.ModelChoiceField(label="Fusionar en", queryset=Campana.objects.none())

    def __init__(self, *args, campana, **kwargs):
        super().__init__(*args, campana=campana, **kwargs)
        self.fields["destino"].queryset = Campana.objects.filter(
            fusionada_en__isnull=True,
        ).exclude(pk=campana.pk)


class FormularioSeparacion(_FormularioCampana):
    envios = forms.ModelMultipleChoiceField(
        label="Envíos que salen a una campaña nueva", queryset=Analisis.objects.none(),
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, campana, **kwargs):
        super().__init__(*args, campana=campana, **kwargs)
        ids = ObservacionCampana.objects.filter(campana=campana).values("analisis_id")
        self.fields["envios"].queryset = Analisis.objects.filter(pk__in=ids)
