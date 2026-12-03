"""Lo que necesita la página `/guia/`: la consulta rápida en HTML y los datos del asistente.

El texto de cada acción va una sola vez en la página, en el catálogo de la consulta rápida
(`#accion-<id>`), con los pasos de cada sistema marcados con `data-sistema`. Las situaciones
listan los títulos de sus acciones con un enlace a ese detalle. El JSON que lee
`static/js/guia.js` (con `json_script`; la CSP `default-src 'self'` no ejecuta un bloque
JSON) lleva solo la estructura, y el asistente arma cada acción copiando su nodo del
catálogo. Así la página no repite el mismo texto en cada situación.
"""

from __future__ import annotations

from dataclasses import dataclass

from core import guia
from core.guia.modelo import (
    CELULAR,
    CELULARES,
    COMPUTADORA,
    CUANDO,
    DISPOSITIVOS,
    GRAVEDAD,
    GRAVEDADES,
    PASOS_DE,
    SISTEMAS,
    TODOS,
    Accion,
    Pregunta,
    Situacion,
    todas_las_acciones,
)

NOMBRES_SISTEMA = {
    "windows": "En Windows",
    "mac": "En Mac",
    "android": "En Android",
    "iphone": "En iPhone o iPad",
}

# Textos del asistente. Van aquí y no en guia.js para que las pruebas revisen su redacción.
TEXTOS = {
    "dispositivo": "¿En qué equipo te pasó?",
    "dispositivo_ayuda": (
        "Puede ser distinto del equipo en el que lees esto. Si te pasó en el celular y ahora "
        "lees en una computadora, elige el celular."
    ),
    "situacion": "¿Qué te pasó?",
    "situacion_ayuda": "Elige lo que más se parezca. Después te hacemos una o dos preguntas.",
    "celular": "¿Con qué celular lo escaneaste?",
    "celular_ayuda": (
        "Los pasos para revisar el celular cambian según cuál es. Si no lo sabes, te mostramos "
        "los de Android y los de iPhone."
    ),
    "elegida": "Tu respuesta",
    "volver": "Volver",
    "de_nuevo": "Empezar de nuevo",
    "imprimir": "Imprimir estos pasos",
    "resumen": "Lo que nos contaste",
    "resumen_vacio": "Aquí verás lo que elijas, y podrás cambiarlo en cualquier momento.",
    "equipo": "Equipo",
    "que_paso": "Qué te pasó",
    "cambiar": "Cambiar",
    "hecha": "Ya lo hice",
    "hechas": "{n} de {total} hechas",
    "progreso": "Marca cada paso cuando lo termines. No se guarda: si cierras la página, se borra.",
    "cuidado": "Cuidado.",
    "otra_pestana": "Se abre en otra pestaña.",
    "pruebas": "Guarda las pruebas",
    "pruebas_ayuda": (
        "Las vas a necesitar para el reclamo en tu banco y para la denuncia. No borres el chat."
    ),
    "pruebas_cuidado": (
        "En las capturas no deben verse tus claves ni los códigos que te llegan por mensaje. "
        "Tápalos antes de enviarlas a alguien."
    ),
    "denunciar": "Dónde pedir ayuda o denunciar",
    "anuncio_eligio": "Elegiste «{texto}».",
    "anuncio_de_nuevo": "Empezamos de nuevo.",
    "anuncio_resultado": "Estos son tus pasos.",
    "ver_todo": "Ver todas las instrucciones",
    "segun": "Además, según lo que te haya pasado",
    "catalogo": "Cómo hacer cada paso",
    "catalogo_ayuda": (
        "Las instrucciones de cada paso de las situaciones de arriba. Si un paso cambia según "
        "el equipo, verás los pasos de cada uno con su nombre."
    ),
}


@dataclass(frozen=True)
class Pasos:
    """Los pasos de una acción para `sistema` (TODOS o uno de SISTEMAS)."""

    sistema: str
    nombre: str
    lista: tuple[str, ...]


@dataclass(frozen=True)
class AccionEnCatalogo:
    accion: Accion
    pasos: tuple[Pasos, ...]


@dataclass(frozen=True)
class Momento:
    id: str
    titulo: str
    # Las que van siempre y las que suma alguna respuesta.
    siempre: tuple[Accion, ...]
    segun: tuple[Accion, ...]


@dataclass(frozen=True)
class SituacionEnConsulta:
    situacion: Situacion
    momentos: tuple[Momento, ...]


@dataclass(frozen=True)
class Grupo:
    titulo: str
    situaciones: tuple[Situacion, ...]


def _orden(accion: Accion) -> tuple[int, int]:
    return tuple(CUANDO).index(accion.cuando), accion.prioridad


def catalogo() -> tuple[AccionEnCatalogo, ...]:
    """Cada acción una vez, con los pasos para todos y después los de cada sistema."""
    salida = []
    for accion in sorted(guia.ACCIONES.values(), key=_orden):
        pasos = [Pasos(TODOS, "", accion.pasos[TODOS])] if accion.pasos.get(TODOS) else []
        pasos += [
            Pasos(sistema, NOMBRES_SISTEMA[sistema], accion.pasos[sistema])
            for sistema in SISTEMAS
            if accion.pasos.get(sistema)
        ]
        salida.append(AccionEnCatalogo(accion, tuple(pasos)))
    return tuple(salida)


def consulta(situacion: Situacion) -> SituacionEnConsulta:
    """Una situación con los títulos de todas sus acciones posibles, por momento y en orden:
    primero las que van siempre y después las que suma alguna respuesta."""
    acciones = sorted(
        (guia.ACCIONES[a] for a in todas_las_acciones(situacion) if a in guia.ACCIONES),
        key=_orden,
    )
    siempre = set(situacion.acciones)
    momentos = []
    for cuando, titulo in CUANDO.items():
        del_momento = [accion for accion in acciones if accion.cuando == cuando]
        if del_momento:
            momentos.append(Momento(
                cuando, titulo,
                tuple(a for a in del_momento if a.id in siempre),
                tuple(a for a in del_momento if a.id not in siempre),
            ))
    return SituacionEnConsulta(situacion, tuple(momentos))


def grupos() -> tuple[Grupo, ...]:
    """Las situaciones del índice, separadas por el equipo en que pasan."""
    titulos = (
        (frozenset({COMPUTADORA, CELULAR}), "En cualquier equipo"),
        (frozenset({COMPUTADORA}), "En la computadora"),
        (frozenset({CELULAR}), "En el celular"),
    )
    salida = []
    for grupos_de, titulo in titulos:
        situaciones = tuple(s for s in guia.SITUACIONES if s.grupos == grupos_de)
        if situaciones:
            salida.append(Grupo(titulo, situaciones))
    return tuple(salida)


def _claves_de_preguntas() -> dict[Pregunta, str]:
    """Una clave por pregunta distinta: las que se repiten entre situaciones van una vez."""
    claves: dict[Pregunta, str] = {}
    for situacion in guia.SITUACIONES:
        for pregunta in situacion.preguntas:
            if pregunta not in claves:
                usada = pregunta.id in claves.values()
                claves[pregunta] = f"{situacion.id}/{pregunta.id}" if usada else pregunta.id
    return claves


def _pregunta(pregunta: Pregunta) -> dict:
    return {
        "texto": pregunta.texto,
        "ayuda": pregunta.ayuda,
        "opciones": [
            {
                "id": opcion.id,
                "texto": opcion.texto,
                "acciones": list(opcion.acciones),
                "gravedad": opcion.gravedad,
                "siguiente": opcion.siguiente,
            }
            for opcion in pregunta.opciones
        ],
    }


def _situacion(situacion: Situacion, claves: dict[Pregunta, str]) -> dict:
    return {
        "id": situacion.id,
        "titulo": situacion.titulo,
        "grupos": sorted(situacion.grupos),
        "gravedad": situacion.gravedad,
        "acciones": list(situacion.acciones),
        "primera": situacion.primera,
        "pide_celular": situacion.pide_celular,
        # El id de cada pregunta en la situación y su clave en `preguntas`.
        "preguntas": {pregunta.id: claves[pregunta] for pregunta in situacion.preguntas},
    }


def _dispositivos(lista) -> list[dict]:
    return [{"id": d.id, "nombre": d.nombre, "grupos": sorted(d.grupos)} for d in lista]


def datos() -> dict:
    """Lo que lee el asistente: la estructura de la guía. El texto de las acciones está en el
    catálogo de la página y no se repite aquí."""
    claves = _claves_de_preguntas()
    return {
        "dispositivos": _dispositivos(DISPOSITIVOS),
        "celulares": _dispositivos(CELULARES),
        "pasos_de": {dispositivo: list(s) for dispositivo, s in PASOS_DE.items()},
        "gravedades": list(GRAVEDADES),
        "gravedad": {g.id: {"titulo": g.titulo, "texto": g.texto} for g in GRAVEDAD.values()},
        "cuando": [[cuando, titulo] for cuando, titulo in CUANDO.items()],
        "situaciones": [_situacion(s, claves) for s in guia.SITUACIONES],
        "preguntas": {clave: _pregunta(pregunta) for pregunta, clave in claves.items()},
        "acciones": {
            accion_id: {"cuando": a.cuando, "prioridad": a.prioridad, "pasos": list(a.pasos)}
            for accion_id, a in guia.ACCIONES.items()
        },
        "textos": TEXTOS,
    }


def contexto() -> dict:
    """El contexto de `templates/guia.html`."""
    return {
        "grupos": grupos(),
        "situaciones": tuple(consulta(s) for s in guia.SITUACIONES),
        "catalogo": catalogo(),
        "canales": guia.CANALES,
        "pruebas": guia.comunes.PRUEBAS,
        "textos": TEXTOS,
        "datos": datos(),
    }
