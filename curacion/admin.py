from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from core.models import InvalidacionDominio
from core.sondeo import posible_sondeo
from motor.models import Reputacion

from . import campanas, estadisticas, panel, servicios
from .formularios import (
    FormularioDecision,
    FormularioFusion,
    FormularioInvalidacion,
    FormularioSeparacion,
)
from .models import Campana, ReporteDesacuerdo, SolicitudRevision

CAMPOS_RESOLUCION = ("decision", "justificacion", "resuelto_por", "resuelto_en")


@admin.register(ReporteDesacuerdo)
class ReporteDesacuerdoAdmin(admin.ModelAdmin):
    """La cola de curación (tarea 37).

    La lista agrupa los reportes y pedidos pendientes por web y los ordena por prioridad.
    Cada web abre su caso, donde se confirma el fraude, se descarta o se marca como falso
    positivo, siempre con justificación y auditoría. Los formularios estándar de Django
    quedan cerrados: nadie agrega, edita ni borra reportes a mano.
    """

    list_display = ("fecha", "tipo", "estado", "dominio", "nivel")
    readonly_fields = ("fecha", "tipo", "estado", "analisis", *CAMPOS_RESOLUCION)
    list_select_related = ("analisis",)

    @admin.display(description="web")
    def dominio(self, reporte):
        return reporte.analisis.dominio

    @admin.display(description="veredicto")
    def nivel(self, reporte):
        return reporte.analisis.get_nivel_display()

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        caso = self.admin_site.admin_view(self.caso_view)
        return [path("caso/<str:dominio>/", caso, name="curacion_caso"), *super().get_urls()]

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_permission(request):
            raise PermissionDenied
        casos = servicios.cola()
        for caso in casos:
            caso["sondeo"] = posible_sondeo(caso["dominio"])
        contexto = {
            **self.admin_site.each_context(request),
            "title": "Cola de curación",
            "opts": self.model._meta,
            "casos": casos,
        }
        return TemplateResponse(request, "admin/curacion/cola.html", contexto)

    def caso_view(self, request, dominio):
        if not self.has_view_permission(request):
            raise PermissionDenied
        puede_decidir = request.user.has_perm("curacion.change_reportedesacuerdo")
        formulario = FormularioDecision(request.POST or None)
        if request.method == "POST":
            if not puede_decidir:
                raise PermissionDenied
            if formulario.is_valid():
                try:
                    servicios.resolver_caso(
                        dominio=dominio, usuario=request.user, **formulario.cleaned_data,
                    )
                except ValidationError as error:
                    formulario.add_error(None, error)
                else:
                    messages.success(request, "Caso resuelto. La decisión quedó auditada.")
                    return redirect("admin:curacion_reportedesacuerdo_changelist")
        reportes, solicitudes = servicios.pendientes_de(dominio)
        contexto = {
            **self.admin_site.each_context(request),
            "title": f"Caso de {dominio}",
            "opts": self.model._meta,
            "dominio": dominio,
            "reportes": reportes,
            "solicitudes": solicitudes,
            "reputacion": Reputacion.objects.filter(
                tipo=Reputacion.Tipo.DOMINIO, clave=dominio,
            ).first(),
            "sondeo": posible_sondeo(dominio),
            "formulario": formulario,
            "puede_decidir": puede_decidir,
        }
        return TemplateResponse(request, "admin/curacion/caso.html", contexto)


@admin.register(SolicitudRevision)
class SolicitudRevisionAdmin(admin.ModelAdmin):
    """Historial de pedidos de revisión. Los pendientes se resuelven desde la cola."""

    list_display = ("fecha", "dominio", "estado", "decision")
    list_filter = ("estado",)
    date_hierarchy = "fecha"
    readonly_fields = ("fecha", "dominio", "mensaje", "estado", *CAMPOS_RESOLUCION)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Campana)
class CampanaAdmin(admin.ModelAdmin):
    """Campañas de estafa agrupadas por similitud (tarea 47).

    La lista muestra el estado, que se calcula al leer. Los formularios estándar quedan
    cerrados: el analista solo fusiona y separa, con justificación y auditoría.
    """

    list_display = ("nombre", "estado_texto", "volumen", "marca", "dominios_texto",
                    "primera_observacion", "ultima_observacion", "acciones")
    search_fields = ("nombre", "marca")
    readonly_fields = ("nombre", "marca", "dominios", "primera_observacion",
                       "ultima_observacion", "volumen", "huella", "patron_ruta", "fusionada_en")
    actions = None

    @admin.display(description="estado")
    def estado_texto(self, campana):
        return campana.estado.label

    @admin.display(description="dominios")
    def dominios_texto(self, campana):
        return ", ".join(campana.dominios[:5]) + (" y más" if len(campana.dominios) > 5 else "")

    @admin.display(description="acciones")
    def acciones(self, campana):
        if campana.fusionada_en_id:
            return ""
        return format_html(
            '<a href="{}">Fusionar</a> <a href="{}">Separar</a>',
            reverse("admin:curacion_campana_fusionar", args=[campana.pk]),
            reverse("admin:curacion_campana_separar", args=[campana.pk]),
        )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        envolver = self.admin_site.admin_view
        return [
            path("<int:pk>/fusionar/", envolver(self.fusionar_view),
                 name="curacion_campana_fusionar"),
            path("<int:pk>/separar/", envolver(self.separar_view),
                 name="curacion_campana_separar"),
            *super().get_urls(),
        ]

    def _accion(self, request, pk, formulario_clase, titulo, ejecutar):
        if not self.has_view_permission(request):
            raise PermissionDenied
        campana = get_object_or_404(Campana, pk=pk, fusionada_en__isnull=True)
        formulario = formulario_clase(request.POST or None, campana=campana)
        if request.method == "POST":
            if not request.user.has_perm(campanas.PERMISO):
                raise PermissionDenied
            if formulario.is_valid():
                try:
                    ejecutar(campana, request.user, formulario.cleaned_data)
                except ValidationError as error:
                    formulario.add_error(None, error)
                else:
                    messages.success(request, "Listo. La decisión quedó auditada.")
                    return redirect("admin:curacion_campana_changelist")
        contexto = {
            **self.admin_site.each_context(request),
            "title": f"{titulo} {campana}",
            "opts": self.model._meta,
            "campana": campana,
            "formulario": formulario,
        }
        return TemplateResponse(request, "admin/curacion/campana_accion.html", contexto)

    def fusionar_view(self, request, pk):
        def ejecutar(campana, usuario, datos):
            campanas.fusionar(
                origen=campana, destino=datos["destino"],
                justificacion=datos["justificacion"], usuario=usuario,
            )
        return self._accion(request, pk, FormularioFusion, "Fusionar", ejecutar)

    def separar_view(self, request, pk):
        def ejecutar(campana, usuario, datos):
            campanas.separar(
                campana=campana, analisis_ids=[a.pk for a in datos["envios"]],
                justificacion=datos["justificacion"], usuario=usuario,
            )
        return self._accion(request, pk, FormularioSeparacion, "Separar", ejecutar)


@admin.register(InvalidacionDominio)
class InvalidacionDominioAdmin(admin.ModelAdmin):
    """Invalidación manual de resultados (tarea 38).

    La lista muestra cuántas veces se invalidó cada web. El botón «Invalidar resultados»
    abre el formulario para una URL exacta o una web completa, con motivo obligatorio.
    Los contadores no se editan a mano.
    """

    list_display = ("dominio", "contador", "actualizado")
    search_fields = ("dominio",)
    readonly_fields = ("dominio", "contador", "actualizado")
    change_list_template = "admin/curacion/invalidaciones.html"
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        vista = self.admin_site.admin_view(self.invalidar_view)
        return [path("invalidar/", vista, name="curacion_invalidar"), *super().get_urls()]

    def invalidar_view(self, request):
        if not request.user.has_perm("core.change_invalidaciondominio"):
            raise PermissionDenied
        formulario = FormularioInvalidacion(request.POST or None)
        if request.method == "POST" and formulario.is_valid():
            try:
                dominio = servicios.invalidar_resultados(
                    usuario=request.user, **formulario.cleaned_data,
                )
            except ValidationError as error:
                formulario.add_error(None, error)
            else:
                messages.success(
                    request, f"Listo. La próxima consulta de {dominio} se analiza de nuevo.",
                )
                return redirect(reverse("admin:core_invalidaciondominio_changelist"))
        contexto = {
            **self.admin_site.each_context(request),
            "title": "Invalidar resultados",
            "opts": self.model._meta,
            "formulario": formulario,
        }
        return TemplateResponse(request, "admin/curacion/invalidar.html", contexto)


# --- Panel de estadísticas y accesos del inicio de la consola -----------------------

admin.site.agregar_vista("panel/", panel.panel_view, "panel")
admin.site.agregar_vista("panel/analisis.csv", panel.exportar_csv, "panel_csv")


def _acceso_panel(request):
    if not request.user.has_perm(panel.PERMISO):
        return None
    dia = estadisticas.Filtros.por_defecto().hasta
    hoy = estadisticas.Filtros(desde=dia, hasta=dia)
    return {
        "titulo": "Panel de estadísticas",
        "cifra": estadisticas.analisis_filtrados(hoy).count(),
        "descripcion": "Análisis de hoy. Abre veredictos, webs, marcas, fuentes y reportes.",
        "url": reverse("admin:panel"),
    }


def _acceso_cola(request):
    if not request.user.has_perm("curacion.view_reportedesacuerdo"):
        return None
    return {
        "titulo": "Cola de curación",
        "cifra": estadisticas.pendientes()["casos"],
        "descripcion": "Webs con reportes o pedidos «Mi web aparece por error» sin revisar.",
        "url": reverse("admin:curacion_reportedesacuerdo_changelist"),
    }


def _acceso_campanas(request):
    if not request.user.has_perm("curacion.view_campana"):
        return None
    return {
        "titulo": "Campañas",
        "cifra": Campana.objects.activas().count(),
        "descripcion": "Campañas activas. Se fusionan o se separan con justificación.",
        "url": reverse("admin:curacion_campana_changelist"),
    }


def _acceso_invalidar(request):
    if not request.user.has_perm("core.change_invalidaciondominio"):
        return None
    return {
        "titulo": "Invalidar resultados",
        "cifra": None,
        "descripcion": "Obliga a analizar de nuevo una dirección o una web completa.",
        "url": reverse("admin:curacion_invalidar"),
    }


admin.site.agregar_acceso(_acceso_panel, orden=10)
admin.site.agregar_acceso(_acceso_cola, orden=20)
admin.site.agregar_acceso(_acceso_campanas, orden=30)
admin.site.agregar_acceso(_acceso_invalidar, orden=40)
