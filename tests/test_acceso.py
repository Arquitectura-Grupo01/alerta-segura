"""Cómo terminó el intento de abrir un enlace: DNS, códigos HTTP, TLS y su estado.

Un nombre que no existe, una falla pasajera del DNS, una página 404 y un certificado
inválido no son lo mismo, ni son evidencia de riesgo. Ninguna prueba sale a internet: el
DNS se simula con `socket.getaddrinfo` y la red con `httpx.MockTransport`.
"""

import functools
import socket
import ssl
from datetime import timedelta

import httpx
import pytest
from django.core.cache import caches
from django.urls import reverse
from django.utils import timezone

from analisis import destino, orquestador
from analisis.destino import acceso_de, seguir_enlace
from analisis.models import Analisis
from analisis.normalizacion import normalizar
from catalogo.models import DominioOficial, Marca
from core import net
from core.models import EventoAuditoria, TipoEvento
from core.net import (
    DNS_NO_EXISTE,
    DNS_SIN_DIRECCION,
    DNS_TEMPORAL,
    RESULTADO_BLOQUEADO,
    RESULTADO_DEMASIADAS_REDIRECCIONES,
    RESULTADO_ERROR_DE_RED,
    RESULTADO_ERROR_TLS,
    RESULTADO_NO_RESUELVE,
    RESULTADO_OK,
    RESULTADO_RESPUESTA_GRANDE,
    RESULTADO_TIEMPO_AGOTADO,
    DestinoBloqueado,
    NoResuelve,
    RespuestaSegura,
    pedir_url,
    resolver_y_validar,
)
from core.resultados import clave_de_resultado
from inteligencia import fuentes as modulo_fuentes
from inteligencia.fuentes import Fuente
from motor import cache as cache_motor
from motor import estado as e
from motor.cache import VIGENCIA_INCOMPLETO, guardar_resultado, vigencia_segundos
from motor.estado import Estado
from motor.models import Reputacion
from motor.riesgo import VERSION_INICIAL, Nivel, Senales, calcular

HORA = 3600
EAI_NODATA = getattr(socket, "EAI_NODATA", None)
requiere_eai_nodata = pytest.mark.skipif(
    EAI_NODATA is None, reason="Esta plataforma no tiene EAI_NODATA"
)


def resolutor(nombres):
    """getaddrinfo falso: {host: [ips]} resuelve; {host: errno} falla con ese código.

    Un nombre que no está en el mapa no existe (NXDOMAIN).
    """

    def falso(host, puerto, *args, **kwargs):
        valor = nombres.get(host, socket.EAI_NONAME)
        if isinstance(valor, int):
            raise socket.gaierror(valor, "falla simulada del DNS")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, puerto)) for ip in valor]

    return falso


def red_simulada(monkeypatch, nombres, rutas=None):
    """El análisis de enlaces sale por el `pedir_url` real, con DNS y red simulados.

    `rutas` va de (Host, ruta) a una respuesta o a una función que recibe la petición.
    Devuelve la lista de peticiones que llegaron a la red.
    """
    pedidas = []

    def manejar(peticion):
        pedidas.append(peticion)
        respuesta = (rutas or {}).get((peticion.headers["host"], peticion.url.path))
        if callable(respuesta):
            return respuesta(peticion)
        return respuesta if respuesta is not None else httpx.Response(404)

    monkeypatch.setattr(socket, "getaddrinfo", resolutor(nombres))
    pedir = functools.partial(net.pedir_url, transporte=httpx.MockTransport(manejar))
    monkeypatch.setattr(destino, "pedir_url", pedir)
    return pedidas


def html(cuerpo, codigo=200, tipo="text/html; charset=utf-8"):
    return httpx.Response(codigo, headers={"Content-Type": tipo}, content=cuerpo.encode())


def falla_tls(peticion):
    """Lo que hace httpx con un certificado inválido: un ConnectError con el SSLError dentro."""
    try:
        raise ssl.SSLCertVerificationError(1, "certificate verify failed")
    except ssl.SSLError as error:
        raise httpx.ConnectError("fallo del saludo TLS") from error


def analizar(client, enlace):
    return client.post(reverse("analizar"), {"enlace": enlace}, follow=True)


def oficial(dominio, nombre):
    marca = Marca.objects.create(nombre=nombre, tipo=Marca.Tipo.BANCO)
    DominioOficial.objects.create(
        marca=marca, dominio=dominio, estado=DominioOficial.Estado.APROBADO,
        fuente_verificacion="https://registro.example/ficha",
    )


class Contada(Fuente):
    nombre = "contada"
    titulo = "Lista de prueba"

    def __init__(self):
        super().__init__()
        self.llamadas = 0

    def _consultar(self, url):
        self.llamadas += 1
        return self.desconocido()


# --- core.net: un nombre que no resuelve no es un destino bloqueado ---------------------


@pytest.mark.parametrize(
    ("codigo", "motivo"),
    [
        (socket.EAI_NONAME, DNS_NO_EXISTE),
        (socket.EAI_AGAIN, DNS_TEMPORAL),
        (socket.EAI_FAIL, DNS_TEMPORAL),
        pytest.param(EAI_NODATA, DNS_SIN_DIRECCION, marks=requiere_eai_nodata),
    ],
)
def test_el_dns_separa_un_nombre_inexistente_de_una_falla_pasajera(monkeypatch, codigo, motivo):
    monkeypatch.setattr(socket, "getaddrinfo", resolutor({"web.example": codigo}))
    with pytest.raises(NoResuelve) as error:
        resolver_y_validar("web.example")
    assert error.value.motivo == motivo
    assert error.value.categoria == "no_resuelve"


def test_una_falla_del_dns_sin_codigo_cuenta_como_pasajera(monkeypatch):
    def falla(*args, **kwargs):
        raise socket.gaierror("sin código")

    monkeypatch.setattr(socket, "getaddrinfo", falla)
    with pytest.raises(NoResuelve) as error:
        resolver_y_validar("web.example")
    assert error.value.motivo == DNS_TEMPORAL


def test_un_nombre_sin_direcciones_queda_sin_direccion(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", resolutor({"vacio.example": []}))
    with pytest.raises(NoResuelve) as error:
        resolver_y_validar("vacio.example")
    assert error.value.motivo == DNS_SIN_DIRECCION


def test_un_nombre_que_no_cabe_en_el_dns_no_existe():
    with pytest.raises(NoResuelve) as error:
        resolver_y_validar("a" * 70 + ".example")
    assert error.value.motivo == DNS_NO_EXISTE


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("codigo", "motivo"),
    [(socket.EAI_NONAME, DNS_NO_EXISTE), (socket.EAI_AGAIN, DNS_TEMPORAL)],
)
def test_pedir_url_devuelve_no_resuelve_sin_auditarlo(monkeypatch, codigo, motivo):
    monkeypatch.setattr(socket, "getaddrinfo", resolutor({"web.example": codigo}))
    pedidas = []
    transporte = httpx.MockTransport(lambda peticion: pedidas.append(peticion))
    respuesta = pedir_url("https://web.example/", transporte=transporte)
    assert (respuesta.resultado, respuesta.motivo) == (RESULTADO_NO_RESUELVE, motivo)
    assert pedidas == []
    assert not EventoAuditoria.objects.exists()


@pytest.mark.django_db
def test_una_redireccion_a_un_nombre_inexistente_no_se_audita(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", resolutor({"publico.example": ["8.8.8.8"]}))
    transporte = httpx.MockTransport(
        lambda peticion: httpx.Response(302, headers={"Location": "https://no-existe.example/"})
    )
    respuesta = pedir_url("https://publico.example/", transporte=transporte)
    assert (respuesta.resultado, respuesta.motivo, respuesta.saltos) == (
        RESULTADO_NO_RESUELVE, DNS_NO_EXISTE, 1,
    )
    assert not EventoAuditoria.objects.exists()


@pytest.mark.django_db
def test_una_ip_privada_sigue_bloqueada_y_auditada(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", resolutor({"interno.example": ["10.0.0.7"]}))
    pedidas = []
    transporte = httpx.MockTransport(lambda peticion: pedidas.append(peticion))
    respuesta = pedir_url("https://interno.example/", transporte=transporte)
    assert (respuesta.resultado, respuesta.motivo) == (RESULTADO_BLOQUEADO, "red_no_permitida")
    assert pedidas == []
    evento = EventoAuditoria.objects.get()
    assert evento.tipo == TipoEvento.DESTINO_BLOQUEADO
    assert evento.detalle == {"categoria": "red_no_permitida", "salto": 0}


def test_abuseipdb_sigue_atrapando_un_nombre_que_no_resuelve(monkeypatch):
    # inteligencia.abuseipdb atrapa DestinoBloqueado para saber si hay una IP que consultar.
    monkeypatch.setattr(socket, "getaddrinfo", resolutor({}))
    with pytest.raises(DestinoBloqueado):
        resolver_y_validar("no-existe.example")


def test_un_certificado_invalido_es_un_error_tls(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", resolutor({"tls.example": ["8.8.8.8"]}))
    respuesta = pedir_url("https://tls.example/", transporte=httpx.MockTransport(falla_tls))
    assert respuesta.resultado == RESULTADO_ERROR_TLS


def test_una_conexion_rechazada_no_es_un_error_tls(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", resolutor({"cerrada.example": ["8.8.8.8"]}))

    def rechaza(peticion):
        raise httpx.ConnectError("conexión rechazada")

    respuesta = pedir_url("https://cerrada.example/", transporte=httpx.MockTransport(rechaza))
    assert respuesta.resultado == RESULTADO_ERROR_DE_RED


def test_un_error_tls_en_una_ip_pesa_mas_que_una_conexion_rechazada_en_otra(monkeypatch):
    monkeypatch.setattr(
        socket, "getaddrinfo", resolutor({"doble.example": ["1.1.1.1", "8.8.8.8"]})
    )

    def manejar(peticion):
        if peticion.url.host == "1.1.1.1":
            falla_tls(peticion)
        raise httpx.ConnectError("conexión rechazada")

    respuesta = pedir_url("https://doble.example/", transporte=httpx.MockTransport(manejar))
    assert respuesta.resultado == RESULTADO_ERROR_TLS


def test_el_error_tls_se_encuentra_aunque_venga_envuelto_dos_veces(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", resolutor({"tls.example": ["8.8.8.8"]}))

    def manejar(peticion):
        try:
            try:
                raise ssl.SSLError(1, "wrong version number")
            except ssl.SSLError as interno:
                raise OSError("capa intermedia") from interno
        except OSError as medio:
            raise httpx.ConnectError("fallo") from medio

    respuesta = pedir_url("https://tls.example/", transporte=httpx.MockTransport(manejar))
    assert respuesta.resultado == RESULTADO_ERROR_TLS


# --- analisis.destino: el código de acceso -----------------------------------------------


class Red:
    """Reemplaza a pedir_url en `analisis.destino` con respuestas fijas por URL."""

    def __init__(self, respuestas):
        self.respuestas = respuestas

    def __call__(self, url, **opciones):
        return self.respuestas.get(url, RespuestaSegura(RESULTADO_ERROR_DE_RED))


def respuesta(url, codigo=200, cuerpo=b"<html></html>", tipo="text/html", resultado=RESULTADO_OK):
    return RespuestaSegura(
        resultado, codigo_http=codigo, url_final=url, cuerpo=cuerpo,
        encabezados={"content-type": tipo},
    )


URL = "https://a.example/"


@pytest.mark.parametrize(
    ("codigo", "acceso"),
    [
        (200, e.ACCESIBLE),
        (204, e.ACCESIBLE),
        (404, e.PAGINA_NO_ENCONTRADA),
        (410, e.PAGINA_ELIMINADA),
        (401, e.ACCESO_RESTRINGIDO),
        (403, e.ACCESO_RESTRINGIDO),
        (451, e.ACCESO_RESTRINGIDO),
        (429, e.ACCESO_RESTRINGIDO),
        (500, e.ERROR_DEL_SERVIDOR),
        (503, e.ERROR_DEL_SERVIDOR),
    ],
)
def test_cada_codigo_http_da_su_acceso(monkeypatch, codigo, acceso):
    monkeypatch.setattr(destino, "pedir_url", Red({URL: respuesta(URL, codigo)}))
    resultado = seguir_enlace(URL)
    assert (resultado.codigo_http, resultado.acceso, resultado.url) == (codigo, acceso, URL)


def test_una_pagina_de_mas_de_2_mb_es_accesible(monkeypatch):
    grande = respuesta(URL, resultado=RESULTADO_RESPUESTA_GRANDE)
    monkeypatch.setattr(destino, "pedir_url", Red({URL: grande}))
    assert seguir_enlace(URL).acceso == e.ACCESIBLE


@pytest.mark.parametrize(
    ("resultado", "motivo", "acceso"),
    [
        (RESULTADO_NO_RESUELVE, DNS_NO_EXISTE, e.DOMINIO_INEXISTENTE),
        (RESULTADO_NO_RESUELVE, DNS_SIN_DIRECCION, e.SIN_DIRECCION),
        (RESULTADO_NO_RESUELVE, DNS_TEMPORAL, e.DNS_TEMPORAL),
        (RESULTADO_ERROR_TLS, "", e.ERROR_TLS),
        (RESULTADO_TIEMPO_AGOTADO, "", e.TIEMPO_AGOTADO),
        (RESULTADO_ERROR_DE_RED, "", e.SIN_CONEXION),
        (RESULTADO_BLOQUEADO, "red_no_permitida", e.DESTINO_BLOQUEADO),
        (RESULTADO_DEMASIADAS_REDIRECCIONES, "", e.DEMASIADAS_REDIRECCIONES),
    ],
)
def test_cada_falla_da_su_acceso(monkeypatch, resultado, motivo, acceso):
    falla = RespuestaSegura(resultado, saltos=1, motivo=motivo)
    monkeypatch.setattr(destino, "pedir_url", Red({URL: falla}))
    llegada = seguir_enlace(URL)
    vista = (llegada.acceso, llegada.url, llegada.codigo_http, llegada.html)
    assert vista == (acceso, "", None, "")


def test_un_resultado_desconocido_nunca_cuenta_como_accesible():
    assert acceso_de("resultado_nuevo") == e.SIN_CONEXION
    assert acceso_de(RESULTADO_NO_RESUELVE, motivo="otro") == e.DNS_TEMPORAL


@pytest.mark.parametrize(
    ("codigo", "tipo", "guardado"),
    [
        (200, "text/html", True),
        (200, "application/xhtml+xml", True),
        (404, "text/html", False),
        (200, "text/plain", False),
        (200, "application/pdf", False),
    ],
)
def test_el_html_solo_queda_de_una_pagina_200_html(monkeypatch, codigo, tipo, guardado):
    monkeypatch.setattr(destino, "pedir_url", Red({URL: respuesta(URL, codigo, tipo=tipo)}))
    assert (seguir_enlace(URL).html == "<html></html>") is guardado


def test_el_html_se_recorta_a_512_kb(monkeypatch):
    cuerpo = b"<p>" + b"a" * (destino.MAX_BYTES_HTML * 2)
    monkeypatch.setattr(destino, "pedir_url", Red({URL: respuesta(URL, cuerpo=cuerpo)}))
    assert len(seguir_enlace(URL).html) == destino.MAX_BYTES_HTML


@pytest.mark.parametrize(
    ("tipo", "esperado"),
    [
        ("text/html; charset=iso-8859-1", "contraseña"),
        ('text/html; charset="ISO-8859-1"', "contraseña"),
        ("text/html; charset=no-existe", "contrase�a"),
        ("text/html; charset=hex", "contrase�a"),
        ("text/html; charset=idna", "contrase�a"),
    ],
)
def test_el_html_se_lee_con_el_charset_de_la_respuesta(monkeypatch, tipo, esperado):
    cuerpo = "contraseña".encode("latin-1")
    monkeypatch.setattr(destino, "pedir_url", Red({URL: respuesta(URL, cuerpo=cuerpo, tipo=tipo)}))
    assert seguir_enlace(URL).html == esperado


# --- De punta a punta: estado, nivel, texto y reputación ---------------------------------


@pytest.mark.django_db
def test_un_dominio_inexistente_queda_sin_nivel_y_sin_auditoria(client, monkeypatch):
    red_simulada(monkeypatch, {})
    pagina = analizar(client, "https://no-existe.example/promo?token=abc").content.decode()
    analisis = Analisis.objects.get()
    assert (analisis.estado, analisis.nivel) == (Estado.NO_ENCONTRADO, None)
    assert analisis.contenido["acceso"] == e.DOMINIO_INEXISTENTE
    assert analisis.url == ""
    assert 'id="resultado-nivel">Dominio no encontrado</h1>' in pagina
    assert "No encontramos el dominio ingresado. Comprueba que la dirección esté escrita" in pagina
    assert "No existe ninguna web con el nombre no-existe.example." in pagina
    for texto in ("No podemos confirmar que sea segura", "Avisar a un familiar", "nivel-cuidado"):
        assert texto not in pagina
    # No es un intento de llegar a una red interna, y el nombre no pasa a la reputación.
    assert not EventoAuditoria.objects.exists()
    assert not Reputacion.objects.exists()


@pytest.mark.django_db
def test_una_falla_pasajera_del_dns_no_se_confunde_con_un_dominio_inexistente(
    client, monkeypatch
):
    red_simulada(monkeypatch, {"lenta.example": socket.EAI_AGAIN})
    pagina = analizar(client, "https://lenta.example/").content.decode()
    analisis = Analisis.objects.get()
    assert (analisis.estado, analisis.nivel) == (Estado.INACCESIBLE, None)
    assert analisis.contenido["acceso"] == e.DNS_TEMPORAL
    assert "Vuelve a analizarlo en unos minutos." in pagina
    assert "Dominio no encontrado" not in pagina
    assert "No existe ninguna web" not in pagina
    assert not Reputacion.objects.exists()


@requiere_eai_nodata
@pytest.mark.django_db
def test_un_nombre_sin_direccion_no_tiene_una_web_funcionando(client, monkeypatch):
    red_simulada(monkeypatch, {"sin-web.example": EAI_NODATA})
    pagina = analizar(client, "https://sin-web.example/").content.decode()
    analisis = Analisis.objects.get()
    assert (analisis.estado, analisis.contenido["acceso"]) == (
        Estado.NO_DISPONIBLE, e.SIN_DIRECCION,
    )
    assert "El nombre sin-web.example existe, pero no tiene ninguna web funcionando." in pagina
    assert not Reputacion.objects.exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("codigo", "estado", "acceso", "texto"),
    [
        (404, Estado.NO_DISPONIBLE, e.PAGINA_NO_ENCONTRADA, "Es el error 404."),
        (410, Estado.NO_DISPONIBLE, e.PAGINA_ELIMINADA, "esa página fue retirada"),
        (403, Estado.INACCESIBLE, e.ACCESO_RESTRINGIDO, "La web no dejó entrar a nuestro servidor"),
        (500, Estado.INACCESIBLE, e.ERROR_DEL_SERVIDOR, "un error de su servidor"),
    ],
)
def test_cada_codigo_http_tiene_su_estado_y_su_explicacion(
    client, monkeypatch, codigo, estado, acceso, texto
):
    red_simulada(
        monkeypatch, {"www.google.example": ["8.8.8.8"]},
        {("www.google.example", "/esta-pagina-no-existe"): html("<p>No</p>", codigo)},
    )
    pagina = analizar(client, "https://www.google.example/esta-pagina-no-existe").content.decode()
    analisis = Analisis.objects.get()
    assert (analisis.estado, analisis.nivel, analisis.contenido["acceso"]) == (
        estado, None, acceso,
    )
    assert analisis.contenido["codigo_http"] == codigo
    assert texto in pagina
    # La web sí existe: su reputación se registra, a diferencia de un nombre inexistente.
    assert Reputacion.objects.filter(clave="www.google.example").exists()


@pytest.mark.django_db
def test_una_pagina_404_dice_que_el_dominio_existe(client, monkeypatch):
    red_simulada(monkeypatch, {"tienda.example": ["8.8.8.8"]})
    pagina = analizar(client, "https://tienda.example/oferta").content.decode()
    assert 'id="resultado-nivel">Página no disponible</h1>' in pagina
    assert "El dominio existe, pero la página solicitada no está disponible." in pagina


@pytest.mark.django_db
def test_un_certificado_invalido_se_explica_sin_confundirlo_con_una_conexion_rechazada(
    client, monkeypatch
):
    red_simulada(
        monkeypatch, {"expired.example": ["8.8.8.8"]}, {("expired.example", "/"): falla_tls}
    )
    pagina = analizar(client, "https://expired.example/").content.decode()
    analisis = Analisis.objects.get()
    assert (analisis.estado, analisis.contenido["acceso"]) == (Estado.INACCESIBLE, e.ERROR_TLS)
    assert 'id="resultado-nivel">Certificado no válido</h1>' in pagina
    assert "El certificado de seguridad de la web no es válido." in pagina
    assert "rechazó la conexión" not in pagina


@pytest.mark.django_db
def test_una_web_que_tarda_demasiado_queda_inaccesible(client, monkeypatch):
    def lenta(peticion):
        raise httpx.ReadTimeout("sin respuesta")

    red_simulada(monkeypatch, {"lenta.example": ["8.8.8.8"]}, {("lenta.example", "/"): lenta})
    pagina = analizar(client, "https://lenta.example/").content.decode()
    analisis = Analisis.objects.get()
    assert (analisis.estado, analisis.contenido["acceso"]) == (
        Estado.INACCESIBLE, e.TIEMPO_AGOTADO,
    )
    assert "La web tardó demasiado en responder." in pagina


@pytest.mark.django_db
def test_demasiadas_redirecciones_quedan_inaccesibles(client, monkeypatch):
    rutas = {
        ("vueltas.example", f"/{numero}"): httpx.Response(
            302, headers={"Location": f"/{numero + 1}"}
        )
        for numero in range(5)
    }
    red_simulada(monkeypatch, {"vueltas.example": ["8.8.8.8"]}, rutas)
    analizar(client, "https://vueltas.example/0")
    analisis = Analisis.objects.get()
    assert (analisis.estado, analisis.contenido["acceso"]) == (
        Estado.INACCESIBLE, e.DEMASIADAS_REDIRECCIONES,
    )


@pytest.mark.django_db
def test_una_web_que_abre_tiene_estado_completo_y_nivel(client, monkeypatch):
    red_simulada(
        monkeypatch, {"tienda.example": ["8.8.8.8"]},
        {("tienda.example", "/"): html("<title>Tienda</title>")},
    )
    analizar(client, "https://tienda.example/")
    analisis = Analisis.objects.get()
    assert (analisis.estado, analisis.contenido["acceso"]) == (Estado.COMPLETO, e.ACCESIBLE)
    assert analisis.nivel == Nivel.TEN_CUIDADO
    assert analisis.contenido == {
        "acceso": "accesible", "codigo_http": 200, "plataforma": "", "recurso": "", "pagina": [],
        "oficial": "",
    }


@pytest.mark.django_db
def test_una_web_inaccesible_que_imita_a_una_marca_conserva_su_nivel(client, monkeypatch):
    def lenta(peticion):
        raise httpx.ReadTimeout("sin respuesta")

    oficial("banco-de-prueba.pe", "Banco de Prueba")
    monkeypatch.setattr(orquestador, "edad_en_dias", lambda dominios: 4)
    host = "banco-de-prueba.pe.sitio-falso.example"
    red_simulada(monkeypatch, {host: ["8.8.8.8"]}, {(host, "/login"): lenta})
    pagina = analizar(client, f"https://{host}/login").content.decode()
    analisis = Analisis.objects.get()
    assert analisis.estado == Estado.INACCESIBLE
    assert analisis.nivel >= Nivel.PELIGROSO
    assert analisis.marca_suplantada == "Banco de Prueba"
    assert (
        "No pudimos abrir la página para revisar su contenido. La web tardó demasiado en "
        "responder."
    ) in pagina


@pytest.mark.django_db
def test_un_dominio_que_ya_no_existe_pero_imitaba_a_una_marca_lo_dice(client, monkeypatch):
    oficial("banco-de-prueba.pe", "Banco de Prueba")
    red_simulada(monkeypatch, {})
    pagina = analizar(client, "https://banco-de-prueba.pe.sitio-falso.example/").content.decode()
    analisis = Analisis.objects.get()
    assert analisis.estado == Estado.NO_ENCONTRADO
    assert analisis.nivel == Nivel.TEN_CUIDADO
    assert "No encontramos esa web, pero su dirección imita a Banco de Prueba." in pagina
    assert "No encontramos esa web, así que no pudimos revisar su contenido." in pagina


# --- La caché y la vigencia según el estado ----------------------------------------------


@pytest.mark.django_db
def test_una_entrada_de_cache_sin_estado_se_descarta_y_se_recalcula(client, monkeypatch):
    contada = Contada()
    monkeypatch.setattr(modulo_fuentes, "_FUENTES", [contada])
    enlace = "https://ejemplo.pe/inicio"
    analizar(client, enlace)
    clave = clave_de_resultado(normalizar(enlace).url, VERSION_INICIAL.numero)
    entrada = caches["resultados"].get(clave)
    assert entrada["estado"] == Estado.COMPLETO
    anterior = {campo: valor for campo, valor in entrada.items() if campo != "estado"}
    caches["resultados"].set(clave, anterior)

    analizar(client, enlace)

    assert contada.llamadas == 2
    assert caches["resultados"].get(clave)["estado"] == Estado.COMPLETO
    assert not Analisis.objects.filter(desde_cache=True).exists()


@pytest.mark.django_db
def test_una_entrada_de_cache_con_otro_nivel_visible_se_recalcula(client, monkeypatch):
    contada = Contada()
    monkeypatch.setattr(modulo_fuentes, "_FUENTES", [contada])
    enlace = "https://ejemplo.pe/inicio"
    analizar(client, enlace)
    clave = clave_de_resultado(normalizar(enlace).url, VERSION_INICIAL.numero)
    entrada = caches["resultados"].get(clave)
    caches["resultados"].set(clave, {**entrada, "nivel_visible": None})
    analizar(client, enlace)
    assert contada.llamadas == 2


@pytest.mark.django_db
def test_un_resultado_de_la_cache_conserva_el_estado(client, monkeypatch):
    red_simulada(monkeypatch, {})
    analizar(client, "https://no-existe.example/")
    pagina = analizar(client, "https://no-existe.example/").content.decode()
    primera, segunda = Analisis.objects.order_by("id")
    assert segunda.desde_cache
    assert (segunda.estado, segunda.nivel, segunda.contenido) == (
        primera.estado, None, primera.contenido,
    )
    assert "Dominio no encontrado" in pagina


SIN_EVIDENCIA = calcular(Senales(heuristicas=(), marca=0))
CON_EVIDENCIA = calcular(Senales(heuristicas=("dominio_parecido",), marca=100, edad_dias=3))


@pytest.mark.parametrize(
    ("estado", "acceso", "segundos"),
    [
        (Estado.NO_ENCONTRADO, e.DOMINIO_INEXISTENTE, HORA),
        (Estado.NO_DISPONIBLE, e.PAGINA_NO_ENCONTRADA, 6 * HORA),
        (Estado.NO_DISPONIBLE, e.SIN_DIRECCION, 6 * HORA),
        (Estado.INSUFICIENTE, e.ACCESIBLE, 6 * HORA),
        (Estado.INACCESIBLE, e.ERROR_TLS, VIGENCIA_INCOMPLETO),
        (Estado.INACCESIBLE, e.ACCESO_RESTRINGIDO, VIGENCIA_INCOMPLETO),
        (Estado.INACCESIBLE, e.DNS_TEMPORAL, VIGENCIA_INCOMPLETO),
        (Estado.INACCESIBLE, e.TIEMPO_AGOTADO, VIGENCIA_INCOMPLETO),
    ],
)
def test_sin_nivel_la_vigencia_depende_del_estado(estado, acceso, segundos):
    assert vigencia_segundos(SIN_EVIDENCIA, estado, acceso) == segundos


def test_con_evidencia_vale_la_vigencia_del_nivel_aunque_la_web_no_exista():
    assert CON_EVIDENCIA.nivel == Nivel.PELIGROSO
    assert vigencia_segundos(CON_EVIDENCIA, Estado.NO_ENCONTRADO, e.DOMINIO_INEXISTENTE) == (
        72 * HORA
    )


def test_sin_estado_la_vigencia_es_la_de_siempre():
    assert vigencia_segundos(SIN_EVIDENCIA) == 6 * HORA


def _datos(veredicto, estado, acceso):
    return {
        "dominio": "web.example", "dominio_origen": "", "estado": estado,
        "contenido": {"acceso": acceso}, "fecha": timezone.now().isoformat(),
    }


@pytest.mark.parametrize(
    ("veredicto", "estado", "acceso", "segundos"),
    [
        (SIN_EVIDENCIA, Estado.NO_ENCONTRADO, e.DOMINIO_INEXISTENTE, HORA),
        (SIN_EVIDENCIA, Estado.INACCESIBLE, e.TIEMPO_AGOTADO, VIGENCIA_INCOMPLETO),
        # Un Ten cuidado con un acceso pasajero se vuelve a revisar pronto.
        (calcular(Senales(heuristicas=("acortador",), marca=0, edad_dias=200, fuentes=60)),
         Estado.INACCESIBLE, e.SIN_CONEXION, VIGENCIA_INCOMPLETO),
        # Un Peligroso conserva su vigencia aunque la web no respondiera.
        (CON_EVIDENCIA, Estado.INACCESIBLE, e.TIEMPO_AGOTADO, 72 * HORA),
        (CON_EVIDENCIA, Estado.COMPLETO, e.ACCESIBLE, 72 * HORA),
    ],
)
def test_guardar_resultado_usa_la_vigencia_del_estado(
    monkeypatch, veredicto, estado, acceso, segundos
):
    vigencias = []
    monkeypatch.setattr(
        caches["resultados"], "set", lambda clave, valor, timeout: vigencias.append(timeout)
    )
    monkeypatch.setattr(cache_motor, "contadores_de", lambda dominios: {})
    guardar_resultado("https://web.example/", veredicto, _datos(veredicto, estado, acceso))
    assert vigencias == [segundos]


def test_la_vigencia_mas_corta_sigue_siendo_de_minutos():
    assert VIGENCIA_INCOMPLETO <= timedelta(minutes=5).total_seconds()


@pytest.mark.django_db
def test_un_dominio_inexistente_con_la_marca_en_el_nombre_conserva_la_suplantacion(
    client, monkeypatch
):
    # Es la forma más común de una página falsa: la marca y una palabra, con guiones.
    oficial("bancoprueba.pe", "Banco de Prueba")
    red_simulada(monkeypatch, {})
    pagina = analizar(client, "https://bancoprueba-validacion-pe.example/acceso").content
    analisis = Analisis.objects.get()
    assert analisis.estado == Estado.NO_ENCONTRADO
    assert analisis.nivel is not None and analisis.nivel >= Nivel.TEN_CUIDADO
    assert analisis.marca_suplantada == "Banco de Prueba"
    assert "No encontramos esa web, pero su dirección imita a Banco de Prueba." in (
        pagina.decode()
    )
