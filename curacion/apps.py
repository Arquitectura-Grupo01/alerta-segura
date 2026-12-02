from django.apps import AppConfig


class CuracionConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "curacion"
    verbose_name = "Consola, reportes y campanas"

    def ready(self):
        # `analisis` no importa de `curacion`: la agrupación en campañas se conecta aquí.
        from django.db.models.signals import post_save

        from analisis.models import Analisis

        from . import campanas

        post_save.connect(
            campanas.al_guardar_analisis, sender=Analisis,
            dispatch_uid="curacion.campanas.al_guardar_analisis",
        )
