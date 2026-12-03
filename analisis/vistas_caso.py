"""Guía del caso: la que se abre desde un resultado con «Ya hice clic», «Entregué datos» o
«Pagué». Ver analisis/caso.py para lo que se sabe y lo que no.

Todo va por POST con CSRF y rate limit, y responde con Cache-Control: no-store. El contexto
viaja firmado en el cuerpo, nunca en la dirección, y no lleva el identificador del análisis:
no da acceso a ningún resultado. Ninguna vista guarda las respuestas.
"""

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from analisis import caso, redaccion
from core import contadores
from core.entrada import GUIA, GUIA_IA, limitar
from core.guia import comunes
from core.guia.modelo import SISTEMAS, TODOS
from core.guia.vista import NOMBRES_SISTEMA

PASO_PREGUNTAS = "preguntas"
PASO_DETALLE = "detalle"
PASO_PLAN = "plan"


def _no_guardar(respuesta):
    respuesta["Cache-Control"] = "no-store"
    return respuesta


def _vencido(request):
    contadores.sumar("guia_contexto_vencido")
    return _no_guardar(render(request, "guia_caso_vencida.html", status=400))


@require_POST
@limitar(GUIA)
def guia_del_caso(request):
    """Muestra la guía base del caso y las preguntas que faltan, o el plan si ya están."""
    token = request.POST.get("contexto", "")
    try:
        contexto = caso.leer(token)
    except caso.ContextoInvalido:
        return _vencido(request)
    inicio = request.POST.get("inicio", "")
    if inicio in caso.INICIOS:
        # Solo el total del día por botón: no se une con el plan que se muestre después.
        contadores.sumar("guia_apertura", inicio)
        return _preguntas(request, contexto, token, inicio)
    formulario = caso.FormularioCaso(request.POST, contexto=contexto)
    if not formulario.is_valid():
        contadores.sumar("guia_respuestas_invalidas")
        return _preguntas(request, contexto, token, "", formulario=formulario, estado=400)
    respuestas = formulario.respuestas()
    paso = request.POST.get("paso", PASO_PREGUNTAS)
    if paso == "editar":
        return _preguntas(request, contexto, token, "", formulario=formulario)
    faltan = caso.faltan(respuestas, contexto)
    if faltan and paso != PASO_DETALLE:
        contadores.sumar("guia_detalle")
        return _detalle(request, contexto, formulario, faltan)
    return _plan(request, contexto, formulario, respuestas)


def _base(contexto, inicio: str):
    """Lo urgente antes de responder: con «datos» se supone lo peor, clave y tarjeta."""
    hechos = {"clic": {"abri"}, "datos": {"clave", "tarjeta"}, "pago": {"pago"}}[inicio]
    respuestas = caso.Respuestas(hechos=frozenset(hechos), equipo=caso.NO_SE)
    plan = caso.armar_plan(contexto, respuestas)
    return [paso for paso in plan.ahora if paso.obligatorio]


def _preguntas(request, contexto, token, inicio, formulario=None, estado=200):
    if formulario is None:
        iniciales = {
            "contexto": token,
            "hechos": list(caso.INICIOS[inicio]),
            "entidad": contexto.entidad.clave if contexto.certeza == caso.IDENTIFICADA else "",
        }
        formulario = caso.FormularioCaso(initial=iniciales, contexto=contexto)
    pide_entidad = contexto.entidad is not None and not contexto.oficial
    respuesta = render(request, "guia_caso.html", {
        "paso": PASO_PREGUNTAS,
        "formulario": formulario,
        "contexto": contexto,
        "pide_entidad": pide_entidad,
        "base": _base(contexto, inicio) if inicio else [],
        "inicio": inicio,
        "textos": TEXTOS,
    }, status=estado)
    return _no_guardar(respuesta)


def _detalle(request, contexto, formulario, faltan):
    respuestas = formulario.respuestas()
    return _no_guardar(render(request, "guia_caso.html", {
        "paso": PASO_DETALLE,
        "formulario": formulario,
        "contexto": contexto,
        "campos": [formulario[nombre] for nombre in faltan],
        "ocultos": [par for par in caso.ocultos(respuestas) if par[0] not in faltan],
        "textos": TEXTOS,
    }))


def _pasos_de(accion, sistemas):
    """Los pasos de una acción que tocan al equipo, como en la guía general."""
    salida = []
    if accion.pasos.get(TODOS):
        salida.append(("", accion.pasos[TODOS]))
    for sistema in SISTEMAS:
        if accion.pasos.get(sistema) and (sistemas is None or sistema in sistemas):
            salida.append((NOMBRES_SISTEMA[sistema], accion.pasos[sistema]))
    return salida


def _contar_plan(plan) -> None:
    """La gravedad del plan y si su contacto tenía un canal aprobado. Nada de las respuestas."""
    contadores.sumar("guia_plan", plan.gravedad)
    contactos = [paso.contacto for paso in plan.pasos if paso.contacto is not None]
    if not contactos:
        valor = "sin_contacto"
    elif any(contacto.canales for contacto in contactos):
        valor = "con_canal"
    else:
        valor = "sin_canal"
    contadores.sumar("guia_plan_canal", valor)


def _contar_redaccion(resultado) -> None:
    if resultado.fuente == redaccion.MODELO:
        contadores.sumar("guia_redaccion", "modelo_cache" if resultado.desde_cache else "modelo")
        if not resultado.desde_cache:
            contadores.sumar("guia_redaccion_tiempo", contadores.tramo(resultado.segundos))
        return
    contadores.sumar("guia_redaccion", "reglas")
    if resultado.motivo in contadores.EVENTOS["guia_redaccion_motivo"]:
        contadores.sumar("guia_redaccion_motivo", resultado.motivo)


def _plan(request, contexto, formulario, respuestas):
    plan = caso.armar_plan(contexto, respuestas)
    _contar_plan(plan)
    hechos = redaccion.hechos_de(contexto, respuestas, plan)
    base = redaccion.redaccion_de_reglas(hechos, plan)
    destacados = set(base.destacados)
    pasos = [
        {"paso": paso, "pasos": _pasos_de(paso.accion, plan.sistemas),
         "destacado": paso.accion.id in destacados}
        for paso in plan.pasos
    ]
    respuesta = render(request, "guia_caso.html", {
        "paso": PASO_PLAN,
        "formulario": formulario,
        "contexto": contexto,
        "plan": plan,
        "ahora": [p for p in pasos if p["paso"].cuando == "ahora"],
        "despues": [p for p in pasos if p["paso"].cuando != "ahora"],
        "titulo_gravedad": caso.TITULO_GRAVEDAD[plan.gravedad],
        "ocultos": caso.ocultos(respuestas),
        "redaccion": base,
        "usa_modelo": redaccion.habilitada(),
        "pruebas": comunes.PRUEBAS,
        "canales_denuncia": [c for c in comunes.CANALES if c.id in DENUNCIA],
        "textos": TEXTOS,
    })
    return _no_guardar(respuesta)


DENUNCIA = ("central-de-denuncias", "policia", "ministerio-publico", "sbs", "indecopi")


@require_POST
@limitar(GUIA_IA)
def redaccion_del_caso(request):
    """La redacción del caso para la página del plan, en JSON. Sin modelo, la de las reglas."""
    try:
        contexto = caso.leer(request.POST.get("contexto", ""))
    except caso.ContextoInvalido:
        return _no_guardar(JsonResponse({"error": "contexto"}, status=400))
    formulario = caso.FormularioCaso(request.POST, contexto=contexto)
    if not formulario.is_valid():
        return _no_guardar(JsonResponse({"error": "respuestas"}, status=400))
    respuestas = formulario.respuestas()
    plan = caso.armar_plan(contexto, respuestas)
    resultado = redaccion.redactar(contexto, respuestas, plan)
    _contar_redaccion(resultado)
    return _no_guardar(JsonResponse({
        "fuente": resultado.fuente,
        "explicaciones": list(resultado.explicaciones),
        "destacados": list(resultado.destacados),
        "vigilar": list(resultado.vigilar),
        "motivo": resultado.motivo,
    }))


TEXTOS = {
    "privacidad_preguntas": (
        "Lo que marques viaja a nuestro servidor como opciones cerradas, por ejemplo «pagué» o "
        "«Android», para armar tus pasos. No lo guardamos ni lo unimos a tu análisis. No te "
        "pedimos claves, DNI, números de tarjeta o de cuenta, códigos ni capturas."
    ),
    "privacidad_plan": (
        "Estos pasos se arman con tus respuestas y no se guardan: si cierras la página, se "
        "borran."
    ),
    "privacidad_modelo": (
        "Para elegir qué explicar primero, nuestro modelo recibe solo esas opciones y el nombre "
        "de la entidad, nunca tu mensaje, tu imagen ni el enlace. No escribe números ni "
        "enlaces: los canales salen de nuestro catálogo verificado."
    ),
    "redaccion_modelo": "Elegimos estas explicaciones con ayuda de nuestro modelo, entre textos "
                        "revisados por el equipo.",
}
