"""Cifras de la consola, con la unidad de conteo de docs/consola-metricas.md.

Reglas que valen para todo el módulo:
- Una consulta es una fila de `Analisis` sin origen. Los enlaces que salen de una captura,
  un QR o un texto tienen origen y se cuentan aparte, como enlaces derivados.
- Los días son de Lima. Un período en curso se compara hasta la misma hora.
- Las cifras de riesgo cuentan solo filas con nivel; las sin nivel se muestran por estado.
- Solo agregados del ORM (`aggregate`, `annotate`) y, para los códigos guardados en JSON,
  una lectura de solo esa columna. Ningún cálculo llama a una fuente externa ni al modelo.
"""

from collections import Counter, defaultdict
from datetime import timedelta
from statistics import median

from django.db.models import (
    BigIntegerField,
    Count,
    F,
    IntegerField,
    Max,
    Min,
    OuterRef,
    Q,
    Subquery,
)
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from analisis.heuristicas import ACORTADORES
from analisis.models import Analisis
from core.models import ContadorDiario, EventoAuditoria, TipoEvento
from curacion.models import Campana, ObservacionCampana, ReporteDesacuerdo, SolicitudRevision
from motor.riesgo import Nivel

from . import etiquetas
from .filtros import Filtros, aplicar
from .periodo import LIMA, Cambio, Periodo, porcentaje

TOP = 10
NIVELES = tuple(Nivel)
ENLACE = Analisis.Tipo.ENLACE
CONSULTA = Q(origen__isnull=True)
DERIVADO = Q(origen__isnull=False)
# Un día con al menos esto más que el promedio de los 7 anteriores, y un 50 % más, se marca.
SALTO_MINIMO = 10
SALTO_RELATIVO = 1.5
# Sin al menos esta cantidad de decisiones revisadas no se calcula ninguna tasa del motor.
DECISIONES_MINIMAS = 30
# Por región no se muestran grupos más chicos: una región con pocos casos identifica a alguien.
MINIMO_POR_REGION = 5


def _consulta_id():
    """La consulta a la que pertenece una fila: la suya o la de su origen."""
    return Coalesce("origen_id", "id", output_field=BigIntegerField())


def periodo_de(filtros: Filtros, consulta=None):
    base = consulta if consulta is not None else Analisis.objects.all()
    return base.filter(fecha__gte=filtros.periodo.inicio, fecha__lt=filtros.periodo.fin)


# --- Series por día -------------------------------------------------------------------------


def por_dia(consulta, periodo: Periodo, *, por_nivel: bool = False) -> list[dict]:
    """Filas por día de Lima, con los días sin filas en cero. Con `por_nivel`, cada día
    trae su cuenta por nivel y la de las filas sin nivel."""
    campos = ("dia", "nivel") if por_nivel else ("dia",)
    filas = (
        consulta.order_by().annotate(dia=TruncDate("fecha", tzinfo=LIMA))
        .values(*campos).annotate(cantidad=Count("id"))
    )
    conteo: dict = defaultdict(Counter)
    for fila in filas:
        conteo[fila["dia"]][fila.get("nivel", "total")] += fila["cantidad"]
    salida = []
    for dia in periodo.dias_lista():
        dia_conteo = conteo.get(dia, Counter())
        fila = {"dia": dia, "total": sum(dia_conteo.values())}
        if por_nivel:
            fila["niveles"] = [dia_conteo.get(nivel.value, 0) for nivel in NIVELES]
            fila["sin_nivel"] = dia_conteo.get(None, 0)
        salida.append(fila)
    return salida


# --- Resumen ------------------------------------------------------------------------------


def _base_resumen(filtros: Filtros):
    """Filas del tipo y departamento elegidos: las consultas que los cumplen y los enlaces
    que salieron de ellas."""
    consulta = Analisis.objects.all()
    for campo, valor in (("tipo_entrada", filtros.tipo), ("departamento", filtros.departamento)):
        if valor:
            consulta = consulta.filter(
                Q(origen__isnull=True, **{campo: valor})
                | Q(origen__isnull=False, **{f"origen__{campo}": valor})
            )
    return consulta


def _totales(consulta, desde, hasta) -> dict:
    return consulta.filter(fecha__gte=desde, fecha__lt=hasta).aggregate(
        consultas=Count("id", filter=CONSULTA),
        con_nivel=Count("id", filter=CONSULTA & Q(nivel__isnull=False)),
        riesgo=Count("id", filter=CONSULTA & Q(nivel__gte=Nivel.PELIGROSO)),
        sin_nivel=Count("id", filter=CONSULTA & Q(nivel__isnull=True)),
        derivados=Count("id", filter=DERIVADO),
        enlaces=Count("id", filter=Q(tipo_entrada=ENLACE)),
        enlaces_cache=Count("id", filter=Q(tipo_entrada=ENLACE, desde_cache=True)),
    )


def resumen(filtros: Filtros, ahora=None) -> dict:
    """Lo que pasó en el período frente al anterior, con la misma unidad que el explorador."""
    periodo = filtros.periodo
    ahora = ahora or timezone.now()
    base = _base_resumen(filtros)
    actual = _totales(base, periodo.inicio, periodo.corte(ahora))
    inicio_anterior, corte_anterior = periodo.ventana_anterior(ahora)
    anterior = _totales(base, inicio_anterior, corte_anterior)
    consultas_periodo = periodo_de(filtros, base).filter(CONSULTA)

    por_nivel = dict(
        consultas_periodo.order_by().values_list("nivel").annotate(cantidad=Count("id"))
    )
    resultados = [
        {
            "nivel": nivel.value, "clave": nivel.clave, "texto": nivel.texto,
            "cantidad": por_nivel.get(nivel.value, 0),
            "porcentaje": porcentaje(por_nivel.get(nivel.value, 0), actual["con_nivel"]),
            "enlace": filtros.enlace(nivel=str(nivel.value)),
        }
        for nivel in NIVELES
    ]
    sin_nivel = [
        {
            "estado": fila["estado"], "texto": etiquetas.nombre(etiquetas.ESTADOS, fila["estado"]),
            "cantidad": fila["cantidad"],
            "porcentaje": porcentaje(fila["cantidad"], actual["consultas"]),
            "enlace": filtros.enlace(nivel="sin", estado=fila["estado"]),
        }
        for fila in consultas_periodo.filter(nivel__isnull=True).order_by().values("estado")
        .annotate(cantidad=Count("id")).order_by("-cantidad", "estado")
    ]
    por_tipo = [
        {
            "tipo": fila["tipo_entrada"],
            "texto": etiquetas.nombre(etiquetas.TIPOS, fila["tipo_entrada"]),
            "cantidad": fila["cantidad"], "riesgo": fila["riesgo"], "sin_nivel": fila["sin_nivel"],
            "porcentaje": porcentaje(fila["cantidad"], actual["consultas"]),
            "enlace": filtros.enlace(tipo=fila["tipo_entrada"]),
        }
        for fila in consultas_periodo.order_by().values("tipo_entrada").annotate(
            cantidad=Count("id"),
            riesgo=Count("id", filter=Q(nivel__gte=Nivel.PELIGROSO)),
            sin_nivel=Count("id", filter=Q(nivel__isnull=True)),
        ).order_by("-cantidad")
    ]
    dias = por_dia(consultas_periodo, periodo, por_nivel=True)
    anteriores = por_dia(
        _base_resumen(filtros).filter(CONSULTA, fecha__gte=periodo.anterior().inicio,
                                      fecha__lt=periodo.anterior().fin),
        periodo.anterior(),
    )
    for dia, previo in zip(dias, anteriores, strict=True):
        dia["anterior"] = previo["total"]
        dia["dia_anterior"] = previo["dia"]
    return {
        "periodo": periodo,
        "incompleto": periodo.incompleto(ahora),
        "corte": periodo.corte(ahora),
        "actual": actual,
        "anterior": anterior,
        "cambios": {clave: Cambio(actual[clave], anterior[clave]) for clave in actual},
        "porcentaje_riesgo": porcentaje(actual["riesgo"], actual["con_nivel"]),
        "porcentaje_sin_nivel": porcentaje(actual["sin_nivel"], actual["consultas"]),
        "porcentaje_cache": porcentaje(actual["enlaces_cache"], actual["enlaces"]),
        "resultados": resultados,
        "sin_nivel": sin_nivel,
        "por_tipo": por_tipo,
        "dias": dias,
        "saltos": saltos_de_volumen(filtros, ahora),
        "entidades": entidades(filtros, ahora=ahora),
        "departamentos": por_departamento(consultas_periodo),
    }


def por_departamento(consulta) -> dict:
    """Consultas por departamento aproximado. Los grupos de menos de MINIMO_POR_REGION se
    suman en «ocultos», sin decir cuáles son."""
    filas = (
        consulta.order_by().values("departamento").annotate(cantidad=Count("id"))
        .order_by("-cantidad", "departamento")
    )
    visibles, ocultos, grupos_ocultos = [], 0, 0
    for fila in filas:
        if fila["cantidad"] >= MINIMO_POR_REGION:
            visibles.append({"departamento": fila["departamento"] or "Sin dato",
                             "cantidad": fila["cantidad"]})
        else:
            ocultos += fila["cantidad"]
            grupos_ocultos += 1
    return {"visibles": visibles, "ocultos": ocultos, "grupos_ocultos": grupos_ocultos}


def saltos_de_volumen(filtros: Filtros, ahora=None) -> list[dict]:
    """Días del período con muchas más (o muchas menos) consultas que los 7 anteriores."""
    periodo = filtros.periodo
    ahora = ahora or timezone.now()
    extendido = Periodo(periodo.desde - timedelta(days=7), periodo.hasta)
    consulta = _base_resumen(filtros).filter(
        CONSULTA, fecha__gte=extendido.inicio, fecha__lt=extendido.fin,
    )
    dias = por_dia(consulta, extendido)
    hoy = ahora.astimezone(LIMA).date()
    salida = []
    for posicion in range(7, len(dias)):
        dia = dias[posicion]
        if dia["dia"] >= hoy:
            # Un día a medio pasar no se compara con días completos.
            continue
        previos = [d["total"] for d in dias[posicion - 7:posicion]]
        promedio = sum(previos) / 7
        diferencia = dia["total"] - promedio
        if dia["total"] >= promedio * SALTO_RELATIVO and diferencia >= SALTO_MINIMO:
            salida.append({"dia": dia["dia"], "total": dia["total"],
                           "promedio": round(promedio, 1), "sentido": "sube"})
        elif promedio >= 2 * SALTO_MINIMO and dia["total"] <= promedio / 2:
            salida.append({"dia": dia["dia"], "total": dia["total"],
                           "promedio": round(promedio, 1), "sentido": "baja"})
    return sorted(salida, key=lambda fila: fila["dia"], reverse=True)[:5]


def entidades(filtros: Filtros, *, ahora=None, top: int = TOP) -> list[dict]:
    """Entidades suplantadas, contadas por consulta: un texto que nombra al BCP y su enlace
    que imita al BCP son una sola consulta."""
    periodo = filtros.periodo
    ahora = ahora or timezone.now()
    consulta = aplicar(Analisis.objects.all(), filtros, periodo=False, origen=False).exclude(
        marca_suplantada="",
    )

    def contar(desde, hasta):
        return {
            fila["marca_suplantada"]: fila
            for fila in consulta.filter(fecha__gte=desde, fecha__lt=hasta).order_by()
            .values("marca_suplantada").annotate(
                consultas=Count(_consulta_id(), distinct=True),
                riesgo=Count(_consulta_id(), distinct=True, filter=Q(nivel__gte=Nivel.PELIGROSO)),
                dominios=Count("dominio", distinct=True),
            )
        }

    actual = contar(periodo.inicio, periodo.corte(ahora))
    anterior = contar(*periodo.ventana_anterior(ahora))
    filas = sorted(actual.values(), key=lambda f: (-f["consultas"], f["marca_suplantada"]))
    return [
        {
            **fila,
            "cambio": Cambio(fila["consultas"], anterior.get(fila["marca_suplantada"], {})
                             .get("consultas", 0)),
            "enlace": filtros.enlace(marca=fila["marca_suplantada"], origen="todos"),
        }
        for fila in filas[:top]
    ]


# --- Estado actual ------------------------------------------------------------------------


def pendientes() -> dict:
    """Lo que espera a un administrador, sin importar el período."""
    reportes = ReporteDesacuerdo.objects.filter(estado=ReporteDesacuerdo.Estado.PENDIENTE)
    pedidos = SolicitudRevision.objects.filter(estado=SolicitudRevision.Estado.PENDIENTE)
    webs = set(reportes.values_list("analisis__dominio", flat=True))
    webs |= set(pedidos.values_list("dominio", flat=True))
    mas_antiguo = min(
        [f for f in (reportes.aggregate(m=Min("fecha"))["m"],
                     pedidos.aggregate(m=Min("fecha"))["m"]) if f],
        default=None,
    )
    return {
        "reportes": reportes.count(),
        "pedidos": pedidos.count(),
        "casos": len(webs),
        "mas_antiguo": mas_antiguo,
        "campanas_activas": Campana.objects.activas().count(),
    }


# --- Explorador ---------------------------------------------------------------------------

ORDENES = {
    "fecha": ("fecha", "id"),
    "-fecha": ("-fecha", "-id"),
    "nivel": ("nivel", "-fecha"),
    "-nivel": ("-nivel", "-fecha"),
    "puntaje": ("puntaje", "-fecha"),
    "-puntaje": ("-puntaje", "-fecha"),
    "cobertura": ("cobertura", "-fecha"),
    "-cobertura": ("-cobertura", "-fecha"),
    "dominio": ("dominio", "-fecha"),
    "-dominio": ("-dominio", "-fecha"),
    "tipo": ("tipo_entrada", "-fecha"),
    "-tipo": ("-tipo_entrada", "-fecha"),
}


def explorador(filtros: Filtros, orden: str, *, puede_ver_direcciones: bool):
    """Las filas filtradas y ordenadas, listas para paginar. Sin nivel va al final."""
    consulta = aplicar(Analisis.objects.all(), filtros, puede_ver_direcciones=puede_ver_direcciones)
    campos = ORDENES.get(orden, ORDENES["-fecha"])
    principal = campos[0]
    if principal == "nivel":
        principal = F("nivel").asc(nulls_last=True)
    elif principal == "-nivel":
        principal = F("nivel").desc(nulls_last=True)
    # Cuentas en subconsultas y no con JOIN y GROUP BY: así PostgreSQL ordena y corta la
    # página primero y cuenta solo para esas filas (docs/consola.md, «Rendimiento»).
    return consulta.select_related("direccion_recibida", "origen").annotate(
        n_enlaces=_cuenta(Analisis.objects, "origen"),
        n_reportes=_cuenta(ReporteDesacuerdo.objects, "analisis"),
    ).order_by(principal, campos[1])


def _cuenta(gestor, campo: str):
    filas = (gestor.filter(**{campo: OuterRef("pk")}).order_by().values(campo)
             .annotate(n=Count("pk")).values("n")[:1])
    return Coalesce(Subquery(filas, output_field=IntegerField()), 0)


# --- Direcciones --------------------------------------------------------------------------


def direcciones(filtros: Filtros, ahora=None) -> dict:
    """Enlaces analizados (pegados y derivados) y sus direcciones, por dimensión."""
    # Pegados y derivados: un enlace que vino en una captura también es una dirección.
    filtros = filtros.con(tipo=ENLACE, origen="todos")
    enlaces = aplicar(Analisis.objects.all(), filtros)
    totales = enlaces.aggregate(
        enlaces=Count("id"),
        pegados=Count("id", filter=CONSULTA),
        derivados=Count("id", filter=DERIVADO),
        con_direccion=Count("id", filter=Q(direccion_recibida__isnull=False)),
        exactas=Count("direccion_recibida", distinct=True),
        normalizadas=Count("direccion_recibida__huella_normalizada", distinct=True),
        dominios=Count("dominio", distinct=True),
        con_redireccion=Count("id", filter=Q(redirecciones__gt=0)),
        otra_web=Count("id", filter=~Q(dominio_origen="")),
        cache=Count("id", filter=Q(desde_cache=True)),
        riesgo=Count("id", filter=Q(nivel__gte=Nivel.PELIGROSO)),
    )
    acortados = enlaces.filter(
        Q(dominio_origen__in=ACORTADORES) | Q(dominio__in=ACORTADORES)
    )
    totales["acortados"] = acortados.count()
    totales["acortados_con_destino"] = acortados.filter(dominio_origen__in=ACORTADORES).count()
    desde = Analisis.objects.filter(direccion_recibida__isnull=False).aggregate(
        m=Min("fecha"))["m"]

    exactas = list(
        enlaces.filter(direccion_recibida__isnull=False).order_by()
        .values("direccion_recibida", "direccion_recibida__url", "direccion_recibida__dominio",
                "direccion_recibida__patron", "direccion_recibida__recortada")
        .annotate(
            cantidad=Count("id"), consultas=Count(_consulta_id(), distinct=True),
            primera=Min("fecha"), ultima=Max("fecha"), nivel=Max("nivel"),
            destinos=Count("direccion_final", distinct=True),
        ).order_by("-cantidad", "-ultima")[:TOP]
    )
    patrones = list(
        enlaces.filter(direccion_recibida__isnull=False).order_by()
        .values("direccion_recibida__dominio", "direccion_recibida__patron")
        .annotate(
            cantidad=Count("id"), exactas=Count("direccion_recibida", distinct=True),
            primera=Min("fecha"), ultima=Max("fecha"), nivel=Max("nivel"),
        ).filter(exactas__gte=1).order_by("-cantidad", "direccion_recibida__dominio")[:TOP]
    )
    dominios = list(
        enlaces.exclude(dominio="").order_by().values("dominio").annotate(
            cantidad=Count("id"), exactas=Count("direccion_recibida", distinct=True),
            primera=Min("fecha"), ultima=Max("fecha"),
            riesgo=Count("id", filter=Q(nivel__gte=Nivel.PELIGROSO)), nivel_maximo=Max("nivel"),
            origenes=Count("dominio_origen", distinct=True, filter=~Q(dominio_origen="")),
        ).order_by("-cantidad", "dominio")[:TOP]
    )
    for fila in exactas:
        fila["enlace"] = filtros.enlace(direccion=fila["direccion_recibida"], origen="todos")
    for fila in patrones:
        fila["enlace"] = filtros.enlace(web="", patron=fila["direccion_recibida__patron"],
                                        dominio=fila["direccion_recibida__dominio"],
                                        origen="todos")
    for fila in dominios:
        fila["enlace"] = filtros.enlace(web=fila["dominio"], origen="todos")
    return {
        "totales": totales,
        "desde": desde,
        "exactas": exactas,
        "patrones": patrones,
        "dominios": dominios,
        "dias": por_dia(enlaces, filtros.periodo, por_nivel=True),
        "entidades": entidades(filtros.con(origen="todos"), ahora=ahora),
        "filtros": filtros,
    }


# --- Contenidos: QR, capturas y textos -----------------------------------------------------


def _contenidos(consulta) -> list[dict]:
    """Solo la columna `contenido` de las filas, para contar los códigos guardados en JSON."""
    return [c if isinstance(c, dict) else {} for c in consulta.values_list("contenido", flat=True)]


def _ranking(contador: Counter, nombres: dict, enlace=None, top: int = TOP) -> list[dict]:
    total = sum(contador.values())
    return [
        {"codigo": codigo, "texto": etiquetas.nombre(nombres, codigo), "cantidad": cantidad,
         "porcentaje": porcentaje(cantidad, total),
         "enlace": enlace(codigo) if enlace else ""}
        for codigo, cantidad in contador.most_common(top)
    ]


def _distribucion(consulta, filtros: Filtros) -> dict:
    """Resultados y estados de un grupo de consultas, con los sin nivel aparte."""
    por_nivel = dict(consulta.order_by().values_list("nivel").annotate(c=Count("id")))
    total = sum(por_nivel.values())
    con_nivel = total - por_nivel.get(None, 0)
    return {
        "total": total,
        "con_nivel": con_nivel,
        "niveles": [
            {"nivel": n.value, "clave": n.clave, "texto": n.texto,
             "cantidad": por_nivel.get(n.value, 0),
             "porcentaje": porcentaje(por_nivel.get(n.value, 0), con_nivel),
             "enlace": filtros.enlace(nivel=str(n.value))}
            for n in NIVELES
        ],
        "estados": [
            {"estado": f["estado"], "texto": etiquetas.nombre(etiquetas.ESTADOS, f["estado"]),
             "cantidad": f["c"], "porcentaje": porcentaje(f["c"], total),
             "enlace": filtros.enlace(nivel="sin", estado=f["estado"])}
            for f in consulta.filter(nivel__isnull=True).order_by().values("estado")
            .annotate(c=Count("id")).order_by("-c")
        ],
    }


def _modelo(contenidos: list[dict]) -> dict:
    estados, tipos, indicadores, segundos = Counter(), Counter(), Counter(), []
    for contenido in contenidos:
        modelo = contenido.get("modelo") or {}
        if not modelo:
            continue
        estados[modelo.get("estado") or "sin_dato"] += 1
        if modelo.get("tipo"):
            tipos[modelo["tipo"]] += 1
        indicadores.update(modelo.get("indicadores") or [])
        if modelo.get("estado") == "ok" and isinstance(modelo.get("segundos"), (int, float)):
            segundos.append(float(modelo["segundos"]))
    segundos.sort()
    return {
        "pedidos": sum(estados.values()),
        "estados": _ranking(estados, etiquetas.ESTADOS_MODELO),
        "ok": estados.get("ok", 0),
        "porcentaje_ok": porcentaje(estados.get("ok", 0), sum(estados.values())),
        "tipos": _ranking(tipos, etiquetas.TIPOS_IMAGEN),
        "indicadores": _ranking(indicadores, etiquetas.INDICADORES),
        "mediana": round(median(segundos), 1) if segundos else None,
        "p95": round(segundos[min(len(segundos) - 1, int(0.95 * len(segundos)))], 1)
        if segundos else None,
        "medidos": len(segundos),
        "segundos_total": round(sum(segundos), 1),
    }


def _enlaces_de(consulta, filtros: Filtros) -> dict:
    """Los enlaces derivados de un grupo de consultas y sus resultados."""
    hijos = Analisis.objects.filter(origen__in=consulta.values("id"))
    datos = _distribucion(hijos, filtros.con(origen="derivados", tipo=ENLACE))
    datos["consultas_con_enlaces"] = consulta.filter(enlaces__isnull=False).distinct().count()
    datos["dominios"] = list(
        hijos.exclude(dominio="").order_by().values("dominio")
        .annotate(cantidad=Count("id"), nivel=Max("nivel")).order_by("-cantidad")[:TOP]
    )
    for fila in datos["dominios"]:
        fila["enlace"] = filtros.enlace(origen="derivados", tipo=ENLACE, web=fila["dominio"])
    return datos


def qr(filtros: Filtros) -> dict:
    """Consultas que eran un QR y capturas que traían uno. Un QR no es una persona."""
    periodo = periodo_de(filtros)
    comunes = aplicar(Analisis.objects.all(), filtros.con(tipo="", origen="consultas"))
    consultas_qr = comunes.filter(tipo_entrada=Analisis.Tipo.QR)
    capturas_con_qr = comunes.filter(tipo_entrada=Analisis.Tipo.CAPTURA,
                                     contenido__qr__0__isnull=False)
    tipos, por_imagen, abre_app = Counter(), Counter(), 0
    contenidos = _contenidos(consultas_qr) + _contenidos(capturas_con_qr)
    for contenido in contenidos:
        codigos = contenido.get("qr") or []
        tipos.update(codigos)
        por_imagen[len(codigos)] += 1
        abre_app += bool(contenido.get("qr_abre_app"))
    filtros_qr = filtros.con(tipo=Analisis.Tipo.QR, origen="consultas")
    return {
        "consultas": consultas_qr.count(),
        "capturas_con_qr": capturas_con_qr.count(),
        "codigos": sum(tipos.values()),
        "varios": sum(c for n, c in por_imagen.items() if n > 1),
        "tipos": _ranking(tipos, etiquetas.TIPOS_QR),
        "pagos": tipos.get("pago", 0),
        "abre_app": abre_app,
        "distribucion": _distribucion(consultas_qr, filtros_qr),
        "destinos": _enlaces_de(consultas_qr, filtros_qr),
        "dias": por_dia(consultas_qr, filtros.periodo, por_nivel=True),
        "enlace_capturas": filtros.enlace(tipo=Analisis.Tipo.CAPTURA, con_qr="si"),
        "enlace_consultas": filtros_qr.enlace(),
        "hay_periodo": periodo.exists(),
    }


def capturas(filtros: Filtros) -> dict:
    """Capturas de pantalla: resultados, legibilidad, enlaces, QR y el modelo local."""
    filtros_cap = filtros.con(tipo=Analisis.Tipo.CAPTURA, origen="consultas")
    consulta = aplicar(Analisis.objects.all(), filtros_cap)
    contenidos = _contenidos(consulta)
    return {
        "total": len(contenidos),
        "con_qr": sum(1 for c in contenidos if c.get("qr")),
        "con_texto": sum(1 for c in contenidos if c.get("hay_texto")),
        "con_pago": sum(1 for c in contenidos if c.get("constancia_de_pago")),
        "sin_analizar": sum(int(c.get("enlaces_sin_analizar") or 0) for c in contenidos),
        "distribucion": _distribucion(consulta, filtros_cap),
        "enlaces": _enlaces_de(consulta, filtros_cap),
        "modelo": _modelo(contenidos),
        "dias": por_dia(consulta, filtros.periodo, por_nivel=True),
        "enlace_qr": filtros_cap.enlace(con_qr="si"),
        "filtros": filtros_cap,
    }


def textos(filtros: Filtros) -> dict:
    """Mensajes pegados: categorías, modalidades, entidades y enlaces, sin el texto."""
    filtros_txt = filtros.con(tipo=Analisis.Tipo.TEXTO, origen="consultas")
    consulta = aplicar(Analisis.objects.all(), filtros_txt)
    contenidos = _contenidos(consulta)
    categorias, patrones, marcas = Counter(), Counter(), Counter()
    for contenido in contenidos:
        categorias.update(contenido.get("categorias") or [])
        patrones.update(contenido.get("patrones") or [])
        marcas.update(contenido.get("marcas") or [])
    reglas = Counter()
    for activas in consulta.values_list("reglas", flat=True):
        reglas.update(activas or [])
    return {
        "total": len(contenidos),
        "con_categoria": sum(1 for c in contenidos if c.get("categorias")),
        "categorias": _ranking(categorias, etiquetas.CATEGORIAS,
                               lambda c: filtros_txt.enlace(senal=f"c:{c}")),
        "patrones": _ranking(patrones, etiquetas.PATRONES),
        "marcas": _ranking(marcas, {}),
        "reglas": _ranking(reglas, etiquetas.REGLAS,
                           lambda c: filtros_txt.enlace(senal=f"r:{c}")),
        "distribucion": _distribucion(consulta, filtros_txt),
        "enlaces": _enlaces_de(consulta, filtros_txt),
        "modelo": _modelo(contenidos),
        "dias": por_dia(consulta, filtros.periodo, por_nivel=True),
        "filtros": filtros_txt,
    }


# --- Contadores diarios -------------------------------------------------------------------


def contadores(eventos, periodo: Periodo) -> dict:
    """Totales por evento y valor en el período, y desde cuándo se mide cada evento."""
    totales: dict = defaultdict(Counter)
    for fila in ContadorDiario.objects.filter(
        evento__in=eventos, dia__gte=periodo.desde, dia__lte=periodo.hasta,
    ).values_list("evento", "valor", "cantidad"):
        totales[fila[0]][fila[1]] += fila[2]
    desde = dict(
        ContadorDiario.objects.filter(evento__in=eventos).order_by().values_list("evento")
        .annotate(m=Min("dia"))
    )
    return {"totales": totales, "desde": desde}


def cobertura_de(desde_por_evento: dict, eventos, periodo: Periodo) -> dict:
    """«no_medido» si el período terminó antes de medir, «parcial» si empezó antes y «total»."""
    fechas = [desde_por_evento[e] for e in eventos if e in desde_por_evento]
    if not fechas:
        return {"estado": "no_medido", "desde": None}
    desde = min(fechas)
    if desde > periodo.hasta:
        return {"estado": "no_medido", "desde": desde}
    if desde > periodo.desde:
        return {"estado": "parcial", "desde": desde}
    return {"estado": "total", "desde": desde}


EVENTOS_GUIA = (
    "guia_apertura", "guia_contexto_vencido", "guia_respuestas_invalidas", "guia_detalle",
    "guia_plan", "guia_plan_canal", "guia_redaccion", "guia_redaccion_motivo",
    "guia_redaccion_tiempo",
)


def guia(filtros: Filtros) -> dict:
    from django.conf import settings

    from analisis import modelo, redaccion
    from catalogo.models import CanalOficial, Marca

    periodo = filtros.periodo
    datos = contadores(EVENTOS_GUIA, periodo)
    t = datos["totales"]
    serie = defaultdict(Counter)
    for dia, evento, cantidad in ContadorDiario.objects.filter(
        evento__in=("guia_apertura", "guia_plan"), dia__gte=periodo.desde, dia__lte=periodo.hasta,
    ).values_list("dia", "evento", "cantidad"):
        serie[dia][evento] += cantidad
    dias = [{"dia": d, "aperturas": serie[d]["guia_apertura"], "planes": serie[d]["guia_plan"]}
            for d in periodo.dias_lista()]
    hoy = timezone.localdate()
    vigentes = CanalOficial.objects.vigentes()
    marcas_con_canal = vigentes.values("marca").distinct().count()
    return {
        "cobertura": cobertura_de(datos["desde"], EVENTOS_GUIA, periodo),
        "aperturas": _ranking(t["guia_apertura"], etiquetas.APERTURAS),
        "total_aperturas": sum(t["guia_apertura"].values()),
        "planes": _ranking(t["guia_plan"], etiquetas.GRAVEDADES),
        "total_planes": sum(t["guia_plan"].values()),
        "canal": _ranking(t["guia_plan_canal"], etiquetas.CANAL_EN_PLAN),
        "redaccion": _ranking(t["guia_redaccion"], etiquetas.REDACCION),
        "total_redaccion": sum(t["guia_redaccion"].values()),
        "motivos": _ranking(t["guia_redaccion_motivo"], etiquetas.MOTIVOS_REDACCION),
        "tiempos": [{"tramo": tramo, "cantidad": t["guia_redaccion_tiempo"].get(tramo, 0)}
                    for tramo in _tramos()],
        "vencidos": t["guia_contexto_vencido"].get("", 0),
        "invalidas": t["guia_respuestas_invalidas"].get("", 0),
        "detalle": t["guia_detalle"].get("", 0),
        "dias": dias,
        "ia": {
            "encendida": bool(settings.ALERTA_GUIA_IA),
            "modelo_configurado": modelo.habilitado(),
            "solo_despierto": bool(settings.ALERTA_GUIA_IA_SOLO_DESPIERTO),
            "tope_diario": settings.ALERTA_GUIA_IA_DIARIO,
            "usado_hoy": redaccion.presupuesto_usado(),
            "segundos": settings.ALERTA_GUIA_IA_SEGUNDOS,
        },
        "canales": {
            "vigentes": vigentes.count(),
            "marcas_con_canal": marcas_con_canal,
            "marcas_activas": Marca.objects.filter(activa=True).count(),
            "pendientes": CanalOficial.objects.filter(estado=CanalOficial.Estado.PENDIENTE).count(),
            "vencidos": CanalOficial.objects.filter(
                estado=CanalOficial.Estado.APROBADO, revisar_antes__lt=hoy).count(),
            "por_vencer": CanalOficial.objects.filter(
                estado=CanalOficial.Estado.APROBADO, revisar_antes__gte=hoy,
                revisar_antes__lt=hoy + timedelta(days=30)).count(),
        },
        "consultas_con_guia": periodo_de(filtros).filter(
            CONSULTA, nivel__gte=Nivel.TEN_CUIDADO).count(),
    }


def _tramos():
    from core.contadores import TRAMOS

    return TRAMOS


# --- Amenazas y revisión ------------------------------------------------------------------


def amenazas(filtros: Filtros, ahora=None) -> dict:
    periodo = filtros.periodo
    ahora = ahora or timezone.now()
    en_periodo = {"fecha__gte": periodo.inicio, "fecha__lt": periodo.fin}
    reportes = ReporteDesacuerdo.objects.filter(**en_periodo)
    decisiones_rep = ReporteDesacuerdo.objects.filter(
        resuelto_en__gte=periodo.inicio, resuelto_en__lt=periodo.fin)
    decisiones_ped = SolicitudRevision.objects.filter(
        resuelto_en__gte=periodo.inicio, resuelto_en__lt=periodo.fin)
    decisiones = Counter(dict(decisiones_rep.order_by().values_list("decision").annotate(
        c=Count("id"))))
    decisiones.update(dict(decisiones_ped.order_by().values_list("decision").annotate(
        c=Count("id"))))
    total_decisiones = sum(decisiones.values())
    observaciones = (
        ObservacionCampana.objects.filter(**en_periodo).order_by().values("campana")
        .annotate(cantidad=Count("id"), ultima=Max("fecha"))
    )
    por_campana = {f["campana"]: f for f in observaciones}
    campanas = list(Campana.objects.filter(pk__in=por_campana, fusionada_en__isnull=True))
    filas_campana = sorted(
        [{"campana": c, "en_periodo": por_campana[c.pk]["cantidad"],
          "enlace": filtros.enlace(campana=c.pk, origen="todos")} for c in campanas],
        key=lambda f: (-f["en_periodo"], -f["campana"].volumen),
    )[:TOP]
    modalidades = Counter(dict(
        periodo_de(filtros).exclude(modalidad="").order_by().values_list("modalidad")
        .annotate(c=Count(_consulta_id(), distinct=True))
    ))
    return {
        "entidades": entidades(filtros.con(origen="todos"), ahora=ahora),
        "modalidades": _ranking(modalidades, etiquetas.MODALIDAD,
                                lambda c: filtros.enlace(modalidad=c, origen="todos")),
        "reportes": reportes.aggregate(
            total=Count("id"),
            era_estafa=Count("id", filter=Q(tipo=ReporteDesacuerdo.Tipo.ERA_ESTAFA)),
            era_legitimo=Count("id", filter=Q(tipo=ReporteDesacuerdo.Tipo.ERA_LEGITIMO)),
            pendientes=Count("id", filter=Q(estado=ReporteDesacuerdo.Estado.PENDIENTE)),
        ),
        "pedidos": SolicitudRevision.objects.filter(**en_periodo).count(),
        "decisiones": [
            {"decision": d, "texto": {"confirmar": "Fraude confirmado", "descartar": "Descartado",
                                      "falso_positivo": "Falso positivo confirmado"}.get(d, d),
             "cantidad": decisiones.get(d, 0)}
            for d in ("confirmar", "falso_positivo", "descartar")
        ],
        "total_decisiones": total_decisiones,
        "decisiones_suficientes": total_decisiones >= DECISIONES_MINIMAS,
        "decisiones_minimas": DECISIONES_MINIMAS,
        "campanas": filas_campana,
        "campanas_nuevas": Campana.objects.filter(
            primera_observacion__gte=periodo.inicio, primera_observacion__lt=periodo.fin,
            fusionada_en__isnull=True).count(),
        "pendientes": pendientes(),
    }


# --- Operación ----------------------------------------------------------------------------

EVENTOS_OPERACION = (
    "tiempo_enlace", "tiempo_enlace_cache", "tiempo_imagen", "tiempo_texto", "analisis_ocupado",
    "limite_429",
)


def operacion(filtros: Filtros) -> dict:
    from analisis import modelo
    from analisis.orquestador import estados_de
    from core.entrada import CONSULTAS_EXTERNAS_POR_HORA, presupuesto_externo_usado
    from inteligencia.fuentes import estado_operativo

    periodo = filtros.periodo
    enlaces = periodo_de(filtros).filter(tipo_entrada=ENLACE)
    calculados = enlaces.filter(desde_cache=False)
    por_fuente: dict = defaultdict(Counter)
    for fuentes in calculados.values_list("fuentes", flat=True):
        for titulo, estado in estados_de(fuentes or []):
            por_fuente[titulo][estado] += 1
    fuentes_historial = []
    for titulo in sorted(por_fuente):
        estados = por_fuente[titulo]
        total = sum(estados.values())
        fallos = estados.get("fallo", 0)
        sin_cupo = estados.get("sin_cupo", 0)
        fuentes_historial.append({
            "titulo": titulo, "total": total,
            "estados": [{"clave": c, "texto": t, "cantidad": estados.get(c, 0)}
                        for c, t in etiquetas.ESTADOS_FUENTE.items()],
            "consultadas": total - sin_cupo,
            "porcentaje_fallo": porcentaje(fallos, total - sin_cupo),
            "enlace_fallos": filtros.enlace(tipo=ENLACE, origen="todos", fuente=titulo,
                                            fuente_estado="fallo"),
        })
    en_vivo = []
    for fuente in estado_operativo():
        cuota = fuente["cuota_diaria"]
        usada = fuente["cuota_usada"]
        problema = ""
        if not fuente["disponible"]:
            problema = "Sin clave: no se consulta"
        elif fuente["circuito_abierto"]:
            problema = "Circuito abierto tras 3 fallos: en pausa 5 minutos"
        elif cuota and usada is not None and usada >= 0.8 * cuota:
            problema = "Usó el 80 % o más de su cuota diaria"
        en_vivo.append({**fuente, "problema": problema,
                        "porcentaje_cuota": porcentaje(usada or 0, cuota) if cuota else None})
    contenidos = _contenidos(
        periodo_de(filtros).filter(CONSULTA).exclude(tipo_entrada=ENLACE)
    )
    datos = contadores(EVENTOS_OPERACION, periodo)
    t = datos["totales"]
    tramos = _tramos()
    tiempos = [
        {"evento": evento, "texto": texto,
         "tramos": [{"tramo": tramo, "cantidad": t[evento].get(tramo, 0)} for tramo in tramos],
         "total": sum(t[evento].values())}
        for evento, texto in (
            ("tiempo_enlace", "Enlace calculado"), ("tiempo_enlace_cache", "Enlace desde la caché"),
            ("tiempo_imagen", "Captura o QR"), ("tiempo_texto", "Texto"),
        )
    ]
    eventos = dict(
        EventoAuditoria.objects.filter(
            fecha__gte=periodo.inicio, fecha__lt=periodo.fin,
            tipo__in=(TipoEvento.FALLO_FUENTE, TipoEvento.DESTINO_BLOQUEADO,
                      TipoEvento.ALERTA_SEGURIDAD),
        ).order_by().values_list("tipo").annotate(c=Count("id"))
    )
    totales_enlaces = enlaces.aggregate(
        total=Count("id"), cache=Count("id", filter=Q(desde_cache=True)),
    )
    consultas_externas = sum(f["consultadas"] for f in fuentes_historial)
    return {
        "en_vivo": en_vivo,
        "con_problema": [f for f in en_vivo if f["problema"] and f["disponible"]],
        "presupuesto": {"usado": presupuesto_externo_usado(), "total": CONSULTAS_EXTERNAS_POR_HORA},
        "fuentes": fuentes_historial,
        "consultas_externas": consultas_externas,
        "enlaces": totales_enlaces,
        "porcentaje_cache": porcentaje(totales_enlaces["cache"], totales_enlaces["total"]),
        "dias_cache": _cache_por_dia(enlaces, periodo),
        "modelo": _modelo(contenidos),
        "modelo_configurado": modelo.habilitado(),
        "modelo_despierto": modelo.despierto(),
        "tiempos": tiempos,
        "cobertura_tiempos": cobertura_de(datos["desde"], EVENTOS_OPERACION, periodo),
        "ocupado": t["analisis_ocupado"].get("", 0),
        "limites": _ranking(t["limite_429"], etiquetas.POLITICAS),
        "total_429": sum(t["limite_429"].values()),
        "auditoria": {
            "fallo_fuente": eventos.get(TipoEvento.FALLO_FUENTE, 0),
            "destino_bloqueado": eventos.get(TipoEvento.DESTINO_BLOQUEADO, 0),
            "alerta_seguridad": eventos.get(TipoEvento.ALERTA_SEGURIDAD, 0),
        },
        "guia": guia(filtros)["ia"],
    }


def _cache_por_dia(enlaces, periodo: Periodo) -> list[dict]:
    filas = (
        enlaces.order_by().annotate(dia=TruncDate("fecha", tzinfo=LIMA)).values("dia")
        .annotate(total=Count("id"), cache=Count("id", filter=Q(desde_cache=True)))
    )
    por_dia_ = {f["dia"]: f for f in filas}
    salida = []
    for dia in periodo.dias_lista():
        fila = por_dia_.get(dia, {"total": 0, "cache": 0})
        salida.append({"dia": dia, "total": fila["total"], "cache": fila["cache"],
                       "porcentaje": porcentaje(fila["cache"], fila["total"])})
    return salida


def estado_actual() -> dict:
    """Problemas operativos de ahora mismo para el resumen. No llama a ningún proveedor."""
    from analisis import modelo
    from inteligencia.fuentes import estado_operativo

    problemas = []
    for fuente in estado_operativo():
        if not fuente["disponible"]:
            continue
        if fuente["circuito_abierto"]:
            problemas.append(f"{fuente['titulo']}: en pausa tras 3 fallos seguidos")
        cuota, usada = fuente["cuota_diaria"], fuente["cuota_usada"]
        if cuota and usada is not None and usada >= 0.8 * cuota:
            problemas.append(f"{fuente['titulo']}: usó {usada} de {cuota} consultas de hoy")
    desde = timezone.now() - timedelta(hours=24)
    pedidos = Counter(
        (c.get("modelo") or {}).get("estado") for c in _contenidos(
            Analisis.objects.filter(fecha__gte=desde, origen__isnull=True).exclude(
                tipo_entrada=ENLACE))
    )
    pedidos.pop(None, None)
    fallidos = sum(v for k, v in pedidos.items() if k not in ("ok", "apagado"))
    if pedidos and fallidos and fallidos >= 0.2 * sum(pedidos.values()):
        problemas.append(f"Modelo local: {fallidos} de {sum(pedidos.values())} lecturas fallaron "
                         "en las últimas 24 horas")
    return {"problemas": problemas, "modelo_configurado": modelo.habilitado()}
