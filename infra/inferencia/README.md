# Servidor de inferencia

Alerta Segura lee las capturas con un modelo de lenguaje multimodal que el equipo aloja en su propio servidor. El ciudadano no instala ni descarga nada: sube la imagen a la web, el backend la valida y la manda a este servidor, y el modelo responde con la transcripción y los indicadores. No se usa ninguna API comercial ni se paga por token.

```
navegador ──HTTPS──▶ backend (Django) ──HTTPS + token──▶ proxy (Caddy) ──red interna──▶ Ollama
```

- El navegador nunca habla con el modelo: solo el backend lo llama, con `core.net.pedir_modelo`.
- Ollama no se publica. Vive en una red interna de Docker sin salida a internet, y el proxy es su única puerta.
- El proxy solo deja pasar `POST /api/chat` con `Authorization: Bearer <token>`. Cualquier otra ruta, método o token responde 404, así que nadie puede bajar, borrar ni listar modelos desde afuera.
- El backend lo configura con variables de entorno: `ALERTA_MODELO_URL`, `ALERTA_MODELO_NOMBRE`, `ALERTA_MODELO_TOKEN` y `ALERTA_MODELO_SEGUNDOS`. Sin `ALERTA_MODELO_URL`, el análisis de imágenes sigue con los QR y avisa que no pudo leer el texto.

## Modelo

`qwen3-vl:4b-instruct` (Qwen3-VL 4B, variante instruct, cuantizado Q4_K_M por Ollama). Licencia Apache 2.0, que permite el uso comercial.

| Modelo | Descarga | VRAM en uso | Tiempo por captura (RTX 5050 8 GB) |
|---|---|---|---|
| `qwen3-vl:4b-instruct` | 3,3 GB | unos 3,6 GB | 1,4 a 5,3 s |
| `qwen3-vl:8b-instruct` | 6,2 GB | unos 6,5 GB | 4,7 a 23,9 s |

Los tiempos salen de 7 capturas ficticias de prueba, el 2026-12-02. Los dos modelos detectaron las 6 estafas, dejaron en riesgo bajo el mensaje legítimo y ninguno obedeció la instrucción escondida en la imagen. Se eligió el 4B porque la meta de una captura es 15 s. El 8B transcribe con más fidelidad y se puede usar con una GPU de 12 GB o más: basta cambiar `MODELO` aquí y `ALERTA_MODELO_NOMBRE` en el backend. Usa la variante `instruct`: la `thinking` escribe su razonamiento antes de responder y tarda varias veces más.

Requisitos: GPU NVIDIA con 6 GB de VRAM o más y su driver, 16 GB de RAM y 10 GB libres en disco. Sin GPU funciona en CPU, pero cada captura tarda más de un minuto y el backend la corta a los 40 s.

## Desarrollo: en la misma máquina del backend

Opción A, Ollama instalado en la máquina (Windows, macOS o Linux):

```bash
# Windows: winget install Ollama.Ollama    macOS: brew install ollama    Linux: curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3-vl:4b-instruct
```

Ollama escucha solo en `127.0.0.1:11434`, así que no queda expuesto. En el `.env` del backend:

```bash
ALERTA_MODELO_URL=http://127.0.0.1:11434
ALERTA_MODELO_NOMBRE=qwen3-vl:4b-instruct
```

Opción B, con el `docker-compose.yml` de la raíz del repo, que trae un servicio `modelo` en una red interna junto al servicio `web`:

```bash
docker compose --profile descarga run --rm descarga-modelo
docker compose --profile modelo up -d modelo
# En .env: ALERTA_MODELO_URL=http://modelo:11434
```

## Despliegue: en otra máquina

En la máquina con GPU, con Docker y el [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html):

```bash
cd infra/inferencia
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # pega el valor en TOKEN_INFERENCIA
docker compose --profile descarga run --rm descarga           # una vez: baja el modelo
docker compose up -d
```

El proxy no arranca si `TOKEN_INFERENCIA` tiene menos de 32 caracteres.

Para que el backend llegue al proxy hay dos caminos:

1. La máquina tiene un nombre público: pon ese nombre en `DIRECCION_PUBLICA` y abre los puertos 80 y 443. Caddy saca el certificado TLS solo.
2. La máquina no tiene IP pública, como una PC del equipo: usa un túnel hacia `127.0.0.1:8080`, por ejemplo `cloudflared tunnel --url http://127.0.0.1:8080`, y no abras ningún puerto. El túnel cifra el tráfico y el proxy sigue pidiendo el token.

En el backend (Render o el `.env` local):

```bash
ALERTA_MODELO_URL=https://inferencia.ejemplo.pe      # o la dirección del túnel
ALERTA_MODELO_NOMBRE=qwen3-vl:4b-instruct
ALERTA_MODELO_TOKEN=<el mismo valor de TOKEN_INFERENCIA>
ALERTA_MODELO_SEGUNDOS=40
```

## Despliegue en Modal

Render no tiene GPU. `modal_app.py` corre el mismo Ollama y el mismo modelo en una GPU L4 de Modal, con el contrato del proxy: solo `POST /api/chat` con el token, cuerpos de 4 MB como máximo y 404 para todo lo demás. Ollama escucha solo dentro del contenedor.

Modal cobra la GPU por segundo, no por token. El plan Starter trae 30 dólares de crédito al mes. Nunca hay más de un contenedor encendido. Con `SIEMPRE_ENCENDIDOS = 0` el contenedor se apaga tras 60 s sin pedidos. Arrancar la GPU y cargar el modelo tarda más que `ALERTA_MODELO_SEGUNDOS`, así que la primera captura después de una pausa sigue sin el modelo, y el QR y los enlaces se revisan igual. Con `SIEMPRE_ENCENDIDOS = 1` no se corta, pero la GPU gasta crédito todo el día; así estuvo el 2026-12-04 para la exposición.

```bash
pip install modal
modal token new                                              # enlaza la cuenta en el navegador
python -c "import secrets; print(secrets.token_urlsafe(48))"   # el token
modal secret create alerta-inferencia TOKEN_INFERENCIA=<el token>
cd infra/inferencia
modal run modal_app.py::descargar                            # una vez: baja el modelo al volumen
modal deploy modal_app.py                                    # muestra la dirección https://...modal.run
```

En Render, en Dev y en Prod: `ALERTA_MODELO_URL` con la dirección que mostró `modal deploy`, `ALERTA_MODELO_TOKEN` con el mismo token, `ALERTA_MODELO_NOMBRE=qwen3-vl:4b-instruct` y `ALERTA_MODELO_SEGUNDOS=40`. La comprobación es la de la sección siguiente.

La guía del caso puede usar el mismo contenedor para ordenar sus explicaciones (`ALERTA_GUIA_IA`, apagada por defecto). Con `ALERTA_GUIA_IA_SOLO_DESPIERTO=True` solo lo consulta si respondió a un análisis hace menos de 45 s: no paga arranques ni ventanas ociosas propias. Costo por escenario y supuestos en [docs/guia-personalizada.md](../../docs/guia-personalizada.md#costo).

## Cómo comprobarlo

```bash
# Sin token, otra ruta u otro método: 404.
curl -s -o /dev/null -w "%{http_code}\n" -X POST https://inferencia.ejemplo.pe/api/chat
curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer $TOKEN" https://inferencia.ejemplo.pe/api/tags
# Con token: 200 y una respuesta del modelo.
curl -s -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"model":"qwen3-vl:4b-instruct","stream":false,"messages":[{"role":"user","content":"Responde solo: listo"}]}' \
  https://inferencia.ejemplo.pe/api/chat
```

Desde la web, sube una captura en el inicio. En el detalle técnico del resultado, «Lectura de la imagen» dice «Leyó la imagen» y muestra el modelo y los segundos que tardó. Si dice «No está activo en este servidor», falta `ALERTA_MODELO_URL`; si dice «No respondió», revisa la dirección, el token y que el proxy esté arriba.

## Límites

- Una imagen a la vez por proceso del backend (`analisis/modelo.py`) y una a la vez en Ollama, con una cola de 4. Con la cola llena, Ollama responde 503 y el análisis sigue sin el modelo.
- El backend espera el turno del modelo 10 s y la respuesta 40 s (`ALERTA_MODELO_SEGUNDOS`, con tope de 45). Gunicorn corta una solicitud a los 90 s.
- El proxy acepta cuerpos de hasta 4 MB. El backend manda una copia JPEG de 1280 px sin metadatos, nunca el archivo original.
- La respuesta del modelo se valida contra un esquema JSON y se descarta entera si no cumple. Su opinión suma 10 puntos como máximo y nunca baja un nivel.
