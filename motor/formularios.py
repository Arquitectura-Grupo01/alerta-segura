"""Formularios de la consola para las versiones de reglas (tarea 46).

Las reglas de fondo están en `motor.versiones.validar`, que también revisa cada versión
al cargarla de la base. Aquí solo se arman los campos y se muestran sus errores.
"""

from dataclasses import replace
from types import MappingProxyType

from django import forms
from django.core.exceptions import ValidationError

from motor import riesgo, versiones

MAX_MOTIVO = 200

# Nombre interno y etiqueta de cada parámetro que se puede cambiar. Las señales de cada
# tipo de entrada y la vigencia de los análisis externos se copian de la versión base.
PESOS = (
    (riesgo.FUENTES, "Fuentes externas"),
    (riesgo.EDAD, "Edad de la web"),
    (riesgo.HEURISTICAS, "Señales de la dirección"),
    (riesgo.MARCA, "Imitación de una marca"),
    (riesgo.INGENIERIA_SOCIAL, "Presión o engaño en el mensaje"),
)
PUNTOS = (
    ("ip", "IP en lugar del nombre de la web"),
    ("acortador", "Acortador de enlaces"),
    ("enganoso", "Caracteres engañosos"),
    ("subdominios", "Más de 3 subdominios"),
    ("palabras", "Palabras como verifica o login"),
)
# El límite de Peligro alto es siempre 100.
UMBRALES = (
    ("seguro", "Seguro hasta"),
    ("cuidado", "Ten cuidado hasta"),
    ("peligroso", "Peligroso hasta"),
)
PISOS = (
    ("cobertura_minima", "Cobertura mínima para Seguro, en %",
     versiones.COBERTURA_MINIMA, 100),
    ("suplantacion_minima", "Imitación de marca que cuenta como suplantación", 1, 100),
    ("dias_web_nueva", "Días en que una web cuenta como nueva",
     versiones.DIAS_WEB_NUEVA_MINIMO, versiones.DIAS_WEB_NUEVA_MAXIMO),
    ("aporte_maximo_modelo", "Puntos máximos del modelo de lenguaje",
     0, versiones.APORTE_MAXIMO_MODELO),
)
GRUPOS = (
    ("Pesos de cada señal", "De 0 a 100. Deben sumar 100.",
     tuple(f"peso_{clave}" for clave, _ in PESOS)),
    ("Puntos de las señales de la dirección", "De 0 a 100. La suma tiene tope de 100.",
     tuple(f"puntos_{clave}" for clave, _ in PUNTOS)),
    ("Puntaje de cada nivel", "Cada límite es mayor que el anterior. Peligro alto llega a 100.",
     tuple(f"umbral_{clave}" for clave, _ in UMBRALES)),
    ("Pisos", "No pueden bajar de lo que fijan los requisitos.",
     tuple(campo for campo, *_ in PISOS)),
)


def _campo_motivo():
    return forms.CharField(
        label="Motivo", max_length=MAX_MOTIVO, widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Queda en la versión y en la auditoría. Sin enlaces, IP ni datos personales.",
    )


def valores_de(reglas: riesgo.VersionReglas) -> dict[str, int]:
    """Los valores de una versión con los nombres de los campos del formulario."""
    valores = {f"peso_{clave}": reglas.pesos[clave] for clave, _ in PESOS}
    valores |= {f"puntos_{clave}": reglas.puntos_heuristicas[clave] for clave, _ in PUNTOS}
    valores |= {
        f"umbral_{clave}": limite
        for (clave, _), (limite, _) in zip(UMBRALES, reglas.umbrales[:-1], strict=True)
    }
    valores |= {campo: getattr(reglas, campo) for campo, *_ in PISOS}
    return valores


def etiquetas() -> dict[str, str]:
    """Etiqueta de cada campo, para mostrar una versión sin el formulario."""
    return {
        **{f"peso_{clave}": texto for clave, texto in PESOS},
        **{f"puntos_{clave}": texto for clave, texto in PUNTOS},
        **{f"umbral_{clave}": texto for clave, texto in UMBRALES},
        **{campo: texto for campo, texto, *_ in PISOS},
    }


def comparar(reglas: riesgo.VersionReglas, activa: riesgo.VersionReglas) -> list[dict]:
    """Cada parámetro con su valor en las dos versiones, agrupado como en el formulario."""
    textos = etiquetas()
    propios, activos = valores_de(reglas), valores_de(activa)
    return [
        {
            "titulo": titulo,
            "filas": [
                {"etiqueta": textos[campo], "valor": propios[campo], "activo": activos[campo],
                 "cambia": propios[campo] != activos[campo]}
                for campo in campos
            ],
        }
        for titulo, _, campos in GRUPOS
    ]


class FormularioVersion(forms.Form):
    """Pesos, puntos, umbrales y pisos de una versión candidata, sobre una versión base."""

    def __init__(self, *args, base: riesgo.VersionReglas, **kwargs):
        super().__init__(*args, **kwargs)
        self.base = base
        for clave, texto in PESOS:
            self.fields[f"peso_{clave}"] = forms.IntegerField(
                label=texto, min_value=0, max_value=100,
            )
        for clave, texto in PUNTOS:
            self.fields[f"puntos_{clave}"] = forms.IntegerField(
                label=texto, min_value=0, max_value=100,
            )
        for clave, texto in UMBRALES:
            self.fields[f"umbral_{clave}"] = forms.IntegerField(
                label=texto, min_value=0, max_value=99,
            )
        for campo, texto, minimo, maximo in PISOS:
            self.fields[campo] = forms.IntegerField(
                label=texto, min_value=minimo, max_value=maximo,
            )
        self.fields["motivo"] = _campo_motivo()

    def grupos(self):
        """Los campos agrupados para la plantilla: título, nota y campos."""
        return [
            (titulo, nota, [self[campo] for campo in campos])
            for titulo, nota, campos in GRUPOS
        ] + [("", "", [self["motivo"]])]

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        reglas = self._reglas(datos)
        try:
            versiones.validar(reglas)
        except ValidationError as error:
            raise ValidationError(error.messages) from None
        datos["reglas"] = reglas
        return datos

    def _reglas(self, datos) -> riesgo.VersionReglas:
        limites = [datos[f"umbral_{clave}"] for clave, _ in UMBRALES] + [100]
        return replace(
            self.base,
            pesos=MappingProxyType({clave: datos[f"peso_{clave}"] for clave, _ in PESOS}),
            puntos_heuristicas=MappingProxyType(
                {clave: datos[f"puntos_{clave}"] for clave, _ in PUNTOS}
            ),
            umbrales=tuple(zip(limites, versiones.NIVELES, strict=True)),
            **{campo: datos[campo] for campo, *_ in PISOS},
        )


class FormularioAplicar(forms.Form):
    codigo = forms.RegexField(
        label="Código de tu autenticador", regex=r"^\d{6}$", max_length=6,
        error_messages={"invalid": "Escribe los 6 dígitos del autenticador."},
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
        help_text="Aplicar una versión pide el código otra vez. Si acabas de ingresar, "
                  "espera a que la app muestre un código nuevo.",
    )
    motivo = _campo_motivo()

    def grupos(self):
        return [("", "", list(self))]
