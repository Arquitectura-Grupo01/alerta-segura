"""Exportaciones de la consola: CSV para analizar y XLSX para trabajar en Excel.

Respetan los mismos filtros que el explorador y su permiso. Cada archivo dice el período, la
zona horaria, cuándo se generó y con qué filtros. Ninguno trae imágenes, textos de la persona,
respuestas de proveedores ni secretos.

- Una celda que empieza con =, +, -, @, tabulación o retorno lleva un apóstrofo en el CSV,
  para que Excel no la ejecute como fórmula. El XLSX escribe todo texto como texto.
- La dirección completa (recibida y final) solo sale si se pide con `direcciones=1` y la
  cuenta tiene el permiso; esa descarga deja un evento en la auditoría.
- Hay un tope de filas: más allá se pide acotar el período. El XLSX se arma en un archivo
  temporal sin nombre que el sistema borra al cerrarlo, también si la descarga se corta.
"""

import csv
import tempfile
from datetime import datetime

from django.contrib import messages
from django.http import FileResponse, StreamingHttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

from analisis.models import PERMISO_DIRECCION, Analisis
from analisis.orquestador import estados_de
from core.auditoria import registrar_evento
from core.enmascarado import url_para_guardar
from core.models import TipoEvento

from . import diccionario, etiquetas, filtros, metricas
from .periodo import LIMA
from .vistas import exigir

MAX_FILAS_CSV = 250_000
MAX_FILAS_XLSX = 50_000
INICIOS_DE_FORMULA = ("=", "+", "-", "@", "\t", "\r")
ZONA = "America/Lima (UTC-5)"

COLUMNAS = (
    ("id", "N.° de análisis", "Identificador interno de la fila."),
    ("fecha", "Fecha (hora de Lima)", "Cuándo llegó la consulta."),
    ("tipo", "Tipo", "Enlace, captura, código QR o texto."),
    ("fila", "Fila", "Consulta de la persona o enlace sacado de un contenido."),
    ("consulta", "N.° de consulta", "La consulta a la que pertenece la fila. Agrupa los "
                                    "enlaces derivados con su captura, QR o texto."),
    ("resultado", "Resultado", "Nivel que vio la persona. «Sin nivel» si no se pudo evaluar."),
    ("estado", "Estado del análisis", "Completo, parcial, sin relación, sin acceso..."),
    ("puntaje", "Puntaje", "De 0 a 100, según la versión de reglas."),
    ("cobertura", "Cobertura", "Porcentaje de señales que se pudieron revisar."),
    ("web", "Web de destino", "Dominio donde terminó el enlace."),
    ("web_origen", "Web del enlace pegado", "Dominio del enlace recibido si es otro."),
    ("redirecciones", "Redirecciones", "Saltos seguidos hasta el destino."),
    ("direccion", "Dirección (forma mínima)",
     "La dirección normalizada con valores y códigos cambiados por [DATO]."),
    ("patron", "Patrón de ruta", "Forma de la ruta sin tramos que identifiquen a alguien."),
    ("entidad", "Entidad suplantada", "Marca del catálogo que imita."),
    ("modalidad", "Modalidad", "Pista de la modalidad por las palabras de la dirección."),
    ("cache", "Desde la caché", "Sí si el resultado se reutilizó sin consultar fuentes."),
    ("version", "Versión de reglas", "Versión del motor que calculó el nivel."),
    ("reglas", "Reglas activadas", "Pisos del motor que se activaron."),
    ("senales", "Señales de la dirección", "Heurísticas que encontró el análisis."),
    ("fuentes", "Fuentes con detección o sospecha", "Solo el estado, nunca la respuesta."),
    ("categorias", "Categorías del texto", "Lo que encontraron las reglas en el texto."),
    ("qr", "Tipos de QR", "Enlace, pago o texto."),
    ("modelo", "Estado del modelo local", "Si el modelo leyó la imagen o el texto."),
)
COLUMNAS_DIRECCION = (
    ("recibida", "Dirección recibida (completa)",
     "Tal como llegó. Puede traer datos de una víctima: no la compartas fuera del equipo."),
    ("final", "Destino final (completo)",
     "Donde terminó el enlace o la última dirección que se intentó."),
)


def _celda(valor) -> str:
    """Texto seguro para una hoja de cálculo: sin fórmulas (inyección de CSV)."""
    texto = "" if valor is None else str(valor)
    if texto.startswith(INICIOS_DE_FORMULA):
        return "'" + texto
    return texto


def _consulta(request):
    _, filtros_ = filtros.leer(request.GET)
    consulta = filtros.aplicar(
        Analisis.objects.all(), filtros_,
        puede_ver_direcciones=request.user.has_perm(PERMISO_DIRECCION),
    ).select_related("direccion_recibida", "direccion_final").order_by("fecha", "id")
    return filtros_, consulta


def _con_direcciones(request) -> bool:
    return request.GET.get("direcciones") == "1" and request.user.has_perm(PERMISO_DIRECCION)


def _columnas(con_direcciones: bool):
    return COLUMNAS + (COLUMNAS_DIRECCION if con_direcciones else ())


def _valores(analisis: Analisis, con_direcciones: bool) -> dict:
    contenido = analisis.contenido if isinstance(analisis.contenido, dict) else {}
    recibida = analisis.direccion_recibida
    final = analisis.direccion_final
    fuentes = [f"{t}: {etiquetas.nombre(etiquetas.ESTADOS_FUENTE, e)}"
               for t, e in estados_de(analisis.fuentes or [])
               if e in ("deteccion", "sospecha", "no_concluyente")]
    modelo = (contenido.get("modelo") or {}).get("estado")
    fila = {
        "id": analisis.pk,
        "fecha": timezone.localtime(analisis.fecha, LIMA).replace(tzinfo=None),
        "tipo": etiquetas.TIPOS.get(analisis.tipo_entrada, analisis.tipo_entrada),
        "fila": "Enlace derivado" if analisis.origen_id else "Consulta",
        "consulta": analisis.origen_id or analisis.pk,
        "resultado": etiquetas.NIVELES.get(analisis.nivel, "Sin nivel"),
        "estado": etiquetas.nombre(etiquetas.ESTADOS, analisis.estado),
        "puntaje": analisis.puntaje,
        "cobertura": round(analisis.cobertura, 1),
        "web": analisis.dominio,
        "web_origen": analisis.dominio_origen,
        "redirecciones": analisis.redirecciones,
        "direccion": url_para_guardar(recibida.url) if recibida else analisis.url,
        "patron": (recibida.patron if recibida else "") or analisis.patron_ruta,
        "entidad": analisis.marca_suplantada,
        "modalidad": etiquetas.MODALIDAD.get(analisis.modalidad, analisis.modalidad),
        "cache": "Sí" if analisis.desde_cache else "No",
        "version": analisis.version_reglas,
        "reglas": "; ".join(etiquetas.nombre(etiquetas.REGLAS, c) for c in analisis.reglas or []),
        "senales": "; ".join(etiquetas.nombre(etiquetas.HEURISTICAS, c)
                             for c in (analisis.senales or {}).get("heuristicas") or []),
        "fuentes": "; ".join(fuentes),
        "categorias": "; ".join(etiquetas.nombre(etiquetas.CATEGORIAS, c)
                                for c in contenido.get("categorias") or []),
        "qr": "; ".join(etiquetas.nombre(etiquetas.TIPOS_QR, c) for c in contenido.get("qr") or []),
        "modelo": etiquetas.nombre(etiquetas.ESTADOS_MODELO, modelo) if modelo else "",
    }
    if con_direcciones:
        fila["recibida"] = recibida.url if recibida else ""
        fila["final"] = final.url if final else ""
    return fila


def _demasiadas(request, total: int, maximo: int):
    messages.error(
        request,
        f"La descarga tendría {total} filas y el máximo es {maximo}. Acorta el período o "
        "agrega filtros.",
    )
    return redirect(f"{reverse('admin:consola_explorador')}?{request.GET.urlencode()}")


def _auditar(request, formato: str, filas: int, con_direcciones: bool, filtros_) -> None:
    registrar_evento(
        TipoEvento.EXPORTACION, usuario=request.user, objeto="consola.exportar",
        motivo="Exportación con direcciones completas" if con_direcciones else "Exportación",
        detalle={"formato": formato, "filas": filas,
                 "direcciones_completas": con_direcciones,
                 "desde": filtros_.desde.isoformat(), "hasta": filtros_.hasta.isoformat()},
    )


def _nombre(filtros_, extension: str) -> str:
    return f"alerta-segura_analisis_{filtros_.desde:%Y%m%d}-{filtros_.hasta:%Y%m%d}.{extension}"


def _encabezado(request, filtros_, con_direcciones: bool) -> list[tuple[str, str]]:
    activos = "; ".join(f"{n}: {v}" for n, v in filtros_.activos) or "ninguno"
    return [
        ("Período", f"{filtros_.desde:%Y-%m-%d} a {filtros_.hasta:%Y-%m-%d}"),
        ("Zona horaria", ZONA),
        ("Generado", timezone.localtime(timezone.now(), LIMA).strftime("%Y-%m-%d %H:%M")),
        ("Generado por", request.user.get_username()),
        ("Filtros", activos),
        ("Filas", dict(filtros.ORIGENES)[filtros_.origen]),
        ("Direcciones completas", "Sí" if con_direcciones else "No (forma mínima)"),
    ]


class _Eco:
    """Archivo falso para csv.writer: devuelve la línea en lugar de guardarla."""

    def write(self, linea):
        return linea


def _filas_csv(request, filtros_, consulta, con_direcciones: bool):
    escritor = csv.writer(_Eco())
    columnas = _columnas(con_direcciones)
    yield "﻿"
    for clave, valor in _encabezado(request, filtros_, con_direcciones):
        yield escritor.writerow([f"# {clave}", _celda(valor)])
    yield escritor.writerow([titulo for _, titulo, _ in columnas])
    for analisis in consulta.iterator(chunk_size=2000):
        valores = _valores(analisis, con_direcciones)
        valores["fecha"] = valores["fecha"].strftime("%Y-%m-%d %H:%M")
        yield escritor.writerow([_celda(valores[clave]) for clave, _, _ in columnas])


def csv_view(request):
    exigir(request)
    filtros_, consulta = _consulta(request)
    total = consulta.count()
    if total > MAX_FILAS_CSV:
        return _demasiadas(request, total, MAX_FILAS_CSV)
    con_direcciones = _con_direcciones(request)
    _auditar(request, "csv", total, con_direcciones, filtros_)
    respuesta = StreamingHttpResponse(
        _filas_csv(request, filtros_, consulta, con_direcciones),
        content_type="text/csv; charset=utf-8",
    )
    respuesta["Content-Disposition"] = f'attachment; filename="{_nombre(filtros_, "csv")}"'
    respuesta["Cache-Control"] = "no-store"
    return respuesta


def xlsx_view(request):
    import xlsxwriter

    exigir(request)
    filtros_, consulta = _consulta(request)
    total = consulta.count()
    if total > MAX_FILAS_XLSX:
        return _demasiadas(request, total, MAX_FILAS_XLSX)
    con_direcciones = _con_direcciones(request)
    columnas = _columnas(con_direcciones)
    resumen = metricas.resumen(filtros_)
    archivo = tempfile.TemporaryFile(suffix=".xlsx")
    libro = xlsxwriter.Workbook(archivo, {
        "constant_memory": True, "strings_to_formulas": False, "strings_to_urls": False,
        "strings_to_numbers": False, "default_date_format": "yyyy-mm-dd hh:mm",
    })
    negrita = libro.add_format({"bold": True})
    titulo = libro.add_format({"bold": True, "font_size": 14})
    fecha = libro.add_format({"num_format": "yyyy-mm-dd hh:mm"})
    dia_formato = libro.add_format({"num_format": "yyyy-mm-dd"})

    hoja = libro.add_worksheet("Resumen")
    hoja.set_column(0, 0, 34)
    hoja.set_column(1, 3, 18)
    fila = 0
    hoja.write_string(fila, 0, "Alerta Segura: análisis exportados", titulo)
    fila += 2
    for clave, valor in _encabezado(request, filtros_, con_direcciones):
        hoja.write_string(fila, 0, clave, negrita)
        hoja.write_string(fila, 1, str(valor))
        fila += 1
    fila += 1
    hoja.write_string(fila, 0, "Cifra", negrita)
    hoja.write_string(fila, 1, "Período", negrita)
    hoja.write_string(fila, 2, "Período anterior", negrita)
    fila += 1
    nombres = (("consultas", "Consultas recibidas"), ("con_nivel", "Consultas con resultado"),
               ("riesgo", "Peligroso o Peligro alto"), ("sin_nivel", "Sin nivel"),
               ("derivados", "Enlaces derivados"), ("enlaces", "Enlaces analizados"),
               ("enlaces_cache", "Enlaces desde la caché"))
    for clave, nombre in nombres:
        hoja.write_string(fila, 0, nombre)
        hoja.write_number(fila, 1, resumen["actual"][clave])
        hoja.write_number(fila, 2, resumen["anterior"][clave])
        fila += 1
    fila += 1
    hoja.write_string(fila, 0, "Resultado (consultas)", negrita)
    hoja.write_string(fila, 1, "Cantidad", negrita)
    fila += 1
    for resultado in resumen["resultados"]:
        hoja.write_string(fila, 0, resultado["texto"])
        hoja.write_number(fila, 1, resultado["cantidad"])
        fila += 1
    hoja.write_string(fila, 0, "Sin nivel")
    hoja.write_number(fila, 1, resumen["actual"]["sin_nivel"])
    fila += 2
    hoja.write_string(fila, 0, "Las cifras de esta hoja cuentan consultas de la persona. "
                               "La hoja Análisis trae las filas que eligieron los filtros.")

    hoja = libro.add_worksheet("Análisis")
    for posicion, (_, nombre, _) in enumerate(columnas):
        hoja.write_string(0, posicion, nombre, negrita)
        hoja.set_column(posicion, posicion, 22)
    for numero, analisis in enumerate(consulta.iterator(chunk_size=2000), start=1):
        valores = _valores(analisis, con_direcciones)
        for posicion, (clave, _, _) in enumerate(columnas):
            valor = valores[clave]
            if isinstance(valor, datetime):
                hoja.write_datetime(numero, posicion, valor, fecha)
            elif isinstance(valor, (int, float)) and not isinstance(valor, bool):
                hoja.write_number(numero, posicion, valor)
            elif valor is None:
                hoja.write_blank(numero, posicion, None)
            else:
                hoja.write_string(numero, posicion, str(valor))

    hoja = libro.add_worksheet("Por día")
    for posicion, nombre in enumerate(("Día", "Consultas", "Seguro", "Ten cuidado", "Peligroso",
                                       "Peligro alto", "Sin nivel", "Período anterior")):
        hoja.write_string(0, posicion, nombre, negrita)
    for numero, dia in enumerate(resumen["dias"], start=1):
        hoja.write_datetime(numero, 0, datetime.combine(dia["dia"], datetime.min.time()),
                            dia_formato)
        hoja.write_number(numero, 1, dia["total"])
        for posicion, cantidad in enumerate(dia["niveles"], start=2):
            hoja.write_number(numero, posicion, cantidad)
        hoja.write_number(numero, 6, dia["sin_nivel"])
        hoja.write_number(numero, 7, dia["anterior"])

    hoja = libro.add_worksheet("Definiciones")
    hoja.set_column(0, 0, 30)
    hoja.set_column(1, 6, 45)
    for posicion, nombre in enumerate(("Columna o cifra", "Qué es", "Fuente", "Unidad",
                                       "Fórmula", "Denominador", "Límites")):
        hoja.write_string(0, posicion, nombre, negrita)
    numero = 1
    for _, nombre, descripcion in columnas:
        hoja.write_string(numero, 0, nombre)
        hoja.write_string(numero, 1, descripcion)
        numero += 1
    for metrica in diccionario.METRICAS:
        for posicion, valor in enumerate((metrica.nombre, metrica.pregunta, metrica.fuente,
                                          metrica.unidad, metrica.formula, metrica.denominador,
                                          metrica.limitaciones)):
            hoja.write_string(numero, posicion, valor)
        numero += 1
    libro.close()
    _auditar(request, "xlsx", total, con_direcciones, filtros_)
    archivo.seek(0)
    respuesta = FileResponse(
        archivo, as_attachment=True, filename=_nombre(filtros_, "xlsx"),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    respuesta["Cache-Control"] = "no-store"
    return respuesta
