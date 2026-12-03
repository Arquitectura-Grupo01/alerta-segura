from django.apps import AppConfig


class ConsolaConfig(AppConfig):
    """Pantallas de la consola interna. Lee de todas las apps y ninguna importa de ella.

    Registra sus vistas en `admin.site` (core/consola.py), que exige la sesión con segundo
    factor. Cada vista revisa además el permiso que necesita.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "consola"
