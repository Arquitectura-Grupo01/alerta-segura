"""Guía «Ya hice clic, di mis datos o pagué»: consulta rápida sin JavaScript y asistente.

Las pruebas de estructura usan una guía de ejemplo, para no depender del contenido. Las de
contenido leen la guía real de core.guia.
"""

import gzip
import html as html_lib
import json
import re
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from django.urls import reverse

import core.guia as guia
from core.guia import vista
from core.guia.modelo import (
    AHORA,
    CELULAR,
    CELULAR_SIN_SABER,
    COMPROMISO,
    COMPUTADORA,
    CUANDO,
    DESPUES,
    DISPOSITIVOS,
    EXPOSICION,
    GRAVEDAD,
    PASOS_DE,
    PREVENIR,
    SOSPECHA,
    TODOS,
    Accion,
    Canal,
    Enlace,
    Opcion,
    Pregunta,
    Situacion,
    acciones_de,
    problemas,
    textos,
    todas_las_acciones,
)
from motor.explicacion import terminos_prohibidos

RAIZ = Path(__file__).resolve().parent.parent
GUIA_JS = RAIZ / "static" / "js" / "guia.js"
# El inicio y los resultados enlazan a estas secciones: tienen que seguir existiendo.
SITUACIONES = ("hice-clic", "di-mis-datos", "pague", "instale-una-app", "codigo-whatsapp")


# --- Guía de ejemplo ----------------------------------------------------------------------

def _enlace(texto, ruta):
    return Enlace(texto, f"https://ayuda.example/{ruta}", "2026-12-01")


ACCIONES_DE_EJEMPLO = (
    Accion(
        "desconectar", "Desconecta la computadora de internet",
        "Así el programa deja de enviar lo que encuentra.", AHORA, 10,
        {"windows": ("Abre la red y elige Desconectar.",), "mac": ("Apaga el wifi.",)},
    ),
    Accion(
        "llamar-al-banco", "Llama a tu banco",
        "Mientras antes avises, más fácil es frenar un pago.", AHORA, 20,
        {TODOS: ("Usa el número de tu tarjeta.", "Pide el número de tu reclamo.")},
        enlaces=(_enlace("Ayuda de un banco de ejemplo", "banco"),),
        cuidado="No pagues a quien te ofrezca recuperar tu dinero.",
    ),
    Accion(
        "quitar-el-programa", "Quita el programa", "Si sigue instalado, puede volver a abrirse.",
        DESPUES, 40, {"windows": ("Abre Configuración y entra a Aplicaciones.",),
                      "mac": ("Arrastra la app a la papelera.",)},
    ),
    Accion(
        "pedir-ayuda", "Pide a alguien de confianza que revise el equipo",
        "Con permisos para hacer cambios, el programa pudo quedarse escondido.", DESPUES, 40,
        {TODOS: ("Llévalo a un técnico de confianza.",)},
    ),
    Accion(
        "modo-avion", "Pon el celular en modo avión", "Así la app deja de conectarse.", AHORA, 10,
        {"android": ("Baja la barra de arriba y toca Modo avión.",),
         "iphone": ("Abre el Centro de control y toca el avión.",)},
    ),
    Accion(
        "dos-pasos", "Activa la verificación en dos pasos",
        "Así una clave robada no alcanza para entrar.", PREVENIR, 70,
        {TODOS: ("Entra a la seguridad de tu cuenta.",)},
    ),
)
SITUACIONES_DE_EJEMPLO = (
    Situacion(
        "pague", "Pagué o transferí", frozenset({COMPUTADORA, CELULAR}), 10, EXPOSICION,
        ("llamar-al-banco",), resumen="Cada minuto cuenta.",
    ),
    Situacion(
        "programa", "Abrí un programa que me enviaron", frozenset({COMPUTADORA}), 20, SOSPECHA,
        ("desconectar", "dos-pasos"),
        preguntas=(
            Pregunta("abriste", "¿Llegaste a abrirlo?", (
                Opcion("si", "Sí, lo abrí", ("quitar-el-programa",), EXPOSICION, "permisos"),
                Opcion("no", "No lo abrí"),
            )),
            Pregunta("permisos", "¿Te pidió permiso para hacer cambios en el equipo?", (
                Opcion("si", "Sí, se lo di", ("pedir-ayuda",), COMPROMISO),
                Opcion("no", "No se lo di"),
            )),
        ),
        primera="abriste",
    ),
    Situacion(
        "qr", "Escaneé un código QR", frozenset({CELULAR}), 40, SOSPECHA,
        ("modo-avion", "llamar-al-banco"),
    ),
)
CANALES_DE_EJEMPLO = (
    Canal("policia", "Policía de ejemplo", "Recibe denuncias por estafas.",
          _enlace("Página de denuncias", "denuncias")),
)
PRUEBAS_DE_EJEMPLO = ("Capturas del mensaje.", "La fecha y la hora.")


@pytest.fixture
def ejemplo(monkeypatch):
    """Cambia el contenido de core.guia por la guía de ejemplo mientras dura la prueba."""
    monkeypatch.setattr(guia, "SITUACIONES", SITUACIONES_DE_EJEMPLO)
    monkeypatch.setattr(guia, "ACCIONES", {a.id: a for a in ACCIONES_DE_EJEMPLO})
    monkeypatch.setattr(guia, "CANALES", CANALES_DE_EJEMPLO)
    monkeypatch.setattr(guia, "SITIOS", frozenset({"ayuda.example"}))
    monkeypatch.setattr(guia.comunes, "PRUEBAS", PRUEBAS_DE_EJEMPLO)


@pytest.fixture
def html(client):
    respuesta = client.get(reverse("guia"))
    assert respuesta.status_code == 200
    return respuesta.content.decode()


def _visible(pagina):
    """El texto de la página sin scripts, comentarios de plantilla ni etiquetas."""
    sin_scripts = re.sub(
        r"<script\b[^>]*>.*?</script\b[^>]*>", " ", pagina, flags=re.S | re.IGNORECASE
    )
    return html_lib.unescape(re.sub(r"<[^>]+>", " ", sin_scripts))


def _consulta(pagina):
    return pagina[pagina.index('id="consulta"'):pagina.index('class="guia-volver"')]


def _seccion(pagina, situacion_id):
    encontrada = re.search(
        rf'<section class="guia-caso" id="{situacion_id}".*?</section>', pagina, re.S
    )
    assert encontrada, situacion_id
    return encontrada.group(0)


def _datos(pagina):
    bloque = re.search(
        r'<script id="guia-datos" type="application/json">(.*?)</script>', pagina, re.S
    )
    assert bloque
    return json.loads(bloque.group(1))


def _todos_los_textos():
    """Todo lo que lee la persona en la guía real, también lo que arma el asistente."""
    salida = textos(guia.SITUACIONES, guia.ACCIONES, guia.CANALES)
    salida += list(guia.comunes.PRUEBAS) + list(vista.TEXTOS.values()) + list(CUANDO.values())
    salida += [d.nombre for d in DISPOSITIVOS] + list(vista.NOMBRES_SISTEMA.values())
    salida += [t for g in GRAVEDAD.values() for t in (g.titulo, g.texto)]
    return salida


# --- La página ----------------------------------------------------------------------------


def test_la_guia_existe_en_su_direccion(client):
    assert reverse("guia") == "/guia/"
    assert client.get("/guia/").status_code == 200


def test_la_guia_no_pide_ningun_dato(html):
    for etiqueta in ("form", "input", "textarea", "select"):
        assert not re.search(rf"<{etiqueta}\b", html, flags=re.IGNORECASE)
    assert "csrfmiddlewaretoken" not in html


def test_la_guia_no_recibe_datos(client):
    assert client.post(reverse("guia"), {"dato": "x"}).status_code == 405


def test_dice_que_el_numero_del_banco_sale_de_la_tarjeta_y_no_del_mensaje(html):
    assert "Llama a tu banco con el número que está en tu tarjeta o en su app." in html
    assert "Nunca uses el número que vino en el mensaje." in html


def test_solo_carga_scripts_propios_y_los_datos_como_json(html):
    # La CSP no ejecuta un bloque JSON: los datos del asistente viajan así, sin script en línea.
    assert re.findall(r"<script[^>]*>", html, flags=re.IGNORECASE) == [
        '<script src="/static/js/accesibilidad.js">',
        '<script src="/static/js/pwa.js" defer>',
        '<script src="/static/js/guia.js" defer>',
        '<script id="guia-datos" type="application/json">',
    ]
    assert not re.search(r"<style|\sstyle=|\son[a-z]+=", html, flags=re.IGNORECASE)


def test_el_asistente_empieza_oculto_y_sin_javascript_se_ve_la_consulta(html):
    assert re.search(r'<section class="asistente"[^>]*\shidden>', html)
    assert re.search(r'<p class="guia-alternativa"[^>]*\shidden>', html)
    assert re.search(r'<div class="consulta" id="consulta" data-consulta>', html)
    assert re.search(r'role="status" aria-live="polite" data-anuncio', html)


def test_cada_anclaje_interno_de_la_guia_existe(html):
    for ancla in re.findall(r'<a href="#([^"]+)"', html):
        assert f'id="{ancla}"' in html, ancla


def test_ningun_comentario_de_la_plantilla_llega_a_la_pagina(html):
    # En Django, {# #} solo vale en una línea. Uno de varias líneas se imprime tal cual.
    assert "{#" not in html and "#}" not in html
    assert "{%" not in html and "JavaScript arma" not in html


def test_la_guia_no_se_confunde_con_el_inicio(client, html):
    inicio = client.get(reverse("inicio")).content.decode()
    titulo = re.search(r"<h1>(.*?)</h1>", html, re.S).group(1)
    assert titulo == "Qué hacer si ya hiciste clic, diste tus datos o pagaste"
    assert titulo not in inicio
    # La cabecera marca la guía como la página actual, y solo en la guía.
    assert '<a href="/guia/" aria-current="page">Ya hice clic</a>' in html
    assert "aria-current" not in inicio
    assert '<p class="guia-ruta"><a href="/">Inicio</a>' in html


def test_la_pagina_entra_en_el_presupuesto_de_la_primera_carga(html):
    # 200 KB comprimidos: el HTML, el CSS, los scripts y las fuentes (woff2 ya va comprimido).
    estaticos = ["css/sitio.css", "js/accesibilidad.js", "js/pwa.js", "js/guia.js"]
    peso = len(gzip.compress(html.encode()))
    peso += sum(len(gzip.compress((RAIZ / "static" / r).read_bytes())) for r in estaticos)
    peso += sum(f.stat().st_size for f in (RAIZ / "static" / "fonts").glob("*.woff2"))
    assert peso <= 200 * 1024, peso


def test_el_html_de_la_guia_pesa_200_kb_o_menos_sin_comprimir(html):
    # Django no comprime las respuestas (GZipMiddleware tiene riesgo BREACH), así que el
    # límite vale para el HTML tal como sale. Por eso cada acción va una sola vez.
    assert len(html.encode()) <= 200 * 1024, len(html.encode())


# --- Consulta rápida, con la guía de ejemplo ------------------------------------------------


def test_la_guia_de_ejemplo_esta_bien_armada():
    acciones = {a.id: a for a in ACCIONES_DE_EJEMPLO}
    sitios = frozenset({"ayuda.example"})
    assert problemas(SITUACIONES_DE_EJEMPLO, acciones, CANALES_DE_EJEMPLO, sitios) == []


def _enlaces(fragmento):
    return re.findall(r'<li><a href="#accion-([^"]+)">', fragmento)


def test_cada_situacion_lista_sus_acciones_por_momento_con_enlace_al_detalle(ejemplo, html):
    consulta = _consulta(html)
    for situacion in SITUACIONES_DE_EJEMPLO:
        assert f'<a href="#{situacion.id}">{situacion.titulo}</a>' in consulta
        seccion = _seccion(html, situacion.id)
        assert f'<h2 id="t-{situacion.id}">{situacion.titulo}</h2>' in seccion
        momentos = re.findall(r'<h3 class="guia-momento">(.*?)</h3>', seccion)
        assert momentos == [t for c, t in CUANDO.items() if c in {
            guia.ACCIONES[a].cuando for a in todas_las_acciones(situacion)
        }]
        assert set(_enlaces(seccion)) == set(todas_las_acciones(situacion))
        # Solo títulos: el detalle de cada acción está en el catálogo.
        assert 'class="guia-pasos"' not in seccion
    # Por momento y prioridad; en un empate, en el orden en que la situación las suma.
    assert _enlaces(_seccion(html, "programa")) == [
        "desconectar", "quitar-el-programa", "pedir-ayuda", "dos-pasos",
    ]


def test_las_acciones_que_suma_una_respuesta_van_aparte(ejemplo, html):
    seccion = _seccion(html, "programa")
    despues = seccion[seccion.index("Después, hoy"):seccion.index("Para que no vuelva")]
    assert despues.count(f'<p class="guia-si">{vista.TEXTOS["segun"]}</p>') == 1
    ahora = seccion[:seccion.index("Después, hoy")]
    assert "guia-si" not in ahora


def test_el_texto_de_cada_accion_va_una_sola_vez(ejemplo, html):
    for accion in ACCIONES_DE_EJEMPLO:
        assert html.count(f'id="accion-{accion.id}"') == 1
        assert html.count(f'<h3 class="guia-accion-titulo">{accion.titulo}</h3>') == 1
        assert html.count(accion.por_que) == 1, accion.id
        for pasos in accion.pasos.values():
            for paso in pasos:
                assert html.count(paso) == 1, paso
    # Ni en el JSON, que lleva solo la estructura.
    assert "Desconecta la computadora" not in json.dumps(_datos(html), ensure_ascii=False)


def _detalle(pagina, accion_id):
    """El nodo de una acción en el catálogo de la consulta rápida."""
    catalogo = pagina[pagina.index('id="acciones"'):pagina.index('id="pruebas"')]
    partes = catalogo.split('<li class="guia-accion" id="accion-')
    return next(parte for parte in partes if parte.startswith(f'{accion_id}"'))


def test_los_pasos_de_cada_sistema_van_marcados_con_su_sistema(ejemplo, html):
    modo_avion = _detalle(html, "modo-avion")
    assert re.findall(r'data-sistema="([^"]+)"', modo_avion) == ["android", "iphone"]
    assert '<p class="guia-sistema">En Android</p>' in modo_avion
    banco = _detalle(html, "llamar-al-banco")
    assert re.findall(r'data-sistema="([^"]+)"', banco) == ["todos"]
    assert "No pagues a quien te ofrezca recuperar tu dinero." in banco
    assert '<a href="https://ayuda.example/banco" rel="noopener noreferrer">' in banco


def test_la_consulta_muestra_pruebas_y_canales(ejemplo, html):
    pruebas = _seccion(html, "pruebas")
    for prueba in PRUEBAS_DE_EJEMPLO:
        assert f"<li>{prueba}</li>" in pruebas
    assert "claves" in pruebas and "códigos" in pruebas
    denunciar = _seccion(html, "denunciar")
    assert '<a href="https://ayuda.example/denuncias" rel="noopener noreferrer">' in denunciar


def test_el_indice_separa_las_situaciones_por_equipo(ejemplo, html):
    grupos = re.findall(r'<h3 class="guia-indice-grupo">(.*?)</h3>', html)
    assert grupos == ["En cualquier equipo", "En la computadora", "En el celular"]


def test_el_json_lleva_solo_la_estructura(ejemplo, html):
    datos = _datos(html)
    assert [s["id"] for s in datos["situaciones"]] == ["pague", "programa", "qr"]
    assert datos["acciones"]["llamar-al-banco"] == {
        "cuando": AHORA, "prioridad": 20, "pasos": [TODOS],
    }
    assert datos["acciones"]["modo-avion"]["pasos"] == ["android", "iphone"]
    assert [d["id"] for d in datos["dispositivos"]] == [d.id for d in DISPOSITIVOS]
    assert [d["id"] for d in datos["celulares"]] == ["android", "iphone", CELULAR_SIN_SABER]
    assert datos["pasos_de"][CELULAR_SIN_SABER] == ["android", "iphone"]
    programa = datos["situaciones"][1]
    assert programa["primera"] == "abriste" and programa["pide_celular"] is False
    assert programa["preguntas"] == {"abriste": "abriste", "permisos": "permisos"}
    assert datos["preguntas"]["abriste"]["opciones"][0] == {
        "id": "si", "texto": "Sí, lo abrí", "acciones": ["quitar-el-programa"],
        "gravedad": EXPOSICION, "siguiente": "permisos",
    }
    assert datos["textos"] == vista.TEXTOS


def test_las_preguntas_repetidas_entre_situaciones_van_una_vez(monkeypatch):
    programa = SITUACIONES_DE_EJEMPLO[1]
    compartida = programa.preguntas[1]
    otra = Pregunta("permisos", "¿Otra pregunta con el mismo id?", compartida.opciones)
    situaciones = (
        programa,
        replace(programa, id="otra", preguntas=(compartida,), primera="permisos"),
        replace(programa, id="distinta", preguntas=(otra,), primera="permisos"),
    )
    monkeypatch.setattr(guia, "SITUACIONES", situaciones)
    datos = vista.datos()
    assert set(datos["preguntas"]) == {"abriste", "permisos", "distinta/permisos"}
    assert datos["situaciones"][1]["preguntas"] == {"permisos": "permisos"}
    assert datos["situaciones"][2]["preguntas"] == {"permisos": "distinta/permisos"}


# --- Las reglas que guia.js repite ---------------------------------------------------------


def _resolver(situacion_id, dispositivo, respuestas):
    situacion = next(s for s in SITUACIONES_DE_EJEMPLO if s.id == situacion_id)
    acciones = {a.id: a for a in ACCIONES_DE_EJEMPLO}
    elegidas, gravedad = acciones_de(situacion, dispositivo, respuestas, acciones)
    return [a.id for a in elegidas], gravedad


def test_las_respuestas_suman_acciones_y_suben_la_gravedad():
    respuestas = {"abriste": "si", "permisos": "si"}
    assert _resolver("programa", "windows", respuestas) == (
        ["desconectar", "quitar-el-programa", "pedir-ayuda", "dos-pasos"], COMPROMISO,
    )
    # Una respuesta fuera del camino no cuenta.
    assert _resolver("programa", "windows", {"abriste": "no", "permisos": "si"}) == (
        ["desconectar", "dos-pasos"], SOSPECHA,
    )


def test_sin_pasos_para_el_sistema_elegido_la_accion_no_va_salvo_con_otro_o_no_se():
    assert _resolver("qr", "windows", {}) == (["llamar-al-banco"], SOSPECHA)
    assert _resolver("qr", "android", {}) == (["modo-avion", "llamar-al-banco"], SOSPECHA)
    for dispositivo in ("otro", "no-se"):
        assert _resolver("qr", dispositivo, {})[0] == ["modo-avion", "llamar-al-banco"]


def test_un_celular_sin_saber_cual_ve_los_pasos_de_android_y_de_iphone_y_no_los_de_computadora():
    # El QR visto en la computadora: «No estoy seguro» del celular con que se escaneó.
    assert _resolver("qr", CELULAR_SIN_SABER, {}) == (["modo-avion", "llamar-al-banco"], SOSPECHA)
    assert _resolver("programa", CELULAR_SIN_SABER, {})[0] == ["dos-pasos"]
    assert PASOS_DE[CELULAR_SIN_SABER] == ("android", "iphone")


def test_guia_js_no_envia_ni_guarda_nada():
    codigo = GUIA_JS.read_text(encoding="utf-8")
    for prohibido in (
        "fetch", "XMLHttpRequest", "sendBeacon", "localStorage", "sessionStorage",
        "document.cookie", "innerHTML", "outerHTML", "insertAdjacentHTML", "document.write",
        "eval(", "new Function", "WebSocket", "EventSource", "indexedDB",
    ):
        assert prohibido not in codigo, prohibido
    assert not re.search(r'createElement\("(form|input|select|textarea)"', codigo)
    assert "textContent" in codigo and "JSON.parse" in codigo


def test_guia_js_es_chico_y_repite_las_reglas_del_modelo():
    codigo = GUIA_JS.read_text(encoding="utf-8")
    assert len(codigo.encode()) < 20 * 1024
    # Las claves que lee existen en el JSON, y las reglas de acciones_de están todas.
    for clave in ("primera", "siguiente", "gravedades", "prioridad", "cuando", "todos",
                  "pasos_de", "pide_celular", "data-sistema", "cloneNode"):
        assert clave in codigo
    assert 'aria-pressed' in codigo and 'aria-expanded' in codigo


# --- La guía real ---------------------------------------------------------------------------


def test_la_guia_esta_bien_armada():
    assert guia.errores() == []


def test_la_guia_no_usa_jerga():
    for texto in _todos_los_textos():
        assert terminos_prohibidos(texto) == [], texto


def test_la_guia_sigue_las_reglas_de_redaccion():
    for texto in _todos_los_textos():
        assert not re.search("[—–·•]", texto), texto
    assert not re.search("[—–·•]", GUIA_JS.read_text(encoding="utf-8"))


@pytest.mark.parametrize("situacion", SITUACIONES)
def test_los_enlaces_de_siempre_siguen_llevando_a_su_situacion(html, situacion):
    assert situacion in {s.id for s in guia.SITUACIONES}
    seccion = _seccion(html, situacion)
    assert '<ul class="guia-lista-acciones">' in seccion
    assert f'<a href="#{situacion}">' in html


def test_las_pruebas_y_la_denuncia_tienen_su_seccion(html):
    assert 'id="pruebas"' in html and 'id="denunciar"' in html


def test_cada_accion_y_cada_canal_aparecen_en_la_consulta_rapida(html):
    consulta = _consulta(html)
    assert guia.ACCIONES and guia.CANALES
    for accion in guia.ACCIONES.values():
        assert consulta.count(f'<li class="guia-accion" id="accion-{accion.id}">') == 1
        titulo = f'<h3 class="guia-accion-titulo">{html_lib.escape(accion.titulo)}</h3>'
        assert consulta.count(titulo) == 1, accion.id
    for canal in guia.CANALES:
        assert f"<dt>{html_lib.escape(canal.nombre)}</dt>" in consulta
        assert f'href="{canal.enlace.url}"' in consulta


def test_el_qr_pregunta_con_que_celular_se_escaneo():
    qr = next(s for s in guia.SITUACIONES if s.id == "escanee-qr")
    assert qr.pide_celular and COMPUTADORA in qr.grupos


def test_el_json_se_puede_leer_y_trae_toda_la_guia(html):
    datos = _datos(html)
    assert [s["id"] for s in datos["situaciones"]] == [s.id for s in guia.SITUACIONES]
    assert set(datos["acciones"]) == set(guia.ACCIONES)
    for situacion in datos["situaciones"]:
        for accion_id in situacion["acciones"]:
            assert accion_id in datos["acciones"]
        for clave in situacion["preguntas"].values():
            for opcion in datos["preguntas"][clave]["opciones"]:
                assert opcion["siguiente"] in (None, *situacion["preguntas"])
                assert set(opcion["acciones"]) <= set(datos["acciones"])


def test_los_enlaces_de_fuera_van_solo_a_sitios_oficiales_por_https(html):
    externos = re.findall(r'<a href="(https?://[^"]+)"([^>]*)>', html)
    assert externos
    for url, atributos in externos:
        partes = urlsplit(url)
        assert partes.scheme == "https"
        assert partes.hostname in guia.SITIOS, url
        assert 'rel="noopener noreferrer"' in atributos


def test_no_hay_telefonos_que_no_se_pudieron_verificar(html):
    assert not re.search(r"\b\d{3}[ -]?\d{3,4}\b", _visible(html))
    assert "tel:" not in html and "wa.me" not in html


def test_la_pagina_no_usa_jerga(html):
    assert terminos_prohibidos(_visible(html)) == []


def test_el_inicio_y_la_cabecera_enlazan_a_la_guia(client):
    inicio = client.get(reverse("inicio")).content.decode()
    assert '<a href="/guia/"' in inicio
    for situacion in SITUACIONES:
        assert f'href="/guia/#{situacion}"' in inicio


@pytest.mark.parametrize("enlace", [
    "https://ejemplo.com/inicio",
    "http://192.0.2.10/verifica",
    "https://banco.pe@a.b.c.d.bit.ly/verifica",
])
@pytest.mark.django_db
def test_todo_resultado_desde_ten_cuidado_enlaza_a_la_guia(client, enlace):
    # Desde la guía personalizada, el resultado abre la guía del caso con tres botones y
    # deja a mano la guía general (tests/test_guia_caso.py prueba el resto).
    respuesta = client.post(reverse("analizar"), {"enlace": enlace}, follow=True)
    resultado = respuesta.content.decode()
    assert ">Seguro</h1>" not in resultado
    assert f'action="{reverse("guia_caso")}"' in resultado
    for inicio in ("clic", "datos", "pago"):
        assert f'name="inicio" value="{inicio}"' in resultado
    assert re.search(r'<input type="hidden" name="contexto" value="[^"]+">', resultado)
    assert 'href="/guia/"' in resultado


def _caminos(situacion, dispositivo):
    """Cada camino de respuestas de la situación con sus acciones y su gravedad."""
    preguntas = {pregunta.id: pregunta for pregunta in situacion.preguntas}
    salida = []

    def recorrer(actual, respuestas):
        if actual is None:
            acciones, gravedad = acciones_de(situacion, dispositivo, respuestas, guia.ACCIONES)
            salida.append((respuestas, {accion.id for accion in acciones}, gravedad))
            return
        for opcion in preguntas[actual].opciones:
            recorrer(opcion.siguiente, {**respuestas, actual: opcion.id})

    recorrer(situacion.primera, {})
    return salida


def _situacion(situacion_id):
    return next(s for s in guia.SITUACIONES if s.id == situacion_id)


@pytest.mark.parametrize("situacion_id", ["pague", "escanee-qr"])
def test_todo_pago_suma_las_pruebas_la_denuncia_y_el_aviso_de_los_recuperadores(situacion_id):
    pagos = [
        (respuestas, acciones)
        for respuestas, acciones, _ in _caminos(_situacion(situacion_id), "android")
        if "como-pagaste" in respuestas
    ]
    assert pagos
    for respuestas, acciones in pagos:
        faltan = {"guardar-pruebas", "denunciar", "desconfiar-recuperadores"} - acciones
        assert not faltan, (respuestas, faltan)


def test_un_programa_abierto_en_windows_no_recibe_lo_mismo_que_una_pagina_visitada():
    programa = _caminos(_situacion("abri-un-programa"), "windows")
    pagina = _caminos(_situacion("hice-clic"), "windows")
    assert all(gravedad == COMPROMISO for _, _, gravedad in programa)
    # Con permisos de administrador el programa pudo esconderse: suma el análisis sin conexión.
    for respuestas, acciones, _ in programa:
        assert ("analisis-sin-conexion" in acciones) == (respuestas["permisos"] != "no")
        assert "desconectar-computadora" in acciones
    assert any(gravedad == SOSPECHA for _, _, gravedad in pagina)
    assert not any("analisis-sin-conexion" in acciones for _, acciones, _ in pagina)


def test_en_mac_un_programa_abierto_no_muestra_el_analisis_de_windows():
    for _, acciones, _ in _caminos(_situacion("abri-un-programa"), "mac"):
        assert "analisis-sin-conexion" not in acciones
        assert "revisar-programas" in acciones
