"""Geometría de los gráficos de la consola, calculada en el servidor.

Los gráficos son SVG sin estilos en línea (la CSP los bloquea) y sin librerías: el área
de dibujo se estira al ancho disponible y los textos van en HTML, así se leen igual en un
celular. Cada barra o día es un enlace al explorador con los mismos filtros, y cada gráfico
va con una tabla de los mismos números. static/consola/js/graficos.js solo agrega el globo
con la cifra al pasar el mouse; sin JavaScript el título del enlace dice lo mismo.
"""

import math

from . import etiquetas
from .periodo import fecha_corta

PASO = 10
ALTO = 100
MAX_ETIQUETAS = 5


def num(valor: float) -> str:
    """Un número para un atributo SVG, siempre con punto decimal.

    Las plantillas en español escriben los decimales con coma («50,0»), que el SVG no acepta.
    """
    texto = f"{valor:.3f}".rstrip("0").rstrip(".")
    return texto or "0"


def techo(maximo: float) -> int:
    """Un tope redondo para el eje: 1, 2, 5, 10, 20, 50..."""
    if maximo <= 0:
        return 1
    base = 10 ** max(0, math.floor(math.log10(maximo)))
    for paso in (1, 2, 5, 10):
        if paso * base >= maximo:
            return paso * base
    return 10 * base


def _etiquetas_x(dias: list) -> list[str]:
    if not dias:
        return []
    if len(dias) <= MAX_ETIQUETAS:
        return [fecha_corta(d) for d in dias]
    posiciones = sorted({round(i * (len(dias) - 1) / (MAX_ETIQUETAS - 1))
                         for i in range(MAX_ETIQUETAS)})
    return [fecha_corta(dias[p]) for p in posiciones]


def _y(valor: float, tope: int) -> float:
    return round(ALTO - valor * ALTO / tope, 2)


def linea(dias: list[dict], *, clave: str = "total", anterior: str | None = None,
          enlace=None, unidad: str = "consultas") -> dict:
    """Una línea por día y, si hay, la del período anterior punteada.

    `enlace(dia)` devuelve los parámetros del explorador para ese día.
    """
    valores = [d[clave] for d in dias]
    previos = [d[anterior] for d in dias] if anterior else []
    tope = techo(max([*valores, *previos], default=0))

    def camino(serie):
        puntos = [f"{num(i * PASO + PASO / 2)},{num(_y(v, tope))}" for i, v in enumerate(serie)]
        return "M" + " L".join(puntos) if puntos else ""

    zonas = []
    for i, dia in enumerate(dias):
        texto = f"{fecha_corta(dia['dia'])}: {dia[clave]} {unidad}"
        if anterior:
            texto += f"; período anterior ({fecha_corta(dia['dia_anterior'])}): {dia[anterior]}"
        zonas.append({"x": i * PASO, "texto": texto,
                      "enlace": enlace(dia["dia"]) if enlace else ""})
    return {
        "ancho": max(PASO, len(dias) * PASO), "alto": ALTO, "paso": PASO, "tope": tope,
        "mitad": tope / 2 if tope > 1 else None, "y_mitad": num(ALTO / 2),
        "actual": camino(valores), "anterior": camino(previos) if anterior else "",
        "zonas": zonas, "etiquetas": _etiquetas_x([d["dia"] for d in dias]),
        "unidad": unidad,
    }


def apiladas(dias: list[dict], *, enlace=None, unidad: str = "consultas") -> dict:
    """Barras por día apiladas por nivel, con las filas sin nivel arriba en gris.

    `dias` sale de `metricas.por_dia(..., por_nivel=True)`. `enlace(dia, nivel)` devuelve
    los parámetros del explorador; nivel es "0" a "3" o "sin".
    """
    tope = techo(max((d["total"] for d in dias), default=0))
    barras = []
    for i, dia in enumerate(dias):
        base = ALTO
        tramos = []
        partes = [(str(n), etiquetas.NIVELES[n], etiquetas.CLAVES_NIVEL[n], c)
                  for n, c in enumerate(dia["niveles"])]
        partes.append(("sin", "Sin nivel", "sin", dia["sin_nivel"]))
        for nivel, texto, clase, cantidad in partes:
            if not cantidad:
                continue
            alto = cantidad * ALTO / tope
            base -= alto
            tramos.append({
                "y": num(base), "alto": num(alto), "clase": clase,
                "texto": f"{fecha_corta(dia['dia'])}, {texto}: {cantidad} {unidad}",
                "enlace": enlace(dia["dia"], nivel) if enlace else "",
            })
        barras.append({"x": i * PASO + 1, "tramos": tramos})
    return {
        "ancho": max(PASO, len(dias) * PASO), "alto": ALTO, "ancho_barra": PASO - 2,
        "tope": tope, "mitad": tope / 2 if tope > 1 else None, "y_mitad": num(ALTO / 2),
        "barras": barras, "etiquetas": _etiquetas_x([d["dia"] for d in dias]),
        "unidad": unidad,
    }


def horizontales(filas: list[dict], *, etiqueta: str = "texto", cantidad: str = "cantidad",
                 clase=None) -> list[dict]:
    """Cada fila con el largo de su barra en porcentaje del máximo."""
    maximo = max((f[cantidad] for f in filas), default=0) or 1
    return [
        {**fila, "etiqueta": fila[etiqueta], "valor": fila[cantidad],
         "largo": num(100 * fila[cantidad] / maximo) if fila[cantidad] else "",
         "clase": clase(fila) if clase else "total"}
        for fila in filas
    ]


def composicion(partes: list[dict]) -> list[dict]:
    """Una barra de 100 % partida en tramos, con su posición en porcentaje."""
    total = sum(p["cantidad"] for p in partes) or 1
    x = 0.0
    salida = []
    for parte in partes:
        largo = 100 * parte["cantidad"] / total
        salida.append({**parte, "x": num(x), "largo": num(largo) if largo else ""})
        x += largo
    return salida
