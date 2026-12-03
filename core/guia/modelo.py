"""Modelo de la guía de respuesta (`/guia/`): dispositivos, situaciones, preguntas y acciones.

Es texto fijo del código. La página lo muestra completo para quien lee sin JavaScript o
prefiere ver todo junto (la consulta rápida) y lo pasa como JSON al asistente, que corre
solo en el navegador: lo que la persona elige nunca se envía al servidor ni se guarda.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

# --- Dispositivos -------------------------------------------------------------------------

COMPUTADORA = "computadora"
CELULAR = "celular"
GRUPOS = frozenset({COMPUTADORA, CELULAR})


@dataclass(frozen=True)
class Dispositivo:
    id: str
    nombre: str
    # En qué grupos de situaciones se ofrece: «otro» y «no sé» ven las de los dos.
    grupos: frozenset[str]


DISPOSITIVOS = (
    Dispositivo("windows", "Computadora con Windows", frozenset({COMPUTADORA})),
    Dispositivo("mac", "Computadora Mac", frozenset({COMPUTADORA})),
    Dispositivo("android", "Celular Android", frozenset({CELULAR})),
    Dispositivo("iphone", "iPhone o iPad", frozenset({CELULAR})),
    Dispositivo("otro", "Otro dispositivo", GRUPOS),
    Dispositivo("no-se", "No estoy seguro", GRUPOS),
)

# Claves de `Accion.pasos`: TODOS vale para cualquier equipo; las demás, solo para ese sistema.
TODOS = "todos"
SISTEMAS = ("windows", "mac", "android", "iphone")

# Un QR visto en la computadora se escanea con el celular. En las situaciones con
# `pide_celular`, quien eligió Windows o Mac dice con qué celular lo escaneó, y ese celular
# reemplaza al equipo para elegir las acciones. CELULAR_SIN_SABER es «No estoy seguro».
CELULAR_SIN_SABER = "celular"
CELULARES = (
    Dispositivo("android", "Celular Android", frozenset({CELULAR})),
    Dispositivo("iphone", "iPhone o iPad", frozenset({CELULAR})),
    Dispositivo(CELULAR_SIN_SABER, "No estoy seguro", frozenset({CELULAR})),
)

# Los sistemas cuyos pasos ve cada dispositivo, además de los de TODOS. «otro» y «no sé» no
# están: ven los de todos los sistemas.
PASOS_DE = {
    **{sistema: (sistema,) for sistema in SISTEMAS},
    CELULAR_SIN_SABER: ("android", "iphone"),
}

# --- Urgencia, orden y gravedad -----------------------------------------------------------

AHORA = "ahora"
DESPUES = "despues"
PREVENIR = "prevenir"
CUANDO = {
    AHORA: "Haz esto ahora",
    DESPUES: "Después, hoy o en los próximos días",
    PREVENIR: "Para que no vuelva a pasar",
}

# Dentro de cada momento las acciones van por prioridad, de menor a mayor:
#   10 cortar la conexión o el acceso de otro (desconectar, modo avión, cerrar acceso remoto)
#   20 proteger el dinero (banco, Yape, Plin)
#   30 recuperar y proteger las cuentas (claves desde un equipo confiable, sesiones, 2 pasos)
#   40 revisar y limpiar el equipo (análisis, desinstalar, extensiones, permisos)
#   50 guardar las pruebas
#   60 denunciar y avisar a otros
#   70 vigilar y prevenir
PRIORIDADES = range(10, 80)

# Qué tan seguro es que hubo daño. Nunca se afirma más de lo que la persona contó.
SOSPECHA = "sospecha"
EXPOSICION = "exposicion"
COMPROMISO = "compromiso"
GRAVEDADES = (SOSPECHA, EXPOSICION, COMPROMISO)


@dataclass(frozen=True)
class Gravedad:
    id: str
    titulo: str
    texto: str


GRAVEDAD = {
    SOSPECHA: Gravedad(
        SOSPECHA,
        "Es poco probable que te hayan robado algo",
        "Por lo que cuentas, no le diste nada a nadie. Estos pasos cierran la puerta por si acaso.",
    ),
    EXPOSICION: Gravedad(
        EXPOSICION,
        "Tus datos o tu dinero quedaron a la vista de otros",
        "No quiere decir que ya los usaron. Si actúas ahora, les cierras el paso.",
    ),
    COMPROMISO: Gravedad(
        COMPROMISO,
        "Otra persona pudo tomar el control",
        "De tu equipo o de una cuenta. Sigue los pasos en orden y pide ayuda si no puedes.",
    ),
}

# --- Contenido ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Enlace:
    """Un enlace a un sitio oficial, leído en ese sitio en la fecha `verificado` (AAAA-MM-DD)."""

    texto: str
    url: str
    verificado: str


@dataclass(frozen=True)
class Accion:
    id: str
    # En imperativo y corto: «Desconecta la computadora de internet».
    titulo: str
    # Una o dos oraciones: por qué hace falta, sin alarmar.
    por_que: str
    cuando: str
    prioridad: int
    # TODOS y los SISTEMAS que tengan pasos propios. La página muestra los de TODOS y después
    # los del sistema elegido; con «otro» o «no sé», los de cada sistema con su nombre.
    pasos: Mapping[str, tuple[str, ...]]
    enlaces: tuple[Enlace, ...] = ()
    # Una advertencia corta, si hace falta: «No pagues a quien ofrezca recuperar tu dinero».
    cuidado: str = ""


@dataclass(frozen=True)
class Opcion:
    id: str
    texto: str
    # Acciones que suma esta respuesta, además de las de la situación.
    acciones: tuple[str, ...] = ()
    # La gravedad que implica; la del resultado es la mayor de todas las respuestas.
    gravedad: str | None = None
    # La pregunta que sigue, o None si con esta respuesta ya se muestra el resultado.
    siguiente: str | None = None


@dataclass(frozen=True)
class Pregunta:
    id: str
    texto: str
    opciones: tuple[Opcion, ...]
    ayuda: str = ""


@dataclass(frozen=True)
class Situacion:
    # Las cinco de siempre conservan su id, porque el inicio y los resultados enlazan a
    # /guia/#hice-clic, #di-mis-datos, #pague, #instale-una-app y #codigo-whatsapp.
    id: str
    # En primera persona, como lo diría quien busca ayuda: «Abrí un enlace sospechoso».
    titulo: str
    grupos: frozenset[str]
    # Posición en el selector: 10 a 19 las comunes, 20 a 39 computadora, 40 a 59 celular.
    orden: int
    gravedad: str
    # Las acciones que van siempre, respondas lo que respondas.
    acciones: tuple[str, ...]
    # Una o dos oraciones que ubican a la persona, sin alarmar.
    resumen: str = ""
    preguntas: tuple[Pregunta, ...] = ()
    # La primera pregunta; None si la situación no necesita preguntas.
    primera: str | None = None
    # Si quien eligió una computadora tiene que decir con qué celular lo hizo (ver CELULARES).
    pide_celular: bool = False


@dataclass(frozen=True)
class Canal:
    """Dónde pedir ayuda o denunciar. Sin teléfonos que no se hayan leído en el sitio oficial."""

    id: str
    nombre: str
    para: str
    enlace: Enlace


# --- Resolución ---------------------------------------------------------------------------


def acciones_de(
    situacion: Situacion,
    dispositivo: str,
    respuestas: Mapping[str, str],
    acciones: Mapping[str, Accion],
) -> tuple[tuple[Accion, ...], str]:
    """Las acciones y la gravedad de una situación según el equipo y las respuestas.

    Recorre las preguntas desde la primera siguiendo las respuestas (pregunta → opción); las
    que no están en el camino no cuentan. Una acción sin pasos para TODOS ni para los
    sistemas del dispositivo (PASOS_DE) no se muestra; «otro» y «no sé» ven las de cada
    sistema, y «celular» (CELULAR_SIN_SABER), las de Android y de iPhone. El asistente en
    JavaScript (`static/js/guia.js`) aplica las mismas reglas.
    """
    elegidas = list(situacion.acciones)
    gravedad = situacion.gravedad
    preguntas = {pregunta.id: pregunta for pregunta in situacion.preguntas}
    actual = situacion.primera
    while actual is not None:
        opciones = {opcion.id: opcion for opcion in preguntas[actual].opciones}
        opcion = opciones.get(respuestas.get(actual, ""))
        if opcion is None:
            break
        elegidas.extend(opcion.acciones)
        if opcion.gravedad and GRAVEDADES.index(opcion.gravedad) > GRAVEDADES.index(gravedad):
            gravedad = opcion.gravedad
        actual = opcion.siguiente
    unicas = {
        accion_id: acciones[accion_id]
        for accion_id in elegidas
        if dispositivo not in PASOS_DE
        or {TODOS, *PASOS_DE[dispositivo]} & set(acciones[accion_id].pasos)
    }
    orden = (AHORA, DESPUES, PREVENIR)
    return (
        tuple(sorted(unicas.values(), key=lambda a: (orden.index(a.cuando), a.prioridad))),
        gravedad,
    )


def todas_las_acciones(situacion: Situacion) -> tuple[str, ...]:
    """Las acciones posibles de una situación, para la consulta rápida, sin repetir."""
    ids = list(situacion.acciones)
    for pregunta in situacion.preguntas:
        for opcion in pregunta.opciones:
            ids.extend(opcion.acciones)
    return tuple(dict.fromkeys(ids))


# --- Validación ---------------------------------------------------------------------------

_TELEFONO = re.compile(r"\b\d{3}[ -]?\d{3,4}\b")


def problemas(
    situaciones: Iterable[Situacion],
    acciones: Mapping[str, Accion],
    canales: Iterable[Canal],
    sitios: frozenset[str],
) -> list[str]:
    """Lo que está mal armado en la guía. La prueba exige que la lista salga vacía."""
    errores: list[str] = []
    situaciones = tuple(situaciones)
    vistas: set[str] = set()
    for situacion in situaciones:
        if situacion.id in vistas:
            errores.append(f"situación repetida: {situacion.id}")
        vistas.add(situacion.id)
        if not situacion.grupos or not situacion.grupos <= GRUPOS:
            errores.append(f"{situacion.id}: grupos inválidos")
        if situacion.gravedad not in GRAVEDADES:
            errores.append(f"{situacion.id}: gravedad inválida")
        preguntas = {pregunta.id: pregunta for pregunta in situacion.preguntas}
        if len(preguntas) != len(situacion.preguntas):
            errores.append(f"{situacion.id}: pregunta repetida")
        if situacion.primera is not None and situacion.primera not in preguntas:
            errores.append(f"{situacion.id}: la primera pregunta no existe")
        alcanzadas = _alcanzadas(situacion, preguntas, errores)
        for pregunta_id in preguntas.keys() - alcanzadas:
            errores.append(f"{situacion.id}: la pregunta {pregunta_id} nunca se hace")
        for accion_id in todas_las_acciones(situacion):
            if accion_id not in acciones:
                errores.append(f"{situacion.id}: la acción {accion_id} no existe")
        for pregunta in situacion.preguntas:
            if len(pregunta.opciones) < 2:
                errores.append(f"{situacion.id}/{pregunta.id}: menos de dos opciones")
            for opcion in pregunta.opciones:
                if opcion.gravedad is not None and opcion.gravedad not in GRAVEDADES:
                    errores.append(f"{situacion.id}/{opcion.id}: gravedad inválida")
    for accion in acciones.values():
        if accion.cuando not in CUANDO:
            errores.append(f"{accion.id}: momento inválido")
        if accion.prioridad not in PRIORIDADES:
            errores.append(f"{accion.id}: prioridad fuera de rango")
        if not accion.pasos or not set(accion.pasos) <= {TODOS, *SISTEMAS}:
            errores.append(f"{accion.id}: claves de pasos inválidas")
    enlaces = [enlace for accion in acciones.values() for enlace in accion.enlaces]
    enlaces += [canal.enlace for canal in canales]
    for enlace in enlaces:
        partes = urlsplit(enlace.url)
        if partes.scheme != "https" or partes.hostname not in sitios:
            errores.append(f"enlace a un sitio no verificado: {enlace.url}")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", enlace.verificado):
            errores.append(f"enlace sin fecha de verificación: {enlace.url}")
    for texto in textos(situaciones, acciones, canales):
        if _TELEFONO.search(texto):
            errores.append(f"teléfono sin verificar: {texto[:60]}")
    return errores


def textos(
    situaciones: Iterable[Situacion], acciones: Mapping[str, Accion], canales: Iterable[Canal]
) -> list[str]:
    """Todo el texto que ve la persona, para revisar la jerga y los teléfonos."""
    salida: list[str] = []
    for situacion in situaciones:
        salida += [situacion.titulo, situacion.resumen]
        for pregunta in situacion.preguntas:
            salida += [pregunta.texto, pregunta.ayuda, *(o.texto for o in pregunta.opciones)]
    for accion in acciones.values():
        salida += [accion.titulo, accion.por_que, accion.cuidado]
        salida += [paso for pasos in accion.pasos.values() for paso in pasos]
        salida += [enlace.texto for enlace in accion.enlaces]
    for canal in canales:
        salida += [canal.nombre, canal.para, canal.enlace.texto]
    return [texto for texto in salida if texto]


def _alcanzadas(situacion: Situacion, preguntas: Mapping[str, Pregunta], errores: list[str]):
    """Las preguntas a las que se llega desde la primera; anota los saltos rotos y los ciclos."""
    alcanzadas: set[str] = set()

    def visitar(pregunta_id: str, camino: tuple[str, ...]) -> None:
        if pregunta_id in camino:
            errores.append(f"{situacion.id}: ciclo en {pregunta_id}")
            return
        if pregunta_id not in preguntas:
            errores.append(f"{situacion.id}: la pregunta {pregunta_id} no existe")
            return
        alcanzadas.add(pregunta_id)
        for opcion in preguntas[pregunta_id].opciones:
            if opcion.siguiente is not None:
                visitar(opcion.siguiente, (*camino, pregunta_id))

    if situacion.primera is not None:
        visitar(situacion.primera, ())
    return alcanzadas
