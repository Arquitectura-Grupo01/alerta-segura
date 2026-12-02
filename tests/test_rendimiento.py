"""Rendimiento de la caché de resultados (tarea 56).

20 enlaces ficticios se analizan una vez, con fuentes simuladas que cuentan sus llamadas y
tardan lo que tardaría una fuente real. Después se consultan 200 veces desde la caché y se
lee el tiempo de servidor de la cabecera Server-Timing. Todo corre sin red.

La caché es la tabla de la base que usa Render (`CACHE_BACKEND=db`), no la de memoria de
los demás tests. Por eso las tablas se crean de verdad y el test no corre dentro de una
transacción: las fuentes consultan la caché desde sus propios hilos y conexiones.

`pytest -m rendimiento -s` imprime los percentiles para guardarlos como evidencia. El
primer análisis con fuentes reales lo mide `scripts/medir_rendimiento.py`.
"""

import re
import statistics
import time

import pytest
from django.core.cache import caches
from django.core.management import call_command
from django.urls import reverse

from config.settings.cache import construir_caches
from inteligencia import fuentes as modulo_fuentes
from inteligencia.fuentes import Fuente

pytestmark = [pytest.mark.rendimiento, pytest.mark.django_db(transaction=True)]

CANTIDAD_DE_URL = 20
CANTIDAD_DE_CONSULTAS = 200
# Demora de cada fuente simulada. Una fuente real tarda de 0,3 s a 2 s: con menos, la
# comparación entre el primer análisis y la caché no tendría sentido.
DEMORA_DE_FUENTE_SEGUNDOS = 0.3
P95_MAXIMO_DE_CACHE_MS = 1000
VECES_MENOR_DE_LA_MEDIANA = 5
# El rate limit cuenta también los aciertos de caché (lo prueba test_orquestador.py): con
# 30 análisis por IP cada 10 minutos, cada tanda de 20 consultas usa otra IP de documentación.
CONSULTAS_POR_IP = 20

URLS = [f"https://sitio-{n:02d}.example/pago?ref={n}" for n in range(CANTIDAD_DE_URL)]


class Lenta(Fuente):
    """Fuente simulada que cuenta sus llamadas y tarda como una real."""

    def __init__(self, nombre):
        super().__init__()
        self.nombre = nombre
        self.titulo = nombre
        self.llamadas = 0

    def _consultar(self, url):
        self.llamadas += 1
        time.sleep(DEMORA_DE_FUENTE_SEGUNDOS)
        return self.desconocido()


@pytest.fixture
def caches_de_render(settings):
    """Las tres cachés en tablas de la base, como en Render, vacías al empezar."""
    settings.CACHES = construir_caches("db", "")
    call_command("createcachetable", verbosity=0)
    for nombre in settings.CACHES:
        caches[nombre].clear()
    yield
    for nombre in settings.CACHES:
        caches[nombre].clear()


def _tiempo_de_servidor_ms(respuesta) -> float:
    coincidencia = re.fullmatch(r"app;dur=(\d+(?:\.\d+)?)", respuesta.headers["Server-Timing"])
    assert coincidencia is not None
    return float(coincidencia.group(1))


def _p95(valores: list[float]) -> float:
    return statistics.quantiles(valores, n=100, method="inclusive")[94]


def _analizar(client, enlace: str, ip: str):
    respuesta = client.post(reverse("analizar"), {"enlace": enlace}, REMOTE_ADDR=ip)
    assert respuesta.status_code == 302, respuesta.status_code
    return respuesta


def test_la_cache_responde_rapido_y_sin_llamar_a_las_fuentes(
    client, monkeypatch, caches_de_render
):
    simuladas = [Lenta("simulada_a"), Lenta("simulada_b")]
    monkeypatch.setattr(modulo_fuentes, "_FUENTES", simuladas)

    primeros = []
    for numero, enlace in enumerate(URLS):
        respuesta = _analizar(client, enlace, f"192.0.2.{numero + 1}")
        primeros.append(_tiempo_de_servidor_ms(respuesta))
    llamadas_del_primer_analisis = sum(fuente.llamadas for fuente in simuladas)
    # Cada enlace consulta cada fuente una vez: las simuladas sí se usaron.
    assert llamadas_del_primer_analisis == CANTIDAD_DE_URL * len(simuladas)

    cache_ms = []
    for consulta in range(CANTIDAD_DE_CONSULTAS):
        enlace = URLS[consulta % CANTIDAD_DE_URL]
        ip = f"198.51.100.{consulta // CONSULTAS_POR_IP + 1}"
        cache_ms.append(_tiempo_de_servidor_ms(_analizar(client, enlace, ip)))
    llamadas_en_la_cache = sum(f.llamadas for f in simuladas) - llamadas_del_primer_analisis

    print(
        f"\nCaché en {caches['resultados'].__class__.__name__}. Primer análisis de "
        f"{CANTIDAD_DE_URL} URL con fuentes simuladas de {DEMORA_DE_FUENTE_SEGUNDOS} s: "
        f"mediana {statistics.median(primeros):.1f} ms, p95 {_p95(primeros):.1f} ms. "
        f"{CANTIDAD_DE_CONSULTAS} consultas desde la caché: mediana "
        f"{statistics.median(cache_ms):.1f} ms, p95 {_p95(cache_ms):.1f} ms, máximo "
        f"{max(cache_ms):.1f} ms. Llamadas a las fuentes desde la caché: {llamadas_en_la_cache}."
    )
    assert len(cache_ms) == CANTIDAD_DE_CONSULTAS
    assert llamadas_en_la_cache == 0
    assert _p95(cache_ms) <= P95_MAXIMO_DE_CACHE_MS
    assert statistics.median(cache_ms) * VECES_MENOR_DE_LA_MEDIANA <= statistics.median(primeros)
