"""Orquestador de capturas, códigos QR y textos (tareas 42, 43, 44 y 51).

Una imagen pasa por tres lecturas independientes: zxing-cpp decodifica sus QR, el modelo
local transcribe su texto, dice qué muestra y marca indicadores, y las reglas propias del
texto buscan las frases de estafa. Los enlaces salen del QR o de la transcripción con
reglas propias, nunca de lo que el modelo diga que son enlaces, y cada uno pasa por el
análisis de enlaces completo, con su caché. Un mensaje pegado pasa por las reglas y, si no
encontraron nada y no trae enlaces, por la revisión del modelo (`modelo.revisar_texto`).

Estado y nivel (`motor.estado`). Que algo no se pueda analizar no es evidencia de riesgo:
- Sin lectura del modelo y sin QR, la imagen queda con información insuficiente. Lo mismo
  si el modelo dice que no se puede leer o que trae texto que no transcribió.
- Sin evidencia de las reglas, del QR, de enlaces ni del modelo, el contenido no tiene
  relación con estafas: una foto, un meme o un mensaje cotidiano. No recibe nivel.
- Con evidencia, el nivel es el más alto entre el del texto y el de cada enlace. Un enlace
  sin nivel, como un dominio que no existe, no cuenta; si ninguno tiene nivel y no hay
  otra evidencia, el contenido toma el estado de su enlace.
El modelo nunca baja un nivel ni descarta lo que encontraron las reglas, un QR o un enlace:
lo que diga de la imagen solo sirve cuando no hay nada de eso. Tampoco sube uno por su
cuenta: su opinión no es evidencia. Un QR es un medio de transporte: con solo un enlace,
vale lo mismo que ese enlace pegado.

Qué se guarda: una fila de `Analisis` con códigos y cantidades, la huella del texto
enmascarado si el resultado tiene nivel, y los enlaces como filas propias con `origen`.
La imagen y el texto no se guardan. Lo que la página muestra y puede tener datos (citas de
la imagen y lo que trae un QR, ya enmascarados) vive 24 h en la caché técnica, como el
detalle de las fuentes.
"""

import logging
import re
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
from analisis.orquestador import Ocupado, analizar_enlace, oficial_de, recurso_de
from analisis.texto import PUNTAJE_MARCA, ResultadoTexto, analizar_texto, extraer_enlaces
from catalogo.models import DominioOficial
from core.enmascarado import enmascarar
from motor.contenido import Contenido, EnlaceVisto
from motor.estado import ESTADOS_CON_NIVEL, Estado, nivel_visible
from motor.riesgo import (
    Nivel,
    Senales,
    Veredicto,
    VersionReglas,
    calcular,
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
# Si el modelo dice que la imagen es una foto o un meme pero transcribió esto o más, la
# imagen no se descarta: la contradicción puede venir de una orden escondida en ella.
PALABRAS_DE_MUCHO_TEXTO = 30
LARGO_TEXTO = 5000
LARGO_EXTRACTO = 600
LARGO_QR_VISIBLE = 300
VIGENCIA_VISIBLE_SEGUNDOS = 24 * 60 * 60

CAPTURA = Analisis.Tipo.CAPTURA
QR = Analisis.Tipo.QR
TEXTO = Analisis.Tipo.TEXTO

# Lo que el modelo puede ver en una imagen que cuenta como evidencia de su contenido.
# «enlace_o_qr_visible» no está: el enlace o el QR se revisan por su cuenta, y si no se
# pudieron leer la imagen queda con información insuficiente.
VISUALES_CON_EVIDENCIA = frozenset(
    {"logo_o_marca", "aspecto_de_web_oficial", "comprobante_de_pago"}
)
# Un logo en la foto de un producto o de un letrero no es un mensaje.
VISUALES_EN_UNA_FOTO = frozenset({"aspecto_de_web_oficial", "comprobante_de_pago"})
# Cuando ningún enlace tiene nivel, el contenido toma el estado del que más pesa.
PESO_DEL_ESTADO = (
    Estado.NO_ENCONTRADO, Estado.NO_DISPONIBLE, Estado.INACCESIBLE, Estado.INSUFICIENTE,
)
# Un QR de texto que empieza con un esquema, como bitcoin:, upi://, WIFI:, tel: o intent://,
# no es un mensaje para leer: abre otra app para pagar, llamar, conectarse o abrir una web
# que no revisamos. Como un pago, nunca queda sin nivel. Solo cuentan «algo://» y los
# esquemas conocidos: un texto como «Hora:5pm» o «BCP:Su cuenta» se lee como un mensaje.
ABRE_OTRA_APP = re.compile(
    r"^(?:[a-z][a-z0-9+.-]*://|begin:vcard|(?:bitcoin|ethereum|litecoin|lightning|upi|wifi|smsto|sms|mms"
    r"|tel|mailto|matmsg|mecard|geo|market|otpauth|intent|whatsapp|tg):)",
    re.IGNORECASE,
)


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
    # Un QR que trae un texto, y no un enlace ni un pago, se lee como un mensaje pegado:
    # pasa por las mismas reglas y sus enlaces se revisan.
    textos_qr = [codigo.texto for codigo in codigos if codigo.tipo == qr.TEXTO]
    leido = "\n".join(parte for parte in (texto, *textos_qr) if parte)
    reglas = analizar_texto(leido, marcas) if leido.strip() else None
    direcciones = list(dict.fromkeys([*enlaces_qr, *(extraer_enlaces(leido) if leido else ())]))
    if (
        tipo == TEXTO
        and not direcciones
        and not hallazgos_de_reglas(reglas)
        and modelo.vale_revisar_texto(texto)
        and modelo.habilitado()
    ):
        # Las reglas no vieron nada: el modelo puede sumar sospechas con su cita, nunca
        # quitar lo que vieron las reglas.
        revision = modelo.revisar_texto(texto)
    hijos, sin_analizar = _analizar_enlaces(direcciones, inicio, departamento)
    marcas_vistas, valor_marca, marca_del_modelo = _marcas(reglas, revision, marcas, hijos)

    senales = _senales(tipo, reglas, revision, valor_marca)
    estado, evidencia = _estado(
        tipo, texto, reglas, revision, codigos, direcciones, hijos, sin_analizar,
        valor_marca, marca_del_modelo,
    )
    contenido = {
        "tipo": tipo,
        "hay_texto": reglas is not None,
        "categorias": list(reglas.categorias) if reglas else [],
        "patrones": list(reglas.patrones) if reglas else [],
        "marcas": marcas_vistas,
        "constancia_de_pago": bool(reglas and reglas.constancia_de_pago)
        or _comprobante_visto(revision),
        "telefonos": reglas.telefonos if reglas else 0,
        "qr": [codigo.tipo for codigo in codigos],
        "qr_abre_app": _abre_otra_app(codigos),
        "enlaces_sin_analizar": sin_analizar,
        "aporte_modelo": _aporte(tipo, revision),
        # El texto o la imagen traen evidencia propia: su veredicto cuenta para el nivel.
        "evidencia": evidencia,
        "modelo": _resumen_modelo(revision),
    }
    senales_guardadas = asdict(senales) if senales else {}
    enlaces = tuple((_nivel_del_enlace(hijo), hijo.puntaje) for hijo in hijos)
    # El nivel se calcula antes de crear la fila: las campañas leen el nivel al guardarla.
    nivel, propio = _nivel(estado, senales_guardadas, contenido, enlaces, reglas_activas)
    with transaction.atomic():
        padre = Analisis.objects.create(
            tipo_entrada=tipo,
            dominio=max(hijos, key=_peso_del_enlace).dominio if hijos else "",
            nivel=None if nivel is None else int(nivel),
            estado=estado.value,
            puntaje=max([propio.puntaje if propio else 0, *(puntaje for _, puntaje in enlaces)]),
            cobertura=propio.cobertura if propio else 0,
            version_reglas=reglas_activas.numero,
            departamento=departamento,
            senales=senales_guardadas,
            reglas=list(propio.reglas) if propio else [],
            # Sin nivel no hay campaña que agrupar: la huella no se guarda.
            huella=simhash(leido) if leido and nivel is not None else None,
            marca_suplantada=marcas_vistas[0] if valor_marca == 60 and marcas_vistas else "",
            contenido=contenido,
        )
        if hijos:
            Analisis.objects.filter(pk__in=[hijo.pk for hijo in hijos]).update(origen=padre)
    _guardar_visible(padre, texto, codigos, revision)
    return padre


def veredicto_de(analisis: Analisis) -> tuple[Nivel | None, Veredicto | None]:
    """Recalcula el nivel de un contenido guardado. Con lo mismo da lo mismo."""
    enlaces = tuple(
        (_nivel_del_enlace(hijo), hijo.puntaje) for hijo in analisis.enlaces.all()
    )
    return _nivel(
        analisis.estado,
        analisis.senales,
        analisis.contenido,
        enlaces,
        version(analisis.version_reglas),
    )


def _nivel(
    estado: Estado | str,
    senales: dict,
    contenido: dict,
    enlaces: tuple[tuple[Nivel | None, int], ...],
    reglas: VersionReglas,
) -> tuple[Nivel | None, Veredicto | None]:
    """Nivel visible de un contenido con sus enlaces. None si el estado no permite darlo.

    El texto cuenta solo si trae evidencia propia; si no, su «Ten cuidado» por falta de
    información no es evidencia de riesgo (`motor.estado.nivel_visible`). Un enlace sin
    nivel no cuenta. Si nada da nivel, queda en Ten cuidado: un QR de pago o un logo sin
    texto que leer no prueban que sea seguro. Un enlace que no se pudo revisar tampoco
    deja que el resultado sea Seguro.
    """
    propio = None
    if senales:
        propio = calcular(
            Senales(**senales), reglas, aporte_modelo=contenido.get("aporte_modelo", 0)
        )
    if Estado(estado) not in ESTADOS_CON_NIVEL:
        return None, propio
    niveles = [nivel for nivel, _ in enlaces if nivel is not None]
    if propio is not None:
        # Un análisis guardado antes de que existiera «evidencia» contaba siempre el texto.
        del_texto = Estado.COMPLETO if contenido.get("evidencia", True) else Estado.IRRELEVANTE
        nivel_texto = nivel_visible(del_texto, propio)
        if nivel_texto is not None:
            niveles.append(nivel_texto)
    nivel = max(niveles, default=Nivel.TEN_CUIDADO)
    if contenido.get("enlaces_sin_analizar"):
        nivel = max(nivel, Nivel.TEN_CUIDADO)
    return Nivel(nivel), propio


def hallazgos_de_reglas(reglas: ResultadoTexto | None) -> bool:
    """Las reglas del texto encontraron algo.

    Un teléfono solo no es un hallazgo, ni una marca nombrada junto a su web oficial.
    """
    return bool(reglas and (_senales_del_texto(reglas) or reglas.marca == PUNTAJE_MARCA))


def _senales_del_texto(reglas: ResultadoTexto) -> bool:
    """Lo que las reglas vieron en el texto, sin contar la marca."""
    return bool(
        reglas.categorias
        or reglas.patrones
        or reglas.constancia_de_pago
        or reglas.instrucciones_ocultas
    )


def _evidencia_del_modelo(tipo: str, revision: modelo.Revision | None) -> bool:
    """El modelo vio algo del contenido que suele usar una estafa.

    Vale un indicador con su cita en el texto. En una captura además lo visual, como un
    formulario o un comprobante; si el modelo la llama foto o meme, un logo no basta. Su
    opinión del riesgo nunca es evidencia: sin nada que la sostenga, el modelo decidiría
    solo el nivel. En un QR tampoco vale lo visual: el modelo no lee el código y solo ve
    su dibujo. Lo que trae lo lee zxing-cpp y su enlace pasa por el análisis completo.
    """
    if revision is None or revision.estado != modelo.OK:
        return False
    codigos = set(revision.codigos)
    citados = bool(codigos & set(modelo.INDICADORES_DE_TEXTO))
    if tipo != CAPTURA:
        return citados
    en_una_foto = revision.tipo in modelo.TIPOS_SIN_RELACION
    visuales = VISUALES_EN_UNA_FOTO if en_una_foto else VISUALES_CON_EVIDENCIA
    return bool(citados or codigos & visuales or revision.tipo == "comprobante")


def _estado(
    tipo, texto, reglas, revision, codigos, direcciones, hijos, sin_analizar,
    valor_marca, marca_del_modelo,
) -> tuple[Estado, bool]:
    """Qué se pudo analizar y si el contenido trae evidencia propia."""
    leida = revision is not None and revision.estado == modelo.OK
    clase = revision.tipo if leida else ""
    en_una_foto = clase in modelo.TIPOS_SIN_RELACION
    # Una marca es evidencia si aparece sin su web oficial, mirada donde termina cada
    # enlace. Con su web oficial no dice nada del riesgo: un mensaje con un video de
    # YouTube no se vuelve seguro ni sospechoso por nombrar a YouTube.
    marca = valor_marca == PUNTAJE_MARCA and not (marca_del_modelo and en_una_foto)
    evidencia = bool(
        (reglas is not None and _senales_del_texto(reglas))
        or marca
        or _evidencia_del_modelo(tipo, revision)
    )
    pagos = any(codigo.tipo == qr.PAGO for codigo in codigos) or _abre_otra_app(codigos)
    if tipo != TEXTO and not leida and not codigos:
        # Sin el modelo no hay transcripción ni enlaces: no hay nada que decir de la imagen.
        return Estado.INSUFICIENTE, False
    if not (evidencia or pagos or direcciones or sin_analizar):
        # Un QR que se leyó y solo trae un texto sin hallazgos es como ese texto pegado.
        if tipo == TEXTO or codigos:
            return Estado.IRRELEVANTE, False
        if _no_se_leyo(clase, texto, revision):
            return Estado.INSUFICIENTE, False
        if en_una_foto and modelo.palabras(texto) >= PALABRAS_DE_MUCHO_TEXTO:
            # Una «foto» con un texto largo: no se descarta, se evalúa ese texto.
            return Estado.PARCIAL, True
        return Estado.IRRELEVANTE, False
    # Un pago, o un QR que abre otra app, no se puede verificar, y la evidencia sin texto no
    # tiene puntaje propio.
    sin_veredicto = pagos or (evidencia and reglas is None)
    if (
        hijos
        and not evidencia
        and not sin_veredicto
        and not sin_analizar
        and all(hijo.nivel is None for hijo in hijos)
    ):
        return _estado_de_los_enlaces(hijos), False
    incompleto = bool(sin_analizar) or (tipo != TEXTO and (not leida or clase == "ilegible"))
    return (Estado.PARCIAL if incompleto else Estado.COMPLETO), evidencia


def _abre_otra_app(codigos) -> bool:
    return any(
        codigo.tipo == qr.TEXTO and ABRE_OTRA_APP.match(codigo.texto) for codigo in codigos
    )


def _no_se_leyo(clase: str, texto: str, revision: modelo.Revision | None) -> bool:
    """El modelo dice que la imagen trae algo que no pudo leer, o que es ilegible."""
    if clase == "ilegible" or clase == "codigo_qr":
        return True
    if clase in modelo.TIPOS_CON_TEXTO and not modelo.palabras(texto):
        return True
    return bool(revision and "enlace_o_qr_visible" in revision.codigos)


def _estado_de_los_enlaces(hijos: list[Analisis]) -> Estado:
    estados = {Estado(hijo.estado) for hijo in hijos}
    return next((estado for estado in PESO_DEL_ESTADO if estado in estados), Estado.INACCESIBLE)


def _nivel_del_enlace(hijo: Analisis) -> Nivel | None:
    return None if hijo.nivel is None else Nivel(hijo.nivel)


def _peso_del_enlace(hijo: Analisis) -> int:
    return -1 if hijo.nivel is None else hijo.nivel


def _aporte(tipo: str, revision: modelo.Revision | None) -> int:
    """Puntos de la opinión del modelo. En un mensaje pegado o en un QR, solo con alguna cita.

    Frente a un QR la opinión no dice nada del contenido: el modelo local da riesgo medio o
    alto a cualquier código, aunque lleve a un video, y nunca lo cita.
    """
    if revision is None:
        return 0
    if tipo in (TEXTO, QR) and not any(indicador.citado for indicador in revision.indicadores):
        return 0
    return revision.aporte


def _comprobante_visto(revision: modelo.Revision | None) -> bool:
    return bool(
        revision
        and revision.estado == modelo.OK
        and ("comprobante_de_pago" in revision.codigos or revision.tipo == "comprobante")
    )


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
            EnlaceVisto(
                hijo.dominio, _nivel_del_enlace(hijo), hijo.estado, hijo.marca_suplantada,
                recurso_de(hijo.contenido),
                oficial=oficial_de(hijo.contenido),
                acceso=str((hijo.contenido or {}).get("acceso") or ""),
            )
            for hijo in analisis.enlaces.all()
        ),
        enlaces_sin_analizar=datos.get("enlaces_sin_analizar", 0),
        qr=tuple(datos.get("qr", ())),
        qr_abre_app=datos.get("qr_abre_app", False),
        modelo=resumen.get("estado", ""),
        indicadores=tuple(resumen.get("indicadores", ())),
        riesgo_modelo=resumen.get("riesgo", ""),
        tipo_imagen=resumen.get("tipo", ""),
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
) -> tuple[list[str], int | None, bool]:
    """Marcas del catálogo nombradas en el texto o vistas en la imagen, y su señal.

    La señal vale 60 si alguna aparece sin ninguno de sus dominios oficiales entre los
    enlaces o el texto; 0 si todas vienen con el suyo; None si no aparece ninguna o si el
    texto solo la nombra de pasada («fui al BCP») y no hay enlaces. El tercer valor dice
    si alguna marca la vio solo el modelo.
    """
    vistas = list(reglas.marcas) if reglas else []
    del_modelo = False
    if revision is not None:
        por_nombre = {nombre.casefold(): nombre for nombre in marcas}
        for crudo in revision.marcas:
            nombre = por_nombre.get(crudo.casefold())
            if nombre and nombre not in vistas:
                vistas.append(nombre)
                del_modelo = True
    if not vistas:
        return [], None, False
    if reglas is not None and reglas.marca is None and not del_modelo and not hijos:
        return vistas, None, False
    dominios = {hijo.dominio for hijo in hijos}
    con_oficial = all(_tiene_oficial(marcas[nombre], dominios) for nombre in vistas)
    # Las reglas del texto ya vieron el dominio oficial escrito en el mensaje.
    if reglas is not None and reglas.marca == 0 and set(vistas) <= set(reglas.marcas):
        con_oficial = True
    return vistas, 0 if con_oficial else PUNTAJE_MARCA, del_modelo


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
        # Las reglas comparan la marca con el host escrito, que en un acortador nunca es el
        # oficial. Vale lo que dice `valor_marca`, que mira la web donde termina cada enlace:
        # un bit.ly a la web oficial no es un enlace ajeno, y uno que no se pudo seguir sí.
        suplantacion_con_pedido=reglas.suplantacion_con_pedido and valor_marca == PUNTAJE_MARCA,
        premio_con_pedido=reglas.premio_con_pedido,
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
        "tipo": revision.tipo,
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
