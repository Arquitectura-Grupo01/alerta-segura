import json

import pytest
from django.core.cache import cache, caches


@pytest.fixture(autouse=True)
def cache_limpia():
    """La caché de los tests vive en el proceso: sin esto, los contadores del rate limit
    de un test se arrastrarían al siguiente."""
    cache.clear()
    caches["tecnica"].clear()
    caches["resultados"].clear()
    yield
    cache.clear()
    caches["tecnica"].clear()
    caches["resultados"].clear()


@pytest.fixture(autouse=True)
def reglas_sin_memoria():
    """La versión de reglas activa queda en la memoria del proceso. Cada test la lee de su
    propia base: sin esto, una versión aplicada en un test seguiría activa en el siguiente."""
    from motor import versiones

    versiones.olvidar()
    yield
    versiones.olvidar()


@pytest.fixture(autouse=True)
def analisis_sin_red(monkeypatch):
    """Ningún test sale a internet. El enlace analizado lleva a una página vacía que
    responde 200, salvo que el test ponga sus propias respuestas: así el estado del
    análisis es completo y el nivel depende solo de las señales del test. La edad recibe
    «error_de_red» y el registro de IANA guardado se vacía."""
    from analisis import destino, edad
    from core.net import RESULTADO_ERROR_DE_RED, RESULTADO_OK, RespuestaSegura

    def pagina_vacia(url, **opciones):
        return RespuestaSegura(
            RESULTADO_OK, codigo_http=200, url_final=url, encabezados={"content-type": "text/html"}
        )

    def sin_red(url, **opciones):
        return RespuestaSegura(RESULTADO_ERROR_DE_RED)

    monkeypatch.setattr(destino, "pedir_url", pagina_vacia)
    monkeypatch.setattr(edad, "pedir_url", sin_red)
    monkeypatch.setattr(edad, "_registro", edad._RegistroIana())


@pytest.fixture
def ingresar_consola(client):
    """Inicia sesión en la consola con el segundo factor ya verificado.

    force_login solo autentica; la consola exige además un dispositivo TOTP verificado
    en la sesión, como queda tras pasar por el formulario de ingreso.
    """
    from django_otp import DEVICE_ID_SESSION_KEY
    from django_otp.plugins.otp_totp.models import TOTPDevice

    def ingresar(cuenta):
        dispositivo = TOTPDevice.objects.create(user=cuenta, name="Pruebas", confirmed=True)
        client.force_login(cuenta)
        sesion = client.session
        sesion[DEVICE_ID_SESSION_KEY] = dispositivo.persistent_id
        sesion.save()
        return client

    return ingresar


@pytest.fixture
def ia(settings, monkeypatch):
    """El modelo local activo con respuestas fijas: los tests nunca llaman al modelo real.
    Sus métodos encolan una respuesta o un error; `pedidos` guarda lo que la app le mandó."""
    from analisis import modelo
    from core.net import ModeloNoDisponible

    settings.ALERTA_MODELO_URL = "http://127.0.0.1:11434"
    cola: list = []
    pedidos: list = []

    def falso(pedido, segundos):
        pedidos.append(pedido)
        siguiente = cola.pop(0)
        if isinstance(siguiente, Exception):
            raise siguiente
        return siguiente

    monkeypatch.setattr(modelo, "pedir_modelo", falso)

    class Modelo:
        def __init__(self):
            self.pedidos = pedidos

        def imagen(self, transcripcion="", tipo="mensaje_o_chat", riesgo="bajo",
                   indicadores=(), marcas=()):
            self.crudo({
                "transcripcion": transcripcion,
                "tipo_de_imagen": tipo,
                "indicadores": [{"codigo": c, "evidencia": e} for c, e in indicadores],
                "marcas": list(marcas),
                "riesgo": riesgo,
            })

        def texto(self, riesgo="bajo", indicadores=()):
            self.crudo({
                "indicadores": [{"codigo": c, "evidencia": e} for c, e in indicadores],
                "riesgo": riesgo,
            })

        def crudo(self, datos):
            contenido = datos if isinstance(datos, str) else json.dumps(datos, ensure_ascii=False)
            cola.append({"message": {"content": contenido}})

        def error(self, motivo):
            cola.append(ModeloNoDisponible(motivo))

    return Modelo()
