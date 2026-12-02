"""Lectura de la página final sin ejecutarla: contraseña, tarjeta, formulario y marcas."""

import time

import pytest
from django.urls import reverse
from test_acceso import html, oficial, red_simulada

from analisis import orquestador
from analisis.heuristicas import detectar_senales, marca_en_ruta, palabras
from analisis.models import Analisis
from analisis.pagina import (
    ENVIA_A_OTRA_WEB,
    LECTURA_PARCIAL,
    MAX_ETIQUETAS,
    NOMBRA_MARCA,
    NOMBRA_VARIAS_MARCAS,
    PIDE_CONTRASENA,
    PIDE_TARJETA,
    RevisionPagina,
    revisar_pagina,
    terminos_de_marcas,
)
from motor.estado import Estado
from motor.riesgo import Nivel, Senales, calcular

URL = "https://login-seguro.example/ingresar"
MARCAS = terminos_de_marcas({
    "bancodeprueba.pe": "Banco de Prueba",
    "bcp.com.pe": "BCP",
    "interbank.pe": "Interbank",
    "yape.com.pe": "Yape",
})


def revisar(cuerpo, url=URL):
    return revisar_pagina(cuerpo, url, MARCAS)


def test_los_terminos_de_cada_marca_salen_de_su_nombre_y_de_sus_dominios():
    assert MARCAS["Banco de Prueba"] == ("banco de prueba", "bancodeprueba")
    assert MARCAS["BCP"] == ("bcp",)
    # Un nombre de 1 o 2 letras no se busca.
    assert terminos_de_marcas({"bn.com.pe": "BN"}) == {}


def test_un_campo_de_contrasena():
    revision = revisar('<form><input type="password" name="x"></form>')
    assert revision.codigos == (PIDE_CONTRASENA,)
    assert revision.pide_datos


def test_una_clave_de_seis_cifras_en_un_campo_numerico_tambien_es_una_contrasena():
    assert PIDE_CONTRASENA in revisar('<input type="tel" name="clave">').codigos
    assert PIDE_CONTRASENA in revisar('<input type="number" id="Clave-Internet">').codigos


def test_un_buscador_no_es_un_campo_de_contrasena():
    assert revisar('<input type="search" name="palabraclave">').codigos == ()


@pytest.mark.parametrize(
    "campo",
    [
        '<input name="cvv">',
        '<input name="card-number">',
        '<input autocomplete="cc-number">',
        '<input placeholder="Número de tarjeta">',
        '<label>Fecha de vencimiento</label><input name="f">',
        '<input aria-label="Código de seguridad">',
    ],
)
def test_los_campos_de_tarjeta(campo):
    assert PIDE_TARJETA in revisar(f"<form>{campo}</form>").codigos


@pytest.mark.parametrize(
    ("accion", "otra_web"),
    [
        ("https://recolector.example/guardar.php", True),
        ("//recolector.example/x", True),
        ("/ingresar", False),
        ("https://www.login-seguro.example/ok", False),
        ("#", False),
        ("", False),
        ("javascript:void(0)", False),
    ],
)
def test_un_formulario_que_envia_a_otra_web(accion, otra_web):
    revision = revisar(f'<form action="{accion}"><input type="password"></form>')
    assert (ENVIA_A_OTRA_WEB in revision.codigos) is otra_web


@pytest.mark.parametrize(
    "cuerpo",
    [
        "<title>Banca por Internet | Banco de Prueba</title>",
        "<h1>Bienvenido a BCP</h1>",
        '<img src="logo.png" alt="Logo de Interbank">',
        "<form><label>Usuario de Yape</label></form>",
        '<form><input placeholder="Clave BCP"></form>',
        '<form><button>Ingresar a BCP</button></form>',
    ],
)
def test_una_marca_nombrada_en_el_titulo_los_encabezados_las_imagenes_o_el_formulario(cuerpo):
    revision = revisar(cuerpo)
    assert NOMBRA_MARCA in revision.codigos
    assert revision.marca_que_imita in MARCAS


@pytest.mark.parametrize(
    "cuerpo",
    [
        # Por palabra completa: «abcperu» no nombra a BCP.
        "<title>abcperu</title>",
        # El texto corrido de la página, el pie y el menú no cuentan.
        "<p>Paga con BCP o Interbank</p>",
        '<footer><img alt="BCP"><h2>Interbank</h2></footer>',
        '<nav><a>BCP</a><h3>BCP</h3></nav>',
        "<script>document.title = 'BCP'</script>",
        "<template><h1>BCP</h1></template>",
    ],
)
def test_lo_que_no_describe_a_la_pagina_no_nombra_marcas(cuerpo):
    assert revisar(cuerpo).marcas == ()


def test_una_pagina_que_nombra_muchas_marcas_no_imita_a_ninguna():
    revision = revisar("<h2>BCP</h2><h2>Interbank</h2><h2>Yape</h2><input type=password>")
    assert NOMBRA_VARIAS_MARCAS in revision.codigos
    assert revision.marca_que_imita == ""


def test_las_marcas_salen_en_el_orden_en_que_aparecen():
    assert revisar("<title>Yape</title><h1>BCP</h1>").marcas == ("Yape", "BCP")


def test_tolera_html_roto():
    cuerpo = '<![x[ <title>BCP</h1><form><input type="password" <<<'
    revision = revisar(cuerpo)
    assert isinstance(revision, RevisionPagina)


def test_se_detiene_en_el_tope_de_etiquetas():
    cuerpo = "<div>" * (MAX_ETIQUETAS + 10) + '<input type="password">'
    revision = revisar(cuerpo)
    assert LECTURA_PARCIAL in revision.codigos
    assert PIDE_CONTRASENA not in revision.codigos


def test_solo_devuelve_codigos_y_nombres_del_catalogo():
    revision = revisar(
        "<title>Hola Juan Pérez, DNI 12345678</title><h1>BCP</h1><input type=password>"
    )
    guardado = f"{revision.codigos} {revision.marcas}"
    assert "Juan" not in guardado and "12345678" not in guardado


# --- ReDoS y HTML hostil -----------------------------------------------------------------

HOSTILES = [
    "a" * 2048,
    "-" * 2048,
    "a-" * 1024,
    "<" * 2048,
    "<a " * 682,
    '<input name="' + "c" * 2045,
    "<!--" * 512,
    "&#" * 1024,
    "</" * 1024,
    "<title>" + "bcp " * 460,
]


@pytest.mark.parametrize("texto", HOSTILES)
def test_la_lectura_de_la_pagina_no_se_cuelga_con_entrada_hostil(texto):
    inicio = time.perf_counter()
    revisar(texto)
    palabras(texto)
    marca_en_ruta("sitio.example", texto, ["bcp.com.pe", "bancodeprueba.pe"])
    detectar_senales("https://t.me/" + texto[:1900].replace(" ", "_"), ["bcp.com.pe"])
    assert time.perf_counter() - inicio < 1


def test_miles_de_etiquetas_sin_cerrar_no_vuelven_cuadratica_la_lectura():
    cuerpo = "<div><span>" * 2400 + "</p>" * 50_000
    inicio = time.perf_counter()
    revisar(cuerpo)
    assert time.perf_counter() - inicio < 2


# --- Señal: formulario que imita a una marca ---------------------------------------------

OFICIALES = ["bancodeprueba.pe", "bcp.com.pe"]


def senales(enlace, cuerpo):
    return detectar_senales(enlace, OFICIALES, revisar(cuerpo, enlace))


def test_pide_la_clave_con_el_nombre_de_una_marca_fuera_de_su_web():
    cuerpo = '<title>Banco de Prueba</title><form><input type="password"></form>'
    assert "formulario_imita_marca" in senales("https://login-seguro.example/", cuerpo)


def test_en_la_web_oficial_no_es_una_imitacion():
    cuerpo = '<title>Banco de Prueba</title><form><input type="password"></form>'
    assert "formulario_imita_marca" not in senales("https://www.bancodeprueba.pe/", cuerpo)


def test_sin_campos_que_pidan_datos_no_hay_imitacion():
    assert "formulario_imita_marca" not in senales(
        "https://noticias.example/", "<title>BCP sube sus tasas</title><p>Texto</p>"
    )


def test_sin_marca_nombrada_no_hay_imitacion():
    assert "formulario_imita_marca" not in senales(
        "https://foro.example/", '<title>Foro</title><input type="password">'
    )


def test_el_formulario_que_imita_a_una_marca_es_peligroso():
    veredicto = calcular(
        Senales(heuristicas=("formulario_imita_marca",), marca=100, edad_dias=4000, fuentes=0)
    )
    assert "formulario_imita_marca" in veredicto.reglas
    assert veredicto.nivel >= Nivel.PELIGROSO


def test_una_senal_nueva_no_cambia_el_puntaje_de_las_senales_de_siempre():
    antes = Senales(heuristicas=("palabras_sospechosas",), marca=0, edad_dias=200, fuentes=0)
    assert calcular(antes) == calcular(antes)
    assert calcular(antes).reglas == ()
    assert calcular(antes).puntaje == calcular(
        Senales(heuristicas=("palabras_sospechosas",), marca=0, edad_dias=200, fuentes=0)
    ).puntaje


# --- De punta a punta --------------------------------------------------------------------

FORMULARIO_FALSO = (
    "<html><head><title>Banca por Internet | Banco de Prueba</title></head><body>"
    '<img src="logo.png" alt="Banco de Prueba">'
    '<form action="https://recolector.example/guardar.php" method="post">'
    '<label>Número de tarjeta</label><input name="tarjeta">'
    '<label>Clave de internet</label><input type="password" name="clave">'
    "<button>Ingresar</button></form></body></html>"
)


@pytest.mark.django_db
def test_una_pagina_que_pide_la_clave_con_el_nombre_de_una_marca_es_peligrosa(
    client, monkeypatch
):
    oficial("bancodeprueba.pe", "Banco de Prueba")
    monkeypatch.setattr(orquestador, "edad_en_dias", lambda dominios: 4000)
    red_simulada(
        monkeypatch, {"login-seguro.example": ["8.8.8.8"]},
        {("login-seguro.example", "/ingresar"): html(FORMULARIO_FALSO)},
    )
    pagina = client.post(reverse("analizar"), {"enlace": URL}, follow=True).content.decode()
    analisis = Analisis.objects.get()
    assert analisis.estado == Estado.COMPLETO
    assert analisis.nivel >= Nivel.PELIGROSO
    assert "formulario_imita_marca" in analisis.senales["heuristicas"]
    assert analisis.marca_suplantada == "Banco de Prueba"
    assert set(analisis.contenido["pagina"]) == {
        PIDE_CONTRASENA, PIDE_TARJETA, ENVIA_A_OTRA_WEB, NOMBRA_MARCA,
    }
    # De la página solo quedan códigos: nada de su texto.
    assert "Banca por Internet" not in str(analisis.contenido)
    assert (
        "La página pide tu contraseña y usa el nombre de Banco de Prueba, pero no está en su "
        "web oficial."
    ) in pagina
    assert "Lo que escribas en su formulario se envía a otra web." in pagina
    assert "<dd>Contraseña y datos de tarjeta</dd>" in pagina


@pytest.mark.django_db
def test_la_misma_pagina_en_la_web_oficial_no_se_marca(client, monkeypatch):
    oficial("bancodeprueba.pe", "Banco de Prueba")
    monkeypatch.setattr(orquestador, "edad_en_dias", lambda dominios: 4000)
    red_simulada(
        monkeypatch, {"www.bancodeprueba.pe": ["8.8.8.8"]},
        {("www.bancodeprueba.pe", "/ingresar"): html(FORMULARIO_FALSO)},
    )
    client.post(reverse("analizar"), {"enlace": "https://www.bancodeprueba.pe/ingresar"})
    analisis = Analisis.objects.get()
    assert "formulario_imita_marca" not in analisis.senales["heuristicas"]
    assert analisis.marca_suplantada == ""
