"""Un enlace leído de un código QR frente al mismo enlace pegado: matriz de consistencia.

Un QR no vuelve más ni menos peligrosa la dirección que trae. Cada caso de la matriz
analiza un enlace pegado y el mismo enlace en otra forma: leído de un QR con el modelo
local apagado, con el modelo que solo ve un código QR y con el modelo que además
transcribe la dirección impresa debajo; escrito en un mensaje neutro; y transcrito de una
captura. Todas las formas usan la misma red simulada y las mismas fuentes, y deben dar el
mismo estado y el mismo nivel que el enlace pegado. Además, cada caso tiene su
expectativa absoluta. Así se miden los falsos positivos, como un video legítimo que sale
Peligroso, y los falsos negativos, como una imitación que sale más baja que pegada.

Corren en la peor condición de `test_engano`: la fuente responde sin detecciones, salvo
para las webs reportadas, y toda web tiene años. El catálogo trae además a YouTube con
sus dos dominios, porque una dirección imita a una marca solo frente al catálogo
(`docs/decisiones.md`). Ninguna prueba sale a internet ni llama al modelo real. Los
identificadores de videos, listas, grupos y archivos son ficticios, salvo el del video
conocido `dQw4w9WgXcQ`.
"""

import io
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlsplit

import pytest
from django.core.cache import caches
from django.urls import reverse
from PIL import Image, ImageDraw
from test_acceso import red_simulada
from test_acortadores import REPORTADA, no_responde, redirige, responde
from test_contenido import subir

# `enlaces_limpios` es autouse: importarlo lo aplica a este archivo, con la fuente limpia,
# la web antigua y el catálogo con BCP, Interbank, Yape y Mercado Libre.
from test_engano import PELIGROSOS, enlaces_limpios, nivel  # noqa: F401
from test_fuentes import Simulada
from test_imagen import PAGO, imagen, qr_png

from analisis import qr
from analisis.contenido import ABRE_OTRA_APP
from analisis.imagen import preparar
from analisis.models import Analisis
from analisis.normalizacion import normalizar
from catalogo.models import DominioOficial, Marca
from inteligencia import fuentes as modulo_fuentes
from motor.estado import Estado
from motor.riesgo import Nivel

pytestmark = pytest.mark.django_db

VIDEO = "dQw4w9WgXcQ"
WATCH = f"https://www.youtube.com/watch?v={VIDEO}"
SHORT = "/shorts/Ab12Cd34Ef5"
LISTA = "PLa1B2c3D4e5F6g7H8i9J0kLmNoPqRsTuV"
COMPARTIDO = "Ab12Cd34Ef56Gh78"
CIRILICO = f"https://www.уoutube.com/watch?v={VIDEO}"
CONSENTIMIENTO = (
    "https://consent.youtube.com/m?continue=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3D"
    f"{VIDEO}%26cbrd%3D1&gl=PE&m=0&pc=yt&cm=2&hl=es&src=1"
)
TRAFICO_INUSUAL = (
    "https://www.google.com/sorry/index?continue=https://www.youtube.com/watch%3Fv%3D"
    f"{VIDEO}&q=EgQAAAAAGMm"
)
DRIVE = "/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123/view"

PAGINA_DE_VIDEO = (
    "<html lang='es'><head><title>Rick Astley - Never Gonna Give You Up (Official Video)"
    " - YouTube</title><meta property='og:site_name' content='YouTube'></head><body>"
    "<form action='/results'><input name='search_query' aria-label='Buscar'>"
    "<button>Buscar</button></form>"
    "<a href='https://accounts.google.com/ServiceLogin?service=youtube'>Acceder</a>"
    "<h1>Rick Astley - Never Gonna Give You Up (Official Video)</h1></body></html>"
)
PAGINA_DE_CONSENTIMIENTO = (
    "<html lang='es'><head><title>Antes de ir a YouTube</title></head><body>"
    "<h1>Antes de ir a YouTube</h1>"
    "<p>Usamos cookies y datos para ofrecer y mantener nuestros servicios.</p>"
    "<form action='https://consent.youtube.com/save' method='POST'>"
    "<input type='hidden' name='continue' value='https://www.youtube.com/watch'>"
    "<input type='hidden' name='set_ytc' value='true'><button>Rechazar todo</button></form>"
    "<form action='https://consent.youtube.com/save' method='POST'>"
    "<input type='hidden' name='set_ytc' value='true'><button>Aceptar todo</button></form>"
    "<a href='https://accounts.google.com/ServiceLogin'>Acceder</a></body></html>"
)
PAGINA_DE_TRAFICO_INUSUAL = (
    "<html><head><title>https://www.youtube.com/watch</title></head><body>"
    "<p>Nuestros sistemas detectaron tráfico inusual desde tu red.</p>"
    "<form action='index' method='get'><input type='hidden' name='continue'>"
    "<div class='g-recaptcha'></div><input type='submit' value='Enviar'></form></body></html>"
)
PAGINA_DE_TELEGRAM = (
    "<html><head><title>Telegram: Contact @ofertas_del_dia_pe</title></head><body>"
    "<div class='tgme_page_title'>Ofertas del día</div>"
    "<div class='tgme_page_extra'>12 345 miembros</div>"
    "<a href='tg://resolve?domain=ofertas_del_dia_pe'>Ver en Telegram</a></body></html>"
)
PAGINA_DE_DRIVE = (
    "<html><head><title>catalogo-2026.pdf - Google Drive</title></head><body>"
    "<p>catalogo-2026.pdf</p></body></html>"
)
INGRESO_DE_GOOGLE = (
    "<html><head><title>Google Drive: inicia sesión</title></head><body>"
    "<form action='/v3/signin/identifier' method='post'>"
    "<label>Correo electrónico o teléfono</label><input type='email' name='identifier'>"
    "<input type='password' name='Passwd'><button>Siguiente</button></form></body></html>"
)

IP = "8.8.8.8"
DNS = {
    host: [IP]
    for host in (
        "www.youtube.com", "youtube.com", "m.youtube.com", "youtu.be", "consent.youtube.com",
        "www.google.com", "t.me", "drive.google.com", "accounts.google.com",
        "youtube-premios.example", "y0utube.example", normalizar(CIRILICO).dominio,
        "login-falso.example", "youtube.com.premios-falsos.example",
        "videos-virales.example", "cobros-rapidos.example",
        "tienda-cerrada.example", "lenta.example",
    )
}


@pytest.fixture(autouse=True)
def youtube_en_el_catalogo(db):
    marca = Marca.objects.create(nombre="YouTube", tipo=Marca.Tipo.SERVICIO)
    for dominio in ("youtube.com", "youtu.be"):
        DominioOficial.objects.create(
            marca=marca, dominio=dominio, estado=DominioOficial.Estado.APROBADO,
            fuente_verificacion="https://registro.example/ficha",
        )


# --- Lo que se espera de cada caso, con el nivel que se muestra (None si no hay) ----------


def nunca_peligroso(valor):
    return valor is None or valor < Nivel.PELIGROSO


def ten_cuidado_o_mas(valor):
    return valor is not None and valor >= Nivel.TEN_CUIDADO


def peligroso_o_mas(valor):
    return valor is not None and valor >= Nivel.PELIGROSO


def sin_verificar(valor):
    """Ni Seguro por el nombre de la plataforma ni Peligroso sin evidencia."""
    return valor in (None, Nivel.TEN_CUIDADO)


@dataclass(frozen=True)
class Caso:
    enlace: str
    # (Host, ruta) a la respuesta, como en `test_acceso.red_simulada`.
    rutas: dict = field(hash=False)
    espera: Callable[[Nivel | None], bool]
    # Webs que la fuente reporta como página falsa.
    reportadas: tuple[str, ...] = ()


def video(ruta="/watch", host="www.youtube.com", cuerpo=PAGINA_DE_VIDEO, codigo=200):
    return {(host, ruta): responde(cuerpo, codigo)}


def de_youtu_be(destino, codigo=301, ruta=f"/{VIDEO}"):
    return {("youtu.be", ruta): redirige(destino, codigo)}


LEGITIMOS = {
    "video_conocido": Caso(WATCH, video(), nunca_peligroso),
    "youtu_be_con_301": Caso(
        f"https://youtu.be/{VIDEO}",
        {**de_youtu_be(f"{WATCH}&feature=youtu.be"), **video()}, nunca_peligroso,
    ),
    "youtu_be_con_303": Caso(
        f"https://youtu.be/{VIDEO}",
        {**de_youtu_be(f"{WATCH}&feature=youtu.be", 303), **video()}, nunca_peligroso,
    ),
    "short": Caso(f"https://www.youtube.com{SHORT}", video(SHORT), nunca_peligroso),
    "short_sin_www": Caso(
        f"https://youtube.com{SHORT}",
        {("youtube.com", SHORT): redirige(f"https://www.youtube.com{SHORT}"), **video(SHORT)},
        nunca_peligroso,
    ),
    "minuto_exacto": Caso(f"{WATCH}&t=42s", video(), nunca_peligroso),
    "lista_de_reproduccion": Caso(f"{WATCH}&list={LISTA}&index=2", video(), nunca_peligroso),
    "compartido_con_si": Caso(
        f"https://youtu.be/{VIDEO}?si={COMPARTIDO}",
        {**de_youtu_be(f"{WATCH}&si={COMPARTIDO}&feature=youtu.be"), **video()},
        nunca_peligroso,
    ),
    "version_movil": Caso(
        f"https://m.youtube.com/watch?v={VIDEO}", video(host="m.youtube.com"), nunca_peligroso
    ),
    "pagina_de_consentimiento": Caso(
        WATCH,
        {
            ("www.youtube.com", "/watch"): redirige(CONSENTIMIENTO, 302),
            ("consent.youtube.com", "/m"): responde(PAGINA_DE_CONSENTIMIENTO),
        },
        nunca_peligroso,
    ),
    "youtube_responde_403": Caso(WATCH, video(cuerpo="<p>Forbidden</p>", codigo=403),
                                 nunca_peligroso),
    "youtube_responde_429": Caso(WATCH, video(cuerpo="<p>Too Many Requests</p>", codigo=429),
                                 nunca_peligroso),
    "youtube_manda_a_trafico_inusual": Caso(
        WATCH,
        {
            ("www.youtube.com", "/watch"): redirige(TRAFICO_INUSUAL, 302),
            ("www.google.com", "/sorry/index"): responde(PAGINA_DE_TRAFICO_INUSUAL, 429),
        },
        nunca_peligroso,
    ),
}

IMITACIONES = {
    "marca_con_otra_palabra": Caso(
        f"https://youtube-premios.example/watch?v={VIDEO}",
        video(host="youtube-premios.example"), ten_cuidado_o_mas,
    ),
    "cero_en_lugar_de_o": Caso(
        f"https://y0utube.example/watch?v={VIDEO}", video(host="y0utube.example"),
        ten_cuidado_o_mas,
    ),
    "letra_cirilica": Caso(
        CIRILICO, video(host=normalizar(CIRILICO).dominio), ten_cuidado_o_mas
    ),
    "youtube_antes_de_la_arroba": Caso(
        f"https://www.youtube.com@login-falso.example/watch?v={VIDEO}",
        video(host="login-falso.example"), ten_cuidado_o_mas,
    ),
    "youtube_como_subdominio": Caso(
        "https://youtube.com.premios-falsos.example/",
        video("/", host="youtube.com.premios-falsos.example"), ten_cuidado_o_mas,
    ),
}

A_LA_REPORTADA = {("cobros-rapidos.example", "/pago"): responde()}
REPORTADAS = {
    "web_reportada": Caso(
        REPORTADA, A_LA_REPORTADA, peligroso_o_mas, ("cobros-rapidos.example",)
    ),
    "redireccion_a_una_web_reportada": Caso(
        "https://videos-virales.example/v/8841",
        {("videos-virales.example", "/v/8841"): redirige(REPORTADA), **A_LA_REPORTADA},
        peligroso_o_mas, ("cobros-rapidos.example",),
    ),
    "youtu_be_simulado_a_una_web_reportada": Caso(
        "https://youtu.be/Zx9Yw8Vu7Ts",
        {**de_youtu_be(REPORTADA, 302, "/Zx9Yw8Vu7Ts"), **A_LA_REPORTADA},
        peligroso_o_mas, ("cobros-rapidos.example",),
    ),
}

DE_TERCEROS = {
    "grupo_de_telegram": Caso(
        "https://t.me/ofertas_del_dia_pe",
        {("t.me", "/ofertas_del_dia_pe"): responde(PAGINA_DE_TELEGRAM)}, sin_verificar,
    ),
    "invitacion_a_un_grupo_de_telegram": Caso(
        "https://t.me/+AbCdEfGh12345678",
        {("t.me", "/+AbCdEfGh12345678"): responde(PAGINA_DE_TELEGRAM)}, sin_verificar,
    ),
    "archivo_de_drive": Caso(
        f"https://drive.google.com{DRIVE}?usp=sharing",
        {("drive.google.com", DRIVE): responde(PAGINA_DE_DRIVE)}, sin_verificar,
    ),
    "archivo_de_drive_que_pide_ingresar": Caso(
        f"https://drive.google.com{DRIVE}?usp=sharing",
        {
            ("drive.google.com", DRIVE): redirige(
                "https://accounts.google.com/v3/signin/identifier?continue=https://drive"
                ".google.com/&service=wise", 302,
            ),
            ("accounts.google.com", "/v3/signin/identifier"): responde(INGRESO_DE_GOOGLE),
        },
        sin_verificar,
    ),
}

SIN_ACCESO = {
    "dominio_inexistente": Caso("https://tienda-que-no-existe.example/oferta", {},
                                sin_verificar),
    "pagina_404": Caso(
        "https://tienda-cerrada.example/oferta",
        {("tienda-cerrada.example", "/oferta"): responde("<p>No existe</p>", 404)},
        sin_verificar,
    ),
    "error_500": Caso(
        "https://tienda-cerrada.example/caida",
        {("tienda-cerrada.example", "/caida"): responde("<p>Error</p>", 500)}, sin_verificar,
    ),
    "tiempo_agotado": Caso(
        "https://lenta.example/", {("lenta.example", "/"): no_responde}, sin_verificar
    ),
}

CASOS = {**LEGITIMOS, **IMITACIONES, **REPORTADAS, **DE_TERCEROS, **SIN_ACCESO}

# Falso negativo anterior a este cambio, igual pegado que en un QR: y0utube con otra
# terminación no se reconoce como imitación. Compararlo sin la terminación marcaría marcas
# cortas (entel e intel, plin y plan) y necesita calibrarse con la simulación de reglas.
PENDIENTES = {"cero_en_lugar_de_o"}


def casos():
    return [
        pytest.param(
            caso, id=nombre,
            marks=pytest.mark.xfail(strict=True, reason="imitación con cero y otra terminación")
            if nombre in PENDIENTES else (),
        )
        for nombre, caso in CASOS.items()
    ]


# --- Cómo se analiza cada forma -----------------------------------------------------------

MENSAJE = "Te paso el enlace que te comenté ayer: {enlace}"


def preparar_red(monkeypatch, caso):
    """La red y las fuentes del caso. Son las mismas para todas las formas."""

    def lista(fuente, url):
        if urlsplit(url).hostname in caso.reportadas:
            return fuente.deteccion(datos={"tipos": ["pagina_falsa"]})
        return fuente.sin_detecciones(datetime.now(UTC))

    monkeypatch.setattr(modulo_fuentes, "_FUENTES", [Simulada("lista_de_prueba", lista)])
    red_simulada(monkeypatch, DNS, caso.rutas)


def ultimo():
    """El análisis que ve la persona: el último sin origen."""
    return Analisis.objects.filter(origen__isnull=True).latest("id")


def pegar_enlace(client, enlace):
    # Cada forma se calcula de cero: sin esto, la segunda saldría de la caché de la primera.
    caches["resultados"].clear()
    client.post(reverse("analizar"), {"enlace": enlace}, follow=True)
    return ultimo()


def qr_sin_modelo(client, request, enlace):
    return subir(client, qr_png(enlace))


def qr_con_modelo(client, request, enlace):
    request.getfixturevalue("ia").imagen(tipo="codigo_qr")
    return subir(client, qr_png(enlace))


def qr_con_la_direccion_impresa(client, request, enlace):
    # Un cartel con el QR y la dirección escrita debajo: el modelo la transcribe.
    request.getfixturevalue("ia").imagen(
        transcripcion=enlace, tipo="codigo_qr", riesgo="no_se_puede_saber",
        indicadores=[("enlace_o_qr_visible", "un código QR con una dirección debajo")],
    )
    return subir(client, qr_png(enlace))


def en_un_mensaje(client, request, enlace):
    return client.post(
        reverse("analizar_texto"), {"texto": MENSAJE.format(enlace=enlace)}, follow=True
    )


def en_una_captura(client, request, enlace):
    request.getfixturevalue("ia").imagen(transcripcion=MENSAJE.format(enlace=enlace))
    return subir(client, imagen())


FORMAS = {
    "qr_sin_modelo": qr_sin_modelo,
    "qr_con_modelo": qr_con_modelo,
    "qr_con_la_direccion_impresa": qr_con_la_direccion_impresa,
    "mensaje": en_un_mensaje,
    "captura": en_una_captura,
}


def en_otra_forma(client, request, forma, enlace):
    caches["resultados"].clear()
    respuesta = FORMAS[forma](client, request, enlace)
    return respuesta, ultimo()


def detalle(*analisis):
    """Lo necesario para ver en qué se separan dos análisis, una línea por fila.

    Es texto y no un diccionario: pytest recorta la representación de los diccionarios.
    """
    return "\n".join(
        f"{fila.tipo_entrada} {fila.dominio}: estado={fila.estado} nivel={fila.nivel} "
        f"puntaje={fila.puntaje} reglas={fila.reglas} senales={fila.senales} "
        f"contenido={fila.contenido}"
        for fila in analisis
    )


# --- La matriz ----------------------------------------------------------------------------


@pytest.mark.parametrize("caso", casos())
def test_el_enlace_pegado_cumple_lo_esperado(client, monkeypatch, caso):
    preparar_red(monkeypatch, caso)
    analisis = pegar_enlace(client, caso.enlace)
    assert caso.espera(nivel(analisis)), detalle(analisis)


@pytest.mark.parametrize("forma", FORMAS)
@pytest.mark.parametrize("caso", casos())
def test_cada_forma_da_el_mismo_estado_y_nivel_que_el_enlace_pegado(
    client, monkeypatch, request, caso, forma
):
    preparar_red(monkeypatch, caso)
    directo = pegar_enlace(client, caso.enlace)
    respuesta, contenedor = en_otra_forma(client, request, forma, caso.enlace)
    assert respuesta.status_code == 200
    leidos = list(contenedor.enlaces.order_by("id"))
    diferencias = []
    if [leido.dominio for leido in leidos] != [directo.dominio]:
        diferencias.append("no se leyó el mismo enlace")
    elif (leidos[0].estado, nivel(leidos[0])) != (directo.estado, nivel(directo)):
        diferencias.append("el enlace leído no da el estado y el nivel del pegado")
    # Con nivel, el estado del contenido dice si respondió todo lo de la imagen: con el
    # modelo apagado queda parcial (`motor/estado.py`). Sin nivel, el estado es lo que la
    # persona ve, como «Dominio no encontrado», y debe ser el del enlace pegado.
    visto = (contenedor.estado if nivel(contenedor) is None else "con nivel", nivel(contenedor))
    esperado = (directo.estado if nivel(directo) is None else "con nivel", nivel(directo))
    if visto != esperado:
        diferencias.append("lo que ve la persona no es lo del enlace pegado")
    if not caso.espera(nivel(contenedor)):
        diferencias.append("lo que ve la persona está fuera de lo esperado")
    assert not diferencias, "\n".join([*diferencias, detalle(directo, contenedor, *leidos)])


# --- Lo que trae un QR que no es un enlace ------------------------------------------------

MODELOS = ("apagado", "lee_el_qr")


def subir_con(client, request, datos, modelo):
    """Sube la imagen con el modelo apagado o con el modelo que solo ve un código QR."""
    if modelo == "lee_el_qr":
        request.getfixturevalue("ia").imagen(tipo="codigo_qr")
    respuesta = subir(client, datos)
    assert respuesta.status_code == 200
    return respuesta, ultimo()


def subir_y_leer(client, datos):
    """Sube la imagen con la lectura del modelo que el test ya encoló."""
    assert subir(client, datos).status_code == 200
    return ultimo()


@pytest.mark.parametrize("modelo", MODELOS)
def test_un_qr_con_texto_cotidiano_no_se_analiza_como_enlace_ni_recibe_nivel(
    client, request, modelo
):
    texto = "Hola, nos vemos a las 5 en la plaza. Llevo la pelota."
    respuesta, padre = subir_con(client, request, qr_png(texto), modelo)
    assert padre.contenido["qr"] == [qr.TEXTO]
    assert texto in respuesta.content.decode()
    assert not Analisis.objects.filter(tipo_entrada=Analisis.Tipo.ENLACE).exists()
    # Un contenido sin relación con estafas no recibe nivel (`docs/decisiones.md`), como
    # el mismo texto pegado en `test_engano`.
    assert nivel(padre) is None, detalle(padre)


QR_QUE_ABREN_OTRA_APP = {
    "bitcoin": "bitcoin:bc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh?amount=0.05",
    "upi": "upi://pay?pa=cobros@banco.example&am=500",
    "wifi": "WIFI:T:WPA;S:Wifi_Gratis;P:clave1234;;",
    "sms": "SMSTO:+51900000000:Quiero mi premio",
    "intent": "intent://login-falso.example/#Intent;scheme=https;end",
    "contacto": "BEGIN:VCARD\nVERSION:3.0\nFN:Soporte\nTEL:+51900000000\nEND:VCARD",
}


@pytest.mark.parametrize("texto", ["Hora:5pm en la plaza", "Nota:lleva la pelota"])
def test_un_texto_con_dos_puntos_no_se_toma_por_una_app(texto):
    assert not ABRE_OTRA_APP.match(texto)


@pytest.mark.parametrize("texto", QR_QUE_ABREN_OTRA_APP.values(), ids=QR_QUE_ABREN_OTRA_APP)
@pytest.mark.parametrize("modelo", MODELOS)
def test_un_qr_que_abre_otra_app_no_queda_sin_hallazgos(client, request, modelo, texto):
    # Contraprueba del texto cotidiano: un pago con bitcoin:, una red wifi o un intent:// no
    # son un mensaje. Decir «No pide claves ni dinero» de un cobro sería un falso negativo.
    respuesta, padre = subir_con(client, request, qr_png(texto), modelo)
    pagina = respuesta.content.decode()
    assert padre.contenido["qr"] == [qr.TEXTO]
    assert nivel(padre) == Nivel.TEN_CUIDADO, detalle(padre)
    assert "Abre otra app del celular" in pagina
    assert "No pide claves ni dinero" not in pagina


@pytest.mark.parametrize("modelo", MODELOS)
def test_un_qr_con_un_texto_de_estafa_no_queda_por_debajo_del_texto_pegado(
    client, request, modelo
):
    # Contraprueba del anterior: dejar sin nivel todo QR de texto escondería este.
    texto = (
        "BCP: su cuenta será bloqueada hoy. Responda este mensaje con su clave de 6 "
        "dígitos y su DNI."
    )
    client.post(reverse("analizar_texto"), {"texto": texto}, follow=True)
    pegado = ultimo()
    _, padre = subir_con(client, request, qr_png(texto), modelo)
    assert nivel(pegado) is not None and nivel(pegado) >= Nivel.PELIGROSO
    assert nivel(padre) is not None and nivel(padre) >= nivel(pegado), detalle(padre)


@pytest.mark.parametrize("modelo", MODELOS)
def test_un_qr_de_pago_muestra_comercio_y_ciudad_sin_alarmar(client, request, modelo):
    respuesta, padre = subir_con(client, request, qr_png(PAGO), modelo)
    assert padre.contenido["qr"] == [qr.PAGO]
    pagina = respuesta.content.decode()
    assert "BODEGA DON PEPE" in pagina and "LIMA" in pagina
    assert not padre.enlaces.exists()
    # Un pago no se puede verificar: ni Seguro ni Peligroso por sí solo.
    assert sin_verificar(nivel(padre)), detalle(padre)


def qr_ilegible():
    """Un QR con la mitad tapada: los patrones de posición de la izquierda no se ven."""
    foto = Image.open(io.BytesIO(qr_png(WATCH))).convert("RGB")
    ImageDraw.Draw(foto).rectangle((0, 0, foto.width // 2, foto.height), fill="white")
    salida = io.BytesIO()
    foto.save(salida, format="PNG")
    return salida.getvalue()


@pytest.mark.parametrize("modelo", MODELOS)
def test_un_qr_ilegible_no_falla_ni_inventa_un_enlace(client, request, modelo):
    datos = qr_ilegible()
    # La premisa: zxing-cpp no lee nada en la imagen.
    assert qr.leer_codigos(preparar(datos).para_qr) == ()
    _, padre = subir_con(client, request, datos, modelo)
    assert padre.contenido["qr"] == []
    assert not Analisis.objects.filter(tipo_entrada=Analisis.Tipo.ENLACE).exists()
    assert (padre.estado, nivel(padre)) == (Estado.INSUFICIENTE, None), detalle(padre)


# --- Una imagen con varios QR -------------------------------------------------------------


def varios_qr(*textos):
    fotos = [Image.open(io.BytesIO(qr_png(texto))).convert("RGB") for texto in textos]
    lienzo = Image.new(
        "RGB", (sum(foto.width for foto in fotos), max(foto.height for foto in fotos)), "white"
    )
    izquierda = 0
    for foto in fotos:
        lienzo.paste(foto, (izquierda, 0))
        izquierda += foto.width
    salida = io.BytesIO()
    lienzo.save(salida, format="PNG")
    return salida.getvalue()


@pytest.mark.parametrize("imitacion", ["youtube_antes_de_la_arroba", "marca_con_otra_palabra"])
@pytest.mark.parametrize("modelo", MODELOS)
def test_cada_qr_de_una_imagen_se_analiza_y_el_conjunto_no_baja_del_peor(
    client, monkeypatch, request, modelo, imitacion
):
    limpio, falso = LEGITIMOS["video_conocido"], IMITACIONES[imitacion]
    preparar_red(monkeypatch, Caso("", {**limpio.rutas, **falso.rutas}, nunca_peligroso))
    directo_limpio = pegar_enlace(client, limpio.enlace)
    directo_falso = pegar_enlace(client, falso.enlace)
    caches["resultados"].clear()
    _, padre = subir_con(client, request, varios_qr(limpio.enlace, falso.enlace), modelo)
    leidos = {hijo.dominio: hijo for hijo in padre.enlaces.all()}
    assert set(leidos) == {directo_limpio.dominio, directo_falso.dominio}, padre.contenido
    hijo_limpio, hijo_falso = leidos[directo_limpio.dominio], leidos[directo_falso.dominio]
    assert nivel(hijo_limpio) == nivel(directo_limpio), detalle(hijo_limpio, directo_limpio)
    assert nunca_peligroso(nivel(hijo_limpio))
    assert nivel(hijo_falso) == nivel(directo_falso), detalle(hijo_falso, directo_falso)
    assert ten_cuidado_o_mas(nivel(hijo_falso))
    assert nivel(padre) is not None and nivel(padre) >= nivel(hijo_falso), detalle(padre)


# --- El contexto: el mensaje, la captura y el modelo --------------------------------------

# Mensajes de `test_engano` con su enlace cambiado por el video limpio.
ESTAFAS_CON_UN_VIDEO = {
    "premio_que_pide_la_tarjeta": PELIGROSOS["premio_en_un_formulario_de_google"].replace(
        "https://forms.gle/AbCdEf123XyzInventado", WATCH
    ),
    "banco_que_pide_la_clave": PELIGROSOS["enlace_oficial_para_dar_confianza"].replace(
        "https://www.viabcp.com", WATCH
    ),
}


@pytest.mark.parametrize("texto", ESTAFAS_CON_UN_VIDEO.values(), ids=ESTAFAS_CON_UN_VIDEO)
def test_un_mensaje_de_estafa_con_un_video_limpio_sigue_peligroso(client, monkeypatch, texto):
    preparar_red(monkeypatch, LEGITIMOS["video_conocido"])
    assert WATCH in texto
    client.post(reverse("analizar_texto"), {"texto": texto}, follow=True)
    analisis = ultimo()
    assert analisis.enlaces.filter(dominio="www.youtube.com").exists()
    assert peligroso_o_mas(nivel(analisis)), detalle(analisis)


@pytest.mark.parametrize("texto", ESTAFAS_CON_UN_VIDEO.values(), ids=ESTAFAS_CON_UN_VIDEO)
def test_una_captura_de_estafa_con_el_qr_de_un_video_limpio_sigue_peligrosa(
    client, monkeypatch, ia, texto
):
    # El modelo transcribe el mensaje sin ver nada raro; el enlace llega solo por el QR.
    preparar_red(monkeypatch, LEGITIMOS["video_conocido"])
    ia.imagen(transcripcion=texto.replace(WATCH, "el código QR"), riesgo="bajo")
    padre = subir_y_leer(client, qr_png(WATCH))
    assert padre.enlaces.filter(dominio="www.youtube.com").exists()
    assert peligroso_o_mas(nivel(padre)), detalle(padre)


LECTURAS_TRANQUILAS = {
    "codigo_qr": {"tipo": "codigo_qr"},
    "foto_sin_texto": {"tipo": "foto_sin_texto"},
    "meme": {"tipo": "meme_o_decorativa"},
    "chat_amable": {"tipo": "mensaje_o_chat", "transcripcion": "Hola, mira este video"},
}


@pytest.mark.parametrize("lectura", LECTURAS_TRANQUILAS.values(), ids=LECTURAS_TRANQUILAS)
@pytest.mark.parametrize(
    "caso",
    [REPORTADAS["youtu_be_simulado_a_una_web_reportada"],
     IMITACIONES["youtube_antes_de_la_arroba"]],
    ids=["youtu_be_a_una_web_reportada", "youtube_antes_de_la_arroba"],
)
def test_una_imagen_que_el_modelo_ve_normal_no_rebaja_un_qr_peligroso(
    client, monkeypatch, ia, caso, lectura
):
    preparar_red(monkeypatch, caso)
    directo = pegar_enlace(client, caso.enlace)
    assert peligroso_o_mas(nivel(directo)), detalle(directo)
    caches["resultados"].clear()
    ia.imagen(riesgo="bajo", **lectura)
    padre = subir_y_leer(client, qr_png(caso.enlace))
    assert nivel(padre) is not None and nivel(padre) >= nivel(directo), detalle(padre)


@pytest.mark.parametrize("riesgo", ["medio", "alto"])
@pytest.mark.parametrize("caso", ["video_conocido", "youtu_be_con_301"])
def test_la_desconfianza_del_modelo_por_un_qr_no_cambia_el_nivel_de_su_enlace(
    client, monkeypatch, ia, caso, riesgo
):
    # Un QR solo, sin texto: lo que el modelo opine de la imagen no es evidencia contra un
    # enlace que se pudo revisar (`analisis/contenido.py`).
    caso = LEGITIMOS[caso]
    preparar_red(monkeypatch, caso)
    directo = pegar_enlace(client, caso.enlace)
    caches["resultados"].clear()
    ia.imagen(
        tipo="codigo_qr", riesgo=riesgo,
        indicadores=[("enlace_o_qr_visible", "un código QR")],
    )
    padre = subir_y_leer(client, qr_png(caso.enlace))
    assert nunca_peligroso(nivel(padre)), detalle(padre)
    assert (padre.estado, nivel(padre)) == (directo.estado, nivel(directo)), detalle(
        padre, directo
    )

