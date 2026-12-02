"""Orquestador de capturas, códigos QR y textos (tareas 42, 43, 44 y 51).

Una imagen pasa por tres lecturas independientes: zxing-cpp decodifica sus QR, el modelo
local transcribe su texto y marca indicadores, y las reglas propias del texto buscan las
frases de estafa. Los enlaces salen del QR o de la transcripción con reglas propias, nunca
de lo que el modelo diga que son enlaces, y cada uno pasa por el análisis de enlaces
completo, con su caché. El nivel final es el más alto entre el del texto y el de cada
enlace.

Qué se guarda: una fila de `Analisis` con códigos y cantidades, la huella del texto
enmascarado y los enlaces como filas propias con `origen`. La imagen y el texto no se
guardan. Lo que la página muestra y puede tener datos (citas de la imagen y lo que trae
un QR, ya enmascarados) vive 24 h en la caché técnica, como el detalle de las fuentes.
"""

import logging
import time
from dataclasses import asdict

from django.core.cache import caches
from django.db import transaction
from django.utils import timezone

from analisis import modelo, qr
from analisis.huella import simhash
from analisis.imagen import preparar
from analisis.models import Analisis
from analisis.normalizacion import URLInvalida, normalizar
from analisis.orquestador import Ocupado, analizar_enlace
from analisis.texto import ResultadoTexto, analizar_texto, extraer_enlaces
from catalogo.models import DominioOficial
from core.enmascarado import enmascarar
from motor.contenido import Contenido, EnlaceVisto
from motor.riesgo import (
    Nivel,
    Senales,
    Veredicto,
    VersionReglas,
    calcular,
    nivel_de_contenido,
)
from motor.versiones import version, version_activa

logger = logging.getLogger(__name__)

MAXIMO_ENLACES = 3
# Después de este tiempo desde que empezó el análisis no se empieza otro enlace: los que
# faltan quedan sin revisar y el resultado no puede ser Seguro. El primero siempre se
# revisa. Así una imagen cabe en el plazo de Gunicorn (scripts/entrypoint.sh).
PRESUPUESTO_ENLACES_SEGUNDOS = 30
# Una imagen con pocas palabras y un QR es un código QR; con más, una captura que lo trae.
PALABRAS_DE_UN_QR = 12
LARGO_TEXTO = 5000
LARGO_EXTRACTO = 600
LARGO_QR_VISIBLE = 300
VIGENCIA_VISIBLE_SEGUNDOS = 24 * 60 * 60

CAPTURA = Analisis.Tipo.CAPTURA
QR = Analisis.Tipo.QR
TEXTO = Analisis.Tipo.TEXTO


def analizar_imagen(datos: bytes, departamento: str = "") -> Analisis:
    """Analiza una captura o un QR. Lanza `analisis.imagen.ImagenInvalida` si no sirve.

    `datos` son los bytes de la imagen en memoria: nada se escribe en disco aquí.
    `departamento` es el estimado de la IP de la persona; la IP no llega aquí.
    """
    inicio = time.monotonic()
    imagen = preparar(datos)
    codigos = qr.leer_codigos(imagen.para_qr)
    revision = modelo.revisar_imagen(imagen.para_modelo)
    texto = revision.transcripcion if revision.estado == modelo.OK else ""
    pocas_palabras = len(texto.split()) < PALABRAS_DE_UN_QR
    tipo = QR if codigos and pocas_palabras else CAPTURA
    enlaces_qr = [codigo.texto for codigo in codigos if codigo.tipo == qr.ENLACE]
    return _analizar(tipo, texto, enlaces_qr, codigos, revision, inicio, departamento)


def analizar_mensaje(texto: str, departamento: str = "") -> Analisis:
    """Analiza el texto de un mensaje pegado. El largo ya lo validó la vista."""
    return _analizar(
        TEXTO, texto[:LARGO_TEXTO], [], (), None, time.monotonic(), departamento
    )


def _analizar(tipo, texto, enlaces_qr, codigos, revision, inicio, departamento) -> Analisis:
    # La misma versión para el texto y para sus enlaces, leída una vez.
    reglas_activas = version_activa()
    marcas = marcas_del_catalogo()
    reglas = analizar_texto(texto, marcas) if texto.strip() else None
    direcciones = list(dict.fromkeys([*enlaces_qr, *(extraer_enlaces(texto) if texto else ())]))
    hijos, sin_analizar = _analizar_enlaces(direcciones, inicio, departamento)
    marcas_vistas, valor_marca = _marcas(reglas, revision, marcas, hijos)

    senales = _senales(tipo, reglas, revision, valor_marca)
    aporte = revision.aporte if revision is not None else 0
    contenido = {
        "tipo": tipo,
        "hay_texto": reglas is not None,
        "categorias": list(reglas.categorias) if reglas else [],
        "patrones": list(reglas.patrones) if reglas else [],
        "marcas": marcas_vistas,
        "constancia_de_pago": bool(reglas and reglas.constancia_de_pago)
        or bool(revision and "comprobante_de_pago" in revision.codigos),
        "telefonos": reglas.telefonos if reglas else 0,
        "qr": [codigo.tipo for codigo in codigos],
        "enlaces_sin_analizar": sin_analizar,
        "aporte_modelo": aporte,
        "modelo": _resumen_modelo(revision),
    }
    senales_guardadas = asdict(senales) if senales else {}
    enlaces = tuple((Nivel(hijo.nivel), hijo.puntaje) for hijo in hijos)
    # El nivel se calcula antes de crear la fila: las campañas leen el nivel al guardarla.
    nivel, propio = _nivel(senales_guardadas, contenido, enlaces, reglas_activas)
    with transaction.atomic():
        padre = Analisis.objects.create(
            tipo_entrada=tipo,
            dominio=max(hijos, key=lambda hijo: hijo.nivel).dominio if hijos else "",
            nivel=int(nivel),
            puntaje=max([propio.puntaje if propio else 0, *(puntaje for _, puntaje in enlaces)]),
            cobertura=propio.cobertura if propio else 0,
            version_reglas=reglas_activas.numero,
            departamento=departamento,
            senales=senales_guardadas,
            reglas=list(propio.reglas) if propio else [],
            huella=simhash(texto) if texto else None,
            marca_suplantada=marcas_vistas[0] if valor_marca == 60 and marcas_vistas else "",
            contenido=contenido,
        )
        if hijos:
            Analisis.objects.filter(pk__in=[hijo.pk for hijo in hijos]).update(origen=padre)
    _guardar_visible(padre, texto, codigos, revision)
    return padre


def veredicto_de(analisis: Analisis) -> tuple[Nivel, Veredicto | None]:
    """Recalcula el nivel de un contenido guardado. Con lo mismo da lo mismo."""
    enlaces = tuple((Nivel(hijo.nivel), hijo.puntaje) for hijo in analisis.enlaces.all())
    return _nivel(
        analisis.senales, analisis.contenido, enlaces, version(analisis.version_reglas)
    )


def _nivel(
    senales: dict,
    contenido: dict,
    enlaces: tuple[tuple[Nivel, int], ...],
    reglas: VersionReglas,
) -> tuple[Nivel, Veredicto | None]:
    """Nivel de un contenido con sus enlaces.

    Sin texto que evaluar, el nivel sale solo de sus enlaces. Sin texto ni enlaces no hay
    nada que pruebe que es seguro: queda en Ten cuidado. Un enlace que no se pudo
    revisar tampoco deja que el resultado sea Seguro.
    """
    propio = None
    if senales:
        propio = calcular(
            Senales(**senales), reglas, aporte_modelo=contenido.get("aporte_modelo", 0)
        )
    if propio is None and not enlaces:
        return Nivel.TEN_CUIDADO, None
    if propio is None:
        nivel = max(nivel for nivel, _ in enlaces)
    else:
        nivel, _ = nivel_de_contenido(propio, enlaces)
    if contenido.get("enlaces_sin_analizar"):
        nivel = max(nivel, Nivel.TEN_CUIDADO)
    return Nivel(nivel), propio


def contenido_para_explicar(analisis: Analisis) -> Contenido:
    """Los códigos guardados, como los pide `motor.contenido.explicar_contenido`."""
    datos = analisis.contenido
    resumen = datos.get("modelo") or {}
    return Contenido(
        tipo=datos.get("tipo", analisis.tipo_entrada),
        hay_texto=datos.get("hay_texto", False),
        categorias=tuple(datos.get("categorias", ())),
        patrones=tuple(datos.get("patrones", ())),
        marcas=tuple(datos.get("marcas", ())),
        marca=(analisis.senales or {}).get("marca"),
        constancia_de_pago=datos.get("constancia_de_pago", False),
        telefonos=datos.get("telefonos", 0),
        enlaces=tuple(
            EnlaceVisto(hijo.dominio, Nivel(hijo.nivel)) for hijo in analisis.enlaces.all()
        ),
        enlaces_sin_analizar=datos.get("enlaces_sin_analizar", 0),
        qr=tuple(datos.get("qr", ())),
        modelo=resumen.get("estado", ""),
        indicadores=tuple(resumen.get("indicadores", ())),
        riesgo_modelo=resumen.get("riesgo", ""),
    )


def visible_de(analisis: Analisis) -> dict:
    """Lo que la página muestra y no se guarda: citas, extracto y contenido de los QR.

    Vacío pasadas 24 h.
    """
    return caches["tecnica"].get(_clave_visible(analisis)) or {}


def marcas_del_catalogo() -> dict[str, tuple[str, ...]]:
    """Marcas activas del catálogo con sus dominios oficiales aprobados."""
    marcas: dict[str, list[str]] = {}
    filas = DominioOficial.objects.filter(
        estado=DominioOficial.Estado.APROBADO, marca__activa=True
    ).values_list("marca__nombre", "dominio")
    for nombre, dominio in filas:
        marcas.setdefault(nombre, []).append(dominio)
    return {nombre: tuple(dominios) for nombre, dominios in marcas.items()}


def _analizar_enlaces(
    direcciones: list[str], inicio: float, departamento: str
) -> tuple[list[Analisis], int]:
    hijos: list[Analisis] = []
    vistos: set[str] = set()
    sin_analizar = 0
    for direccion in direcciones:
        if len(vistos) == MAXIMO_ENLACES:
            break
        try:
            enlace = normalizar(direccion)
        except URLInvalida:
            continue
        if enlace.url in vistos:
            continue
        vistos.add(enlace.url)
        if hijos and time.monotonic() - inicio > PRESUPUESTO_ENLACES_SEGUNDOS:
            sin_analizar += 1
            continue
        try:
            hijos.append(analizar_enlace(enlace, departamento))
        except Ocupado:
            sin_analizar += 1
    return hijos, sin_analizar


def _marcas(
    reglas: ResultadoTexto | None,
    revision: modelo.Revision | None,
    marcas: dict[str, tuple[str, ...]],
    hijos: list[Analisis],
) -> tuple[list[str], int | None]:
    """Marcas del catálogo nombradas en el texto o vistas en la imagen, y su señal.

    60 si alguna aparece sin ninguno de sus dominios oficiales entre los enlaces o el
    texto; 0 si todas vienen con el suyo; None si no aparece ninguna.
    """
    vistas = list(reglas.marcas) if reglas else []
    if revision is not None:
        por_nombre = {nombre.casefold(): nombre for nombre in marcas}
        for crudo in revision.marcas:
            nombre = por_nombre.get(crudo.casefold())
            if nombre and nombre not in vistas:
                vistas.append(nombre)
    if not vistas:
        return [], None
    dominios = {hijo.dominio for hijo in hijos}
    con_oficial = all(_tiene_oficial(marcas[nombre], dominios) for nombre in vistas)
    # Las reglas del texto ya vieron el dominio oficial escrito en el mensaje.
    if reglas is not None and reglas.marca == 0 and set(vistas) <= set(reglas.marcas):
        con_oficial = True
    return vistas, 0 if con_oficial else 60


def _tiene_oficial(oficiales: tuple[str, ...], dominios: set[str]) -> bool:
    return any(
        dominio == oficial or dominio.endswith("." + oficial)
        for dominio in dominios
        for oficial in oficiales
    )


def _senales(tipo, reglas, revision, valor_marca) -> Senales | None:
    """Señales del texto. None si no hay texto que evaluar."""
    if reglas is None:
        return None
    ordenes = reglas.instrucciones_ocultas or bool(
        revision
        and any(
            indicador.codigo == "instrucciones_para_la_ia" and indicador.citado
            for indicador in revision.indicadores
        )
    )
    return Senales(
        tipo_entrada=tipo,
        ingenieria_social=reglas.puntaje,
        marca=valor_marca,
        credenciales_con_urgencia=reglas.credenciales_con_urgencia,
        instrucciones_ocultas=ordenes,
    )


def _resumen_modelo(revision: modelo.Revision | None) -> dict:
    if revision is None:
        return {}
    return {
        "estado": revision.estado,
        "nombre": revision.modelo,
        "segundos": round(revision.segundos, 1),
        "riesgo": revision.riesgo if revision.estado == modelo.OK else "",
        "indicadores": list(revision.codigos),
        "descartados": list(revision.descartados),
    }


def _guardar_visible(padre: Analisis, texto: str, codigos, revision) -> None:
    visible = {
        "citas": [
            {
                "codigo": indicador.codigo,
                "evidencia": indicador.evidencia,
                "citado": indicador.citado,
            }
            for indicador in (revision.indicadores if revision else ())
        ],
        "extracto": _recortar(enmascarar(texto), LARGO_EXTRACTO) if texto else "",
        "qr": [
            {
                "tipo": codigo.tipo,
                "texto": _recortar(enmascarar(codigo.texto), LARGO_QR_VISIBLE),
                "comercio": enmascarar(codigo.comercio)[:60],
                "ciudad": enmascarar(codigo.ciudad)[:40],
            }
            for codigo in codigos
        ],
        "fecha": timezone.now().isoformat(),
    }
    caches["tecnica"].set(_clave_visible(padre), visible, timeout=VIGENCIA_VISIBLE_SEGUNDOS)


def _clave_visible(analisis: Analisis) -> str:
    return f"contenido:{analisis.publico}"


def _recortar(texto: str, largo: int) -> str:
    return texto if len(texto) <= largo else texto[: largo - 1] + "…"
