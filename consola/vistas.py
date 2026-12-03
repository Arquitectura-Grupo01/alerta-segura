"""Vistas de la consola. Se registran en `admin.site` desde consola/admin.py.

Todas pasan por `admin_view`, que exige una cuenta interna con el segundo factor verificado,
y cada una revisa además su permiso: ocultar un enlace no protege nada. Ninguna llama a una
fuente externa ni al modelo: solo leen lo guardado.
"""

import hashlib
import logging
import time
from contextlib import contextmanager
from urllib.parse import urlencode

from django.contrib import admin
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Count, Max
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone

from analisis.models import PERMISO_DIRECCION, Analisis
from core.enmascarado import url_para_guardar
from core.models import EventoAuditoria, TipoEvento
from core.roles import es_administrador
from curacion.models import ObservacionCampana, ReporteDesacuerdo

from . import detalle as detalle_de_analisis
from . import diccionario, etiquetas, filtros, graficos, metricas
from .periodo import DIAS_POR_DEFECTO

logger = logging.getLogger(__name__)

PERMISO = "analisis.view_analisis"
SEGUNDOS_CACHE = 60
POR_PAGINA = (25, 50, 100)
CAMPOS_COMUNES = ("tipo", "nivel", "estado")
MAS_COMUNES = ("marca", "dominio", "modalidad", "departamento", "cache", "senal", "fuente",
               "reportes")

COLUMNAS = (
    ("fecha", "Fecha", True),
    ("tipo", "Tipo", True),
    ("resultado", "Resultado", True),
    ("estado", "Estado", False),
    ("web", "Web de destino", True),
    ("origen_web", "Web del enlace pegado", False),
    ("direccion", "Dirección (forma mínima)", True),
    ("marca", "Entidad suplantada", True),
    ("modalidad", "Modalidad", False),
    ("puntaje", "Puntaje", False),
    ("cobertura", "Cobertura", False),
    ("cache", "Caché", True),
    ("enlaces", "Enlaces", False),
    ("reportes", "Reportes", False),
    ("reglas", "Versión de reglas", False),
)
ORDENABLES = {"fecha": "fecha", "tipo": "tipo", "resultado": "nivel", "web": "dominio",
              "puntaje": "puntaje", "cobertura": "cobertura"}


def exigir(request, permiso: str = PERMISO) -> None:
    if not request.user.has_perm(permiso):
        raise PermissionDenied


def exigir_administrador(request) -> None:
    if not es_administrador(request.user):
        raise PermissionDenied


def puede_ver_direcciones(request) -> bool:
    return request.user.has_perm(PERMISO_DIRECCION)


@contextmanager
def medir():
    """Cuenta las consultas a la base y el tiempo de lo que corre adentro."""
    datos = {"consultas": 0, "inicio": time.perf_counter(), "cache": False}

    def contar(ejecutar, sql, params, many, context):
        datos["consultas"] += 1
        return ejecutar(sql, params, many, context)

    with connection.execute_wrapper(contar):
        yield datos
    datos["ms"] = round((time.perf_counter() - datos["inicio"]) * 1000)


def en_cache(seccion: str, filtros_, calcular, medicion):
    """Cifras agregadas guardadas un minuto. La clave cambia con cada análisis nuevo, así
    que una consulta nueva nunca queda escondida detrás de la caché. Solo para cifras que
    salen de `Analisis`: la guía, las amenazas y la operación leen otras tablas y no se
    guardan."""
    ultimo = Analisis.objects.aggregate(m=Max("id"))["m"] or 0
    huella = hashlib.sha256(urlencode(sorted(filtros_.parametros().items())).encode()).hexdigest()
    clave = f"consola:{seccion}:{huella[:24]}:{ultimo}:{timezone.localdate().isoformat()}"
    guardado = cache.get(clave)
    if guardado is not None:
        medicion["cache"] = True
        return guardado
    datos = calcular()
    cache.set(clave, datos, timeout=SEGUNDOS_CACHE)
    return datos


def contexto(request, titulo: str, **extra) -> dict:
    return {
        **admin.site.each_context(request),
        "titulo": titulo,
        "url_explorador": reverse("admin:consola_explorador"),
        "puede_ver_direcciones": puede_ver_direcciones(request),
        "es_administrador": es_administrador(request.user),
        "metricas": diccionario.POR_CLAVE,
        **extra,
    }


def _rangos(filtros_: filtros.Filtros) -> list:
    """Enlaces rápidos de período que conservan los demás filtros."""
    salida = []
    for valor, texto in filtros.RANGOS:
        parametros = filtros_.parametros()
        parametros.pop("desde", None)
        parametros.pop("hasta", None)
        parametros["rango"] = valor
        salida.append(((valor, urlencode(parametros)), texto))
    return salida


def _rango_actual(filtros_: filtros.Filtros) -> str:
    hoy = timezone.localdate()
    if filtros_.hasta != hoy:
        return ""
    return str(filtros_.periodo.dias) if str(filtros_.periodo.dias) in dict(filtros.RANGOS) else ""


def contexto_filtros(formulario, filtros_, campos, mas_campos=(), ocultar=()) -> dict:
    """Lo que necesita la parcial de filtros. Los filtros activos que la página no muestra
    viajan ocultos."""
    visibles = {"desde", "hasta", *campos, *mas_campos}
    if "fuente" in mas_campos:
        visibles.add("fuente_estado")
    ocultos = [(clave, valor) for clave, valor in filtros_.parametros().items()
               if clave not in visibles and clave not in ocultar]
    avanzados = any(getattr(filtros_, c) not in ("", None) for c in mas_campos)
    return {
        "formulario": formulario, "filtros": filtros_, "campos": campos,
        "mas_campos": mas_campos, "ocultos": ocultos, "filtros_avanzados_activos": avanzados,
        "rangos": _rangos(filtros_), "rango_actual": _rango_actual(filtros_),
        "marcas_conocidas": list(
            Analisis.objects.exclude(marca_suplantada="").order_by().values_list(
                "marca_suplantada", flat=True).distinct()[:200]
        ) if "marca" in mas_campos else [],
        "fuentes_conocidas": _fuentes_conocidas() if "fuente" in mas_campos else [],
    }


def _fuentes_conocidas() -> list[str]:
    from inteligencia.fuentes import estado_operativo

    return [fuente["titulo"] for fuente in estado_operativo()]


def responder(request, plantilla: str, datos: dict, medicion: dict):
    datos["medicion"] = {"ms": round((time.perf_counter() - medicion["inicio"]) * 1000),
                         "consultas": medicion["consultas"], "cache": medicion["cache"]}
    respuesta = render(request, plantilla, datos)
    respuesta["Cache-Control"] = "no-store"
    return respuesta


# --- Resumen --------------------------------------------------------------------------------


def resumen(request):
    exigir(request)
    with medir() as medicion:
        formulario, filtros_ = filtros.leer(request.GET)
        datos = en_cache("resumen", filtros_, lambda: metricas.resumen(filtros_), medicion)
        actuales = {"pendientes": metricas.pendientes(), "operacion": metricas.estado_actual()}
        g_linea = graficos.linea(
            datos["dias"], clave="total", anterior="anterior",
            enlace=lambda dia: filtros_.enlace(desde=dia, hasta=dia),
        )
        g_apiladas = graficos.apiladas(
            datos["dias"],
            enlace=lambda dia, nivel: filtros_.enlace(desde=dia, hasta=dia, nivel=nivel),
        )
        contenido = contexto(
            request, "Resumen",
            descripcion="Cuánto se usa la plataforma, qué resultados da y qué requiere atención.",
            datos=datos, actuales=actuales, g_linea=g_linea, g_apiladas=g_apiladas,
            composicion=graficos.composicion(
                [{"clave": r["clave"], "texto": r["texto"], "cantidad": r["cantidad"]}
                 for r in datos["resultados"]]
                + [{"clave": "sin", "texto": "Sin nivel", "cantidad": datos["actual"]["sin_nivel"]}]
            ),
            barras_tipo=graficos.horizontales(datos["por_tipo"]),
            barras_entidades=graficos.horizontales(
                datos["entidades"], etiqueta="marca_suplantada", cantidad="consultas"),
            incompleto=datos["incompleto"],
            **contexto_filtros(formulario, filtros_, ("tipo",), ("departamento",)),
        )
    return responder(request, "consola/resumen.html", contenido, medicion)


def informe(request):
    """El resumen en una página para imprimir o guardar como PDF desde el navegador."""
    exigir(request)
    with medir() as medicion:
        _, filtros_ = filtros.leer(request.GET)
        # La misma entrada de caché que el resumen con esos filtros.
        datos = en_cache("resumen", filtros_, lambda: metricas.resumen(filtros_), medicion)
        contenido = contexto(
            request, "Informe del período", datos=datos, filtros=filtros_,
            amenazas=metricas.amenazas(filtros_), pendientes=metricas.pendientes(),
            generado=timezone.localtime(), definiciones=diccionario.METRICAS,
            g_linea=graficos.linea(datos["dias"], clave="total", anterior="anterior"),
            incompleto=datos["incompleto"],
        )
    return responder(request, "consola/informe.html", contenido, medicion)


# --- Explorador ---------------------------------------------------------------------------


def _columnas(request) -> list[str]:
    pedidas = [c for c in request.GET.getlist("col") if c in dict((c, t) for c, t, _ in COLUMNAS)]
    return pedidas or [c for c, _, defecto in COLUMNAS if defecto]


def explorador(request):
    exigir(request)
    with medir() as medicion:
        formulario, filtros_ = filtros.leer(request.GET)
        orden = request.GET.get("orden", "-fecha")
        if orden.lstrip("-") not in ORDENABLES.values():
            orden = "-fecha"
        por_pagina = int(request.GET.get("por_pagina") or 50)
        por_pagina = por_pagina if por_pagina in POR_PAGINA else 50
        consulta = metricas.explorador(
            filtros_, orden, puede_ver_direcciones=puede_ver_direcciones(request))
        paginador = Paginator(consulta, por_pagina)
        pagina = paginador.get_page(request.GET.get("pagina"))
        columnas = _columnas(request)
        filas = [_fila(analisis) for analisis in pagina.object_list]
        base = filtros_.parametros()
        extra = {"orden": orden, "por_pagina": por_pagina}
        encabezados = []
        for clave, titulo, _ in COLUMNAS:
            if clave not in columnas:
                continue
            campo = ORDENABLES.get(clave)
            sentido = ""
            enlace = ""
            if campo:
                actual = orden.lstrip("-") == campo
                sentido = ("descending" if orden.startswith("-") else "ascending") if actual else ""
                nuevo = campo if actual and orden.startswith("-") else f"-{campo}"
                enlace = urlencode({**base, **extra, "orden": nuevo}, doseq=True) + "".join(
                    f"&col={c}" for c in columnas)
            encabezados.append({"clave": clave, "titulo": titulo, "enlace": enlace,
                                "sentido": sentido, "numero": clave in ("puntaje", "cobertura",
                                                                         "enlaces", "reportes")})
        pie = urlencode({**base, **extra}) + "".join(f"&col={c}" for c in columnas)
        contenido = contexto(
            request, "Explorador de análisis",
            descripcion="Cada consulta con su resultado. Combina filtros, ordena y abre el "
                        "detalle de un análisis.",
            pagina=pagina, filas=filas, columnas=columnas, encabezados=encabezados,
            todas_las_columnas=COLUMNAS, enlace_paginas=pie, orden=orden,
            por_pagina=por_pagina, opciones_por_pagina=POR_PAGINA,
            exportar=filtros_.enlace(),
            **contexto_filtros(formulario, filtros_, ("tipo", "origen", "nivel", "estado", "q"),
                               (*MAS_COMUNES, "web", "con_qr")),
        )
    return responder(request, "consola/explorador.html", contenido, medicion)


def _fila(analisis: Analisis) -> dict:
    direccion = analisis.direccion_recibida
    minima = url_para_guardar(direccion.url) if direccion else analisis.url
    return {
        "a": analisis,
        "tipo": etiquetas.TIPOS.get(analisis.tipo_entrada, analisis.tipo_entrada),
        "derivado": analisis.origen_id is not None,
        "estado": etiquetas.nombre(etiquetas.ESTADOS, analisis.estado),
        "modalidad": etiquetas.MODALIDAD.get(analisis.modalidad, ""),
        "direccion": minima,
    }


def detalle(request, pk):
    exigir(request)
    with medir() as medicion:
        analisis = get_object_or_404(
            Analisis.objects.select_related("direccion_recibida", "direccion_final", "origen"),
            pk=pk,
        )
        ver = puede_ver_direcciones(request)
        contenido = contexto(
            request, f"Análisis n.° {analisis.pk}",
            a=analisis, d=detalle_de_analisis.armar(analisis, ver_direcciones=ver),
            hijos=list(analisis.enlaces.select_related("direccion_recibida").order_by("id")),
            reportes=list(ReporteDesacuerdo.objects.filter(analisis=analisis).order_by("-fecha")),
            campana=ObservacionCampana.objects.filter(analisis=analisis).select_related(
                "campana").first(),
            volver=request.GET.get("volver", ""),
        )
    return responder(request, "consola/detalle.html", contenido, medicion)


# --- Secciones ----------------------------------------------------------------------------


def _seccion(request, *, seccion, titulo, descripcion, plantilla, calcular, campos=("nivel",),
             mas=("marca", "dominio"), por_defecto=None, guardar=True, **extra):
    exigir(request)
    with medir() as medicion:
        formulario, filtros_ = filtros.leer(request.GET, **(por_defecto or {}))
        if guardar:
            datos = en_cache(seccion, filtros_, lambda: calcular(filtros_), medicion)
        else:
            datos = calcular(filtros_)
        contenido = contexto(
            request, titulo, descripcion=descripcion, datos=datos,
            **contexto_filtros(formulario, filtros_, campos, mas, ocultar=("tipo", "origen")),
            **{clave: valor(datos, filtros_) if callable(valor) else valor
               for clave, valor in extra.items()},
        )
    return responder(request, plantilla, contenido, medicion)


def _enlace_dia_nivel(filtros_, **fijos):
    return lambda dia, nivel: filtros_.enlace(desde=dia, hasta=dia, nivel=nivel, **fijos)


def direcciones(request):
    return _seccion(
        request, seccion="direcciones", titulo="Direcciones",
        descripcion="Las webs y direcciones que llegan a analizarse: exactas, por patrón y por "
                    "dominio, con sus redirecciones y acortadores.",
        plantilla="consola/direcciones.html", calcular=metricas.direcciones,
        campos=("nivel", "estado"), mas=("marca", "dominio", "cache"),
        g_apiladas=lambda datos, f: graficos.apiladas(
            datos["dias"], unidad="enlaces",
            enlace=_enlace_dia_nivel(datos["filtros"], origen="todos")),
        barras_entidades=lambda datos, f: graficos.horizontales(
            datos["entidades"], etiqueta="marca_suplantada", cantidad="consultas"),
    )


def qr(request):
    return _seccion(
        request, seccion="qr", titulo="Códigos QR",
        descripcion="Consultas que eran un QR, capturas que traían uno y a dónde llevaban.",
        plantilla="consola/qr.html", calcular=metricas.qr, campos=("nivel", "estado"), mas=(),
        g_apiladas=lambda datos, f: graficos.apiladas(
            datos["dias"], enlace=_enlace_dia_nivel(f, tipo="qr")),
        barras_tipos=lambda datos, f: graficos.horizontales(datos["tipos"]),
    )


def capturas(request):
    return _seccion(
        request, seccion="capturas", titulo="Capturas e imágenes",
        descripcion="Qué llega en las capturas, cuántas se pudieron leer y cómo funcionó el "
                    "modelo local. Las imágenes no se guardan: todo sale de códigos.",
        plantilla="consola/capturas.html", calcular=metricas.capturas,
        campos=("nivel", "estado"), mas=("marca",),
        g_apiladas=lambda datos, f: graficos.apiladas(
            datos["dias"], enlace=_enlace_dia_nivel(f, tipo="captura")),
    )


def textos(request):
    return _seccion(
        request, seccion="textos", titulo="Textos y mensajes",
        descripcion="Qué piden y cómo presionan los mensajes que llegan. Los textos no se "
                    "guardan: se cuentan las categorías que encontraron las reglas.",
        plantilla="consola/textos.html", calcular=metricas.textos,
        campos=("nivel", "estado"), mas=("marca",),
        g_apiladas=lambda datos, f: graficos.apiladas(
            datos["dias"], enlace=_enlace_dia_nivel(f, tipo="texto")),
    )


def guia(request):
    return _seccion(
        request, seccion="guia", titulo="Guía personalizada",
        descripcion="Cuánto se usa la guía del caso y de dónde sale su redacción. Son totales "
                    "por día: no se guardan respuestas ni se sigue a nadie.",
        plantilla="consola/guia.html", calcular=metricas.guia, campos=(), mas=(), guardar=False,
        g_linea=lambda datos, f: graficos.linea(datos["dias"], clave="aperturas",
                                                unidad="aperturas"),
    )


def amenazas(request):
    return _seccion(
        request, seccion="amenazas", titulo="Amenazas y entidades",
        descripcion="Qué entidades se imitan, qué campañas siguen activas y qué concluyó el "
                    "equipo al revisar.",
        plantilla="consola/amenazas.html", calcular=metricas.amenazas, campos=(), mas=(),
        guardar=False,
        barras_entidades=lambda datos, f: graficos.horizontales(
            datos["entidades"], etiqueta="marca_suplantada", cantidad="consultas"),
        barras_modalidades=lambda datos, f: graficos.horizontales(datos["modalidades"]),
    )


def operacion(request):
    exigir(request)
    with medir() as medicion:
        formulario, filtros_ = filtros.leer(request.GET)
        datos = metricas.operacion(filtros_)
        contenido = contexto(
            request, "Operación y consumo",
            descripcion="Si las fuentes y el modelo responden, cuánto tarda cada análisis y "
                        "cuánto se gasta de cada cuota.",
            datos=datos,
            **contexto_filtros(formulario, filtros_, (), ()),
        )
    return responder(request, "consola/operacion.html", contenido, medicion)


# --- Administración -----------------------------------------------------------------------


def catalogo(request):
    exigir_administrador(request)
    from . import catalogo as resumen_catalogo

    with medir() as medicion:
        contenido = contexto(
            request, "Catálogo",
            descripcion="Marcas, dominios oficiales y canales que usa el motor y la guía. "
                        "Los cambios se aprueban con el TOTP de otro administrador.",
            datos=resumen_catalogo.resumen(),
        )
    return responder(request, "consola/catalogo.html", contenido, medicion)


def auditoria(request):
    exigir_administrador(request)
    with medir() as medicion:
        tipo = request.GET.get("tipo", "")
        tipo = tipo if tipo in TipoEvento.values else ""
        _, filtros_ = filtros.leer(
            {k: v for k, v in request.GET.items() if k in ("desde", "hasta", "rango")})
        consulta = EventoAuditoria.objects.filter(
            fecha__gte=filtros_.periodo.inicio, fecha__lt=filtros_.periodo.fin,
        ).select_related("usuario")
        if tipo:
            consulta = consulta.filter(tipo=tipo)
        usuario = request.GET.get("usuario", "")
        if usuario.isdigit():
            consulta = consulta.filter(usuario_id=int(usuario))
        conteo = dict(EventoAuditoria.objects.filter(
            fecha__gte=filtros_.periodo.inicio, fecha__lt=filtros_.periodo.fin,
        ).order_by().values_list("tipo").annotate(c=Count("id")))
        pagina = Paginator(consulta, 50).get_page(request.GET.get("pagina"))
        parametros = {"desde": filtros_.desde.isoformat(), "hasta": filtros_.hasta.isoformat()}
        if tipo:
            parametros["tipo"] = tipo
        if usuario.isdigit():
            parametros["usuario"] = usuario
        contenido = contexto(
            request, "Auditoría",
            descripcion="Inicios de sesión, bloqueos, decisiones, cambios y exportaciones. "
                        "Nadie la edita ni la borra desde la consola.",
            pagina=pagina, filtros=filtros_, tipo=tipo, tipos=[
                {"valor": t.value, "texto": t.label, "cantidad": conteo.get(t.value, 0)}
                for t in TipoEvento],
            enlace_paginas=urlencode(parametros), usuario=usuario,
        )
    return responder(request, "consola/auditoria.html", contenido, medicion)


def tecnico(request):
    """La lista de modelos del admin de Django, para lo que la consola no tiene pantalla."""
    exigir_administrador(request)
    with medir() as medicion:
        contenido = contexto(
            request, "Administración técnica",
            descripcion="Los formularios del admin de Django que sigue usando la consola. "
                        "Exigen la misma sesión con TOTP y los mismos permisos.",
            app_list=admin.site.get_app_list(request),
        )
    return responder(request, "consola/tecnico.html", contenido, medicion)


DIAS = DIAS_POR_DEFECTO
