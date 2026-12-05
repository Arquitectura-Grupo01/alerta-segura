"""Servidor de inferencia en Modal: el mismo Ollama y el mismo contrato que el proxy Caddy.

El backend manda `POST <ALERTA_MODELO_URL>/api/chat` con `Authorization: Bearer <token>`.
Igual que el Caddyfile de esta carpeta, aquí solo pasa ese pedido, con el token exacto y un
cuerpo de 4 MB como máximo. Cualquier otro método, ruta o token recibe 404. Ollama escucha
en 127.0.0.1 dentro del contenedor y nunca queda expuesto.

La dirección pública es una puerta en CPU (`web`) que revisa el pedido. Solo uno válido
despierta la GPU (`Inferencia`), así que un bot que recorre direcciones no gasta crédito.

La GPU se cobra por segundo. `SIEMPRE_ENCENDIDOS` deja un contenedor listo aunque no haya
pedidos: arrancar la GPU y cargar el modelo tarda más que los 40 s que espera el backend, así
que con 0 la primera captura después de una pausa siempre se corta. Con 0, el contenedor se
apaga tras `APAGAR_TRAS_SEGUNDOS` sin pedidos. `max_containers=1` pone un tope al gasto: nunca
hay dos GPU encendidas a la vez.

Uso, desde esta carpeta y con la cuenta de Modal ya enlazada (`modal token new`):

    modal secret create alerta-inferencia TOKEN_INFERENCIA=<48 caracteres o más>
    modal run modal_app.py::descargar     # una vez: baja el modelo al volumen (3,3 GB)
    modal deploy modal_app.py             # publica la dirección https://...modal.run

Detalle y vínculo con Render en README.md, sección «Despliegue en Modal».
"""

import hmac
import os

# Solo lanza el binario de Ollama con argumentos fijos, sin shell ni datos externos.
import subprocess  # nosec B404
import time
from contextlib import contextmanager

import modal

MODELO = "qwen3-vl:4b-instruct"
# La misma versión que docker-compose.yml, para que el modelo responda igual en los dos.
IMAGEN_OLLAMA = "ollama/ollama:0.40.19"
GPU = "L4"
APAGAR_TRAS_SEGUNDOS = 60
# Contenedores que quedan encendidos sin pedidos, en la GPU y en la puerta. Con 0, la GPU se
# apaga tras APAGAR_TRAS_SEGUNDOS y la primera captura después de una pausa se corta mientras
# arranca. Estuvo en 1 el 2026-12-04 para la exposición (docs/decisiones.md): así no se corta,
# pero la GPU gasta crédito todo el día.
SIEMPRE_ENCENDIDOS = 0
RUTA_MODELOS = "/modelos"
OLLAMA_LOCAL = "http://127.0.0.1:11434"
MAXIMO_CUERPO = 4 * 1024 * 1024
TOKEN_MINIMO = 32
# Lo que espera Caddy la respuesta de Ollama (response_header_timeout 60s).
ESPERA_RESPUESTA_SEGUNDOS = 60

ENTORNO_OLLAMA = {
    "OLLAMA_HOST": "127.0.0.1:11434",
    "OLLAMA_MODELS": RUTA_MODELOS,
    "OLLAMA_NUM_PARALLEL": "1",
    "OLLAMA_MAX_QUEUE": "4",
    "OLLAMA_KEEP_ALIVE": "-1",
}

app = modal.App("alerta-inferencia")
volumen = modal.Volume.from_name("alerta-inferencia-modelos", create_if_missing=True)
DEPENDENCIAS_WEB = ("fastapi[standard]>=0.115,<1", "httpx~=0.29")
imagen = (
    modal.Image.from_registry(IMAGEN_OLLAMA, add_python="3.12")
    .entrypoint([])
    .pip_install(*DEPENDENCIAS_WEB)
)
imagen_puerta = modal.Image.debian_slim(python_version="3.12").pip_install(*DEPENDENCIAS_WEB)


@contextmanager
def ollama_en_marcha():
    """Lanza `ollama serve` en 127.0.0.1 y espera a que responda."""
    import httpx

    proceso = subprocess.Popen(  # nosec B603 B607
        ["ollama", "serve"], env={**os.environ, **ENTORNO_OLLAMA}
    )
    try:
        for _ in range(120):
            try:
                httpx.get(f"{OLLAMA_LOCAL}/api/version", timeout=1).raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            raise RuntimeError("Ollama no arrancó en 60 s")
        yield proceso
    finally:
        proceso.terminate()


@app.function(image=imagen, volumes={RUTA_MODELOS: volumen}, timeout=1800)
def descargar():
    """Baja el modelo al volumen. Se corre una vez; los contenedores lo leen de ahí."""
    with ollama_en_marcha():
        subprocess.run(  # nosec B603 B607
            ["ollama", "pull", MODELO], check=True, env={**os.environ, **ENTORNO_OLLAMA}
        )
    volumen.commit()


async def reenviar_a_ollama(cuerpo: bytes, destino: str = OLLAMA_LOCAL):
    """Manda el pedido a Ollama y devuelve código, contenido y tipo de la respuesta."""
    import httpx

    plazo = httpx.Timeout(ESPERA_RESPUESTA_SEGUNDOS, connect=5)
    async with httpx.AsyncClient(timeout=plazo) as cliente:
        respuesta = await cliente.post(
            f"{destino}/api/chat", content=cuerpo, headers={"Content-Type": "application/json"}
        )
    tipo = respuesta.headers.get("content-type", "application/json")
    return respuesta.status_code, respuesta.content, tipo


def crear_api(token: str, reenviar):
    """La API pública: solo POST /api/chat con el token exacto. `reenviar(cuerpo)` lleva el
    pedido al modelo. Separada de Modal para poder probarla contra un Ollama local."""
    from fastapi import FastAPI, Request, Response

    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    esperado = f"Bearer {token}".encode()
    valido = len(token) >= TOKEN_MINIMO
    no_encontrado = Response(status_code=404)

    @api.api_route("/{ruta:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"])
    async def entrada(ruta: str, request: Request):
        recibido = request.headers.get("authorization", "").encode()
        if (
            not valido
            or request.method != "POST"
            or ruta != "api/chat"
            or not hmac.compare_digest(recibido, esperado)
        ):
            return no_encontrado
        if int(request.headers.get("content-length") or 0) > MAXIMO_CUERPO:
            return Response(status_code=413)
        cuerpo = await request.body()
        if len(cuerpo) > MAXIMO_CUERPO:
            return Response(status_code=413)
        codigo, contenido, tipo = await reenviar(cuerpo)
        return Response(content=contenido, status_code=codigo, media_type=tipo)

    return api


@app.cls(
    image=imagen,
    gpu=GPU,
    volumes={RUTA_MODELOS: volumen},
    scaledown_window=APAGAR_TRAS_SEGUNDOS,
    min_containers=SIEMPRE_ENCENDIDOS,
    max_containers=1,
    timeout=180,
)
@modal.concurrent(max_inputs=5)
class Inferencia:
    @modal.enter()
    def arrancar(self):
        import httpx

        self._ollama = ollama_en_marcha()
        self._ollama.__enter__()
        # Carga el modelo en la GPU antes del primer pedido real.
        httpx.post(
            f"{OLLAMA_LOCAL}/api/generate",
            json={"model": MODELO, "keep_alive": -1},
            timeout=120,
        ).raise_for_status()

    @modal.exit()
    def detener(self):
        self._ollama.__exit__(None, None, None)

    @modal.method()
    async def chat(self, cuerpo: bytes):
        return await reenviar_a_ollama(cuerpo)


@app.function(
    image=imagen_puerta,
    secrets=[modal.Secret.from_name("alerta-inferencia")],
    min_containers=SIEMPRE_ENCENDIDOS,
    max_containers=1,
    timeout=180,
)
@modal.concurrent(max_inputs=20)
@modal.asgi_app()
def web():
    """La puerta pública, en CPU. Solo un pedido válido llega a la GPU."""

    async def a_la_gpu(cuerpo: bytes):
        return await Inferencia().chat.remote.aio(cuerpo)

    return crear_api(os.environ.get("TOKEN_INFERENCIA", ""), a_la_gpu)
