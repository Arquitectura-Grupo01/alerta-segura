"""Versiones de reglas guardadas en la base (tarea 21).

`motor.riesgo.calcular` sigue siendo una función pura que recibe la versión. Este módulo
la busca: `version_activa()` para un análisis nuevo y `version(numero)` para volver a
calcular uno guardado con la versión que usó. Si la tabla está vacía o la base falla,
vale `riesgo.VERSION_INICIAL`, que se carga en la base con `manage.py cargar_reglas`.

La versión activa se guarda en la memoria del proceso por `SEGUNDOS_EN_MEMORIA`, para no
leer la base en cada análisis. Otro proceso ve una versión recién aplicada a lo sumo
ese tiempo después.
"""

import logging
import threading
import time
from types import MappingProxyType

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from core.auditoria import registrar_evento
from core.models import TipoEvento
from motor import riesgo
from motor.models import VersionReglas

logger = logging.getLogger(__name__)

SEGUNDOS_EN_MEMORIA = 30
CATEGORIAS = (
    riesgo.FUENTES, riesgo.EDAD, riesgo.HEURISTICAS, riesgo.MARCA, riesgo.INGENIERIA_SOCIAL,
)
# Grupos de heurísticas en el orden del registro de señales, sin repetir.
GRUPOS = tuple(dict.fromkeys(riesgo.GRUPO_DE_SENAL.values()))
NIVELES = tuple(riesgo.Nivel)
# Pisos que fijan los requisitos y que ninguna versión puede aflojar: nunca Seguro con
# cobertura menor al 70 % ni para una web de menos de 30 días, y el modelo de lenguaje
# suma 10 puntos como máximo.
COBERTURA_MINIMA = 70
DIAS_WEB_NUEVA_MINIMO = 30
DIAS_WEB_NUEVA_MAXIMO = 365
APORTE_MAXIMO_MODELO = 10
HORAS_MAXIMAS_ANALISIS = 30 * 24
# Lo que dice la fila de la versión inicial cuando la carga `cargar_reglas`.
MOTIVO_INICIAL = "Versión inicial del código"

_cerrojo = threading.Lock()
# (momento de lectura, versión). None hasta la primera lectura.
_activa: tuple[float, riesgo.VersionReglas] | None = None
# Las versiones aplicadas no cambian, así que se guardan sin vencimiento.
_aplicadas: dict[str, riesgo.VersionReglas] = {}


def olvidar() -> None:
    """Borra lo guardado en memoria. La siguiente consulta lee la base."""
    global _activa
    with _cerrojo:
        _activa = None
        _aplicadas.clear()


def version_activa() -> riesgo.VersionReglas:
    """La versión con la que se calcula un análisis nuevo."""
    global _activa
    guardada = _activa
    ahora = time.monotonic()
    if guardada is not None and ahora - guardada[0] < SEGUNDOS_EN_MEMORIA:
        return guardada[1]
    try:
        fila = VersionReglas.objects.filter(activa=True).first()
    except DatabaseError:
        # Sin guardarla: apenas la base responda, vale la versión que tenga activa.
        logger.warning("No se pudo leer la versión de reglas activa. Se usa la inicial.")
        return riesgo.VERSION_INICIAL
    reglas = riesgo.VERSION_INICIAL if fila is None else _cargar(fila)
    with _cerrojo:
        _activa = (ahora, reglas)
    return reglas


def version(numero: str) -> riesgo.VersionReglas:
    """La versión con la que se calculó un análisis guardado.

    Si no está en la base, como las versiones 1 y 2, anteriores a esta tabla, vale la
    inicial.
    """
    if numero in _aplicadas:
        return _aplicadas[numero]
    try:
        fila = VersionReglas.objects.filter(numero=numero).first()
    except DatabaseError:
        logger.warning("No se pudo leer una versión de reglas. Se usa la inicial.")
        return riesgo.VERSION_INICIAL
    if fila is None:
        return riesgo.VERSION_INICIAL
    reglas = _cargar(fila)
    if fila.aplicada and reglas is not riesgo.VERSION_INICIAL:
        with _cerrojo:
            _aplicadas[numero] = reglas
    return reglas


def _cargar(fila: VersionReglas) -> riesgo.VersionReglas:
    try:
        return a_reglas(fila)
    except ValidationError:
        # El detalle no va al log: basta con saber qué versión revisar.
        logger.error("La versión de reglas %s no es válida. Se usa la inicial.", fila.numero)
        return riesgo.VERSION_INICIAL


# --- Conversión entre la fila y la versión que usa el motor -------------------------

def a_reglas(fila: VersionReglas) -> riesgo.VersionReglas:
    """Convierte una fila en la versión del motor. Levanta ValidationError si no es válida."""
    reglas = riesgo.VersionReglas(
        numero=fila.numero,
        pesos=MappingProxyType(_enteros_por_clave(fila.pesos, "pesos", CATEGORIAS)),
        puntos_heuristicas=MappingProxyType(
            _enteros_por_clave(fila.puntos_heuristicas, "puntos de heurísticas", GRUPOS)
        ),
        umbrales=_umbrales(fila.umbrales),
        aplicables=MappingProxyType(_aplicables(fila.aplicables)),
        cobertura_minima=fila.cobertura_minima,
        aporte_maximo_modelo=fila.aporte_maximo_modelo,
        suplantacion_minima=fila.suplantacion_minima,
        dias_web_nueva=fila.dias_web_nueva,
        vigencia_analisis=_vigencia(fila.vigencia_analisis),
    )
    validar(reglas)
    return reglas


def a_campos(reglas: riesgo.VersionReglas) -> dict:
    """Los campos de una fila con los valores de una versión del motor, listos para JSON."""
    return {
        "numero": reglas.numero,
        "pesos": {categoria: reglas.pesos[categoria] for categoria in CATEGORIAS},
        "puntos_heuristicas": {grupo: reglas.puntos_heuristicas[grupo] for grupo in GRUPOS},
        "umbrales": [[limite, int(nivel)] for limite, nivel in reglas.umbrales],
        "aplicables": {tipo: list(categorias) for tipo, categorias in reglas.aplicables.items()},
        "cobertura_minima": reglas.cobertura_minima,
        "aporte_maximo_modelo": reglas.aporte_maximo_modelo,
        "suplantacion_minima": reglas.suplantacion_minima,
        "dias_web_nueva": reglas.dias_web_nueva,
        "vigencia_analisis": [[tope, horas] for tope, horas in reglas.vigencia_analisis],
    }


def validar(reglas: riesgo.VersionReglas) -> None:
    """Revisa que la versión se pueda usar y que no afloje los pisos de los requisitos."""
    errores = []
    if not reglas.numero or len(reglas.numero) > 20:
        errores.append("El número de versión tiene de 1 a 20 caracteres.")
    if set(reglas.pesos) != set(CATEGORIAS):
        errores.append("Faltan o sobran pesos.")
    elif any(not 0 <= peso <= 100 for peso in reglas.pesos.values()):
        errores.append("Cada peso va de 0 a 100.")
    elif sum(reglas.pesos.values()) != 100:
        errores.append("Los pesos deben sumar 100.")
    else:
        for tipo, categorias in reglas.aplicables.items():
            if not sum(reglas.pesos.get(categoria, 0) for categoria in categorias):
                errores.append(f"Las señales de {tipo} quedan con peso 0.")
    if set(reglas.puntos_heuristicas) != set(GRUPOS):
        errores.append("Faltan o sobran puntos de heurísticas.")
    elif any(not 0 <= puntos <= 100 for puntos in reglas.puntos_heuristicas.values()):
        errores.append("Los puntos de cada heurística van de 0 a 100.")
    errores += _errores_de_umbrales(reglas.umbrales)
    errores += _errores_de_aplicables(reglas.aplicables)
    if not COBERTURA_MINIMA <= reglas.cobertura_minima <= 100:
        errores.append(f"La cobertura mínima va de {COBERTURA_MINIMA} a 100.")
    if not 0 <= reglas.aporte_maximo_modelo <= APORTE_MAXIMO_MODELO:
        errores.append(f"El aporte del modelo va de 0 a {APORTE_MAXIMO_MODELO}.")
    if not 1 <= reglas.suplantacion_minima <= 100:
        errores.append("La suplantación mínima va de 1 a 100.")
    if not DIAS_WEB_NUEVA_MINIMO <= reglas.dias_web_nueva <= DIAS_WEB_NUEVA_MAXIMO:
        errores.append(
            f"Una web nueva tiene de {DIAS_WEB_NUEVA_MINIMO} a {DIAS_WEB_NUEVA_MAXIMO} días."
        )
    errores += _errores_de_vigencia(reglas.vigencia_analisis)
    if errores:
        raise ValidationError(errores)


def _errores_de_umbrales(umbrales) -> list[str]:
    if tuple(nivel for _, nivel in umbrales) != NIVELES:
        return ["Hay un umbral por nivel, de Seguro a Peligro alto."]
    limites = [limite for limite, _ in umbrales]
    if limites[0] < 0 or limites[-1] != 100:
        return ["Los umbrales van de 0 a 100 y el último es 100."]
    if limites != sorted(set(limites)):
        return ["Cada umbral debe ser mayor que el anterior."]
    return []


def _errores_de_aplicables(aplicables) -> list[str]:
    if set(aplicables) != set(riesgo.VERSION_INICIAL.aplicables):
        return ["Faltan o sobran tipos de entrada."]
    for categorias in aplicables.values():
        if not categorias or len(set(categorias)) != len(categorias):
            return ["Cada tipo de entrada tiene señales y ninguna repetida."]
        if not set(categorias) <= set(CATEGORIAS):
            return ["Hay señales desconocidas en un tipo de entrada."]
    return []


def _errores_de_vigencia(vigencia) -> list[str]:
    if not vigencia or vigencia[-1][0] is not None:
        return ["El último tramo de vigencia no tiene tope de edad."]
    topes = [tope for tope, _ in vigencia[:-1]]
    if any(tope is None or tope < 1 for tope in topes) or topes != sorted(set(topes)):
        return ["Los tramos de vigencia van de menor a mayor edad."]
    if any(not 1 <= horas <= HORAS_MAXIMAS_ANALISIS for _, horas in vigencia):
        return [f"Un análisis sin hallazgos vale de 1 a {HORAS_MAXIMAS_ANALISIS} horas."]
    return []


def _entero(valor, nombre: str) -> int:
    # bool antes que int: en Python True es un int.
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ValidationError(f"{nombre} debe ser un número entero.")
    return valor


def _enteros_por_clave(valor, nombre: str, claves: tuple[str, ...]) -> dict[str, int]:
    if not isinstance(valor, dict) or set(valor) != set(claves):
        raise ValidationError(f"Faltan o sobran {nombre}.")
    return {clave: _entero(valor[clave], nombre) for clave in claves}


def _pares(valor, nombre: str) -> list[list]:
    if not isinstance(valor, list) or not valor:
        raise ValidationError(f"{nombre} debe ser una lista.")
    if any(not isinstance(par, list) or len(par) != 2 for par in valor):
        raise ValidationError(f"Cada elemento de {nombre} lleva dos valores.")
    return valor


def _umbrales(valor) -> tuple[tuple[int, riesgo.Nivel], ...]:
    umbrales = []
    for limite, nivel in _pares(valor, "umbrales"):
        nivel = _entero(nivel, "El nivel de un umbral")
        if nivel not in {int(n) for n in NIVELES}:
            raise ValidationError("Un umbral tiene un nivel que no existe.")
        umbrales.append((_entero(limite, "Un umbral"), riesgo.Nivel(nivel)))
    return tuple(umbrales)


def _aplicables(valor) -> dict[str, tuple[str, ...]]:
    if not isinstance(valor, dict):
        raise ValidationError("Las señales de cada tipo de entrada deben ser un objeto.")
    aplicables = {}
    for tipo, categorias in valor.items():
        if not isinstance(categorias, list) or not all(isinstance(c, str) for c in categorias):
            raise ValidationError("Las señales de un tipo de entrada deben ser una lista.")
        aplicables[tipo] = tuple(categorias)
    return aplicables


def _vigencia(valor) -> tuple[tuple[int | None, int], ...]:
    return tuple(
        (None if tope is None else _entero(tope, "Un tope de edad"), _entero(horas, "Las horas"))
        for tope, horas in _pares(valor, "vigencia de análisis")
    )


# --- Carga de la versión inicial -----------------------------------------------------

def cargar_inicial() -> tuple[VersionReglas, bool]:
    """Deja la versión inicial del código como activa si no hay ninguna activa.

    Devuelve la versión activa y si la acaba de activar. Correrla otra vez no cambia nada:
    nunca reemplaza una versión calibrada que ya esté activa.
    """
    with transaction.atomic():
        activa = VersionReglas.objects.select_for_update().filter(activa=True).first()
        if activa is not None:
            return activa, False
        fila = VersionReglas.objects.filter(numero=riesgo.VERSION_INICIAL.numero).first()
        if fila is None:
            fila = VersionReglas(
                **a_campos(riesgo.VERSION_INICIAL), motivo=MOTIVO_INICIAL,
            )
        fila.activa = True
        fila.aplicada_en = fila.aplicada_en or timezone.now()
        fila.save()
        registrar_evento(
            TipoEvento.CAMBIO_REGLAS, objeto=f"motor.VersionReglas:{fila.pk}",
            motivo=MOTIVO_INICIAL, detalle={"accion": "carga_inicial", "numero": fila.numero},
        )
    olvidar()
    return fila, True
