"""Una web oficial del catálogo que no deja entrar a nuestro servidor.

Los bancos suelen bloquear las visitas automáticas que llegan desde un servidor, y desde el
despliegue la web oficial del BCP responde 403. Sin ver la página no hay nivel
(`motor/estado.py`), pero el resultado dice que es la web oficial de la marca en vez de
tratarla como una web cualquiera. Vale igual pegada que en un QR. Ningún test sale a
internet: la red es simulada y el QR dinámico es ficticio.
"""

import httpx
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from test_acceso import html, red_simulada
from test_engano import enlaces_limpios, nivel  # noqa: F401
from test_imagen import qr_png

from analisis.models import Analisis
from motor.riesgo import Nivel

QR_DINAMICO = "https://qr-dinamico.example/ab12cd"
OFICIAL = "https://www.viabcp.com/"
NOMBRES = {
    "qr-dinamico.example": ["8.8.8.8"],
    "www.viabcp.com": ["8.8.4.4"],
    "otra-web.example": ["8.8.4.4"],
    "viabcp-pagos.example": ["8.8.4.4"],
}

WEB_OFICIAL = "Lleva a www.viabcp.com, la web oficial de BCP según nuestro catálogo."
NO_DEJA_ENTRAR = "BCP no deja entrar a nuestro servidor, así que no pudimos revisar la página."
ACCION = "Para entrar, escribe tú mismo www.viabcp.com en tu navegador o abre la app de BCP."


def bloqueo():
    return html("<p>Access denied</p>", codigo=403)


def red(monkeypatch, oficial=None):
    """El QR dinámico redirige a la web oficial, que bloquea al servidor salvo otra respuesta."""
    return red_simulada(monkeypatch, NOMBRES, {
        ("qr-dinamico.example", "/ab12cd"): httpx.Response(301, headers={"Location": OFICIAL}),
        ("www.viabcp.com", "/"): oficial or bloqueo(),
        ("otra-web.example", "/"): bloqueo(),
        ("viabcp-pagos.example", "/"): bloqueo(),
    })


def pegar_enlace(client, enlace):
    respuesta = client.post(reverse("analizar"), {"enlace": enlace}, follow=True)
    return respuesta.content.decode(), Analisis.objects.get(origen__isnull=True)


def subir_qr(client, texto):
    imagen = SimpleUploadedFile("qr.png", qr_png(texto), content_type="image/png")
    respuesta = client.post(reverse("analizar_imagen"), {"imagen": imagen}, follow=True)
    return respuesta.content.decode(), Analisis.objects.get(origen__isnull=True)


def test_la_web_oficial_que_bloquea_al_servidor_no_tiene_nivel_y_dice_que_es_oficial(
    client, monkeypatch
):
    red(monkeypatch)
    pagina, analisis = pegar_enlace(client, OFICIAL)
    assert nivel(analisis) is None
    assert analisis.estado == "inaccesible"
    for texto in (WEB_OFICIAL, NO_DEJA_ENTRAR, ACCION, "Web oficial sin revisar"):
        assert texto in pagina, texto
    assert "Pide una cuenta" not in pagina


def test_un_qr_que_lleva_a_la_web_oficial_bloqueada_dice_lo_mismo_que_pegada(
    client, monkeypatch
):
    red(monkeypatch)
    pagina, analisis = subir_qr(client, QR_DINAMICO)
    hijo = analisis.enlaces.get()
    assert hijo.dominio == "www.viabcp.com"
    assert nivel(analisis) is None and nivel(hijo) is None
    for texto in (WEB_OFICIAL, NO_DEJA_ENTRAR, ACCION, "Web oficial sin revisar"):
        assert texto in pagina, texto
    # Reintentar no sirve: el banco bloquea al servidor, no está caído.
    assert "Inténtalo de nuevo en unos minutos" not in pagina


def test_si_la_web_oficial_abre_el_qr_sale_igual_que_pegada(client, monkeypatch):
    red(monkeypatch, oficial=html("<html><title>BCP</title><body>Bienvenido</body></html>"))
    _, pegada = pegar_enlace(client, OFICIAL)
    Analisis.objects.all().delete()
    pagina, qr = subir_qr(client, QR_DINAMICO)
    assert nivel(pegada) == Nivel.SEGURO
    assert nivel(qr) == nivel(pegada)
    assert "web oficial de BCP según nuestro catálogo" not in pagina


def test_una_web_cualquiera_que_bloquea_no_se_presenta_como_oficial(client, monkeypatch):
    red(monkeypatch)
    pagina, analisis = pegar_enlace(client, "https://otra-web.example/")
    assert nivel(analisis) is None
    assert "no dejó entrar a nuestro servidor" in pagina
    assert "la web oficial de" not in pagina
    assert "Pide una cuenta" not in pagina


def test_una_imitacion_que_bloquea_no_se_presenta_como_oficial(client, monkeypatch):
    red(monkeypatch)
    pagina, analisis = pegar_enlace(client, "https://viabcp-pagos.example/")
    assert nivel(analisis) is not None and nivel(analisis) >= Nivel.TEN_CUIDADO
    assert "la web oficial de BCP según nuestro catálogo" not in pagina
