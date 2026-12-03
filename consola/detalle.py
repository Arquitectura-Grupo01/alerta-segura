"""Lo que muestra el detalle de un análisis, en palabras y con cada dirección por separado.

Una misma consulta tiene hasta cinco formas de su dirección y no son intercambiables:
- recibida: lo que pegó la persona o salió de la imagen o el texto, tal cual;
- solicitada: la que pidió el servidor (sin usuario, sin fragmento, con todos sus parámetros);
- normalizada: la clave de la caché (además sin parámetros de rastreo como utm_ o fbclid);
- forma mínima: la normalizada con valores, números largos y códigos cambiados por [DATO];
- final: donde terminó después de las redirecciones o, si no respondió, la última intentada.
La recibida y la final solo existen desde el 3 de diciembre de 2026 y solo las ve quien tiene
el permiso de direcciones completas. Las demás formas se calculan de la recibida.
"""

from analisis.models import Analisis
from analisis.normalizacion import URLInvalida, normalizar
from analisis.orquestador import estados_de
from core.enmascarado import url_para_guardar

from . import etiquetas

FECHA_DIRECCIONES = "3 de diciembre de 2026"


def _formas(analisis: Analisis, ver: bool) -> dict:
    recibida = analisis.direccion_recibida
    final = analisis.direccion_final
    formas = {
        "guardada": bool(recibida),
        "recibida": recibida.url if recibida and ver else "",
        "recibida_recortada": bool(recibida and recibida.recortada),
        "final": final.url if final and ver else "",
        "final_recortada": bool(final and final.recortada),
        "final_alcanzado": (analisis.contenido or {}).get("acceso") == "accesible",
        "id_recibida": recibida.pk if recibida else None,
        "id_final": final.pk if final else None,
        "solicitada": "",
        "normalizada": "",
        "minima": analisis.url,
        "patron": (recibida.patron if recibida else "") or analisis.patron_ruta,
        "huella": analisis.huella_url or (recibida.huella_normalizada if recibida else ""),
        "misma_final": bool(recibida and final and recibida.pk == final.pk),
    }
    if recibida:
        try:
            enlace = normalizar(recibida.url)
        except URLInvalida:
            enlace = None
        if enlace is not None:
            formas["minima"] = url_para_guardar(enlace.url)
            if ver:
                formas["solicitada"] = enlace.url_con_parametros
                formas["normalizada"] = enlace.url
    return formas


def armar(analisis: Analisis, *, ver_direcciones: bool) -> dict:
    senales = analisis.senales or {}
    contenido = analisis.contenido if isinstance(analisis.contenido, dict) else {}
    modelo = contenido.get("modelo") or {}
    fuentes = [
        {"titulo": titulo, "estado": estado,
         "texto": etiquetas.nombre(etiquetas.ESTADOS_FUENTE, estado)}
        for titulo, estado in estados_de(analisis.fuentes or [])
    ]
    return {
        "tipo": etiquetas.TIPOS_LARGOS.get(analisis.tipo_entrada, analisis.tipo_entrada),
        "estado": etiquetas.nombre(etiquetas.ESTADOS, analisis.estado),
        "formas": _formas(analisis, ver_direcciones) if analisis.tipo_entrada == "enlace" else None,
        "fecha_direcciones": FECHA_DIRECCIONES,
        "heuristicas": [etiquetas.nombre(etiquetas.HEURISTICAS, c)
                        for c in senales.get("heuristicas") or []],
        "reglas": [etiquetas.nombre(etiquetas.REGLAS, c) for c in analisis.reglas or []],
        "edad_dias": senales.get("edad_dias"),
        "fuentes": fuentes,
        "acceso": etiquetas.nombre(etiquetas.ACCESOS, contenido.get("acceso"))
        if contenido.get("acceso") else "",
        "codigo_http": contenido.get("codigo_http"),
        "plataforma": contenido.get("plataforma") or "",
        "pagina": contenido.get("pagina") or [],
        "oficial": contenido.get("oficial") or "",
        "categorias": [etiquetas.nombre(etiquetas.CATEGORIAS, c)
                       for c in contenido.get("categorias") or []],
        "patrones": [etiquetas.nombre(etiquetas.PATRONES, c)
                     for c in contenido.get("patrones") or []],
        "marcas": contenido.get("marcas") or [],
        "qr": [etiquetas.nombre(etiquetas.TIPOS_QR, c) for c in contenido.get("qr") or []],
        "qr_abre_app": bool(contenido.get("qr_abre_app")),
        "sin_analizar": contenido.get("enlaces_sin_analizar") or 0,
        "aporte_modelo": contenido.get("aporte_modelo"),
        "modelo": {
            "estado": etiquetas.nombre(etiquetas.ESTADOS_MODELO, modelo.get("estado"))
            if modelo else "",
            "tipo": etiquetas.nombre(etiquetas.TIPOS_IMAGEN, modelo.get("tipo"))
            if modelo.get("tipo") else "",
            "indicadores": [etiquetas.nombre(etiquetas.INDICADORES, c)
                            for c in modelo.get("indicadores") or []],
            "segundos": modelo.get("segundos"),
            "nombre": modelo.get("nombre") or "",
        },
        "modalidad": etiquetas.MODALIDAD.get(analisis.modalidad, analisis.modalidad),
    }
