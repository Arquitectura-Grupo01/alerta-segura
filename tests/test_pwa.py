"""App instalable: manifiesto, íconos, service worker y enlaces compartidos."""
import json
import re
import struct
import time

import pytest
from django.contrib.staticfiles import finders
from django.test import Client
from django.urls import reverse

from analisis.models import Analisis


def _manifiesto(client):
    respuesta = client.get("/manifest.webmanifest")
    return respuesta, json.loads(respuesta.content)


def test_el_manifiesto_se_sirve_desde_la_raiz_con_su_tipo(client):
    respuesta, datos = _manifiesto(client)
    assert respuesta.status_code == 200
    assert respuesta["Content-Type"].startswith("application/manifest+json")
    assert datos["start_url"] == "/"
    assert datos["display"] == "standalone"
    assert datos["name"] and datos["short_name"]
    assert datos["background_color"].upper() == "#0A141B"


def test_el_manifiesto_recibe_enlaces_compartidos_por_get(client):
    _, datos = _manifiesto(client)
    destino = datos["share_target"]
    assert destino["action"] == "/"
    assert destino["method"] == "GET"
    assert destino["params"] == {"title": "title", "text": "text", "url": "url"}


def test_los_iconos_del_manifiesto_existen_con_su_tamano(client):
    _, datos = _manifiesto(client)
    tamanos = {(i["sizes"], i["purpose"]) for i in datos["icons"]}
    assert {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")} <= tamanos
    for icono in datos["icons"]:
        nombre = icono["src"].removeprefix("/static/")
        ruta = finders.find(nombre)
        assert ruta, nombre
        with open(ruta, "rb") as archivo:
            cabecera = archivo.read(24)
        assert cabecera[:8] == b"\x89PNG\r\n\x1a\n"
        ancho, alto = struct.unpack(">II", cabecera[16:24])
        assert f"{ancho}x{alto}" == icono["sizes"]


def test_el_service_worker_se_sirve_sin_cache_y_no_guarda_nada(client):
    respuesta = client.get("/sw.js")
    assert respuesta.status_code == 200
    assert respuesta["Content-Type"].startswith("text/javascript")
    assert respuesta["Cache-Control"] == "no-cache"
    codigo = respuesta.content.decode()
    for prohibido in ("caches.", "cache.put", "cache.add", "indexedDB"):
        assert prohibido not in codigo


def test_la_pagina_registra_el_service_worker_sin_script_en_linea(client):
    html = client.get(reverse("inicio")).content.decode()
    assert 'rel="manifest"' in html
    assert "js/pwa.js" in html
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html, re.IGNORECASE)
    ruta = finders.find("js/pwa.js")
    with open(ruta, encoding="utf-8") as archivo:
        assert 'register("/sw.js"' in archivo.read()


@pytest.mark.django_db
def test_un_enlace_compartido_llena_el_campo_sin_analizar(client):
    respuesta = client.get("/?text=Mira%20esto%20https://ejemplo.pe/x")
    html = respuesta.content.decode()
    assert 'value="https://ejemplo.pe/x"' in html
    assert Analisis.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize(("consulta", "esperado"), [
    ("url=https://ejemplo.pe/a&text=hola", "https://ejemplo.pe/a"),
    ("title=Oferta&text=entra%20a%20www.ejemplo.pe%2Fb.", "www.ejemplo.pe/b"),
    ("title=mira%20https://ejemplo.pe/c", "https://ejemplo.pe/c"),
    ("text=Entra%20a%20ejemplo.com.", "ejemplo.com"),
    ("text=(sub.ejemplo.com.pe%2Fruta)!!", "sub.ejemplo.com.pe/ruta"),
])
def test_el_enlace_compartido_se_busca_en_url_texto_y_titulo(client, consulta, esperado):
    html = client.get(f"/?{consulta}").content.decode()
    assert f'value="{esperado}"' in html
    assert Analisis.objects.count() == 0


@pytest.mark.parametrize("hostil", [
    "a." * 10_000 + "!",
    "http://a.pe/" + "!" * 19_980 + "x",
    "a-" * 10_000 + ".!",
    "a" * 19_999 + "!",
])
def test_un_texto_compartido_hostil_no_traba_el_inicio(hostil):
    # El texto llega por GET sin rate limit: la búsqueda tiene que ser lineal. Antes,
    # «a.a.a.…!» tardaba 14 s por parámetro y una URL podía pedir tres.
    from core.views import _PATRON_ENLACE, _PUNTUACION_FINAL
    inicio = time.perf_counter()
    encontrado = _PATRON_ENLACE.search(hostil)
    if encontrado:
        encontrado.group(0).rstrip(_PUNTUACION_FINAL)
    assert time.perf_counter() - inicio < 0.5


def test_sin_enlace_compartido_el_campo_queda_vacio(client):
    html = client.get("/?text=hola%20que%20tal").content.decode()
    assert "value=" not in re.search(r'<input id="enlace"[^>]*>', html).group(0)


def test_el_texto_compartido_se_escapa(client):
    html = client.get('/?url=https://ejemplo.pe/%22%3E%3Cb%3E').content.decode()
    assert 'value="https://ejemplo.pe/"' in html
    assert "<b>" not in re.search(r'<input id="enlace"[^>]*>', html).group(0)


def test_compartir_no_exime_del_token_csrf():
    cliente = Client(enforce_csrf_checks=True)
    assert cliente.post(reverse("analizar"), {"enlace": "https://ejemplo.pe"}).status_code == 403


def test_la_csp_sigue_igual_en_las_rutas_nuevas(client):
    esperada = client.get("/health/")["Content-Security-Policy"]
    assert "unsafe-inline" not in esperada
    for ruta in ("/manifest.webmanifest", "/sw.js", "/"):
        assert client.get(ruta)["Content-Security-Policy"] == esperada
