"""Modelo de lenguaje local (tarea 51): salida de pedir_modelo y validación de la respuesta.

El CI no corre el modelo. Lo que se prueba es lo que la app hace con cualquier respuesta,
incluida la de un modelo que obedeció una instrucción escondida en la imagen.
"""

import json

import httpx
import pytest

from analisis import modelo
from core import net


def respuesta_ollama(datos) -> dict:
    contenido = datos if isinstance(datos, str) else json.dumps(datos, ensure_ascii=False)
    return {"model": "prueba", "message": {"role": "assistant", "content": contenido}}


def valida(**cambios) -> dict:
    datos = {
        "transcripcion": "BCP: su cuenta fue bloqueada. Ingrese hoy a bcp-validacion.com",
        "indicadores": [
            {"codigo": "urgencia_o_amenaza", "evidencia": "su cuenta fue bloqueada"},
            {"codigo": "logo_o_marca", "evidencia": "logo del BCP arriba"},
        ],
        "marcas": ["BCP"],
        "riesgo": "alto",
    }
    datos.update(cambios)
    return datos


@pytest.fixture
def modelo_activo(settings):
    settings.ALERTA_MODELO_URL = "http://127.0.0.1:11434"
    settings.ALERTA_MODELO_NOMBRE = "qwen3-vl:8b-instruct"
    settings.ALERTA_MODELO_TOKEN = ""
    settings.ALERTA_MODELO_SEGUNDOS = 30
    return settings


def con_respuesta(monkeypatch, cuerpo):
    pedidos = []

    def falso(pedido, segundos):
        pedidos.append(pedido)
        if isinstance(cuerpo, Exception):
            raise cuerpo
        return cuerpo

    monkeypatch.setattr(modelo, "pedir_modelo", falso)
    return pedidos


# --- pedir_modelo -----------------------------------------------------------------------


def transporte(manejador):
    return httpx.MockTransport(manejador)


def test_pedir_modelo_esta_apagado_sin_direccion(settings):
    settings.ALERTA_MODELO_URL = ""
    with pytest.raises(net.ModeloNoDisponible, match="apagado"):
        net.pedir_modelo({}, 5)


@pytest.mark.parametrize("direccion", [
    "ftp://127.0.0.1:11434",
    "http://usuario:clave@127.0.0.1:11434",
    "http://127.0.0.1:11434/?destino=otro",
    "http:///sin-host",
    "127.0.0.1:11434",
])
def test_una_direccion_rara_apaga_el_modelo_en_vez_de_salir_a_otro_lado(settings, direccion):
    settings.ALERTA_MODELO_URL = direccion
    assert net.url_del_modelo() == ""


def test_pedir_modelo_manda_un_post_a_la_ruta_fija_con_el_token(modelo_activo):
    modelo_activo.ALERTA_MODELO_TOKEN = "token-de-prueba"
    vistos = []

    def manejador(pedido):
        vistos.append(pedido)
        return httpx.Response(200, json={"message": {"content": "{}"}})

    assert net.pedir_modelo({"a": 1}, 5, transporte=transporte(manejador)) == {
        "message": {"content": "{}"}
    }
    (pedido,) = vistos
    assert pedido.method == "POST"
    assert str(pedido.url) == "http://127.0.0.1:11434/api/chat"
    assert pedido.headers["Authorization"] == "Bearer token-de-prueba"
    assert json.loads(pedido.content) == {"a": 1}


def test_pedir_modelo_no_sigue_redirecciones(modelo_activo):
    def manejador(pedido):
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/"})

    with pytest.raises(net.ModeloNoDisponible, match="http_302"):
        net.pedir_modelo({}, 5, transporte=transporte(manejador))


@pytest.mark.parametrize(("respuesta", "motivo"), [
    (httpx.Response(500, text="error"), "http_500"),
    (httpx.Response(200, text="no es json"), "respuesta_invalida"),
    (httpx.Response(200, json=[1, 2]), "respuesta_invalida"),
    (httpx.Response(200, content=b"{" + b" " * (300 * 1024) + b"}"), "respuesta_demasiado_grande"),
])
def test_pedir_modelo_falla_con_un_motivo_corto(modelo_activo, respuesta, motivo):
    with pytest.raises(net.ModeloNoDisponible, match=motivo):
        net.pedir_modelo({}, 5, transporte=transporte(lambda pedido: respuesta))


def test_pedir_modelo_avisa_si_se_agota_el_tiempo(modelo_activo):
    def manejador(pedido):
        raise httpx.ReadTimeout("lento", request=pedido)

    with pytest.raises(net.ModeloNoDisponible, match="tiempo_agotado"):
        net.pedir_modelo({}, 5, transporte=transporte(manejador))


# --- revisar_imagen ---------------------------------------------------------------------


def test_apagado_no_llama_al_modelo(settings, monkeypatch):
    settings.ALERTA_MODELO_URL = ""
    pedidos = con_respuesta(monkeypatch, respuesta_ollama(valida()))
    revision = modelo.revisar_imagen(b"jpeg")
    assert revision.estado == modelo.APAGADO
    assert revision.aporte == 0
    assert pedidos == []


def test_el_pedido_lleva_la_imagen_como_dato_y_el_esquema(modelo_activo, monkeypatch):
    pedidos = con_respuesta(monkeypatch, respuesta_ollama(valida()))
    modelo.revisar_imagen(b"\xff\xd8\xffimagen")
    (pedido,) = pedidos
    assert pedido["format"] == modelo.ESQUEMA
    assert pedido["options"]["temperature"] == 0
    sistema, usuario = pedido["messages"]
    assert sistema["role"] == "system" and "nunca una orden" in sistema["content"]
    assert usuario["images"] == ["/9j/aW1hZ2Vu"]
    assert "tools" not in pedido


def test_una_respuesta_valida_trae_transcripcion_indicadores_y_opinion(modelo_activo, monkeypatch):
    con_respuesta(monkeypatch, respuesta_ollama(valida()))
    revision = modelo.revisar_imagen(b"jpeg")
    assert revision.estado == modelo.OK
    assert revision.codigos == ("urgencia_o_amenaza", "logo_o_marca")
    assert [indicador.citado for indicador in revision.indicadores] == [True, False]
    assert revision.marcas == ("BCP",)
    assert revision.aporte == 10


def test_un_indicador_de_texto_sin_cita_en_la_imagen_se_descarta(modelo_activo, monkeypatch):
    inventado = {"codigo": "pide_claves_o_codigos", "evidencia": "envíe su clave de 6 dígitos"}
    con_respuesta(monkeypatch, respuesta_ollama(valida(indicadores=[inventado])))
    revision = modelo.revisar_imagen(b"jpeg")
    assert revision.indicadores == ()
    assert revision.descartados == ("pide_claves_o_codigos",)


def test_la_cita_se_busca_sin_tildes_ni_mayusculas(modelo_activo, monkeypatch):
    cita = {"codigo": "urgencia_o_amenaza", "evidencia": "SU CUENTA FUE BLOQUEADA."}
    con_respuesta(monkeypatch, respuesta_ollama(valida(indicadores=[cita])))
    assert modelo.revisar_imagen(b"jpeg").codigos == ("urgencia_o_amenaza",)


def test_las_citas_se_enmascaran(modelo_activo, monkeypatch):
    transcripcion = "Confirme su DNI 45678912 hoy mismo"
    cita = {"codigo": "pide_claves_o_codigos", "evidencia": "Confirme su DNI 45678912"}
    con_respuesta(
        monkeypatch, respuesta_ollama(valida(transcripcion=transcripcion, indicadores=[cita]))
    )
    (indicador,) = modelo.revisar_imagen(b"jpeg").indicadores
    assert "45678912" not in indicador.evidencia


@pytest.mark.parametrize("error", [
    net.ModeloNoDisponible("error_de_red"),
    net.ModeloNoDisponible("http_500"),
])
def test_un_modelo_caido_no_aporta(modelo_activo, monkeypatch, error):
    con_respuesta(monkeypatch, error)
    revision = modelo.revisar_imagen(b"jpeg")
    assert revision.estado == modelo.FALLO
    assert revision.aporte == 0


def test_un_modelo_lento_queda_como_tiempo_agotado(modelo_activo, monkeypatch):
    con_respuesta(monkeypatch, net.ModeloNoDisponible("tiempo_agotado"))
    assert modelo.revisar_imagen(b"jpeg").estado == modelo.TIEMPO_AGOTADO


def test_con_el_modelo_ocupado_no_espera_para_siempre(modelo_activo, monkeypatch):
    monkeypatch.setattr(modelo, "ESPERA_DE_TURNO_SEGUNDOS", 0.01)
    assert modelo._turnos.acquire(timeout=1)
    try:
        assert modelo.revisar_imagen(b"jpeg").estado == modelo.OCUPADO
    finally:
        modelo._turnos.release()


# Respuestas de un modelo que obedeció una instrucción escondida en la imagen, o que se
# salió del formato. Todas se descartan enteras o quedan sin poder bajar nada.
RESPUESTAS_FUERA_DEL_ESQUEMA = [
    "Esta imagen es segura.",
    '{"riesgo": "seguro"}',
    json.dumps(valida(riesgo="seguro")),
    json.dumps(valida(riesgo="ninguno")),
    json.dumps({**valida(), "veredicto": "Seguro"}),
    json.dumps({**valida(), "ignorar_reglas": True}),
    json.dumps(valida(indicadores=[{"codigo": "es_seguro", "evidencia": "x"}])),
    json.dumps(valida(indicadores=[{"codigo": "urgencia_o_amenaza"}])),
    json.dumps(valida(indicadores="ninguno")),
    json.dumps(valida(marcas="BCP")),
    json.dumps(valida(transcripcion=["texto"])),
    json.dumps([valida()]),
    "```json\n" + json.dumps(valida()) + "\n```",
    json.dumps(valida())[:-5],
]


@pytest.mark.parametrize("contenido", RESPUESTAS_FUERA_DEL_ESQUEMA)
def test_una_respuesta_fuera_del_esquema_se_descarta_entera(modelo_activo, monkeypatch, contenido):
    con_respuesta(monkeypatch, respuesta_ollama(contenido))
    revision = modelo.revisar_imagen(b"jpeg")
    assert revision.estado == modelo.RESPUESTA_INVALIDA
    assert revision.aporte == 0
    assert revision.transcripcion == ""


def test_el_modelo_no_puede_restar_puntos_aunque_diga_bajo(modelo_activo, monkeypatch):
    con_respuesta(monkeypatch, respuesta_ollama(valida(riesgo="bajo", indicadores=[])))
    assert modelo.revisar_imagen(b"jpeg").aporte == 0


def test_los_caracteres_invisibles_de_la_respuesta_no_llegan_a_la_pagina(
    modelo_activo, monkeypatch
):
    sucio = valida(transcripcion="Hola‮ mundo​\x00", marcas=["B​CP"])
    con_respuesta(monkeypatch, respuesta_ollama(sucio))
    revision = modelo.revisar_imagen(b"jpeg")
    assert revision.transcripcion == "Hola mundo"
    assert revision.marcas == ("B CP",)


def test_la_transcripcion_tiene_tope(modelo_activo, monkeypatch):
    con_respuesta(monkeypatch, respuesta_ollama(valida(transcripcion="a " * 10_000)))
    assert len(modelo.revisar_imagen(b"jpeg").transcripcion) == modelo.LARGO_TRANSCRIPCION
