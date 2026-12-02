from django.contrib import admin, messages
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse

from . import versiones
from .formularios import FormularioAplicar, FormularioVersion, comparar, valores_de
from .models import Reputacion, VersionReglas


@admin.register(Reputacion)
class ReputacionAdmin(admin.ModelAdmin):
    """La base de reputación propia, de solo lectura. Solo la ve el rol administrador.

    Se cambia únicamente con las decisiones de la cola de curación
    (motor.reputacion.marcar_confirmado), que quedan auditadas.
    """

    list_display = ("dominio", "tipo", "analisis", "confirmado_por_analista",
                    "reportes_estafa", "reportes_legitimo", "marca", "ultima_vez")
    list_filter = ("tipo", "confirmado_por_analista")
    search_fields = ("dominio",)
    date_hierarchy = "ultima_vez"
    readonly_fields = (
        "tipo", "clave", "dominio", "primera_vez", "ultima_vez", "analisis", "heuristicas",
        "registrado", "marca", "confirmado_por_analista", "reportes_estafa",
        "reportes_legitimo",
    )
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


def _acceso_reputacion(request):
    if not request.user.has_perm("motor.view_reputacion"):
        return None
    return {
        "titulo": "Reputación propia",
        "cifra": Reputacion.objects.filter(confirmado_por_analista=True).count(),
        "descripcion": "Webs y direcciones con fraude confirmado por un analista.",
        "url": reverse("admin:motor_reputacion_changelist") + "?confirmado_por_analista__exact=1",
    }


admin.site.agregar_acceso(_acceso_reputacion, orden=60)


@admin.register(VersionReglas)
class VersionReglasAdmin(admin.ModelAdmin):
    """Versiones de reglas del motor (tarea 46). Solo para el rol administrador.

    Una versión nueva nace como candidata, copiando la activa. Se edita hasta que se
    aplica; aplicarla pide otra vez el código TOTP. La simulación la agrega
    analisis/admin.py, porque lee los análisis guardados. Los formularios estándar de
    Django quedan cerrados: con ellos se podría cambiar una versión sin validación ni
    auditoría.
    """

    list_display = ("version", "estado", "autor", "creada_en", "aplicada_en", "motivo")
    fields = ("version", "estado", "autor", "creada_en", "aplicada_en", "motivo")
    readonly_fields = fields
    actions = None
    change_list_template = "admin/motor/versionreglas/change_list.html"
    change_form_template = "admin/motor/versionreglas/change_form.html"

    @admin.display(description="versión", ordering="numero")
    def version(self, fila):
        return fila.numero

    @admin.display(description="estado")
    def estado(self, fila):
        if fila.activa:
            return "Activa"
        return "Aplicada antes" if fila.aplicada else "Candidata"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        envolver = self.admin_site.admin_view
        return [
            path("nueva/", envolver(self.nueva_view), name="motor_versionreglas_nueva"),
            path("<int:pk>/editar/", envolver(self.editar_view),
                 name="motor_versionreglas_editar"),
            path("<int:pk>/aplicar/", envolver(self.aplicar_view),
                 name="motor_versionreglas_aplicar"),
            *super().get_urls(),
        ]

    def change_view(self, request, object_id, form_url="", extra_context=None):
        """La ficha de solo lectura, con cada valor junto al de la versión activa."""
        fila = VersionReglas.objects.filter(pk=object_id).first() if object_id.isdigit() else None
        contexto = dict(extra_context or {})
        if fila is not None and self.has_view_permission(request, fila):
            puede = request.user.has_perm("motor.change_versionreglas")
            contexto["puede_simular"] = puede
            contexto["puede_cambiar"] = puede and not fila.aplicada
            try:
                contexto["comparacion"] = comparar(
                    versiones.a_reglas(fila), versiones.leer_activa(),
                )
            except ValidationError:
                contexto["danada"] = True
        return super().change_view(request, object_id, form_url, contexto)

    def nueva_view(self, request):
        """Una candidata que parte de la versión activa."""
        if not request.user.has_perm("motor.add_versionreglas"):
            raise PermissionDenied
        base = versiones.leer_activa()
        return self._formulario(
            request, base=base, titulo=f"Nueva versión a partir de la {base.numero}",
            accion=lambda datos: versiones.crear_candidata(
                usuario=request.user, reglas=datos["reglas"], motivo=datos["motivo"],
            ),
            exito="Versión candidata creada. Simúlala antes de aplicarla.",
        )

    def editar_view(self, request, pk):
        if not request.user.has_perm("motor.change_versionreglas"):
            raise PermissionDenied
        fila = get_object_or_404(VersionReglas, pk=pk)
        if fila.aplicada:
            messages.error(request, "Una versión aplicada no se edita. Crea otra.")
            return redirect("admin:motor_versionreglas_change", fila.pk)
        try:
            base = versiones.a_reglas(fila)
        except ValidationError:
            base = versiones.leer_activa()
        return self._formulario(
            request, base=base, titulo=f"Editar la versión {fila.numero}",
            accion=lambda datos: versiones.editar_candidata(
                version_id=fila.pk, usuario=request.user, reglas=datos["reglas"],
                motivo=datos["motivo"],
            ),
            exito="Cambios guardados. Simula la versión otra vez antes de aplicarla.",
            fila=fila,
        )

    def aplicar_view(self, request, pk):
        if not request.user.has_perm("motor.change_versionreglas"):
            raise PermissionDenied
        fila = get_object_or_404(VersionReglas, pk=pk)
        if fila.aplicada:
            messages.error(request, "Esta versión ya se aplicó.")
            return redirect("admin:motor_versionreglas_change", fila.pk)
        formulario = FormularioAplicar(request.POST or None)
        if request.method == "POST" and formulario.is_valid():
            try:
                versiones.aplicar(version_id=fila.pk, usuario=request.user,
                                  **formulario.cleaned_data)
            except (ValidationError, PermissionError, ObjectDoesNotExist) as error:
                _mostrar_error(formulario, error)
            else:
                messages.success(
                    request, f"Versión {fila.numero} aplicada. Los análisis nuevos ya la usan.",
                )
                return redirect("admin:motor_versionreglas_change", fila.pk)
        return self._pagina(
            request, f"Aplicar la versión {fila.numero}", formulario, fila=fila,
            explicacion=f"Reemplaza a la versión {versiones.leer_activa().numero}. Desde ese "
                        "momento, la próxima consulta de cada enlace se analiza de nuevo con "
                        "estas reglas.",
            boton="Aplicar",
        )

    def _formulario(self, request, *, base, titulo, accion, exito, fila=None):
        formulario = FormularioVersion(
            request.POST or None, base=base, initial=valores_de(base),
        )
        if request.method == "POST" and formulario.is_valid():
            try:
                guardada = accion(formulario.cleaned_data)
            except (ValidationError, PermissionError, ObjectDoesNotExist) as error:
                _mostrar_error(formulario, error)
            else:
                messages.success(request, exito)
                return redirect("admin:motor_versionreglas_change", guardada.pk)
        return self._pagina(
            request, titulo, formulario, fila=fila,
            explicacion="Las señales de cada tipo de entrada y el plazo de los análisis "
                        "externos se copian de la versión base.",
            boton="Guardar",
        )

    def _pagina(self, request, titulo, formulario, *, fila, explicacion, boton):
        volver = (
            reverse("admin:motor_versionreglas_change", args=[fila.pk]) if fila
            else reverse("admin:motor_versionreglas_changelist")
        )
        contexto = {
            **self.admin_site.each_context(request),
            "title": titulo,
            "opts": self.model._meta,
            "formulario": formulario,
            "explicacion": explicacion,
            "volver": volver,
            "boton": boton,
        }
        return TemplateResponse(request, "admin/motor/versionreglas/formulario.html", contexto)


def _mostrar_error(formulario, error):
    """Un error del servicio se muestra en el formulario y no cambia nada."""
    mensajes = getattr(error, "messages", None) or [str(error) or "No se pudo guardar."]
    for mensaje in mensajes:
        formulario.add_error(None, mensaje)


def _acceso_reglas(request):
    if not request.user.has_perm("motor.view_versionreglas"):
        return None
    return {
        "titulo": "Reglas del motor",
        "cifra": VersionReglas.objects.filter(aplicada_en__isnull=True).count(),
        "descripcion": "Versiones candidatas sin aplicar. Crea, simula y aplica pesos nuevos.",
        "url": reverse("admin:motor_versionreglas_changelist"),
    }


admin.site.agregar_acceso(_acceso_reglas, orden=55)
