"""Un QR con un enlace legítimo de YouTube vale lo mismo que el enlace pegado.

Causa del falso positivo: el modelo local da riesgo «medio» o «alto» a cualquier QR, aunque
no lo puede leer, y esa opinión contaba como evidencia del contenido. Con un enlace sin
nivel, como un video de YouTube, el QR salía «Ten cuidado» con el motivo «La revisión
automática de la imagen también ve señales de estafa», y el mismo enlace pegado salía
«Contenido no verificado». Un QR es un medio de transporte: lo que trae lo lee zxing-cpp y
su enlace pasa por el análisis completo.

Ninguna prueba sale a internet: el DNS y las respuestas de YouTube se simulan con
`red_simulada`, la fuente externa es `Limpia` y el modelo responde lo que el test le pone
en la cola, que es lo que respondió Qwen3-VL 4B con estas mismas imágenes.
"""

import httpx
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from test_acceso import html, red_simulada
from test_engano import Limpia
from test_imagen import PAGO, imagen, qr_png

from analisis import orquestador
from analisis.models import Analisis
from catalogo.models import DominioOficial, Marca
from inteligencia import fuentes as modulo_fuentes
from motor.contenido import CAPTURA, QR, TEXTO, Contenido, EnlaceVisto, explicar_contenido
from motor.estado import Estado
from motor.explicacion import RecursoAjeno, terminos_prohibidos
from motor.legibilidad import INDICE_MINIMO, indice
from motor.riesgo import Nivel

VIDEO = "dQw4w9WgXcQ"
WATCH = f"https://www.youtube.com/watch?v={VIDEO}"
CORTO = f"https://youtu.be/{VIDEO}"
IP_PUBLICA = ["8.8.8.8"]
NOMBRES = {
    "youtu.be": IP_PUBLICA,
    "www.youtube.com": IP_PUBLICA,
    "consent.youtube.com": IP_PUBLICA,
    "consent.google.com": IP_PUBLICA,
    "www.google.com": IP_PUBLICA,
}
PAGINA_DEL_VIDEO = (
    "<html><head><title>Video de música - YouTube</title></head>"
    "<body><h1>Video de música</h1></body></html>"
)
# Lo esencial de la página de consentimiento de Google: dos botones que envían a su web.
PAGINA_DE_CONSENTIMIENTO = (
    "<html><head><title>Antes de ir a YouTube</title></head><body>"
    "<h1>Antes de ir a YouTube</h1>"
    "<form action='https://{host}/save' method='POST'><button>Rechazar todo</button></form>"
    "<form action='https://{host}/save' method='POST'><button>Aceptar todo</button></form>"
    "</body></html>"
)
# Lo que respondió Qwen3-VL 4B el 2026-12-02 con temperatura 0: «codigo_qr», sin
# transcripción ni indicadores, y riesgo medio, o alto si el QR lleva un logo encima.
OPINIONES_DEL_MODELO = [
    {"riesgo": "medio"},
    {"riesgo": "alto"},
    {"riesgo": "alto", "indicadores": [("logo_o_marca", "logo de YouTube")],
     "marcas": ["YouTube"]},
    {"riesgo": "medio", "indicadores": [("enlace_o_qr_visible", "un código QR")]},
]


def redirige(destino, codigo=302):
    return httpx.Response(codigo, headers={"Location": destino})


def youtube(monkeypatch, video=None):
    """youtu.be redirige al video, como hace YouTube. `video` cambia lo que responde."""
    rutas = {
        ("youtu.be", f"/{VIDEO}"): redirige(f"{WATCH}&feature=youtu.be", 301),
        ("www.youtube.com", "/watch"): video or html(PAGINA_DEL_VIDEO),
    }
    return red_simulada(monkeypatch, NOMBRES, rutas)


@pytest.fixture(autouse=True)
def fuentes_limpias(monkeypatch, db):
    """La fuente externa responde sin detecciones y toda web tiene años, como YouTube."""
    monkeypatch.setattr(modulo_fuentes, "_FUENTES", [Limpia()])
    monkeypatch.setattr(orquestador, "edad_en_dias", lambda dominios: 7000)
    marca = Marca.objects.create(nombre="BCP", tipo=Marca.Tipo.BANCO)
    DominioOficial.objects.create(
        marca=marca, dominio="viabcp.com", estado=DominioOficial.Estado.APROBADO,
        fuente_verificacion="https://registro.example/ficha",
    )


def resultado(respuesta) -> tuple[Analisis, str]:
    """El análisis principal al que redirigió el formulario, y su página."""
    ruta = respuesta.redirect_chain[-1][0]
    publico = ruta.rstrip("/").rsplit("/", 1)[1]
    return Analisis.objects.get(publico=publico), respuesta.content.decode()


def pegar_enlace(client, enlace):
    return resultado(client.post(reverse("analizar"), {"enlace": enlace}, follow=True))


def pegar_texto(client, texto):
    return resultado(client.post(reverse("analizar_texto"), {"texto": texto}, follow=True))


def subir(client, datos):
    archivo = SimpleUploadedFile("qr.png", datos, content_type="image/png")
    return resultado(client.post(reverse("analizar_imagen"), {"imagen": archivo}, follow=True))


def subir_qr(client, ia, contenido, transcripcion="", **opinion):
    ia.imagen(transcripcion, tipo="codigo_qr", **opinion)
    return subir(client, qr_png(contenido))


def evaluacion(analisis):
    return analisis.estado, analisis.nivel


# --- La causa: la opinión del modelo sobre un QR no es evidencia ---------------------------


@pytest.mark.parametrize("enlace", [WATCH, CORTO], ids=["youtube.com", "youtu.be"])
@pytest.mark.parametrize("opinion", OPINIONES_DEL_MODELO)
def test_un_qr_con_un_video_de_youtube_vale_lo_mismo_que_el_enlace_pegado(
    client, ia, monkeypatch, enlace, opinion
):
    youtube(monkeypatch)
    directo, _ = pegar_enlace(client, enlace)
    qr, pagina = subir_qr(client, ia, enlace, **opinion)
    texto, _ = pegar_texto(client, f"Mira este video {enlace}")

    assert evaluacion(directo) == (Estado.INSUFICIENTE, None)
    assert evaluacion(qr) == evaluacion(directo) == evaluacion(texto)
    assert qr.tipo_entrada == Analisis.Tipo.QR
    assert qr.contenido["evidencia"] is False
    assert qr.contenido["aporte_modelo"] == 0
    assert qr.puntaje == directo.puntaje == 0
    (hijo,) = qr.enlaces.all()
    assert hijo.desde_cache and hijo.senales == directo.senales
    # Sin nivel la dirección completa no se guarda: puede llevar datos de la persona.
    assert hijo.url == "" and directo.url == ""
    assert 'id="resultado-nivel">Contenido no verificado</h1>' in pagina
    assert "lleva a un perfil o una publicación de YouTube" in pagina
    assert "también ve señales de estafa" not in pagina
    assert "Ten cuidado" not in pagina


def test_el_qr_da_lo_mismo_con_el_modelo_encendido_o_apagado(client, ia, monkeypatch, settings):
    youtube(monkeypatch)
    con_modelo, _ = subir_qr(client, ia, CORTO, riesgo="alto")
    settings.ALERTA_MODELO_URL = ""
    sin_modelo, _ = subir(client, qr_png(CORTO))
    assert evaluacion(con_modelo) == evaluacion(sin_modelo) == (Estado.INSUFICIENTE, None)


def test_una_captura_de_un_chat_con_el_video_vale_lo_mismo_que_el_texto(client, ia, monkeypatch):
    """La opinión sola tampoco es evidencia en una captura: el modelo decidiría el nivel."""
    youtube(monkeypatch)
    ia.imagen(f"Mira este video, te va a gustar: {CORTO}", tipo="mensaje_o_chat", riesgo="medio")
    captura, _ = subir(client, imagen())
    texto, _ = pegar_texto(client, f"Mira este video, te va a gustar: {CORTO}")
    assert captura.tipo_entrada == Analisis.Tipo.CAPTURA
    assert evaluacion(captura) == evaluacion(texto) == (Estado.INSUFICIENTE, None)


# --- Redirecciones legítimas, consentimiento y bloqueos -------------------------------------


@pytest.mark.parametrize("host", ["consent.youtube.com", "consent.google.com"])
def test_la_pagina_de_consentimiento_de_google_no_cambia_el_resultado(
    client, ia, monkeypatch, host
):
    """Desde Europa, YouTube manda primero a su página de consentimiento."""
    ruta = "/m" if host == "consent.youtube.com" else "/ml"
    destino = f"https://{host}{ruta}?continue={WATCH}&gl=DE&hl=es"
    pedidas = red_simulada(monkeypatch, NOMBRES, {
        ("youtu.be", f"/{VIDEO}"): redirige(f"{WATCH}&feature=youtu.be", 301),
        ("www.youtube.com", "/watch"): redirige(destino),
        (host, ruta): html(PAGINA_DE_CONSENTIMIENTO.format(host=host)),
    })
    directo, _ = pegar_enlace(client, CORTO)
    qr, pagina = subir_qr(client, ia, CORTO, riesgo="medio")
    assert evaluacion(directo) == evaluacion(qr) == (Estado.INSUFICIENTE, None)
    assert directo.redirecciones == 2
    assert directo.contenido["plataforma"] == "youtube"
    assert directo.contenido["pagina"] == []
    assert directo.senales["heuristicas"] == []
    assert "Contenido no verificado" in pagina
    # El QR no volvió a la red: su enlace salió de la caché del análisis pegado.
    assert len(pedidas) == 3


@pytest.mark.parametrize("respuesta", [
    redirige(f"https://www.google.com/sorry/index?continue={WATCH}"),
    httpx.Response(403),
    httpx.Response(429),
], ids=["pagina_antibots", "403", "429"])
def test_un_bloqueo_de_youtube_deja_sin_acceso_y_sin_nivel_en_ambos(
    client, ia, monkeypatch, respuesta
):
    red_simulada(monkeypatch, NOMBRES, {
        ("www.youtube.com", "/watch"): respuesta,
        ("www.google.com", "/sorry/index"): httpx.Response(429),
    })
    directo, _ = pegar_enlace(client, WATCH)
    qr, pagina = subir_qr(client, ia, WATCH, riesgo="alto")
    assert evaluacion(directo) == evaluacion(qr) == (Estado.INACCESIBLE, None)
    assert "No pudimos abrir la web a la que lleva el código QR" in pagina


# --- Lo que sí cuenta en un QR -----------------------------------------------------------


def test_un_mensaje_de_estafa_junto_al_qr_no_se_vuelve_seguro_por_el_video(
    client, ia, monkeypatch
):
    """El contexto sube el riesgo, y vale lo mismo que pegado con el enlace."""
    youtube(monkeypatch)
    estafa = "BCP: tu cuenta fue bloqueada. Ingresa tu clave hoy"
    qr, _ = subir_qr(client, ia, CORTO, transcripcion=estafa, riesgo="alto")
    texto, _ = pegar_texto(client, f"{estafa} {CORTO}")
    assert qr.tipo_entrada == Analisis.Tipo.QR
    assert qr.nivel is not None and qr.nivel >= Nivel.PELIGROSO
    assert (qr.nivel, qr.puntaje, qr.estado) == (texto.nivel, texto.puntaje, texto.estado)
    assert qr.contenido["aporte_modelo"] == 0


def test_una_cita_del_modelo_en_el_texto_del_qr_si_suma_sus_puntos(client, ia, monkeypatch):
    youtube(monkeypatch)
    aviso = "Último aviso: ganaste un premio, escanea hoy"
    qr, _ = subir_qr(
        client, ia, CORTO, transcripcion=aviso, riesgo="alto",
        indicadores=[("premio_o_regalo", "ganaste un premio")],
    )
    assert qr.contenido["evidencia"] is True
    assert qr.contenido["aporte_modelo"] == 10
    assert qr.nivel is not None and qr.nivel >= Nivel.TEN_CUIDADO


def test_un_qr_de_pago_sigue_en_ten_cuidado_con_el_modelo_encendido(client, ia):
    qr, _ = subir_qr(client, ia, PAGO, riesgo="medio")
    assert qr.nivel == Nivel.TEN_CUIDADO
    assert qr.estado == Estado.COMPLETO


def test_un_qr_hacia_una_pagina_falsa_no_suma_la_opinion_ni_la_repite(client, ia, monkeypatch):
    falsa = (
        "<html><head><title>BCP | Banca por Internet</title></head><body>"
        "<h1>Banca por Internet BCP</h1><form action='/entrar'>"
        "<label>Clave de internet</label><input type='password' name='clave'>"
        "</form></body></html>"
    )
    red_simulada(monkeypatch, {"banca-movil-pe.example": IP_PUBLICA}, {
        ("banca-movil-pe.example", "/"): html(falsa),
    })
    directo, _ = pegar_enlace(client, "https://banca-movil-pe.example/")
    qr, pagina = subir_qr(client, ia, "https://banca-movil-pe.example/", riesgo="alto")
    assert directo.nivel >= Nivel.PELIGROSO
    assert (qr.nivel, qr.puntaje) == (directo.nivel, directo.puntaje)
    assert "también ve señales de estafa" not in pagina


# --- Explicación de un enlace a contenido de terceros --------------------------------------

RECURSOS = [
    RecursoAjeno("YouTube", "perfil_o_publicacion"),
    RecursoAjeno("Telegram", "grupo_o_canal"),
    RecursoAjeno("Google Drive", "archivo"),
]


@pytest.mark.parametrize("tipo", [CAPTURA, QR, TEXTO])
@pytest.mark.parametrize("recurso", RECURSOS, ids=lambda recurso: recurso.plataforma)
def test_sin_nivel_el_contenido_nombra_la_plataforma_como_el_enlace_pegado(tipo, recurso):
    contenido = Contenido(
        tipo=tipo, hay_texto=tipo != QR, qr=("enlace",) if tipo == QR else (),
        enlaces=(EnlaceVisto("plataforma.example", None, "insuficiente", recurso=recurso),),
    )
    explicacion = explicar_contenido(None, contenido, None, Estado.INSUFICIENTE)
    assert explicacion.etiqueta == "Contenido no verificado"
    assert f"de {recurso.plataforma}, pero no pudimos revisar su contenido" in explicacion.titular
    assert f"Que {recurso.plataforma} sea conocida" in explicacion.motivos[0]
    texto = " ".join([explicacion.titular, *explicacion.motivos, *explicacion.acciones])
    assert indice(texto) >= INDICE_MINIMO, texto
    assert terminos_prohibidos(texto) == [], texto
    for palabra in ("Seguro", "Ten cuidado", "Peligroso", "Peligro alto"):
        assert palabra not in texto


# --- Una marca con su web oficial y el texto de un QR ---------------------------------------


def test_nombrar_a_youtube_con_su_web_oficial_no_vuelve_seguro_el_mensaje(client, monkeypatch):
    """Con YouTube en el catálogo, su dominio en el mensaje no es evidencia ni de riesgo ni
    de confianza: el mensaje toma el estado del video, como pegado."""
    marca = Marca.objects.create(nombre="YouTube", tipo=Marca.Tipo.SERVICIO)
    DominioOficial.objects.create(
        marca=marca, dominio="youtube.com", estado=DominioOficial.Estado.APROBADO,
        fuente_verificacion="https://registro.example/ficha",
    )
    youtube(monkeypatch)
    directo, _ = pegar_enlace(client, WATCH)
    texto, _ = pegar_texto(client, f"Te paso el enlace que te comenté ayer: {WATCH}")
    assert texto.contenido["marcas"] == ["YouTube"] and texto.senales["marca"] == 0
    assert evaluacion(texto) == evaluacion(directo) == (Estado.INSUFICIENTE, None)


@pytest.mark.parametrize("modelo", ["apagado", "lee_el_qr"])
def test_el_texto_de_un_qr_pasa_por_las_reglas_como_un_mensaje(client, ia, settings, modelo):
    cotidiano = "Hola, nos vemos a las 5 en la plaza. Llevo la pelota."
    estafa = "BCP: su cuenta será bloqueada hoy. Responda con su clave de 6 dígitos y su DNI."
    pegado, _ = pegar_texto(client, estafa)
    if modelo == "apagado":
        settings.ALERTA_MODELO_URL = ""
    else:
        ia.imagen(tipo="codigo_qr", riesgo="medio")
        ia.imagen(tipo="codigo_qr", riesgo="medio")
    sin_relacion, _ = subir(client, qr_png(cotidiano))
    de_estafa, _ = subir(client, qr_png(estafa))
    assert evaluacion(sin_relacion) == (Estado.IRRELEVANTE, None)
    assert (de_estafa.nivel, de_estafa.reglas) == (pegado.nivel, pegado.reglas)
    assert de_estafa.nivel >= Nivel.PELIGROSO
