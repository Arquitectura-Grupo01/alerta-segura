from django.conf import settings
from django.contrib import admin
from django.urls import path

from analisis import views as analisis
from analisis import vistas_caso
from core import views
from curacion import views as curacion

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("manifest.webmanifest", views.manifiesto, name="manifiesto"),
    path("sw.js", views.service_worker, name="service_worker"),
    path("analizar/", analisis.analizar, name="analizar"),
    path("analizar/imagen/", analisis.analizar_imagen, name="analizar_imagen"),
    path("analizar/texto/", analisis.analizar_texto, name="analizar_texto"),
    path("resultado/<uuid:publico>/", analisis.resultado, name="resultado"),
    path("resultado/<uuid:publico>/reporte/", curacion.reportar, name="reportar"),
    path("guia/", views.guia, name="guia"),
    path("guia/caso/", vistas_caso.guia_del_caso, name="guia_caso"),
    path("guia/caso/redaccion/", vistas_caso.redaccion_del_caso, name="guia_caso_redaccion"),
    path("estafas-frecuentes/", analisis.modalidades, name="modalidades"),
    path("privacidad/", views.privacidad, name="privacidad"),
    path("terminos/", views.terminos, name="terminos"),
    path("como-verificamos/", views.como_verificamos, name="como_verificamos"),
    path("contacto/", curacion.contacto, name="contacto"),
    path("contacto/enviar/", curacion.solicitar_revision, name="solicitar_revision"),
    path(".well-known/security.txt", views.security_txt, name="security_txt"),
    path("health/", views.health, name="health"),
    path("ready/", views.ready, name="ready"),
    path(settings.ADMIN_PATH, admin.site.urls),
]
