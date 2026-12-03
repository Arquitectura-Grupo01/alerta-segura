# Alerta Segura

Alerta Segura es una plataforma web para que cualquier persona en el Perú verifique, antes de actuar, si un enlace, una captura de pantalla, un código QR o el texto de un mensaje que recibió puede ser una estafa. Devuelve un nivel de riesgo, los motivos en lenguaje cotidiano y una acción recomendada. El ciudadano no crea cuenta ni inicia sesión; solo el equipo interno entra a una consola con doble factor. Es el trabajo final del curso Arquitectura de Aplicaciones de la UPC.

Las reglas de contribución, para personas y agentes de IA, están en [AGENTS.md](AGENTS.md). Lo que la plataforma debe hacer, sus riesgos y pruebas de seguridad, el plan de tareas numeradas y las decisiones del equipo están en [docs/](docs/).

## Estado actual

Funcionan las tres fases del plan: enlaces, interfaz y consola (v1), capturas y QR (v2), y texto, reglas versionadas y campañas (v3). También el registro estadístico, el panel y la instalación como app (PWA). Quedan fuera la consulta de números telefónicos, que el equipo todavía no decide, y lo que solo se puede comprobar con la plataforma desplegada (ver [Pendiente](#pendiente)).

Lo que recibe el ciudadano:

- Enlaces (`/analizar/`). La dirección se normaliza, se sigue desde el servidor con `core.net.pedir_url` hasta 3 redirecciones, se revisa con heurísticas propias, con la edad de la web por RDAP, con el catálogo de marcas y con seis fuentes externas. `motor` calcula el nivel y lo explica con 3 a 5 motivos. Sin fuentes externas la cobertura no llega a 70 % y el resultado nunca es Seguro.
- Capturas de pantalla y fotos de un QR (`/analizar/imagen/`). La imagen se valida por su firma (JPG, PNG o WEBP, 5 MB y 40 millones de píxeles como máximo), se lee en memoria y nunca se guarda. Un QR se decodifica con zxing-cpp; uno de pago muestra el comercio y la ciudad para compararlos con la app. La captura va, reducida a 1280 px y sin metadatos, al servidor de inferencia del equipo, donde un modelo multimodal (Qwen3-VL 4B) devuelve la transcripción y los indicadores que ve. Los enlaces de la imagen o del QR pasan por el análisis de enlaces.
- Texto de un mensaje (`/analizar/texto/`), hasta 5000 caracteres. `analisis/texto.py` busca pedidos de claves o de pago, urgencia, premios, suplantación, órdenes escondidas para engañar a programas como este y las modalidades peruanas frecuentes, y extrae los enlaces.
- El nivel de una captura, un QR o un texto es el más alto entre lo que dice el contenido y lo que salió de sus enlaces. Un enlace limpio, o la web oficial de la marca, nunca vuelve seguro un mensaje con señales de engaño: las estafas lo ponen para ganarse la confianza, y el resultado lo dice.
- El estado del análisis va aparte del nivel (`motor/estado.py`): completo, parcial, información insuficiente, sin relación con estafas, dominio inexistente, página no disponible y sin acceso. Que algo no se pueda analizar no es evidencia de riesgo: sin evidencia, esos casos no reciben nivel y la página lo explica con un encabezado neutro («Dominio no encontrado», «Página no disponible», «Nada que analizar»). Con evidencia, como un dominio inexistente que imita a un banco, el nivel se conserva.
- `core/net.py` separa un dominio inexistente (NXDOMAIN) de una falla pasajera del DNS y reconoce el error de certificado; `analisis/destino.py` distingue 404, 410, 403, errores del servidor, tiempo agotado y redirecciones.
- Contenido de terceros (`analisis/plataformas.py`): un grupo de Telegram, un formulario de Google, un archivo de Drive, un repositorio de GitHub o un subdominio gratuito no heredan la edad ni la reputación de la plataforma. Sin evidencia, el resultado dice que no se pudo verificar el contenido. Nunca se entra a un grupo ni se descarga un archivo.
- La página final de un enlace se lee sin ejecutarla (`analisis/pagina.py`): un formulario que pide la clave o la tarjeta con el nombre de una marca, fuera de su web oficial, es Peligroso.
- Imitación de marcas: marca como subdominio, junto a otra palabra en el nombre (`bcp-validacion.com`), con letras de otro alfabeto que se ven iguales, antes de una «@», a una o dos letras del nombre oficial o en la ruta de un recurso de terceros. Imitar a una marca o esconder el destino nunca da Seguro, aunque la web tenga años y nadie la reporte.
- El modelo local dice qué muestra una imagen. Una foto o un meme sin hallazgos, sin QR y sin enlaces no se analiza; un mensaje cotidiano tampoco recibe nivel, y la página aclara que eso no garantiza que sea confiable.
- Resultado en `/resultado/<uuid>/`, con identificador aleatorio y `Cache-Control: no-store`: nivel, motivos, qué hacer, detalle técnico colapsado, botón «Avisar a un familiar» desde Ten cuidado y reporte de desacuerdo. Lo que se vio en la imagen (citas, extracto y contenido del QR) se muestra enmascarado y vive 24 h en la caché técnica.
- Guía «Ya hice clic, di mis datos o pagué» (`/guia/`), estafas frecuentes en el Perú (`/estafas-frecuentes/`), páginas legales, `security.txt` y el formulario «Mi web aparece por error».
- Guía del caso (`/guia/caso/`): desde un resultado de Ten cuidado o más, pasos en orden para la entidad detectada, lo que pasó y el equipo afectado, con canales aprobados del catálogo y un texto para el soporte. Preguntas cerradas, sin guardar respuestas. Ver [docs/guia-personalizada.md](docs/guia-personalizada.md).
- Instalable como app (`manifest.webmanifest`, `sw.js` y `static/js/pwa.js`). En Android aparece en el menú de compartir: un enlace compartido llega al inicio ya pegado.
- Ajustes de lectura (tamaño del texto y alto contraste) guardados en `localStorage`, controles de 48 px, contraste medido por tests y revisión con axe-core en el CI.

El modelo multimodal:

- Solo el backend lo llama, con `core.net.pedir_modelo`, la única excepción a la política de salida. El navegador nunca recibe su dirección ni su token.
- El contenido de la imagen se trata como dato, nunca como orden. La respuesta se valida contra un esquema JSON estricto y se descarta entera si no cumple. Un indicador de texto solo cuenta si cita lo que transcribió; los visuales se muestran como sospecha.
- Su opinión suma 10 puntos como máximo, nunca resta y no cuenta para la cobertura. Si está apagado, ocupado o tarda más de su plazo, el análisis sigue con el QR y los enlaces, y el resultado lo dice.
- Una imagen a la vez por proceso, con 10 s de espera por el turno y 40 s para la respuesta (`ALERTA_MODELO_SEGUNDOS`, con tope de 45). Gunicorn corta a los 90 s.

La consola interna (en la ruta de `DJANGO_ADMIN_PATH`), con TOTP obligatorio, bloqueo tras 5 intentos, sesión de 30 minutos y roles Analista y Administrador:

- Consola propia con Tailwind CSS ([docs/consola.md](docs/consola.md)): resumen con comparación contra el período anterior, explorador de análisis con filtros combinables, orden, columnas y detalle, y secciones de direcciones, QR, capturas, textos, guía personalizada, amenazas y operación. Cada gráfico tiene su tabla y lleva a las filas que cuenta. Exporta CSV, Excel e informe imprimible. Qué significa cada cifra está en [docs/consola-metricas.md](docs/consola-metricas.md).
- Cola de revisión de reportes, invalidación de resultados por dominio y consulta de la auditoría, que es de solo agregar.
- Catálogo de marcas y dominios oficiales, con aprobación por TOTP e historial.
- Reglas del motor con versiones: una versión candidata se edita, se simula contra los análisis guardados y se activa con TOTP. Cada veredicto guarda su versión.
- Campañas: desde Ten cuidado, los análisis parecidos (misma web, mismo patrón de dirección, misma marca imitada o texto casi igual por simhash) se agrupan solos. Un analista fusiona o separa campañas con una justificación que queda en la auditoría.
- Base de reputación propia y cuentas internas.

Datos y seguridad:

- Cada análisis guarda fecha, tipo de entrada, nivel, puntaje, señales, versión de reglas, dominio y departamento aproximado. La dirección de cada enlace se guarda completa, la recibida y la final, con cualquier nivel, y solo la ve un administrador; las tablas y exportaciones normales usan su forma mínima, que se guarda con Peligroso o Peligro alto. Nada de IP, imágenes ni texto en claro: el texto se enmascara antes de guardarse o loguearse. `purgar_datos` aplica los plazos de retención.
- El departamento sale de la IP con la base local de DB-IP, en memoria, sin guardar la IP.
- Capa de entrada con rate limit por IP (30 análisis cada 10 minutos, con HMAC de la IP), tope de 5 MB por solicitud, CSRF, CSP sin código en línea, cabeceras de seguridad y `Server-Timing` con la duración de cada solicitud.
- `core/net.py` valida cada destino y cada redirección contra redes privadas, metadatos de nube, IPv4 dentro de IPv6 y NAT64, y se conecta a la IP ya validada para evitar DNS rebinding.
- `docs/pruebas-seguridad.md` cruza cada caso de `docs/seguridad.md` con su test (OWASP WSTG y ASVS).

Hay 3423 tests en `tests/`. Pasan contra PostgreSQL con cobertura del 97 % en `core`, `motor` e `inteligencia`. `tests/test_engano.py` reúne las entradas hechas para engañar al motor: estafas con enlace limpio, evasión de las reglas de texto, homógrafos y prompt injection.

### Pendiente

- Medir en Dev el rendimiento de la tarea 56 y correr el escaneo de ZAP de la tarea 59. Las dos necesitan la plataforma desplegada.
- Montar el servidor de inferencia en una máquina con GPU y cargar sus variables en Render (ver [Servidor de inferencia](#servidor-de-inferencia)). Sin `ALERTA_MODELO_URL`, las capturas se analizan solo por su QR y sus enlaces.
- Probar la instalación en un Android real y el menú de compartir.
- La prueba con 20 personas de la tarea 58.

### Limitaciones conocidas

- Una marca con nombre de 1 o 2 letras (`bn.com.pe`) no se busca dentro de otros nombres, porque casi cualquier dominio corto coincidiría: `bn-bono-familiar.com` no se reconoce como imitación por su nombre, solo por lo que pide el mensaje.
- La imitación se reconoce contra el catálogo de marcas. Una marca que no está en el catálogo no se puede imitar a los ojos del motor.
- El modelo local no lee páginas web: la página final se revisa con reglas (campos de clave o tarjeta y nombres del catálogo), sin ver logos ni colores.
- Una imagen borrosa con partes nítidas puede salir «Nada que analizar» en lugar de «No pudimos leer la imagen». El resultado no alarma, pero no pide una captura más nítida.
- La evaluación de precisión (86 entradas sintéticas, ver el PR) compara versiones del código; no es una tasa de acierto general.

## Arquitectura

Monolito modular en Django 5.2: una sola aplicación, una sola imagen Docker y seis apps con responsabilidades separadas. Un análisis entra por `core`; `analisis` consulta primero la caché y luego los analizadores y las fuentes externas; `motor` decide el nivel. Ninguna fuente externa decide el veredicto por sí sola.

| App | Responsabilidad | Estado |
|---|---|---|
| `core` | Capa de entrada (validación, rate limit, CSRF, CSP), caché de resultados, auditoría, salud y validación de destinos de red | Completa. `net.py` también tiene `pedir_modelo`, la única salida hacia el servidor de inferencia |
| `analisis` | Orquesta cada análisis y contiene los analizadores de URL, imagen y texto | Enlaces, capturas (`imagen.py` y `modelo.py`), QR (`qr.py`), texto (`texto.py`) y la unión de todo en `contenido.py` |
| `inteligencia` | Un adaptador por proveedor de Threat Intelligence, con timeout por fuente y circuit breaker | Interfaz común y seis fuentes externas |
| `motor` | Motor de riesgo, motor de explicación y base de reputación propia | Riesgo con reglas versionadas (`versiones.py`), explicación de enlaces y de contenido, reputación propia |
| `catalogo` | Marcas peruanas, dominios oficiales y variantes de suplantación, con versiones | Marcas y dominios oficiales, con aprobación por TOTP y auditoría |
| `curacion` | Cola de reportes, campañas e invalidación de resultados | Cola, invalidación, campañas y purga por retención |
| `consola` | Pantallas propias de la consola interna | Resumen, explorador, secciones, exportaciones y diccionario de métricas |

`inteligencia` no tiene modelos y no está en `INSTALLED_APPS`.

En la nube la aplicación corre en Render, con dos servicios (Dev y Prod) que usan la misma imagen, y PostgreSQL en Neon. El plan gratuito de Render no tiene workers, por eso allí Celery corre en modo eager (`CELERY_EAGER`). En local, `docker-compose.yml` levanta PostgreSQL, Redis, la aplicación y un worker de Celery.

El modelo multimodal corre aparte, en un servidor de inferencia del equipo (`infra/inferencia/`): Ollama en una red interna de Docker y un proxy Caddy que solo deja pasar `POST /api/chat` con token. El ciudadano no instala ni descarga nada, y no se usa ninguna API comercial de IA.

```text
navegador ──HTTPS──▶ backend (Django) ──HTTPS + token──▶ proxy (Caddy) ──red interna──▶ Ollama
```

## Fuentes externas

Cada fuente se activa al definir su variable de entorno, en `.env` en local y en el panel de Render en Dev y Prod. Sin la variable, la fuente se omite y el análisis sigue con las demás. Las claves nunca van al repo.

Una lista de bloqueo solo aporta detecciones: si la dirección no figura, queda como «desconocido» y nunca como limpia. Solo VirusTotal y urlscan.io pueden decir «sin detecciones», y solo con un análisis vigente: de las últimas 24 h si la web tiene menos de 30 días o no se conoce su edad, de 7 días si tiene menos de un año y de 30 días si tiene más. Si nadie analizó la dirección exacta, vale el análisis de la web completa en VirusTotal cuando ningún antivirus la marca, tiene más de un año y figura en un ranking de webs visitadas. Una sospecha cuenta desde dos fuentes; una confirmación cuenta sola. Ninguna fuente recibe una dirección para escanearla: se consultan análisis que ya existen. Las respuestas crudas viven en la caché técnica, 24 h como máximo, y nunca pasan a la reputación ni a las estadísticas.

| Fuente | Variable | Qué recibe | Qué aporta | Licencia y uso comercial | Cuota que aplica el código |
|---|---|---|---|---|---|
| Google Safe Browsing v5 | `SAFE_BROWSING_API_KEY` | 4 bytes del SHA-256 de cada forma de la dirección, nunca la URL | Página falsa o programa dañino (100) | Gratis solo para uso no comercial; para uso comercial, Web Risk API | 10 000 al día |
| URLhaus (abuse.ch) | `ABUSE_CH_AUTH_KEY` | La dirección, sin parámetros de rastreo | Distribución de programas dañinos (100) | Gratis con uso justo; un uso comercial puede requerir el plan pagado; no se redistribuye | Sin tope fijo |
| PhishTank | `PHISHTANK_APP_KEY` | La dirección, sin parámetros de rastreo | Página falsa verificada y activa (100) | Requiere registro; términos de Cisco | Sin tope publicado; un 509 cuenta como cuota agotada |
| VirusTotal | `VIRUSTOTAL_API_KEY` | El identificador de la dirección y, si hace falta, el nombre de la web | 3 motores o más que coinciden en el tipo de amenaza (100); 3 o más sin tipo, o 1 o 2 (50, una sospecha); 0 con análisis vigente de la dirección o de la web completa (sin detecciones) | API pública: prohíbe el uso comercial y solo sirve para enriquecer | 500 al día y 4 por minuto; la reputación de una web se guarda un día para no repetir la consulta |
| urlscan.io | `URLSCAN_API_KEY` | La dirección, como búsqueda de escaneos existentes, y el identificador del escaneo más reciente para leer su veredicto | Escaneo malicioso (100) o limpio y vigente (sin detecciones) | Plan gratuito limitado | 500 al día y 30 por minuto, los cupos sin cuenta |
| AbuseIPDB | `ABUSEIPDB_API_KEY` | Solo la IP del destino | IP reportada con confianza de 90 o más (50, una sospecha) | Plan gratuito limitado | 1000 al día |

Probado con claves reales el 2026-11-13, salvo PhishTank, que no tiene clave. De ahí salieron dos correcciones. Safe Browsing v5 solo responde en protobuf y contesta 400 a `alt=json`, así que el adaptador lee el mensaje sin sumar una dependencia. La búsqueda de urlscan.io no trae el veredicto: se pide el resultado del escaneo más reciente, dos consultas como máximo por análisis. Hay que revisar estos términos cada cierto tiempo: cambian sin aviso.

El detalle técnico del resultado muestra lo que contó cada fuente, en tres grupos: con evidencia, sin reportes y las que no respondieron. Según la fuente son los antivirus que la marcan, el tipo de amenaza, la marca imitada, las fechas, los reportes de abuso del servidor y dónde está alojado. Un dato que la fuente no trae no deja una línea vacía. Ese detalle es de terceros: se guarda solo en la caché técnica durante 24 h y nunca en `Analisis` ni en la caché de resultados. Pasado ese plazo, el resultado muestra solo el estado de cada fuente.

## Licencias de terceros

- **Ubicación aproximada por IP:** `core/datos/ip_departamento_pe.csv.gz` se genera con `scripts/generar_ip_departamento.py` a partir de la base gratuita [IP to City Lite](https://db-ip.com/db/download/ip-to-city-lite) de [DB-IP.com](https://db-ip.com), licencia CC BY 4.0. Solo conserva los rangos de Perú y el departamento. La búsqueda es local: la IP no sale del servidor ni se guarda. El departamento es aproximado (una conexión móvil suele aparecer como Lima). Lima se parte en «Lima Metropolitana» (Lima Province y la ciudad) y «Lima provincias» (Lima region); Callao va aparte.
- **Modelo multimodal:** Qwen3-VL 4B Instruct, licencia Apache 2.0, que permite el uso comercial. Corre en [Ollama](https://github.com/ollama/ollama) (licencia MIT) y el proxy es [Caddy](https://github.com/caddyserver/caddy) (Apache 2.0). Ninguno se distribuye con el repo: los descarga el servidor de inferencia.
- **Imágenes y QR:** [Pillow](https://github.com/python-pillow/Pillow) (licencia MIT-CMU) valida y reduce las imágenes, y [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp) (Apache 2.0) lee los QR. Las dos se instalan desde `requirements.txt`, sin paquetes del sistema.

## Requisitos previos

- Python 3.12, la versión de la imagen (`python:3.12-slim`), del CI y del `target-version` de ruff en `pyproject.toml`.
- Docker con Docker Compose. Los servicios usan `postgres:16-alpine` y `redis:7-alpine`.
- Git.

Los comandos de este README están escritos para bash. En Windows funcionan en Git Bash o WSL.

## Puesta en marcha

1. Crea el archivo de variables a partir de la plantilla. `docker-compose.yml` lo exige y `.gitignore` lo deja fuera del repo.

   ```bash
   cp .env.example .env
   ```

2. Levanta los servicios. Con ellos arriba, aplica las migraciones desde otra terminal.

   ```bash
   docker compose up --build
   docker compose exec web python manage.py migrate
   ```

3. Comprueba que la aplicación responde y alcanza la base de datos.

   ```bash
   curl http://localhost:8000/health/
   curl http://localhost:8000/ready/
   ```

4. Crea los roles, carga la versión inicial de las reglas y una cuenta de la consola. El último comando pide la clave dos veces y muestra una sola vez el enlace para la app del autenticador y los códigos de recuperación.

   ```bash
   docker compose exec web python manage.py crear_roles
   docker compose exec web python manage.py cargar_reglas
   docker compose exec web python manage.py crear_cuenta_interna <usuario> --rol administrador
   ```

5. Opcional, para que la guía del caso muestre canales oficiales: carga el catálogo con una cuenta administradora y apruébalo con otra desde la consola, con su TOTP ([docs/catalogo-canales.md](docs/catalogo-canales.md)).

   ```bash
   docker compose exec web python manage.py cargar_catalogo --solicitante <usuario>
   ```

6. Opcional, para que las capturas se lean con el modelo: levanta el servidor de inferencia (siguiente sección) y define `ALERTA_MODELO_*` en `.env`. Sin él, la plataforma funciona completa y las capturas se analizan por su QR y sus enlaces.

La primera vez que se crea el volumen `pgdata`, `scripts/init_postgres.sql` crea el rol `alerta` sin superusuario, igual que el de producción. Si tu volumen es anterior a ese script, el rol sigue siendo superusuario. Para recrearlo, borrando los datos locales:

```bash
docker compose down -v
docker compose up -d db
```

## Servidor de inferencia

Las instrucciones completas están en [infra/inferencia/README.md](infra/inferencia/README.md): requisitos de hardware, cómo levantarlo en la misma máquina del backend durante el desarrollo, cómo montarlo en otra máquina con GPU para el despliegue y cómo comprobar el proxy. En desarrollo, con Docker Desktop y una GPU NVIDIA:

```bash
cd infra/inferencia
cp .env.example .env          # pega en TOKEN_INFERENCIA un valor de 32 caracteres o más
docker compose --profile descarga run --rm descarga   # una vez: baja el modelo (3,3 GB)
docker compose up -d          # Ollama en red interna, proxy en 127.0.0.1:8080 y precarga del modelo
```

En el `.env` del backend, con el mismo token:

```bash
ALERTA_MODELO_URL=http://host.docker.internal:8080   # o http://127.0.0.1:8080 si Django corre fuera de Docker
ALERTA_MODELO_NOMBRE=qwen3-vl:4b-instruct
ALERTA_MODELO_TOKEN=<el valor de TOKEN_INFERENCIA>
```

## Pruebas

Los tests corren en tu máquina contra el PostgreSQL de `docker-compose.yml`, igual que en el CI. pytest usa `config.settings.test`, recolecta solo `tests/` y toma `DJANGO_SECRET_KEY` y `DATABASE_URL` del archivo `.env`. Con `--cov` falla si la cobertura de `core`, `motor` e `inteligencia` baja del 70 % (`pyproject.toml`).

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
docker compose up -d db
pytest --cov
```

## Variables de entorno

`.env.example` es la plantilla. En Render los mismos nombres se cargan desde el panel de cada servicio. Nunca subas `.env` ni pegues valores reales en el repo.

| Variable | Uso |
|---|---|
| `DJANGO_SETTINGS_MODULE` | Módulo de `config/settings/` que se carga. `manage.py` usa `dev` si falta; Gunicorn, Celery y `scripts/entrypoint.sh` usan `prod` |
| `DJANGO_SECRET_KEY` | `SECRET_KEY` de Django. Obligatoria |
| `DJANGO_ALLOWED_HOSTS` | Hosts permitidos. Solo tiene efecto en `prod`, porque `dev` y `test` los fijan |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Orígenes confiables para CSRF. Solo la lee `prod` |
| `DJANGO_ADMIN_PATH` | Ruta del admin de Django. Es configurable porque `/admin/` recibe escaneo automatizado |
| `DATABASE_URL` | Conexión a PostgreSQL. Obligatoria. Dentro de Docker Compose la reemplaza la del servicio `db` |
| `REDIS_URL` | Broker de Celery |
| `CACHE_BACKEND` | Almacén de la caché compartida: `redis` en local o `db` (tabla de PostgreSQL). Sin la variable se usa `db`, que es lo que corre en Render |
| `REDIS_CACHE_URL` | Redis de la caché cuando `CACHE_BACKEND=redis`. Usa la base 1 para que `cache.clear()` no vacíe la cola de Celery |
| `CELERY_EAGER` | Si está activa, las tareas corren dentro del proceso web y no en el worker |
| `APP_ENV` | Nombre del ambiente que devuelve `/health/` |
| `LOG_LEVEL` | Nivel del logger raíz |
| `DJANGO_HSTS_SECONDS` | Duración de HSTS en `prod` |
| `ALERTA_DOMINIO_OFICIAL` | Único dominio oficial de la plataforma, que muestran las páginas legales y `security.txt` |
| `SAFE_BROWSING_API_KEY`, `ABUSE_CH_AUTH_KEY`, `PHISHTANK_APP_KEY`, `VIRUSTOTAL_API_KEY`, `URLSCAN_API_KEY`, `ABUSEIPDB_API_KEY` | Claves de las fuentes externas. Sin una clave, esa fuente se omite |
| `ALERTA_MODELO_URL` | Dirección del proxy del servidor de inferencia, sin ruta. Vacía, el modelo queda apagado |
| `ALERTA_MODELO_NOMBRE` | Modelo que se pide al servidor de inferencia. Por defecto `qwen3-vl:4b-instruct` |
| `ALERTA_MODELO_TOKEN` | Token que el proxy exige en `Authorization: Bearer`. Es el `TOKEN_INFERENCIA` del servidor |
| `ALERTA_MODELO_SEGUNDOS` | Plazo de la respuesta del modelo. Por defecto 40, con tope de 45 |
| `ALERTA_GUIA_IA` | Si el modelo elige y ordena los textos de la guía del caso. Apagada por defecto |
| `ALERTA_GUIA_IA_SOLO_DESPIERTO` | Con `True`, la guía usa el modelo solo si respondió a un análisis hace menos de 45 s y nunca lo despierta. Por defecto `True` |
| `ALERTA_GUIA_IA_DIARIO` | Consultas de la guía al modelo por día. Por defecto 100 |
| `ALERTA_GUIA_IA_SEGUNDOS` | Plazo de cada consulta de la guía. Por defecto 12, con tope de 20 |

El código también lee `DB_CONN_MAX_AGE` (`config/settings/base.py`), `PORT` y `WEB_CONCURRENCY` (`scripts/entrypoint.sh`), que no están en la plantilla, y `RENDER_GIT_COMMIT`, que Render define en cada despliegue y `/health/` devuelve como commit.

`DEBUG`, la CSP, el TLS hacia PostgreSQL y la política de salida a internet no se configuran por variables. Son controles de seguridad fijos en `config/settings/` y `core/net.py`, iguales en todos los ambientes, para que una variable mal cargada no pueda desactivarlos.

## CI/CD

`.github/workflows/pipeline.yml` corre en cada push y pull request a `main`. Cinco jobs corren en paralelo, y según el informe del Hito 1 el ruleset de `main` los exige para integrar:

| Job | Qué valida |
|---|---|
| `calidad` | ruff, migraciones completas, pytest contra PostgreSQL con un rol sin superusuario, cobertura mínima de 70 % y `check --deploy` con los settings de producción |
| `sast` | Bandit y Semgrep con las reglas `p/python` y `p/django` |
| `dependencias` | pip-audit sobre `requirements.txt` |
| `secretos` | gitleaks sobre todo el historial |
| `imagen` | Build de la imagen y Trivy, que falla ante vulnerabilidades HIGH o CRITICAL con parche disponible |

Las herramientas de los jobs se instalan desde `requirements-dev.txt`, así que el CI y tu máquina usan las mismas versiones.

En un push a `main`, si los cinco pasan, el pipeline despliega a Dev y corre `scripts/smoke.sh`, que espera a que `/health/` devuelva el commit nuevo y revisa `/ready/` y las cabeceras de seguridad, incluida la CSP. Después corre un escaneo pasivo de OWASP ZAP con las reglas de `.github/zap-rules.tsv`; una alerta marcada como FAIL detiene el pipeline. Si todo pasa, despliega a producción sin aprobación manual y repite el smoke test. La revisión humana es la aprobación del PR antes del merge.

`.github/dependabot.yml` abre un PR mensual con las actualizaciones menores de dependencias de Python y de las acciones de GitHub. Los saltos de versión mayor quedan para decisión del equipo.

Para reproducir los jobs en local, con `.env` creado, el entorno virtual activo y el servicio `db` arriba:

```bash
# calidad
ruff check .
python manage.py makemigrations --check --dry-run
pytest --cov
DJANGO_SETTINGS_MODULE=config.settings.prod DJANGO_ALLOWED_HOSTS=ci.example \
DJANGO_SECRET_KEY="$(python -c 'from django.core.management.utils import get_random_secret_key as g; print(g())')" \
python manage.py check --deploy --fail-level WARNING

# sast
bandit -r . -x ./tests,./.venv -ll -ii
semgrep scan --config p/python --config p/django --error --metrics=off

# dependencias
pip-audit -r requirements.txt

# imagen
docker build -t alerta-segura:ci .
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
  aquasec/trivy:0.58.0 image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 \
  alerta-segura:ci
```

El job `secretos` descarga el binario de gitleaks 8.21.2 y ejecuta `gitleaks detect --source . --redact --verbose` sobre un clon con todo el historial.

## Estructura del repo

```text
.
├── config/                 # settings por ambiente, urls, wsgi y Celery
│   └── settings/           # base, dev, test y prod
├── core/                   # capa de entrada, salud, auditoría, enmascarado, política de salida (net.py)
├── analisis/               # orquestador y analizadores de enlaces, imágenes, QR y texto
├── catalogo/               # marcas peruanas y dominios oficiales
├── curacion/               # cola de reportes, campañas, invalidación y retención
├── consola/                # pantallas de la consola interna, métricas y exportaciones
├── inteligencia/           # interfaz común y un archivo por fuente externa
├── motor/                  # motor de riesgo con versiones, explicación y reputación propia
├── infra/inferencia/       # servidor de inferencia: Ollama y proxy Caddy
├── tests/                  # pruebas de pytest
├── docs/
│   ├── requisitos.md       # qué hace la plataforma, con todos sus valores
│   ├── seguridad.md        # riesgos, controles y pruebas obligatorias
│   ├── pruebas-seguridad.md  # cada caso de seguridad con su test (tarea 57)
│   ├── plan.md             # tareas numeradas en orden de implementación
│   ├── decisiones.md       # decisiones del equipo y pendientes
│   ├── consola.md          # cómo está hecha la consola y cómo se mantiene
│   ├── consola-metricas.md # qué significa cada cifra de la consola
│   └── incidentes.md       # respuesta a incidentes y restauración de la base
├── scripts/
│   ├── accesibilidad/      # revisión con axe-core del job de accesibilidad
│   ├── generar_iconos_pwa.py       # regenera los íconos de la app instalable
│   ├── generar_ip_departamento.py  # regenera core/datos/ip_departamento_pe.csv.gz
│   ├── entrypoint.sh       # migraciones y Gunicorn al arrancar en Render
│   ├── init_postgres.sql   # rol de la app sin superusuario (local y CI)
│   └── smoke.sh            # smoke test posterior a cada despliegue
├── .github/
│   ├── dependabot.yml      # actualizaciones mensuales de dependencias
│   ├── zap-rules.tsv       # alertas de ZAP que detienen el despliegue
│   └── workflows/
│       └── pipeline.yml    # CI/CD
├── Dockerfile
├── docker-compose.yml      # solo para desarrollo local
├── .env.example            # plantilla de variables de entorno
├── pyproject.toml          # configuración de pytest, cobertura y ruff
├── requirements.txt        # dependencias de ejecución
├── requirements-dev.txt    # pruebas, lint y escáneres
├── SECURITY.md             # cómo reportar una vulnerabilidad
├── AGENTS.md               # reglas de contribución
└── CLAUDE.md               # carga AGENTS.md en Claude Code
```
