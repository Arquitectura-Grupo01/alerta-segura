"""Orquestador: lleva un enlace desde la entrada hasta su resultado guardado.

Primero busca un resultado vigente en la caché. Si no hay, sigue el enlace, corre las
heurísticas, busca la edad, consulta las fuentes externas y pasa las señales al motor.
El resultado se guarda en la caché y cada consulta deja su fila en `Analisis`.

Además del nivel, cada análisis guarda su estado (`motor.estado`): cómo terminó el
intento de abrir el enlace, si lleva a contenido de terceros y si alguna fuente no
respondió. Sin evidencia de riesgo, un dominio que no existe o un grupo de Telegram que
no se puede ver quedan sin nivel.

Hoy todo corre dentro de la solicitud, como en Render, donde Celery está en modo eager.
Los tiempos están acotados por cada paso: 10 s el enlace, 5 s la edad y 6 s las fuentes.
"""

import threading
from dataclasses import asdict
from datetime import datetime, timedelta
from urllib.parse import unquote

from django.utils import timezone

from analisis.destino import Destino, seguir_enlace
from analisis.direcciones import registrar_direccion
from analisis.edad import edad_en_dias, es_web_propia
from analisis.heuristicas import (
    HEURISTICAS,
    contexto_de,
    detectar_senales,
    es_acortador,
    es_oficial,
    marca_en_ruta,
    marca_en_usuario,
    marca_imitada,
)
from analisis.huella import patron_de_ruta
from analisis.models import Analisis, Direccion
from analisis.normalizacion import EnlaceNormalizado, URLInvalida, normalizar
from analisis.pagina import RevisionPagina, revisar_pagina, terminos_de_marcas
from analisis.plataformas import TIPOS_DE_TERCEROS, Recurso, nombre_de
from catalogo.models import DominioOficial
from core.enmascarado import url_para_guardar
from core.resultados import leer_resultado
from inteligencia.fuentes import (
    MOTIVO_CUOTA,
    MOTIVO_PRESUPUESTO,
    MOTIVO_SIN_CATEGORIA,
    VALOR_CONFIRMA,
    aplicar_vigencia,
    consultar_fuentes,
    edad_informada,
    fuentes_activas,
    guardar_detalles,
    leer_detalles,
    resumir,
)
from motor import estado as acc
from motor import modalidades, reputacion
from motor.cache import descartar_resultado, guardar_resultado
from motor.estado import Estado, estado_de_enlace, nivel_visible
from motor.explicacion import Recorrido, RecursoAjeno, explicar
from motor.riesgo import (
    Nivel,
    Senales,
    Veredicto,
    VersionReglas,
    calcular,
    horas_de_vigencia,
    puntaje_marca,
)
from motor.versiones import version, version_activa

# Análisis a la vez en un proceso. Cada uno abre conexiones y lee páginas de hasta 2 MB,
# y Render da 512 MB.
MAX_SIMULTANEOS = 2
# El servicio no falló: se acabaron las consultas que permite, las suyas o las nuestras.
MOTIVOS_DE_CUPO = frozenset({MOTIVO_CUOTA, MOTIVO_PRESUPUESTO})
ESPERA_DE_TURNO_SEGUNDOS = 3
# Con estos accesos el nombre no llevó a ninguna web: no pasa a la reputación propia.
ACCESOS_SIN_WEB = frozenset({acc.DOMINIO_INEXISTENTE, acc.SIN_DIRECCION, acc.DNS_TEMPORAL})

_turnos = threading.BoundedSemaphore(MAX_SIMULTANEOS)


class Ocupado(Exception):
    """Hay demasiados análisis a la vez en este proceso."""


def analizar_enlace(enlace: EnlaceNormalizado, departamento: str = "") -> Analisis:
    """Devuelve el análisis guardado de un enlace, de la caché o recién calculado."""
    # La clave incluye la versión: al aplicar otra, los resultados anteriores no se usan.
    reglas = version_activa()
    datos = leer_resultado(enlace.url, reglas.numero)
    if datos is not None:
        try:
            if datos["version"] != reglas.numero:
                raise ValueError("La entrada de la caché es de otra versión de reglas")
            return _registrar(
                enlace, datos, _veredicto(datos), desde_cache=True, reglas=reglas,
                departamento=departamento,
            )
        except (ValueError, TypeError, KeyError):
            # Entrada dañada, o anterior a los estados: se descarta y se calcula de nuevo.
            descartar_resultado(enlace.url, reglas.numero)

    if not _turnos.acquire(timeout=ESPERA_DE_TURNO_SEGUNDOS):
        raise Ocupado
    try:
        veredicto, datos = _calcular(enlace, reglas)
    finally:
        _turnos.release()
    # La dirección final completa va a `Direccion`, nunca a la caché de resultados: allí
    # queda solo el número de su fila, para que un acierto de caché la vuelva a enlazar.
    final = registrar_direccion(datos.pop("url_final", ""))
    datos["direccion_final"] = final.pk if final else None
    sin_cupo = any(_estado_visible(fuente) == "sin_cupo" for fuente in datos["fuentes"])
    guardar_resultado(enlace.url, veredicto, datos, incompleto=sin_cupo)
    return _registrar(
        enlace, datos, veredicto, desde_cache=False, reglas=reglas, departamento=departamento
    )


def senales_de(analisis: Analisis) -> Senales:
    """Las señales guardadas de un análisis, listas para el motor."""
    return _senales(analisis.senales)


def recurso_de(contenido: dict) -> RecursoAjeno | None:
    """El recurso de terceros guardado en `Analisis.contenido`, como lo pide la explicación."""
    if not isinstance(contenido, dict):
        return None
    nombre = nombre_de(contenido.get("plataforma") or "")
    tipo = contenido.get("recurso") or ""
    if not nombre or tipo not in TIPOS_DE_TERCEROS:
        return None
    return RecursoAjeno(nombre, tipo)


def _calcular(enlace: EnlaceNormalizado, reglas: VersionReglas) -> tuple[Veredicto, dict]:
    destino = seguir_enlace(enlace.url_con_parametros)
    final = _enlace_final(destino.url) or _destino_anunciado(destino, enlace)
    marcas = _dominios_oficiales()
    oficiales = tuple(marcas)
    vista = final or enlace
    recurso_enlace = _recurso(enlace)
    recurso = (_recurso(final) if final is not None else None) or recurso_enlace
    if recurso is not None and not recurso.de_terceros and recurso_enlace is not None:
        # El grupo que pegó la persona redirigió a la portada: el recurso es el grupo.
        recurso = recurso_enlace if recurso_enlace.de_terceros else recurso
    terceros = recurso is not None and recurso.de_terceros
    pagina = _revisar(destino, final, marcas)

    if final is not None and final.url == enlace.url:
        # Sin redirecciones la página es la del enlace pegado: una sola pasada basta.
        encontradas = set(detectar_senales(enlace, oficiales, pagina))
    else:
        encontradas = set(detectar_senales(enlace, oficiales))
        if final is not None:
            encontradas.update(detectar_senales(final, oficiales, pagina))
    if final is not None and not es_acortador(final.dominio):
        # Se sabe a qué web lleva: el acortador ya no esconde nada y el veredicto sale de
        # esa web. El recorrido lo cuenta la explicación.
        encontradas.discard("acortador")
    dominio = vista.dominio
    # Sin destino a la vista, el acortador no es la web del enlace: su nombre, su servidor
    # y su reputación son los de todos sus enlaces, legítimos o no.
    acortado = es_acortador(dominio)
    imitado = (
        marca_imitada(dominio, oficiales)
        or marca_imitada(enlace.dominio, oficiales)
        or marca_en_usuario(enlace.original, oficiales)
        or _marca_en_ruta(encontradas, [enlace, *([final] if final else [])], oficiales)
    )
    marca_suplantada = marcas.get(imitado, "")
    if not marca_suplantada and "formulario_imita_marca" in encontradas and pagina:
        marca_suplantada = pagina.marca_que_imita
    vistas = [enlace] + ([final] if final is not None else [])
    modalidad = modalidades.detectar(
        [f"{vista.dominio} {unquote(vista.ruta)}" for vista in vistas], dominio, oficiales
    )
    dominio_origen = enlace.dominio if dominio != enlace.dominio else ""

    # A las fuentes va la dirección de destino sin parámetros de rastreo. En contenido de
    # terceros no se consulta la web: la fama de Telegram no es la del grupo.
    activas = fuentes_activas()
    if acortado:
        activas = [fuente for fuente in activas if not fuente.solo_por_host]
    web = dominio if es_web_propia(dominio) and not terceros else ""
    respuestas = consultar_fuentes(activas, vista.url, web=web)
    edad = edad_en_dias(_dominios_con_edad(enlace, recurso_enlace, final, recurso, terceros))
    # Solo la edad del registro público entra a la reputación propia.
    edad_registro = edad
    if edad is None and web:
        # Sin fecha en el registro público, como en los .pe, vale la que dan las fuentes.
        edad = edad_informada(respuestas)
    # Un análisis externo sin hallazgos vale más tiempo en una web antigua.
    respuestas = aplicar_vigencia(respuestas, timedelta(hours=horas_de_vigencia(edad, reglas)))
    resumen = resumir(respuestas)
    fuentes = [
        {
            "fuente": fuente.nombre,
            "titulo": fuente.titulo or fuente.nombre,
            "estado": respuesta.estado.value,
            "valor": respuesta.valor,
            # Por qué falló, con los códigos de `inteligencia`. No es dato del proveedor.
            **({"motivo": respuesta.motivo} if respuesta.motivo else {}),
        }
        for fuente, respuesta in zip(activas, respuestas, strict=True)
    ]

    # En el orden del registro, para que los motivos salgan siempre en el mismo orden.
    heuristicas = tuple(codigo for codigo in HEURISTICAS if codigo in encontradas)
    senales = Senales(
        tipo_entrada="enlace",
        heuristicas=heuristicas,
        marca=puntaje_marca(heuristicas, catalogo_disponible=bool(oficiales)),
        edad_dias=edad,
        fuentes=resumen.valor,
        fuentes_con_deteccion=resumen.confirmaciones,
        fuentes_en_duda=resumen.en_duda,
        confirmado_por_analista=reputacion.confirmado(
            (enlace.url, final.url if final else ""), "" if acortado else dominio
        ),
        contenido_de_terceros=terceros,
    )
    veredicto = calcular(senales, reglas)
    incompleto = any(fuente["estado"] == "fallo" for fuente in fuentes)
    estado = estado_de_enlace(destino.acceso, contenido_de_terceros=terceros, incompleto=incompleto)
    nivel = nivel_visible(estado, veredicto)
    if destino.acceso not in ACCESOS_SIN_WEB:
        # Un nombre que no lleva a ninguna web no tiene reputación que sumar.
        reputacion.registrar(
            vista.url, dominio, heuristicas, senales.marca, edad_registro,
            solo_direccion=terceros or acortado,
        )
    redirecciones = destino.saltos if final is not None else None
    # Solo códigos: ni el nombre del grupo, ni el texto de la página, ni datos personales.
    contenido = {
        "acceso": destino.acceso,
        "codigo_http": destino.codigo_http,
        "plataforma": recurso.clave if recurso else "",
        "recurso": recurso.tipo if recurso else "",
        "pagina": list(pagina.codigos) if pagina else [],
        # La marca del catálogo cuya web oficial es el destino. Es un nombre público.
        "oficial": _marca_oficial(dominio, marcas),
    }
    explicacion = explicar(
        veredicto, dominio, Recorrido(redirecciones, dominio_origen), estados_de(fuentes),
        estado=estado, acceso=destino.acceso, recurso=recurso_de(contenido),
        pagina=tuple(contenido["pagina"]), oficial=oficial_de(contenido),
    )
    fecha = timezone.now()
    # Lo que contó cada fuente va aparte, a la caché técnica: dura un día y nunca llega
    # a `Analisis` ni a la caché de resultados.
    guardar_detalles(_consulta_de_detalles(fecha, dominio), activas, respuestas)
    datos = {
        # El nivel del motor, para comprobar la entrada al leerla. El que se muestra es
        # «nivel_visible», que puede faltar.
        "nivel": int(veredicto.nivel),
        "nivel_visible": int(nivel) if nivel is not None else None,
        "estado": estado.value,
        "contenido": contenido,
        "puntaje": veredicto.puntaje,
        "cobertura": veredicto.cobertura,
        "reglas": list(veredicto.reglas),
        "version": veredicto.version,
        "senales": asdict(senales),
        "fuentes": fuentes,
        "dominio": dominio,
        "dominio_origen": dominio_origen,
        "redirecciones": redirecciones,
        "marca_suplantada": marca_suplantada,
        "modalidad": modalidad,
        # Dirección completa donde terminó el enlace o, si no respondió, la última que se
        # intentó. analizar_enlace la pasa a `Direccion` y la quita antes de la caché.
        "url_final": destino.url or destino.intentada,
        "motivos": list(explicacion.motivos),
        "acciones": list(explicacion.acciones),
        "fecha": fecha.isoformat(),
    }
    return veredicto, datos


def _recurso(enlace: EnlaceNormalizado) -> Recurso | None:
    return contexto_de(enlace).recurso


def _revisar(
    destino: Destino, final: EnlaceNormalizado | None, marcas: dict[str, str]
) -> RevisionPagina | None:
    """Lo que se ve en la página final. None si no llegó una página HTML que leer."""
    if final is None or not destino.html:
        return None
    return revisar_pagina(destino.html, destino.url, terminos_de_marcas(marcas))


def _marca_en_ruta(
    encontradas: set[str], enlaces: list[EnlaceNormalizado], oficiales: tuple[str, ...]
) -> str:
    """El dominio oficial cuya marca aparece en la ruta, si esa señal se encontró."""
    if "marca_en_ruta" not in encontradas:
        return ""
    for enlace in enlaces:
        contexto = contexto_de(enlace, oficiales)
        oficial = marca_en_ruta(contexto.dominio, contexto.texto_de_la_ruta, oficiales)
        if oficial:
            return oficial
    return ""


def _dominios_con_edad(
    enlace: EnlaceNormalizado,
    recurso_enlace: Recurso | None,
    final: EnlaceNormalizado | None,
    recurso_final: Recurso | None,
    terceros: bool,
) -> list[str]:
    """Las webs cuya edad dice algo: no las plataformas donde publicó un tercero.

    La edad de t.me no es la del grupo. Si una web propia redirige a un grupo, su edad sí
    cuenta: pudo crearse ayer para esconder el destino.
    """
    dominios = []
    if not (recurso_enlace and recurso_enlace.de_terceros):
        dominios.append(enlace.dominio)
    if final is not None and not (terceros and recurso_final and recurso_final.de_terceros):
        dominios.append(final.dominio)
    return dominios


def _marca_oficial(dominio: str, marcas: dict[str, str]) -> str:
    """La marca cuya web oficial es `dominio` o la contiene como subdominio. Vacío si ninguna."""
    for oficial, marca in marcas.items():
        if es_oficial(dominio, (oficial,)):
            return marca
    return ""


def oficial_de(contenido: dict) -> str:
    """La marca de la web oficial guardada en `Analisis.contenido`, como la pide la explicación."""
    if not isinstance(contenido, dict):
        return ""
    oficial = contenido.get("oficial")
    return oficial if isinstance(oficial, str) else ""


def _dominios_oficiales() -> dict[str, str]:
    """Dominios aprobados de las marcas activas del catálogo, con el nombre de su marca."""
    return dict(
        DominioOficial.objects.filter(
            estado=DominioOficial.Estado.APROBADO, marca__activa=True
        ).values_list("dominio", "marca__nombre")
    )


def detalles_de(analisis: Analisis) -> dict[str, dict]:
    """Lo que contó cada fuente en este análisis, por título. Vacío pasado un día."""
    return leer_detalles(_consulta_de_detalles(analisis.fecha_analisis, analisis.dominio))


def _consulta_de_detalles(fecha: datetime, dominio: str) -> str:
    # La fecha y el dominio son los mismos en el análisis y en sus copias de la caché.
    return f"{int(fecha.timestamp() * 1_000_000)}:{dominio}"


def estados_de(fuentes: list[dict]) -> tuple[tuple[str, str], ...]:
    """Título y estado de cada fuente, como los pide el motor de explicación.

    Una detección de menos de VALOR_CONFIRMA, como 1 o 2 motores de VirusTotal o una IP
    reportada, se muestra como sospecha.
    """
    return tuple((fuente["titulo"], _estado_visible(fuente)) for fuente in fuentes)


def _estado_visible(fuente: dict) -> str:
    valor = fuente.get("valor")
    if fuente["estado"] == "deteccion" and fuente.get("motivo") == MOTIVO_SIN_CATEGORIA:
        return "no_concluyente"
    if fuente["estado"] == "deteccion" and valor is not None and valor < VALOR_CONFIRMA:
        return "sospecha"
    if fuente["estado"] == "fallo" and fuente.get("motivo") in MOTIVOS_DE_CUPO:
        return "sin_cupo"
    return fuente["estado"]


def _senales(guardadas: dict) -> Senales:
    return Senales(**{**guardadas, "heuristicas": tuple(guardadas["heuristicas"])})


def _veredicto(datos: dict) -> Veredicto:
    """Recalcula el veredicto de una entrada de la caché y comprueba que coincide.

    Con las mismas señales y la misma versión el motor da el mismo resultado. Si no
    coincide, la entrada está dañada. Una entrada sin «estado» es anterior a los estados
    y tampoco se usa: lanza KeyError.
    """
    veredicto = calcular(_senales(datos["senales"]), version(datos["version"]))
    if veredicto.version != datos["version"]:
        raise ValueError("La versión de reglas de la entrada no existe")
    if (int(veredicto.nivel), veredicto.puntaje) != (datos["nivel"], datos["puntaje"]):
        raise ValueError("La entrada de la caché no coincide con sus señales")
    estado = Estado(datos["estado"])
    if not isinstance(datos["contenido"], dict):
        raise TypeError("El contenido de la entrada no es un diccionario")
    nivel = nivel_visible(estado, veredicto)
    if datos["nivel_visible"] != (int(nivel) if nivel is not None else None):
        raise ValueError("El nivel visible de la entrada no coincide con su estado")
    datetime.fromisoformat(datos["fecha"])
    estados_de(datos["fuentes"])
    return veredicto


def _direccion(numero) -> Direccion | None:
    """La fila de una dirección guardada. Una entrada de caché anterior no trae el número, y
    la purga pudo borrar la fila mientras la entrada seguía vigente."""
    if not isinstance(numero, int) or isinstance(numero, bool):
        return None
    return Direccion.objects.filter(pk=numero).first()


def _registrar(
    enlace: EnlaceNormalizado,
    datos: dict,
    veredicto: Veredicto,
    desde_cache: bool,
    reglas: VersionReglas,
    departamento: str = "",
) -> Analisis:
    nivel = datos["nivel_visible"]
    # La dirección completa se usó para analizar; se guarda solo su forma mínima y su huella.
    guardar_url = nivel is not None and nivel >= Nivel.PELIGROSO
    return Analisis.objects.create(
        fecha_analisis=datetime.fromisoformat(datos["fecha"]),
        tipo_entrada=Analisis.Tipo.ENLACE,
        dominio=datos["dominio"],
        dominio_origen=datos["dominio_origen"],
        redirecciones=datos["redirecciones"],
        # La dirección completa, de cualquier nivel, para investigar (decisión del 2026-12-03).
        # Solo la ve un administrador. En la caché, el destino es el que se vio al calcular.
        direccion_recibida=registrar_direccion(enlace.original),
        direccion_final=_direccion(datos.get("direccion_final")),
        # El modelo las borra si el nivel es menor que Peligroso o no hay nivel.
        url=url_para_guardar(enlace.url) if guardar_url else "",
        huella_url=reputacion.huella(enlace.url) if guardar_url else "",
        nivel=nivel,
        estado=datos["estado"],
        contenido=datos["contenido"],
        puntaje=veredicto.puntaje,
        cobertura=veredicto.cobertura,
        version_reglas=veredicto.version,
        senales=datos["senales"],
        pesos={categoria: reglas.pesos[categoria] for categoria in veredicto.valores},
        reglas=list(veredicto.reglas),
        fuentes=datos["fuentes"],
        # Las entradas de la caché anteriores a estos campos no los traen.
        marca_suplantada=datos.get("marca_suplantada", ""),
        modalidad=datos.get("modalidad", ""),
        desde_cache=desde_cache,
        departamento=departamento,
        # El modelo lo borra por debajo de Peligroso. Sirve para agrupar campañas.
        patron_ruta=patron_de_ruta(enlace.ruta),
    )


def _destino_anunciado(destino: Destino, enlace: EnlaceNormalizado) -> EnlaceNormalizado | None:
    """La web a la que redirigía el enlace cuando esa web no respondió.

    Se juzga como si la persona la hubiera pegado: su nombre, sus fuentes y su edad, sin
    página que leer. None si no hubo redirección a otra web.
    """
    anunciado = _enlace_final(destino.intentada)
    if anunciado is None or anunciado.dominio == enlace.dominio:
        return None
    return anunciado


def _enlace_final(url: str) -> EnlaceNormalizado | None:
    """La URL donde terminó el enlace, leída como la lee el navegador. None si no hay."""
    if not url:
        return None
    try:
        return normalizar(url)
    except URLInvalida:
        return None
