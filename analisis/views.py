import time

from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from analisis import caso
from analisis import contenido as analisis_de_contenido
from analisis.imagen import MAX_BYTES as MAX_BYTES_IMAGEN
from analisis.imagen import VACIA, ImagenInvalida
from analisis.models import NIVEL_NEUTRO, Analisis
from analisis.normalizacion import LARGO_MAXIMO, URLInvalida, normalizar
from analisis.orquestador import (
    Ocupado,
    analizar_enlace,
    detalles_de,
    estados_de,
    oficial_de,
    recurso_de,
    senales_de,
)
from catalogo.models import CanalOficial
from core import contadores
from core.entrada import ANALISIS, ip_del_cliente, limitar
from core.sondeo import anotar_consulta
from core.ubicacion import departamento_de
from motor.contenido import NOMBRE_TIPO, explicar_contenido, nombres_de_indicadores
from motor.estado import ETIQUETA, Estado, nivel_visible
from motor.explicacion import (
    NOTA_FUENTES,
    OCUPADO,
    Marca,
    Recorrido,
    aviso_para_compartir,
    explicar,
    hace_cuanto,
)
from motor.modalidades import MODALIDADES
from motor.riesgo import Nivel, calcular
from motor.versiones import version

ESPERA_SI_OCUPADO_SEGUNDOS = 10
# Un mensaje de WhatsApp o un SMS cabe con holgura.
LARGO_MAXIMO_TEXTO = 5000
TEXTO_VACIO = "Pega el texto del mensaje que recibiste."
TEXTO_LARGO = "El texto es muy largo. Pega solo el mensaje que recibiste."
# Los valores de `curacion.models.ReporteDesacuerdo.Tipo`. Esta app no importa de curacion.
REPORTES_RECIBIDOS = ("era_estafa", "era_legitimo")


@require_POST
@limitar(ANALISIS)
def analizar(request):
    """Recibe un enlace, lo analiza y redirige a la página de su resultado.

    POST, redirect y GET: al recargar el resultado no se envía el formulario otra vez.
    """
    texto = request.POST.get("enlace", "")[:LARGO_MAXIMO + 1]
    try:
        enlace = normalizar(texto)
    except URLInvalida as error:
        # Los mensajes de URLInvalida están escritos para la persona y no traen datos internos.
        return _volver_al_inicio(request, str(error), texto, estado=400)
    # Muchas direcciones de una misma web desde un mismo origen: la cola lo muestra.
    anotar_consulta(request, enlace.dominio, enlace.url)
    inicio = time.monotonic()
    try:
        # La IP solo se usa aquí, en memoria, para estimar el departamento.
        analisis = analizar_enlace(enlace, departamento_de(ip_del_cliente(request)))
    except Ocupado:
        contadores.sumar("analisis_ocupado")
        respuesta = _volver_al_inicio(request, OCUPADO, texto, estado=503)
        respuesta["Retry-After"] = str(ESPERA_SI_OCUPADO_SEGUNDOS)
        return respuesta
    evento = "tiempo_enlace_cache" if analisis.desde_cache else "tiempo_enlace"
    contadores.sumar(evento, contadores.tramo(time.monotonic() - inicio))
    return redirect("resultado", publico=analisis.publico)


@require_POST
@limitar(ANALISIS)
def analizar_imagen(request):
    """Recibe una captura o la foto de un QR, la analiza y redirige a su resultado.

    La imagen se lee en memoria (FILE_UPLOAD_MAX_MEMORY_SIZE cubre los 5 MB) y nunca se
    guarda. El archivo se cierra al terminar, también si el análisis falla.
    """
    archivo = request.FILES.get("imagen")
    if archivo is None:
        return _volver_al_inicio(request, "", "", estado=400, error_imagen=VACIA)
    try:
        if archivo.size > MAX_BYTES_IMAGEN:
            raise ImagenInvalida("La imagen pesa más de 5 MB. Sube una captura de pantalla.")
        datos = archivo.read(MAX_BYTES_IMAGEN + 1)
        inicio = time.monotonic()
        # La IP solo se usa aquí, en memoria, para estimar el departamento.
        analisis = analisis_de_contenido.analizar_imagen(
            datos, departamento_de(ip_del_cliente(request))
        )
        contadores.sumar("tiempo_imagen", contadores.tramo(time.monotonic() - inicio))
    except ImagenInvalida as error:
        # Los mensajes de ImagenInvalida están escritos para la persona.
        return _volver_al_inicio(request, "", "", estado=400, error_imagen=str(error))
    finally:
        archivo.close()
    return redirect("resultado", publico=analisis.publico)


@require_POST
@limitar(ANALISIS)
def analizar_texto(request):
    """Recibe el texto de un mensaje, lo analiza con las reglas y revisa sus enlaces."""
    texto = request.POST.get("texto", "")
    if not texto.strip():
        return _volver_al_inicio(request, "", "", estado=400, error_texto=TEXTO_VACIO)
    if len(texto) > LARGO_MAXIMO_TEXTO:
        return _volver_al_inicio(
            request, "", "", estado=400, error_texto=TEXTO_LARGO,
            texto=texto[:LARGO_MAXIMO_TEXTO],
        )
    inicio = time.monotonic()
    analisis = analisis_de_contenido.analizar_mensaje(
        texto, departamento_de(ip_del_cliente(request))
    )
    contadores.sumar("tiempo_texto", contadores.tramo(time.monotonic() - inicio))
    return redirect("resultado", publico=analisis.publico)


@require_GET
def resultado(request, publico):
    """Muestra un análisis guardado. Quien no tiene su identificador no puede verlo."""
    analisis = get_object_or_404(Analisis, publico=publico)
    if analisis.tipo_entrada != Analisis.Tipo.ENLACE:
        return _resultado_de_contenido(request, analisis)
    # Con las mismas señales y la misma versión de reglas, el motor da el mismo veredicto.
    veredicto = calcular(senales_de(analisis), version(analisis.version_reglas))
    # El estado decide si el nivel se muestra: sin evidencia, un dominio que no existe
    # o una página que no responde no reciben nivel (motor.estado).
    nivel = nivel_visible(analisis.estado, veredicto)
    recorrido = Recorrido(analisis.redirecciones, analisis.dominio_origen)
    # Cómo terminó el intento de abrir el enlace y a qué plataforma lleva. Un análisis
    # anterior a estos datos no los trae y se explica como antes.
    contenido = analisis.contenido if isinstance(analisis.contenido, dict) else {}
    acceso = contenido.get("acceso")
    pagina = contenido.get("pagina")
    explicacion = explicar(
        veredicto,
        analisis.dominio,
        recorrido,
        estados_de(analisis.fuentes),
        detalles_de(analisis),
        modalidad=analisis.modalidad,
        marca=_marca(analisis.marca_suplantada),
        estado=analisis.estado,
        acceso=acceso if isinstance(acceso, str) else "",
        recurso=recurso_de(contenido),
        oficial=oficial_de(contenido),
        pagina=tuple(
            codigo for codigo in (pagina if isinstance(pagina, list) else ())
            if isinstance(codigo, str)
        ),
    )
    segundos = (timezone.now() - analisis.fecha_analisis).total_seconds()
    contexto = {
        "veredicto": veredicto,
        "nivel": nivel,
        "clave": _clave(nivel),
        "etiqueta": _etiqueta(nivel, explicacion.etiqueta, analisis.estado),
        "explicacion": explicacion,
        "nota_fuentes": NOTA_FUENTES,
        "dominio": analisis.dominio,
        # Sin nivel no hay nada que avisar a un familiar.
        "aviso": aviso_para_compartir(veredicto, analisis.dominio) if nivel is not None else "",
        "fecha": analisis.fecha_analisis,
        "hace": hace_cuanto(segundos) if analisis.desde_cache else "",
        "mostrar_guia": _mostrar_guia(nivel),
        "contexto_caso": _contexto_caso(analisis, nivel),
        "publico": analisis.publico,
        # Tras enviar un reporte, la página agradece en lugar de mostrar otra vez las opciones.
        "reporte": _reporte_recibido(request),
    }
    respuesta = render(request, "resultado.html", contexto)
    # El resultado lleva el dominio que pegó la persona: ni el navegador ni un proxy lo guardan.
    respuesta["Cache-Control"] = "no-store"
    return respuesta


def _resultado_de_contenido(request, analisis: Analisis):
    """Resultado de una captura, un QR o un texto, con el detalle de cada enlace.

    Sin nivel (una foto sin relación, un mensaje sin hallazgos, una imagen que no se pudo
    leer) la página dice qué pasó, sin color de riesgo ni cálculo.
    """
    nivel, propio = analisis_de_contenido.veredicto_de(analisis)
    contenido = analisis_de_contenido.contenido_para_explicar(analisis)
    visible = analisis_de_contenido.visible_de(analisis)
    nombres = nombres_de_indicadores()
    explicacion = explicar_contenido(nivel, contenido, propio, analisis.estado)
    contexto = {
        "nivel": nivel,
        "clave": _clave(nivel),
        "etiqueta": _etiqueta(nivel, explicacion.etiqueta, analisis.estado),
        "tipo": NOMBRE_TIPO.get(contenido.tipo, ""),
        "es_texto": contenido.tipo == Analisis.Tipo.TEXTO,
        "explicacion": explicacion,
        # Del nivel más alto al más bajo; los enlaces sin nivel van al final.
        "enlaces": sorted(
            analisis.enlaces.order_by("pk"),
            key=lambda enlace: 0 if enlace.nivel is None else -enlace.nivel - 1,
        ),
        # Un enlace limpio dentro de un mensaje con riesgo: se aclara junto a su tarjeta.
        "enlace_limpio_en_riesgo": nivel is not None
        and nivel >= Nivel.TEN_CUIDADO
        and analisis.enlaces.filter(nivel=Nivel.SEGURO).exists(),
        "qr": visible.get("qr", []),
        "citas": [
            {**cita, "nombre": nombres.get(cita["codigo"], "")}
            for cita in visible.get("citas", [])
        ],
        "extracto": visible.get("extracto", ""),
        "modelo": analisis.contenido.get("modelo") or {},
        "fecha": analisis.fecha_analisis,
        "mostrar_guia": _mostrar_guia(nivel),
        "contexto_caso": _contexto_caso(analisis, nivel),
        "publico": analisis.publico,
        "reporte": _reporte_recibido(request),
    }
    respuesta = render(request, "resultado_contenido.html", contexto)
    respuesta["Cache-Control"] = "no-store"
    return respuesta


def _clave(nivel: Nivel | None) -> str:
    """Clase CSS e ícono del resultado: el del nivel o el neutro si no hay nivel."""
    return nivel.clave if nivel is not None else NIVEL_NEUTRO


def _etiqueta(nivel: Nivel | None, propia: str | None, estado: str) -> str:
    """Palabra de la cabecera sin nivel: la de la explicación o la del estado."""
    if nivel is not None:
        return ""
    return propia or ETIQUETA[Estado(estado)]


def _mostrar_guia(nivel: Nivel | None) -> bool:
    """La guía para quien ya hizo clic aparece desde Ten cuidado, nunca sin nivel."""
    return nivel is not None and nivel >= Nivel.TEN_CUIDADO


def _contexto_caso(analisis: Analisis, nivel: Nivel | None) -> str:
    """El contexto firmado para la guía del caso: la entidad y códigos, sin datos."""
    return caso.firmar(caso.contexto_de(analisis)) if _mostrar_guia(nivel) else ""


def _reporte_recibido(request) -> str:
    reporte = request.GET.get("reporte", "")
    return reporte if reporte in REPORTES_RECIBIDOS else ""


def _marca(nombre: str) -> Marca | None:
    """La marca imitada con sus canales oficiales activos. Se lee al mostrar el resultado:
    un canal que el catálogo corrige se ve corregido también en resultados anteriores."""
    if not nombre:
        return None
    # Solo los aprobados y vigentes: uno vencido deja de mostrarse como oficial.
    canales = CanalOficial.objects.vigentes().filter(marca__nombre=nombre).exclude(
        tipo=CanalOficial.Tipo.REPORTE
    )
    return Marca(
        nombre, tuple((canal.get_tipo_display(), canal.valor) for canal in canales)
    )


@require_GET
def modalidades(request):
    """Página de las estafas frecuentes en el Perú. Texto fijo: no recibe datos."""
    return render(request, "modalidades.html", {"modalidades": MODALIDADES})


def _volver_al_inicio(request, error, enlace, estado, **otros):
    contexto = {"error": error, "enlace": enlace[:LARGO_MAXIMO], **otros}
    respuesta = render(request, "inicio.html", contexto, status=estado)
    respuesta["Cache-Control"] = "no-store"
    return respuesta
