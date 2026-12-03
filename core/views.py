import json
import os
import re
from datetime import date

from django.conf import settings
from django.db import connection
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_safe

from core.guia.vista import contexto as contexto_de_la_guia


@never_cache
@require_GET
def health(request):
    """Liveness: responde si el proceso está vivo. No toca BD ni APIs externas.

    Devuelve el commit desplegado para que el smoke test verifique que está
    probando la versión nueva y no la anterior que Render aún mantiene viva.
    El repo es público, así que exponer el SHA no filtra información nueva.
    """
    return JsonResponse({
        "status": "ok",
        "env": os.environ.get("APP_ENV", "local"),
        "commit": os.environ.get("RENDER_GIT_COMMIT", "unknown"),
    })


@never_cache
@require_GET
def ready(request):
    """Readiness: confirma que la app puede hablar con la base de datos."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        # No se devuelve el detalle del error: evitaría filtrar la cadena de conexión.
        return JsonResponse({"status": "db_unavailable"}, status=503)
    return JsonResponse({"status": "ready"})




# Lo mismo que busca static/js/inicio.js al pegar un mensaje: enlace con esquema o www,
# dominio con extensión o IPv4. El texto lo manda cualquiera por GET, así que el patrón
# tiene que correr en tiempo lineal: un dominio solo empieza al inicio de una palabra
# (si no, la búsqueda repasaría «a.a.a.a…» desde cada letra), sus etiquetas no se
# devuelven una vez leídas (`++`, Python 3.11 o más) y un punto solo cierra una etiqueta
# si sigue otra, para que «ejemplo.com.» al final de una oración se reconozca igual.
_PATRON_ENLACE = re.compile(
    r"""(?:https?://|www\.)[^\s<>"'«»]+"""
    r"""|(?<![a-z0-9.-])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.(?=[a-z0-9]))++[a-z]{2,24}"""
    r"""(?::\d{2,5})?(?:[/?#][^\s<>"'«»]*)?"""
    r"""|\b\d{1,3}(?:\.\d{1,3}){3}(?::\d{2,5})?(?:[/?#][^\s<>"'«»]*)?""",
    re.IGNORECASE,
)
# Con rstrip y no con una expresión `[...]+$`, que con muchos «!» seguidos es cuadrática.
_PUNTUACION_FINAL = """.,;:!?)]}»"'"""
_LARGO_MAXIMO_COMPARTIDO = 2048


def _enlace_compartido(request) -> str:
    """El primer enlace de lo que otra app compartió (?url=, ?text= y ?title=), o "".

    Solo sirve para llenar el campo: aquí no se analiza nada.
    """
    for nombre in ("url", "text", "title"):
        texto = request.GET.get(nombre, "")[:20000]
        encontrado = _PATRON_ENLACE.search(texto.strip())
        if encontrado:
            limpio = encontrado.group(0).rstrip(_PUNTUACION_FINAL)
            return limpio[:_LARGO_MAXIMO_COMPARTIDO]
    return ""


def inicio(request):
    """Página de inicio. Si llega un enlace compartido, deja el campo lleno sin analizarlo."""
    enlace = _enlace_compartido(request)
    return render(request, "inicio.html", {"enlace": enlace} if enlace else {})


@require_safe
def manifiesto(request):
    """Manifiesto de la app instalable, con Web Share Target por GET: abre el inicio con el
    campo lleno y la persona pulsa Analizar."""
    contenido = {
        "id": "/",
        "name": "Alerta Segura",
        "short_name": "Alerta Segura",
        "description": "Revisa si un enlace que te llegó puede ser una estafa.",
        "lang": "es",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#0A141B",
        "theme_color": "#0A141B",
        "icons": [
            {"src": static("img/icono-192.png"), "sizes": "192x192", "type": "image/png",
             "purpose": "any"},
            {"src": static("img/icono-512.png"), "sizes": "512x512", "type": "image/png",
             "purpose": "any"},
            {"src": static("img/icono-maskable-512.png"), "sizes": "512x512",
             "type": "image/png", "purpose": "maskable"},
        ],
        "share_target": {
            "action": reverse("inicio"),
            "method": "GET",
            "params": {"title": "title", "text": "text", "url": "url"},
        },
    }
    respuesta = HttpResponse(
        json.dumps(contenido, ensure_ascii=False), content_type="application/manifest+json"
    )
    respuesta["Cache-Control"] = "no-cache"
    return respuesta


SERVICE_WORKER = """// Alerta Segura: service worker mínimo, solo para que la app sea instalable.
// No guarda nada: ni respuestas del sitio, ni enlaces, ni textos analizados.
// Sin respondWith, cada solicitud sigue su camino normal hacia la red.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (evento) => evento.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => {});
"""


@require_safe
def service_worker(request):
    """El service worker va en la raíz para que su alcance sea todo el sitio."""
    respuesta = HttpResponse(SERVICE_WORKER, content_type="text/javascript")
    respuesta["Cache-Control"] = "no-cache"
    return respuesta


@require_GET
def guia(request):
    """Guía para quien ya hizo clic, dio datos o pagó. Texto fijo: no pide ni recibe datos.

    El asistente corre en el navegador con los datos que van en la página: lo que la
    persona elige no vuelve al servidor.
    """
    return render(request, "guia.html", contexto_de_la_guia())


def _legal(plantilla):
    def vista(request):
        return render(request, plantilla, {"dominio_oficial": settings.DOMINIO_OFICIAL})

    vista.__doc__ = f"Página de texto fijo `{plantilla}`. No recibe datos."
    return require_GET(vista)


privacidad = _legal("legal/privacidad.html")
terminos = _legal("legal/terminos.html")
como_verificamos = _legal("legal/como_verificamos.html")


# RFC 9116: el archivo vence y hay que renovarlo antes de esta fecha. Un test avisa.
SECURITY_TXT_VENCE = date(2027, 11, 1)
CONTACTO_SEGURIDAD = (
    "https://github.com/Arquitectura-Grupo01/alerta-segura/security/advisories/new"
)
POLITICA_SEGURIDAD = (
    "https://github.com/Arquitectura-Grupo01/alerta-segura/blob/main/SECURITY.md"
)


@require_GET
def security_txt(request):
    """`/.well-known/security.txt` según RFC 9116: a quién reportar una vulnerabilidad."""
    lineas = [
        f"Contact: {CONTACTO_SEGURIDAD}",
        f"Expires: {SECURITY_TXT_VENCE.isoformat()}T00:00:00Z",
        "Preferred-Languages: es, en",
        f"Policy: {POLITICA_SEGURIDAD}",
    ]
    if settings.DOMINIO_OFICIAL:
        lineas.append(f"Canonical: https://{settings.DOMINIO_OFICIAL}/.well-known/security.txt")
    return HttpResponse("\n".join(lineas) + "\n", content_type="text/plain; charset=utf-8")
