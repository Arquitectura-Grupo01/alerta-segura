"""Configuración común a todos los ambientes de Alerta Segura.

Regla: ningún secreto ni valor que cambie entre ambientes vive en este archivo.
Todo se lee de variables de entorno: ningún secreto va en el repositorio.
Los controles de seguridad (DEBUG, CSP, política de salida en core/net.py) no
son configuración: valen igual en todos los ambientes y no se leen del entorno.
"""
import os
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

from .cache import construir_caches

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
# En local se lee .env si existe. En Render las variables vienen del panel.
env_file = BASE_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(env_file)

# django-environ toma un valor que empieza con "$" como el nombre de otra variable,
# y una clave aleatoria puede empezar así. La clave se lee tal cual del entorno.
try:
    SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
except KeyError:
    raise ImproperlyConfigured("Falta la variable de entorno DJANGO_SECRET_KEY") from None
# Solo dev.py lo activa. No se lee del entorno para que ningún despliegue
# pueda quedar con DEBUG=True por una variable mal cargada.
DEBUG = False
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])
APP_ENV = env("APP_ENV", default="local")

INSTALLED_APPS = [
    # El admin de Django con el segundo factor obligatorio (core/consola.py).
    "core.apps.ConsolaAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
    "analisis",
    "catalogo.apps.CatalogoConfig",
    "curacion",
    "motor",
    # Pantallas, métricas y exportaciones de la consola. Va después de las apps que lee.
    "consola",
    "django_otp",
    "django_otp.plugins.otp_totp",
    # Códigos de recuperación de un solo uso de la consola.
    "django_otp.plugins.otp_static",
]

MIDDLEWARE = [
    "core.middleware.TiempoServidorMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.CabecerasSeguridadMiddleware",
    "core.middleware.LimiteDeTamanoMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)

# Caché compartida entre procesos (ver config/settings/cache.py). "db" es el valor
# por defecto porque funciona donde haya PostgreSQL, como en Render, y la tabla la
# crea scripts/entrypoint.sh. En local .env.example pide "redis". Redis usa la base
# 1 y no la 0 del broker de Celery: cache.clear() hace FLUSHDB y vaciaría la cola.
CACHE_BACKEND = env("CACHE_BACKEND", default="db")
CACHES = construir_caches(CACHE_BACKEND, env("REDIS_CACHE_URL", default="redis://localhost:6379/1"))

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-pe"
TIME_ZONE = "America/Lima"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# CSS, JS, fuentes e imágenes propios de la interfaz. collectstatic los copia a
# STATIC_ROOT y Whitenoise los sirve con el nombre versionado por su hash.
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Sesión de la consola interna. Controles fijos, no configuración: la sesión vence a
# los 30 minutos sin actividad, porque cada solicitud la renueva. El ciudadano no recibe
# cookie de sesión: Django no guarda una sesión vacía. prod.py agrega Secure.
SESSION_COOKIE_AGE = 30 * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
# Nombre que muestra la app del autenticador junto a la cuenta.
OTP_TOTP_ISSUER = "Alerta Segura"
# El admin de django-otp muestra el secreto TOTP y su QR de cualquier cuenta a quien puede
# ver dispositivos: con eso un administrador podría generar los códigos de otro. Las cuentas
# se configuran con `crear_cuenta_interna` y `reiniciar_totp`, así que esas vistas responden
# 403. Es un control de seguridad: no se lee de una variable de entorno.
OTP_ADMIN_HIDE_SENSITIVE_DATA = True

# Ruta del admin configurable: /admin/ recibe escaneo automatizado constante.
ADMIN_PATH = env("DJANGO_ADMIN_PATH", default="admin/")
# El único dominio desde el que se sirve Alerta Segura en producción. Las páginas legales
# lo muestran para que nadie confunda una copia con la original. Vacío en local.
DOMINIO_OFICIAL = env("ALERTA_DOMINIO_OFICIAL", default="")

# Content-Security-Policy: solo recursos propios y nada en línea. Si un texto de
# un ciudadano llegara sin escapar a una página, el navegador no lo ejecutaría.
# Django 5.2 no la trae; la agrega core.middleware.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)
CONTENT_SECURITY_POLICY_REPORT_ONLY = False

# La cookie de CSRF no la lee ningún JavaScript propio: el token viaja en el
# formulario. HttpOnly evita que un script inyectado la robe. Control fijo.
CSRF_COOKIE_HTTPONLY = True

# WhiteNoise manda Access-Control-Allow-Origin: * en los estáticos, pensado para
# servirlos desde una CDN. Aquí salen del mismo origen y ninguna página de otro
# sitio debe leerlos: ZAP lo marca como mala configuración entre dominios (10098).
WHITENOISE_ALLOW_ALL_ORIGINS = False

# Un formulario sin archivos no pasa de 128 KB (el campo del enlace tiene 2048 caracteres,
# y un texto enmascarable 20 000). Django lo rechaza con 400 al leer el cuerpo. Los archivos
# de más de 5 MB los corta core.middleware.LimiteDeTamanoMiddleware.
DATA_UPLOAD_MAX_MEMORY_SIZE = 128 * 1024
# Una imagen subida se queda en memoria y nunca se escribe en un archivo temporal: el
# cuerpo ya no pasa de 5 MB más un margen (core.middleware). Así no queda nada que borrar
# en disco si el análisis falla (AGENTS.md: las capturas no se guardan).
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024 + 64 * 1024

# Cuántos proxies confiables hay delante de la app, para sacar la IP del cliente de
# X-Forwarded-For (core/entrada.py). 0 ignora la cabecera: en dev y en test cualquiera
# podría escribirla. prod.py lo fija según la topología de Render.
ENTRADA_PROXIES_CONFIABLES = 0

# --- Celery -----------------------------------------------------------------
# En Render Free no existen background workers. CELERY_EAGER=True ejecuta las
# tareas dentro del proceso web (degradación documentada, ver guía paso 07).
CELERY_BROKER_URL = env("REDIS_URL", default="redis://localhost:6379/0")
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_EAGER", default=False)
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TASK_TIME_LIMIT = 30

# Claves de las fuentes externas. Una fuente sin clave se omite.
SAFE_BROWSING_API_KEY = env("SAFE_BROWSING_API_KEY", default="")
ABUSE_CH_AUTH_KEY = env("ABUSE_CH_AUTH_KEY", default="")
PHISHTANK_APP_KEY = env("PHISHTANK_APP_KEY", default="")
VIRUSTOTAL_API_KEY = env("VIRUSTOTAL_API_KEY", default="")
URLSCAN_API_KEY = env("URLSCAN_API_KEY", default="")
ABUSEIPDB_API_KEY = env("ABUSEIPDB_API_KEY", default="")

# Servidor de inferencia con el modelo multimodal que lee las imágenes (tarea 51). Vacío =
# apagado, como pide AGENTS.md. En desarrollo, Ollama en la misma máquina; en el despliegue,
# el proxy de infra/inferencia/ en otra, con su token. Solo lo usa core.net.pedir_modelo:
# el navegador nunca llega al modelo. Gunicorn corta a los 90 s (scripts/entrypoint.sh):
# el plazo del modelo más el de los enlaces de una imagen deben caber ahí.
ALERTA_MODELO_URL = env("ALERTA_MODELO_URL", default="")
ALERTA_MODELO_NOMBRE = env("ALERTA_MODELO_NOMBRE", default="qwen3-vl:4b-instruct")
ALERTA_MODELO_TOKEN = env("ALERTA_MODELO_TOKEN", default="")
ALERTA_MODELO_SEGUNDOS = min(env.int("ALERTA_MODELO_SEGUNDOS", default=40), 45)
# Guía del caso (analisis/redaccion.py): el mismo modelo elige y ordena textos revisados.
# Apagada por defecto. Con ella encendida, una consulta por combinación de categorías, un
# tope diario de consultas y un plazo corto: sin respuesta, la guía sigue con las reglas.
ALERTA_GUIA_IA = env.bool("ALERTA_GUIA_IA", default=False)
ALERTA_GUIA_IA_SEGUNDOS = min(env.int("ALERTA_GUIA_IA_SEGUNDOS", default=12), 20)
ALERTA_GUIA_IA_DIARIO = env.int("ALERTA_GUIA_IA_DIARIO", default=100)
# Con True, la guía usa el modelo solo si respondió a un análisis hace menos de 45 s: nunca
# lo despierta ella sola ni paga un arranque en frío. False sirve con un modelo siempre
# encendido, como el Ollama local.
ALERTA_GUIA_IA_SOLO_DESPIERTO = env.bool("ALERTA_GUIA_IA_SOLO_DESPIERTO", default=True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    # Todo mensaje pasa por el enmascarado antes de escribirse (core/enmascarado.py).
    # Antes, las claves de API de las fuentes externas se cambian por [CLAVE].
    "filters": {
        "claves": {"()": "inteligencia.claves.FiltroClaves"},
        "enmascarar": {"()": "core.enmascarado.FiltroEnmascarado"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "filters": ["claves", "enmascarar"]},
    },
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
    # httpx registra en INFO cada petición con su ruta y sus parámetros completos, que
    # son lo que el ciudadano mandó a analizar. Solo avisos y errores.
    "loggers": {
        "httpx": {"level": "WARNING"},
        "httpcore": {"level": "WARNING"},
    },
}
