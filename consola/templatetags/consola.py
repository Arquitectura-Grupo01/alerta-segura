"""Etiquetas de plantilla de la consola: menú, niveles, cifras y enlaces con filtros."""

from django import template
from django.contrib import admin

from consola import etiquetas
from consola.navegacion import menu

register = template.Library()


@register.inclusion_tag("consola/parciales/menu.html", takes_context=True)
def menu_consola(context):
    request = context.get("request")
    if request is None or not admin.site.has_permission(request):
        return {"grupos": []}
    return {"grupos": menu(request)}


@register.inclusion_tag("consola/parciales/nivel.html")
def nivel(valor, estado=""):
    """Color, ícono y palabra del nivel; sin nivel, el estado en gris."""
    if valor is None or valor == "":
        texto = etiquetas.nombre(etiquetas.ESTADOS, estado) if estado else "Sin nivel"
        return {"clave": "neutro", "texto": texto, "sin": True}
    valor = int(valor)
    return {"clave": etiquetas.CLAVES_NIVEL[valor], "texto": etiquetas.NIVELES[valor],
            "sin": False}


@register.filter
def miles(valor):
    """1234 como «1 234», sin decimales."""
    if valor is None or valor == "":
        return "Sin dato"
    try:
        return f"{int(valor):,}".replace(",", " ")
    except (TypeError, ValueError):
        return valor


@register.filter
def pct(valor):
    """Un porcentaje con coma decimal; sin base, «sin base»."""
    if valor is None:
        return "sin base"
    texto = f"{valor:.1f}".replace(".", ",")
    return f"{texto.removesuffix(',0')} %"


@register.filter
def nombre_de(codigo, diccionario):
    return etiquetas.nombre(getattr(etiquetas, diccionario, {}), codigo)


@register.simple_tag
def con(filtros, **cambios):
    """Los filtros actuales con cambios, como parámetros de una dirección."""
    return filtros.enlace(**cambios)
