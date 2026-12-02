"""Enlaces acortados: el veredicto sale de la web donde terminan, no del acortador.

Bit.ly y los demás acortadores de `analisis.heuristicas.ACORTADORES` los usan tanto webs
legítimas como estafas. Estas pruebas siguen el enlace por la red simulada de
`test_acceso` hasta su destino y, cuando se puede, lo comparan con el mismo destino pegado
sin acortar. Corren en la peor condición de `test_engano`: la fuente responde sin
detecciones y toda web tiene años, así que el nivel depende solo del destino y de lo que
dice el mensaje. Ninguna prueba sale a internet: el DNS, las respuestas y las fuentes son
simulados, y los dominios y las rutas son ficticios.
"""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from django.urls import reverse
from test_acceso import html, red_simulada

# `enlaces_limpios` es autouse: importarlo lo aplica a este archivo, con la fuente limpia,
# la web antigua y el catálogo con BCP, Interbank, Yape y Mercado Libre.
from test_engano import (
    PELIGROSOS,
    WEB_ANTIGUA_DIAS,
    Limpia,
    enlaces_limpios,  # noqa: F401
    nivel,
    pegar,
)
from test_fuentes import Simulada
from test_proveedores import CLAVE, abuse

from analisis.models import Analisis
from analisis.normalizacion import normalizar
from core.models import EventoAuditoria, TipoEvento
from inteligencia import fuentes as modulo_fuentes
from inteligencia.abuseipdb import AbuseIPDB
from motor import estado as e
from motor import reputacion
from motor.estado import Estado
from motor.explicacion import LLEVA_A, Recorrido, explicar
from motor.riesgo import Nivel, Senales, calcular

pytestmark = pytest.mark.django_db

IP_ACORTADOR = "8.8.8.8"
IP_DESTINO = "1.1.1.1"
DNS = {
    "bit.ly": [IP_ACORTADOR],
    "t.co": [IP_ACORTADOR],
    "tinyurl.com": [IP_ACORTADOR],
    "cutt.ly": [IP_ACORTADOR],
    "acortar.link": [IP_ACORTADOR],
    "www.viabcp.com": [IP_DESTINO],
    "www.tienda-antigua.example": [IP_DESTINO],
    "bcp-zonasegura-pe.example": [IP_DESTINO],
    "cobros-rapidos.example": [IP_DESTINO],
    "lenta.example": [IP_DESTINO],
    "cerrada.example": [IP_DESTINO],
    "con-error.example": [IP_DESTINO],
    "panel.interno.example": ["10.0.0.7"],
    # El getaddrinfo simulado también recibe las IP escritas en la dirección.
    "10.0.0.7": ["10.0.0.7"],
}

OFICIAL = "https://www.viabcp.com/"
TIENDA = "https://www.tienda-antigua.example/ofertas"
IMITACION = "https://bcp-zonasegura-pe.example/acceso"
REPORTADA = "https://cobros-rapidos.example/pago"
OCULTA_EL_DESTINO = "No deja ver a qué web lleva"

PAGINA_LIMPIA = "<html><head><title>Inicio</title></head><body><p>Hola.</p></body></html>"
LOGIN_FALSO = (
    "<html><head><title>BCP | Banca por Internet</title></head><body>"
    "<h1>Bienvenido a tu Banca por Internet BCP</h1><form action='/entrar'>"
    "<label>Número de tarjeta</label><input name='tarjeta'>"
    "<label>Clave de internet</label><input type='password' name='clave'>"
    "<button>Ingresar</button></form></body></html>"
)


def redirige(destino, codigo=301):
    """Lo que responde un acortador: manda a `destino`. Una respuesta nueva por pedido."""
    return lambda peticion: httpx.Response(codigo, headers={"Location": destino})


def responde(cuerpo=PAGINA_LIMPIA, codigo=200):
    return lambda peticion: html(cuerpo, codigo)


def no_responde(peticion):
    raise httpx.ReadTimeout("sin respuesta")


def rechaza(peticion):
    raise httpx.ConnectError("conexión rechazada")


def red(monkeypatch, rutas, nombres=None):
    """La red simulada de `test_acceso`, con los acortadores y las webs de este archivo."""
    return red_simulada(monkeypatch, {**DNS, **(nombres or {})}, rutas)


def a_la_oficial(acortador="bit.ly", ruta="/abc123"):
    """Rutas de un enlace acortado que lleva a la portada limpia de la web oficial de BCP."""
    return {(acortador, ruta): redirige(OFICIAL), ("www.viabcp.com", "/"): responde()}


def analizar(client, enlace):
    """Analiza un enlace pegado y devuelve su fila y la página de resultado."""
    respuesta = client.post(reverse("analizar"), {"enlace": enlace}, follow=True)
    return Analisis.objects.filter(origen__isnull=True).latest("id"), respuesta.content.decode()


def explicacion_de(pagina):
    """El titular y los motivos de la página: lo que el resultado dice con palabras."""
    titular = pagina.split('class="resultado-titular">', 1)[1].split("</p>", 1)[0]
    motivos = pagina.split('class="motivos">', 1)[1].split("</ul>", 1)[0]
    return f"{titular} {motivos}"


# --- Un acortador que lleva a una web legítima -------------------------------------------


@pytest.mark.parametrize("acortador", ["bit.ly", "tinyurl.com", "acortar.link"])
def test_un_enlace_acortado_a_la_web_oficial_limpia_no_es_peligroso(
    client, monkeypatch, acortador
):
    red(monkeypatch, a_la_oficial(acortador))
    analisis, _ = analizar(client, f"https://{acortador}/abc123")
    assert (analisis.dominio, analisis.dominio_origen) == ("www.viabcp.com", acortador)
    assert nivel(analisis) is not None and nivel(analisis) < Nivel.PELIGROSO, (
        analisis.reglas, analisis.senales, analisis.fuentes,
    )


@pytest.mark.parametrize("acortador", ["bit.ly", "tinyurl.com", "acortar.link"])
def test_un_enlace_acortado_a_la_web_oficial_sale_igual_que_sin_acortar(
    client, monkeypatch, acortador
):
    red(monkeypatch, a_la_oficial(acortador))
    directo, _ = analizar(client, OFICIAL)
    acortado, _ = analizar(client, f"https://{acortador}/abc123")
    assert acortado.dominio == directo.dominio
    assert nivel(acortado) == nivel(directo), (
        acortado.reglas, acortado.senales, acortado.puntaje, directo.puntaje,
    )


# --- Un acortador que lleva a una imitación o a una web reportada ------------------------


def test_un_bit_ly_a_una_imitacion_de_un_banco_es_peligroso_como_sin_acortar(
    client, monkeypatch
):
    red(monkeypatch, {
        ("bit.ly", "/bcp"): redirige(IMITACION),
        ("bcp-zonasegura-pe.example", "/acceso"): responde(LOGIN_FALSO),
    })
    directo, _ = analizar(client, IMITACION)
    acortado, _ = analizar(client, "https://bit.ly/bcp")
    # La premisa: sin acortar, la imitación ya es Peligroso.
    assert nivel(directo) is not None and nivel(directo) >= Nivel.PELIGROSO
    assert nivel(acortado) is not None and nivel(acortado) >= Nivel.PELIGROSO, (
        acortado.reglas, acortado.senales,
    )
    assert nivel(acortado) >= nivel(directo)
    assert acortado.marca_suplantada == "BCP"


def test_un_bit_ly_a_una_web_reportada_es_peligroso_como_sin_acortar(client, monkeypatch):
    def lista(fuente, url):
        if urlsplit(url).hostname == "cobros-rapidos.example":
            return fuente.deteccion(datos={"tipos": ["pagina_falsa"]})
        return fuente.sin_detecciones(datetime.now(UTC))

    monkeypatch.setattr(modulo_fuentes, "_FUENTES", [Simulada("lista_de_prueba", lista)])
    red(monkeypatch, {
        ("bit.ly", "/pago"): redirige(REPORTADA),
        ("cobros-rapidos.example", "/pago"): responde(),
    })
    directo, _ = analizar(client, REPORTADA)
    acortado, _ = analizar(client, "https://bit.ly/pago")
    assert nivel(directo) is not None and nivel(directo) >= Nivel.PELIGROSO
    assert nivel(acortado) is not None and nivel(acortado) >= nivel(directo), (
        acortado.reglas, acortado.fuentes,
    )


# --- Un acortador cuyo destino no se pudo ver --------------------------------------------

SIN_DESTINO = {
    "el_acortador_no_responde": (
        {("bit.ly", "/caida"): no_responde},
        Estado.INACCESIBLE, e.TIEMPO_AGOTADO,
    ),
    "el_destino_no_responde": (
        {
            ("bit.ly", "/caida"): redirige("https://lenta.example/"),
            ("lenta.example", "/"): no_responde,
        },
        Estado.INACCESIBLE, e.TIEMPO_AGOTADO,
    ),
    "el_destino_rechaza_la_conexion": (
        {
            ("bit.ly", "/caida"): redirige("https://cerrada.example/"),
            ("cerrada.example", "/"): rechaza,
        },
        Estado.INACCESIBLE, e.SIN_CONEXION,
    ),
    "el_destino_tiene_un_error": (
        {
            ("bit.ly", "/caida"): redirige("https://con-error.example/"),
            ("con-error.example", "/"): responde("<p>Error</p>", 500),
        },
        Estado.INACCESIBLE, e.ERROR_DEL_SERVIDOR,
    ),
    "el_destino_no_existe": (
        {("bit.ly", "/caida"): redirige("https://no-existe.example/")},
        Estado.NO_ENCONTRADO, e.DOMINIO_INEXISTENTE,
    ),
}


@pytest.mark.parametrize(
    ("rutas", "estado", "acceso"), SIN_DESTINO.values(), ids=SIN_DESTINO.keys()
)
def test_un_bit_ly_sin_destino_visible_nunca_es_seguro_ni_alarma(
    client, monkeypatch, rutas, estado, acceso
):
    red(monkeypatch, rutas)
    analisis, _ = analizar(client, "https://bit.ly/caida")
    assert (analisis.estado, analisis.contenido["acceso"]) == (estado, acceso)
    assert nivel(analisis) in (None, Nivel.TEN_CUIDADO), (analisis.reglas, analisis.senales)


def test_si_el_destino_no_existe_no_dice_que_el_acortador_no_existe(client, monkeypatch):
    red(monkeypatch, {("bit.ly", "/caida"): redirige("https://no-existe.example/")})
    analisis, pagina = analizar(client, "https://bit.ly/caida")
    assert analisis.estado == Estado.NO_ENCONTRADO
    # bit.ly sí existe y respondió: lo que no existe es la web a la que manda.
    assert "No existe ninguna web con el nombre bit.ly" not in pagina
    assert (analisis.dominio, analisis.dominio_origen) == ("no-existe.example", "bit.ly")
    assert "No existe ninguna web con el nombre no-existe.example" in pagina


def test_un_bit_ly_a_una_imitacion_que_ya_no_responde_sale_como_sin_acortar(
    client, monkeypatch
):
    # La página falsa ya cayó, pero su nombre sigue imitando a BCP: esa evidencia se
    # conserva, con el enlace acortado o sin acortar.
    red(monkeypatch, {
        ("bit.ly", "/caida"): redirige(IMITACION),
        ("bcp-zonasegura-pe.example", "/acceso"): no_responde,
    })
    directo, _ = analizar(client, IMITACION)
    acortado, _ = analizar(client, "https://bit.ly/caida")
    assert acortado.dominio == "bcp-zonasegura-pe.example"
    assert nivel(directo) is not None and nivel(directo) >= Nivel.TEN_CUIDADO
    assert nivel(acortado) == nivel(directo), (acortado.reglas, acortado.senales)


AVISO_DEL_ACORTADOR = (
    "<html><head><title>Aviso</title></head><body><p>Este enlace podría no ser seguro.</p>"
    "<a href='https://lenta.example/'>Continuar</a></body></html>"
)


def test_la_pagina_de_aviso_del_acortador_no_es_el_destino(client, monkeypatch):
    red(monkeypatch, {("bit.ly", "/aviso"): responde(AVISO_DEL_ACORTADOR)})
    analisis, pagina = analizar(client, "https://bit.ly/aviso")
    assert (analisis.estado, analisis.contenido["acceso"]) == (
        Estado.INACCESIBLE, e.ACORTADOR_SIN_DESTINO,
    )
    # La página del acortador no se lee como si fuera la web del enlace.
    assert analisis.contenido["pagina"] == []
    assert nivel(analisis) in (None, Nivel.TEN_CUIDADO), (analisis.reglas, analisis.senales)
    assert "no nos dejó ver a qué web lleva" in pagina


# --- Los controles de salida siguen como hoy ---------------------------------------------


def test_una_cadena_de_mas_de_3_saltos_se_corta_sin_llegar_al_destino(client, monkeypatch):
    pedidas = red(monkeypatch, {
        ("bit.ly", "/uno"): redirige("https://t.co/dos"),
        ("t.co", "/dos"): redirige("https://tinyurl.com/tres"),
        ("tinyurl.com", "/tres"): redirige("https://cutt.ly/cuatro"),
        ("cutt.ly", "/cuatro"): redirige(TIENDA),
        ("www.tienda-antigua.example", "/ofertas"): responde(),
    })
    analisis, _ = analizar(client, "https://bit.ly/uno")
    # La cuarta redirección nunca se sigue: el destino no recibe ningún pedido.
    assert [peticion.headers["host"] for peticion in pedidas] == [
        "bit.ly", "t.co", "tinyurl.com", "cutt.ly",
    ]
    assert (analisis.estado, analisis.contenido["acceso"]) == (
        Estado.INACCESIBLE, e.DEMASIADAS_REDIRECCIONES,
    )
    assert nivel(analisis) in (None, Nivel.TEN_CUIDADO)


@pytest.mark.parametrize("destino", ["https://panel.interno.example/", "http://10.0.0.7/admin"])
def test_un_salto_a_una_red_privada_se_bloquea_y_se_audita(client, monkeypatch, destino):
    pedidas = red(monkeypatch, {("bit.ly", "/interno"): redirige(destino)})
    analisis, _ = analizar(client, "https://bit.ly/interno")
    # Nunca se abre la conexión con la red interna.
    assert [peticion.headers["host"] for peticion in pedidas] == ["bit.ly"]
    evento = EventoAuditoria.objects.get(tipo=TipoEvento.DESTINO_BLOQUEADO)
    assert evento.detalle == {"categoria": "red_no_permitida", "salto": 1}
    assert (analisis.estado, analisis.contenido["acceso"]) == (
        Estado.INACCESIBLE, e.DESTINO_BLOQUEADO,
    )
    assert nivel(analisis) in (None, Nivel.TEN_CUIDADO)


# --- La reputación propia y las fuentes no pasan de un bit.ly a otro ---------------------

ESTAFA_CORTA = "https://bit.ly/estafa"
CONFIRMACIONES = {
    "toda_la_web_bit_ly": lambda: reputacion.marcar_confirmado("bit.ly"),
    "otra_direccion_de_bit_ly": lambda: reputacion.marcar_confirmado(
        "bit.ly", url=normalizar(ESTAFA_CORTA).url
    ),
}


@pytest.mark.parametrize("confirmar", CONFIRMACIONES.values(), ids=CONFIRMACIONES.keys())
def test_un_bit_ly_confirmado_no_vuelve_peligroso_a_otro_bit_ly_limpio(
    client, monkeypatch, confirmar
):
    red(monkeypatch, a_la_oficial(ruta="/limpio"))
    directo, _ = analizar(client, OFICIAL)
    confirmar()
    acortado, _ = analizar(client, "https://bit.ly/limpio")
    assert nivel(acortado) == nivel(directo), (acortado.reglas, acortado.senales)


@pytest.mark.parametrize("confirmar", CONFIRMACIONES.values(), ids=CONFIRMACIONES.keys())
def test_un_bit_ly_confirmado_no_vuelve_peligroso_a_otro_cuyo_destino_no_responde(
    client, monkeypatch, confirmar
):
    red(monkeypatch, {
        ("bit.ly", "/caida"): redirige("https://lenta.example/"),
        ("lenta.example", "/"): no_responde,
    })
    confirmar()
    analisis, _ = analizar(client, "https://bit.ly/caida")
    assert nivel(analisis) in (None, Nivel.TEN_CUIDADO), (analisis.reglas, analisis.senales)


def test_la_direccion_acortada_que_confirmo_un_analista_sigue_en_peligro_alto(
    client, monkeypatch
):
    # Contraprueba: la confirmación de la dirección exacta es evidencia, aunque el destino
    # ya no responda.
    red(monkeypatch, {
        ("bit.ly", "/estafa"): redirige("https://lenta.example/"),
        ("lenta.example", "/"): no_responde,
    })
    reputacion.marcar_confirmado("bit.ly", url=normalizar(ESTAFA_CORTA).url)
    analisis, _ = analizar(client, ESTAFA_CORTA)
    assert nivel(analisis) == Nivel.PELIGRO_ALTO


def fuentes_que_marcan_toda_la_web_bit_ly(monkeypatch):
    """Dos informes de bit.ly entero, ninguno de la dirección exacta ni del destino.

    AbuseIPDB reporta la IP del acortador, que es la misma para todos sus enlaces, y una
    lista marca cualquier dirección de bit.ly. Son dos sospechas: juntas cuentan.
    """

    def api_de_abuseipdb(url, **opciones):
        ip = parse_qs(urlsplit(url).query)["ipAddress"][0]
        return abuse(100 if ip == IP_ACORTADOR else 0)

    def lista_por_web(fuente, url):
        if urlsplit(url).hostname == "bit.ly":
            return fuente.deteccion(50)
        return fuente.desconocido()

    monkeypatch.setattr(modulo_fuentes, "pedir_url", api_de_abuseipdb)
    monkeypatch.setattr(
        modulo_fuentes, "_FUENTES",
        [Limpia(), AbuseIPDB(CLAVE), Simulada("lista_por_web", lista_por_web)],
    )


def test_un_informe_de_toda_la_web_bit_ly_no_cuenta_contra_su_destino(client, monkeypatch):
    fuentes_que_marcan_toda_la_web_bit_ly(monkeypatch)
    red(monkeypatch, a_la_oficial())
    directo, _ = analizar(client, OFICIAL)
    acortado, _ = analizar(client, "https://bit.ly/abc123")
    assert acortado.senales["fuentes"] == directo.senales["fuentes"], acortado.fuentes
    assert nivel(acortado) == nivel(directo)


def test_un_informe_de_toda_la_web_bit_ly_no_cuenta_si_no_se_ve_el_destino(
    client, monkeypatch
):
    fuentes_que_marcan_toda_la_web_bit_ly(monkeypatch)
    red(monkeypatch, {
        ("bit.ly", "/caida"): redirige("https://lenta.example/"),
        ("lenta.example", "/"): no_responde,
    })
    analisis, _ = analizar(client, "https://bit.ly/caida")
    # Lo que se sabe de bit.ly no dice nada de la web a la que manda este enlace.
    assert analisis.senales["fuentes"] in (None, 0), analisis.fuentes
    assert nivel(analisis) in (None, Nivel.TEN_CUIDADO)


# --- Un mensaje de estafa con un bit.ly limpio -------------------------------------------

# Mensajes de `test_engano` con su enlace cambiado por un bit.ly que lleva al mismo lugar.
MENSAJES_CON_BIT_LY = {
    "enlace_oficial_para_dar_confianza": ("https://www.viabcp.com", "https://bit.ly/bcp-info"),
    "premio_en_un_formulario_de_google": (
        "https://forms.gle/AbCdEf123XyzInventado", "https://bit.ly/bono-500",
    ),
    "numeros_en_lugar_de_letras": ("https://bcp-zona-segura.example", "https://bit.ly/cl4ve"),
}


@pytest.mark.parametrize("mensaje", MENSAJES_CON_BIT_LY)
def test_un_mensaje_de_estafa_con_un_bit_ly_limpio_sigue_peligroso(client, monkeypatch, mensaje):
    original, corto = MENSAJES_CON_BIT_LY[mensaje]
    destino = urlsplit(original)
    red(
        monkeypatch,
        {
            ("bit.ly", urlsplit(corto).path): redirige(original),
            (destino.hostname, destino.path or "/"): responde(),
        },
        {destino.hostname: [IP_DESTINO]},
    )
    texto = PELIGROSOS[mensaje].replace(original, corto)
    assert corto in texto
    analisis = pegar(client, texto)
    # El bit.ly se siguió hasta su destino: no falló la red simulada.
    assert analisis.enlaces.filter(dominio_origen="bit.ly", dominio=destino.hostname).exists()
    assert nivel(analisis) is not None and nivel(analisis) >= Nivel.PELIGROSO, (
        analisis.reglas, analisis.contenido,
    )


MENSAJE_DEL_BANCO = "BCP: tienes una deuda pendiente. Paga tu cuota aquí: {enlace}"


def pegar_otro(client, texto):
    """Como `pegar`, pero admite varios mensajes en la misma prueba: da el último."""
    client.post(reverse("analizar_texto"), {"texto": texto}, follow=True)
    return Analisis.objects.filter(origen__isnull=True).latest("id")


def test_un_mensaje_de_la_marca_con_un_bit_ly_a_su_web_oficial_sale_como_con_la_oficial(
    client, monkeypatch
):
    # Las reglas del texto comparaban la marca con el host escrito, bit.ly, que nunca es el
    # oficial: el pedido de pago con un «enlace ajeno» daba Peligroso aunque llevara a la
    # web del banco. Vale la web donde termina el enlace.
    red(monkeypatch, a_la_oficial(ruta="/pago-bcp"))
    oficial = pegar_otro(client, MENSAJE_DEL_BANCO.format(enlace=OFICIAL))
    acortado = pegar_otro(client, MENSAJE_DEL_BANCO.format(enlace="https://bit.ly/pago-bcp"))
    assert acortado.enlaces.filter(dominio_origen="bit.ly", dominio="www.viabcp.com").exists()
    assert nivel(oficial) is None or nivel(oficial) < Nivel.PELIGROSO, oficial.reglas
    assert nivel(acortado) == nivel(oficial), (acortado.reglas, acortado.senales)
    assert "suplantacion_con_pedido" not in acortado.reglas


def test_el_mismo_mensaje_con_un_bit_ly_a_otra_web_sigue_peligroso(client, monkeypatch):
    red(monkeypatch, {
        ("bit.ly", "/pago-bcp"): redirige(TIENDA),
        ("www.tienda-antigua.example", "/ofertas"): responde(),
    })
    analisis = pegar(client, MENSAJE_DEL_BANCO.format(enlace="https://bit.ly/pago-bcp"))
    assert "suplantacion_con_pedido" in analisis.reglas
    assert nivel(analisis) is not None and nivel(analisis) >= Nivel.PELIGROSO


def test_el_mismo_mensaje_con_un_bit_ly_que_no_se_pudo_seguir_sigue_peligroso(
    client, monkeypatch
):
    # Sin ver el destino no se sabe si es la web oficial: el pedido de pago con un enlace
    # que no se puede verificar cuenta como antes.
    red(monkeypatch, {("bit.ly", "/pago-bcp"): no_responde})
    analisis = pegar(client, MENSAJE_DEL_BANCO.format(enlace="https://bit.ly/pago-bcp"))
    assert nivel(analisis) is not None and nivel(analisis) >= Nivel.PELIGROSO


# --- La explicación dice a qué web lleva -------------------------------------------------


def test_la_explicacion_nombra_la_web_a_la_que_lleva_el_enlace_acortado(client, monkeypatch):
    red(monkeypatch, {
        ("bit.ly", "/tienda"): redirige(TIENDA),
        ("www.tienda-antigua.example", "/ofertas"): responde(),
    })
    analisis, pagina = analizar(client, "https://bit.ly/tienda")
    assert (analisis.dominio, analisis.dominio_origen) == ("www.tienda-antigua.example", "bit.ly")
    explicacion = explicacion_de(pagina)
    assert "tienda-antigua.example" in explicacion, explicacion
    assert OCULTA_EL_DESTINO not in pagina


@pytest.mark.parametrize("edad", [WEB_ANTIGUA_DIAS, 10])
def test_explicar_no_dice_que_el_acortador_esconde_un_destino_que_se_vio(edad):
    veredicto = calcular(Senales(heuristicas=("acortador",), marca=0, edad_dias=edad, fuentes=0))
    explicacion = explicar(
        veredicto, "www.viabcp.com", Recorrido(saltos=1, desde="bit.ly"),
        estado=Estado.COMPLETO, acceso=e.ACCESIBLE,
    )
    texto = " ".join((explicacion.titular, *explicacion.motivos))
    assert OCULTA_EL_DESTINO not in texto
    assert LLEVA_A.format(desde="bit.ly", dominio="www.viabcp.com") in explicacion.motivos
