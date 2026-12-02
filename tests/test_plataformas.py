"""Plataformas donde cualquiera publica: el recurso de terceros que abre un enlace.

La reputación de Telegram, Google o GitHub no dice nada del grupo, el formulario o el
repositorio que publicó una persona. Ninguna prueba sale a internet.
"""

from datetime import UTC, datetime, timedelta

import pytest
from django.urls import reverse
from test_acceso import html, oficial, red_simulada

from analisis import edad, orquestador, plataformas
from analisis.heuristicas import detectar_senales
from analisis.models import Analisis
from analisis.plataformas import (
    ALOJAMIENTOS_COMPARTIDOS,
    APLICACION,
    ARCHIVO,
    CHAT,
    DOCUMENTO,
    FORMULARIO,
    GRUPO_O_CANAL,
    INVITACION_PRIVADA,
    PAGINA_ALOJADA,
    PAGINA_DE_ENLACES,
    PAGINA_PROPIA,
    PERFIL_O_PUBLICACION,
    REPOSITORIO,
    identificar,
    nombre_de,
)
from inteligencia import fuentes as modulo_fuentes
from inteligencia.fuentes import Fuente
from motor.estado import Estado
from motor.models import Reputacion
from motor.riesgo import Nivel


@pytest.mark.parametrize(
    ("dominio", "ruta", "plataforma", "tipo"),
    [
        ("t.me", "/estafas_peru", "Telegram", GRUPO_O_CANAL),
        ("t.me", "/s/estafas_peru", "Telegram", GRUPO_O_CANAL),
        ("telegram.me", "/canal", "Telegram", GRUPO_O_CANAL),
        ("t.me", "/+AbCdEf123", "Telegram", INVITACION_PRIVADA),
        ("t.me", "/joinchat/AbCdEf123", "Telegram", INVITACION_PRIVADA),
        ("t.me", "/+51900000000", "Telegram", CHAT),
        ("chat.whatsapp.com", "/AbCdEf123", "WhatsApp", INVITACION_PRIVADA),
        ("wa.me", "/51900000000", "WhatsApp", CHAT),
        ("api.whatsapp.com", "/send", "WhatsApp", CHAT),
        ("whatsapp.com", "/channel/0029Va", "WhatsApp", GRUPO_O_CANAL),
        ("www.whatsapp.com", "/channel/0029Va", "WhatsApp", GRUPO_O_CANAL),
        ("discord.gg", "/abc123", "Discord", GRUPO_O_CANAL),
        ("discord.com", "/invite/abc123", "Discord", GRUPO_O_CANAL),
        ("cdn.discordapp.com", "/attachments/1/2/factura.exe", "Discord", ARCHIVO),
        ("docs.google.com", "/forms/d/e/1FAIpQ/viewform", "Google Forms", FORMULARIO),
        ("forms.gle", "/AbCdEf123", "Google Forms", FORMULARIO),
        ("docs.google.com", "/document/d/1abc/edit", "Google Docs", DOCUMENTO),
        ("docs.google.com", "/spreadsheets/d/1abc/edit", "Google Sheets", DOCUMENTO),
        ("docs.google.com", "/presentation/d/1abc/edit", "Google Slides", DOCUMENTO),
        ("drive.google.com", "/file/d/1abc/view", "Google Drive", ARCHIVO),
        ("drive.google.com", "/drive/folders/1abc", "Google Drive", ARCHIVO),
        ("sites.google.com", "/view/promo-bono", "Google Sites", PAGINA_ALOJADA),
        ("script.google.com", "/macros/s/AKfy/exec", "Google Apps Script", APLICACION),
        ("storage.googleapis.com", "/cubeta/index.html", "Google Cloud Storage", ARCHIVO),
        ("www.dropbox.com", "/scl/fi/abc/factura.pdf", "Dropbox", ARCHIVO),
        ("dl.dropboxusercontent.com", "/s/abc/factura.pdf", "Dropbox", ARCHIVO),
        ("1drv.ms", "/b/s!abc", "OneDrive", ARCHIVO),
        ("empresa-my.sharepoint.com", "/:b:/g/personal/x/abc", "SharePoint", ARCHIVO),
        ("mega.nz", "/file/abc#clave", "MEGA", ARCHIVO),
        ("www.mediafire.com", "/file/abc/factura.rar/file", "MediaFire", ARCHIVO),
        ("wetransfer.com", "/downloads/abc/def", "WeTransfer", ARCHIVO),
        ("we.tl", "/t-abc", "WeTransfer", ARCHIVO),
        ("github.com", "/usuario/proyecto", "GitHub", REPOSITORIO),
        ("github.com", "/usuario/proyecto/releases/download/v1/app.apk", "GitHub", ARCHIVO),
        ("github.com", "/usuario", "GitHub", PERFIL_O_PUBLICACION),
        ("raw.githubusercontent.com", "/usuario/proyecto/main/x.sh", "GitHub", ARCHIVO),
        ("gist.github.com", "/usuario/abc123", "GitHub", ARCHIVO),
        ("gitlab.com", "/usuario/proyecto", "GitLab", REPOSITORIO),
        ("www.facebook.com", "/groups/ofertas", "Facebook", GRUPO_O_CANAL),
        ("www.facebook.com", "/pagina.de.ofertas", "Facebook", PERFIL_O_PUBLICACION),
        ("www.instagram.com", "/p/Cabc123", "Instagram", PERFIL_O_PUBLICACION),
        ("www.tiktok.com", "/@usuario/video/1", "TikTok", PERFIL_O_PUBLICACION),
        ("x.com", "/usuario/status/1", "X", PERFIL_O_PUBLICACION),
        ("twitter.com", "/usuario", "X", PERFIL_O_PUBLICACION),
        ("www.youtube.com", "/watch", "YouTube", PERFIL_O_PUBLICACION),
        ("youtu.be", "/abc123", "YouTube", PERFIL_O_PUBLICACION),
        ("www.linkedin.com", "/in/usuario", "LinkedIn", PERFIL_O_PUBLICACION),
        ("www.threads.net", "/@usuario", "Threads", PERFIL_O_PUBLICACION),
        ("linktr.ee", "/usuario", "Linktree", PAGINA_DE_ENLACES),
        ("forms.office.com", "/r/AbCdEf", "Microsoft Forms", FORMULARIO),
        ("cuenta.typeform.com", "/to/AbCdEf", "Typeform", FORMULARIO),
        ("form.jotform.com", "/123456789", "Jotform", FORMULARIO),
        ("www.jotform.com", "/123456789", "Jotform", FORMULARIO),
        ("play.google.com", "/store/apps/details", "Google Play", APLICACION),
        ("estafa.netlify.app", "/", "Netlify", PAGINA_ALOJADA),
        ("bono.github.io", "/", "GitHub Pages", PAGINA_ALOJADA),
        ("promo.vercel.app", "/login", "Vercel", PAGINA_ALOJADA),
    ],
)
def test_reconoce_el_recurso_de_terceros(dominio, ruta, plataforma, tipo):
    recurso = identificar(dominio, ruta)
    assert (recurso.plataforma, recurso.tipo, recurso.de_terceros) == (plataforma, tipo, True)
    assert nombre_de(recurso.clave) == plataforma


@pytest.mark.parametrize(
    ("dominio", "ruta"),
    [
        ("t.me", "/"),
        ("github.com", "/"),
        ("github.com", "/login"),
        ("github.com", "/features/actions"),
        ("github.com", "/pricing"),
        ("gitlab.com", "/users/sign_in"),
        ("www.facebook.com", "/login.php"),
        ("www.instagram.com", "/accounts/login"),
        ("docs.google.com", "/"),
        ("drive.google.com", "/"),
        ("play.google.com", "/store/games"),
        ("www.dropbox.com", "/login"),
        ("netlify.app", "/"),
        ("www.netlify.app", "/"),
        ("www.whatsapp.com", "/download"),
        ("www.youtube.com", "/results"),
    ],
)
def test_la_portada_y_las_paginas_propias_no_son_de_terceros(dominio, ruta):
    recurso = identificar(dominio, ruta)
    assert (recurso.tipo, recurso.de_terceros) == (PAGINA_PROPIA, False)


@pytest.mark.parametrize("dominio", ["ejemplo.com", "google.com", "www.google.com", "bcp.com.pe"])
def test_una_web_que_no_es_plataforma_no_tiene_recurso(dominio):
    assert identificar(dominio, "/forms/abc") is None


def test_un_parecido_al_dominio_de_una_plataforma_no_es_la_plataforma():
    assert identificar("t.me.sitio-falso.example", "/grupo") is None
    assert identificar("falsot.me", "/grupo") is None


def test_la_portada_con_parametros_de_onedrive_es_un_archivo():
    assert identificar("onedrive.live.com", "/", "id=ABC&authkey=XYZ").tipo == ARCHIVO
    assert identificar("onedrive.live.com", "/", "").tipo == PAGINA_PROPIA


@pytest.mark.parametrize(
    ("dominio", "ruta", "identificador"),
    [
        ("t.me", "/BCP_Soporte", "bcp_soporte"),
        ("t.me", "/s/NoticiasPeru", "noticiasperu"),
        ("www.tiktok.com", "/@usuario", "usuario"),
        ("github.com", "/Usuario/proyecto", "usuario"),
        ("estafa.netlify.app", "/", "estafa"),
        ("linktr.ee", "/promo", "promo"),
    ],
)
def test_el_identificador_sale_de_la_ruta_y_no_se_compara_ni_se_imprime(
    dominio, ruta, identificador
):
    recurso = identificar(dominio, ruta)
    assert recurso.identificador == identificador
    assert identificador not in repr(recurso)


def test_un_telefono_de_wa_me_no_se_usa_como_identificador():
    assert identificar("wa.me", "/51900000000").identificador == ""
    assert identificar("t.me", "/+51900000000").identificador == ""


def test_la_ruta_codificada_tambien_se_reconoce():
    assert identificar("docs.google.com", "/%66orms/d/abc").tipo == FORMULARIO


def test_los_alojamientos_compartidos_viven_aqui_y_la_edad_los_usa():
    assert {"netlify.app", "github.io", "vercel.app", "web.app"} <= ALOJAMIENTOS_COMPARTIDOS
    assert edad.ALOJAMIENTOS_COMPARTIDOS is plataformas.ALOJAMIENTOS_COMPARTIDOS
    assert not edad.es_web_propia("estafa.netlify.app")


def test_cada_plataforma_tiene_nombre_y_dominios_en_minusculas():
    for plataforma in plataformas.PLATAFORMAS:
        assert plataforma.nombre and plataforma.dominios
        assert all(dominio == dominio.lower().strip(".") for dominio in plataforma.dominios)


# --- Señal de marca en la ruta -----------------------------------------------------------

OFICIALES = ["bcp.com.pe", "interbank.pe", "bn.com.pe"]


@pytest.mark.parametrize(
    ("enlace", "encuentra"),
    [
        # Contenido de terceros con el nombre de la marca.
        ("https://t.me/bcp_soporte", True),
        ("https://chat.whatsapp.com/AbC?text=BCP", True),
        ("https://docs.google.com/forms/d/e/abc/viewform?marca=interbank", True),
        ("https://bcp-promo.netlify.app/bcp", True),
        # Una web cualquiera solo cuenta si además pide claves.
        ("https://sitio-falso.example/bcp/login", True),
        ("https://noticias.example/economia/bcp-sube-sus-tasas", False),
        # Palabra completa: «abcperu» no nombra a «bcp».
        ("https://t.me/abcperu", False),
        # La web oficial nunca se imita a sí misma.
        ("https://www.bcp.com.pe/bcp/login", False),
        # Con 1 o 2 letras casi cualquier ruta coincidiría.
        ("https://t.me/bn_ofertas", False),
    ],
)
def test_marca_en_ruta(enlace, encuentra):
    assert ("marca_en_ruta" in detectar_senales(enlace, OFICIALES)) is encuentra


def test_sin_catalogo_no_hay_marca_en_ruta():
    assert "marca_en_ruta" not in detectar_senales("https://t.me/bcp_soporte", [])


# --- De punta a punta --------------------------------------------------------------------


class ConWeb(Fuente):
    """Fuente que guarda la web que le pidieron revisar."""

    nombre = "con_web"
    titulo = "Lista de prueba"
    usa_web = True

    def __init__(self):
        super().__init__()
        self.webs = []

    def _consultar(self, url, web=""):
        self.webs.append(web)
        hace_una_hora = datetime.now(UTC) - timedelta(hours=1)
        return self.sin_detecciones(hace_una_hora, {"edad_web_dias": 4000})


@pytest.fixture
def fuente(monkeypatch):
    simulada = ConWeb()
    monkeypatch.setattr(modulo_fuentes, "_FUENTES", [simulada])
    return simulada


@pytest.fixture
def edades(monkeypatch):
    pedidas = []

    def edad_en_dias(dominios):
        pedidas.append(list(dominios))
        return 10_000 if dominios else None

    monkeypatch.setattr(orquestador, "edad_en_dias", edad_en_dias)
    return pedidas


def analizar(client, enlace):
    return client.post(reverse("analizar"), {"enlace": enlace}, follow=True)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("enlace", "host", "ruta", "titular"),
    [
        ("https://t.me/ofertas_lima", "t.me", "/ofertas_lima",
         "El enlace pertenece a Telegram, pero no hemos podido verificar el contenido del "
         "grupo o canal."),
        ("https://drive.google.com/file/d/1abc/view", "drive.google.com", "/file/d/1abc/view",
         "El enlace pertenece a Google Drive, pero no hemos podido verificar el contenido del "
         "archivo."),
        ("https://docs.google.com/forms/d/e/1abc/viewform", "docs.google.com",
         "/forms/d/e/1abc/viewform",
         "El enlace pertenece a Google Forms, pero no hemos podido verificar el contenido del "
         "formulario."),
        ("https://discord.gg/abc123", "discord.gg", "/abc123",
         "El enlace pertenece a Discord, pero no hemos podido verificar el contenido del grupo "
         "o canal."),
        ("https://github.com/usuario/proyecto", "github.com", "/usuario/proyecto",
         "El enlace pertenece a GitHub, pero no hemos podido verificar el contenido del "
         "repositorio."),
        ("https://t.me/+AbCdEf123", "t.me", "/+AbCdEf123",
         "El enlace pertenece a Telegram, pero no hemos podido verificar el contenido del grupo "
         "al que invita."),
    ],
)
def test_el_contenido_de_terceros_no_hereda_la_confianza_de_la_plataforma(
    client, monkeypatch, fuente, edades, enlace, host, ruta, titular
):
    red_simulada(monkeypatch, {host: ["8.8.8.8"]}, {(host, ruta): html("<title>Hola</title>")})
    pagina = analizar(client, enlace).content.decode()
    analisis = Analisis.objects.get()
    # Ni Seguro ni Peligroso: sin evidencia queda sin nivel, como contenido no verificado.
    assert (analisis.estado, analisis.nivel) == (Estado.INSUFICIENTE, None)
    assert analisis.senales["contenido_de_terceros"] is True
    # La edad y la reputación de la plataforma no cuentan para el recurso.
    assert analisis.senales["edad_dias"] is None
    assert fuente.webs == [""]
    assert edades == [[]]
    assert analisis.contenido["recurso"] in plataformas.TIPOS_DE_TERCEROS
    assert 'id="resultado-nivel">Contenido no verificado</h1>' in pagina
    assert titular in pagina
    assert "no dice nada de lo que publica cada persona" in pagina
    for texto in ("Ten cuidado</h1>", "Seguro</h1>", "Avisar a un familiar"):
        assert texto not in pagina
    # Lo del grupo no se anota a la web de la plataforma: solo a la dirección.
    assert not Reputacion.objects.filter(tipo=Reputacion.Tipo.DOMINIO).exists()
    assert Reputacion.objects.filter(tipo=Reputacion.Tipo.URL).count() == 1


@pytest.mark.django_db
def test_la_pagina_propia_de_una_plataforma_se_analiza_como_cualquier_web(
    client, monkeypatch, fuente, edades
):
    red_simulada(
        monkeypatch, {"github.com": ["8.8.8.8"]}, {("github.com", "/login"): html("<p>Hola</p>")}
    )
    analizar(client, "https://github.com/login")
    analisis = Analisis.objects.get()
    assert analisis.estado == Estado.COMPLETO
    assert analisis.nivel == Nivel.SEGURO
    assert fuente.webs == ["github.com"]
    assert analisis.contenido["recurso"] == PAGINA_PROPIA


@pytest.mark.django_db
def test_un_grupo_con_el_nombre_de_una_marca_queda_en_ten_cuidado(
    client, monkeypatch, fuente, edades
):
    oficial("bcp.com.pe", "BCP")
    red_simulada(
        monkeypatch, {"t.me": ["8.8.8.8"]}, {("t.me", "/bcp_soporte"): html("<title>Hola</title>")}
    )
    pagina = analizar(client, "https://t.me/bcp_soporte").content.decode()
    analisis = Analisis.objects.get()
    assert analisis.estado == Estado.INSUFICIENTE
    assert analisis.nivel == Nivel.TEN_CUIDADO
    assert "marca_en_ruta" in analisis.senales["heuristicas"]
    assert "marca_en_recurso" in analisis.reglas
    assert analisis.marca_suplantada == "BCP"
    assert "Usa el nombre de BCP en Telegram, pero no coincide con sus canales oficiales." in pagina
    assert "Usa el nombre de BCP en un grupo o canal de Telegram" in pagina


@pytest.mark.django_db
def test_una_web_que_lleva_a_un_grupo_cuenta_su_propia_edad_y_no_la_de_la_plataforma(
    client, monkeypatch, fuente, edades
):
    refresco = '<meta http-equiv="refresh" content="0;url=https://t.me/grupo">'
    red_simulada(
        monkeypatch,
        {"web-propia.example": ["8.8.8.8"], "t.me": ["8.8.8.8"]},
        {
            ("web-propia.example", "/"): html(refresco),
            ("t.me", "/grupo"): html("<title>Grupo</title>"),
        },
    )
    analizar(client, "https://web-propia.example/")
    analisis = Analisis.objects.get()
    assert edades == [["web-propia.example"]]
    assert analisis.contenido["plataforma"] == "telegram"
    assert analisis.estado == Estado.INSUFICIENTE
