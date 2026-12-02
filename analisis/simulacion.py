"""Simulación de una versión de reglas sobre los análisis guardados (tarea 46).

Vive en analisis porque lee `Analisis`, y motor no importa de esta app. La cuenta la hace
`motor.versiones.simular`, que es pura: esta página solo lee y no escribe nada. Se
registra en la consola desde analisis/admin.py con admin.site.agregar_vista.

Solo entran los análisis de enlaces. El nivel de una captura, un QR o un texto sale de
sus propias señales y de las de sus enlaces (`motor.riesgo.nivel_de_contenido`), y cada
uno de esos enlaces ya es una fila de tipo enlace que se simula. Recalcular solo las
señales propias del contenido mostraría un nivel que la persona nunca vio.
"""

from django.contrib import admin
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.views.decorators.http import require_GET

from analisis.models import Analisis
from motor import versiones
from motor.models import VersionReglas
from motor.riesgo import Nivel

# Solo el administrador cambia reglas, y solo él simula.
PERMISO = "motor.change_versionreglas"


def senales_recientes(limite: int = versiones.MAXIMO_SIMULACION) -> list[dict]:
    """Las señales de los últimos análisis de enlaces que las guardaron."""
    return list(
        Analisis.objects.filter(tipo_entrada=Analisis.Tipo.ENLACE)
        .exclude(senales={})
        .order_by("-fecha", "-id")
        .values_list("senales", flat=True)[:limite]
    )


@require_GET
def simular_view(request, pk):
    if not request.user.has_perm(PERMISO):
        raise PermissionDenied
    fila = get_object_or_404(VersionReglas, pk=pk)
    activa = versiones.leer_activa()
    contexto = {
        **admin.site.each_context(request),
        "title": f"Simular la versión {fila.numero}",
        "opts": VersionReglas._meta,
        "fila": fila,
        "activa": activa,
        "maximo": versiones.MAXIMO_SIMULACION,
    }
    try:
        candidata = versiones.a_reglas(fila)
    except ValidationError:
        contexto["danada"] = True
    else:
        resultado = versiones.simular(candidata, activa, senales_recientes())
        contexto["resultado"] = resultado
        contexto["niveles"] = [
            {"nivel": int(nivel), "antes": antes, "despues": despues}
            for nivel, antes, despues in zip(
                Nivel, resultado.antes, resultado.despues, strict=True
            )
        ]
        contexto["cambios"] = [
            {"de": int(de), "a": int(a), "cantidad": cantidad, "sube": a > de}
            for de, a, cantidad in resultado.cambios
        ]
    return TemplateResponse(request, "admin/motor/versionreglas/simulacion.html", contexto)
