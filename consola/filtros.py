"""Filtros comunes de la consola: se leen de la dirección y se aplican con el ORM.

Todos los filtros van como parámetros del ORM, nunca pegados al SQL: un dominio con
comillas no puede romper la consulta. Un valor inválido se informa y se ignora; el resto de
los filtros sigue valiendo. Los gráficos arman sus enlaces con `Filtros.enlace`, así el
explorador abre exactamente los registros que suman la barra o el punto.
"""

from dataclasses import dataclass, fields, replace
from datetime import timedelta
from urllib.parse import urlencode

from django import forms
from django.db.models import Q

from motor.estado import Estado

from . import etiquetas
from .periodo import DIAS_POR_DEFECTO, MAX_DIAS, Periodo, hoy_en_lima

RANGOS = (("1", "Hoy"), ("7", "7 días"), ("30", "30 días"), ("90", "90 días"), ("365", "1 año"))
ORIGENES = (
    ("consultas", "Consultas"),
    ("derivados", "Enlaces derivados"),
    ("todos", "Todas"),
)
NIVELES = (
    ("", "Todos"),
    *((str(valor), texto) for valor, texto in etiquetas.NIVELES.items()),
    ("riesgo", "Peligroso o más"),
    ("con", "Con nivel"),
    ("sin", "Sin nivel"),
)
SI_NO = (("", "Todos"), ("si", "Sí"), ("no", "No"))
REPORTES = (("", "Todos"), ("con", "Con reportes"), ("pendientes", "Con reportes pendientes"))
MAX_TEXTO = 120


@dataclass(frozen=True)
class Filtros:
    desde: object
    hasta: object
    tipo: str = ""
    origen: str = "consultas"
    nivel: str = ""
    estado: str = ""
    marca: str = ""
    dominio: str = ""
    web: str = ""
    modalidad: str = ""
    departamento: str = ""
    cache: str = ""
    senal: str = ""
    fuente: str = ""
    fuente_estado: str = ""
    campana: int | None = None
    reportes: str = ""
    q: str = ""
    con_qr: str = ""
    direccion: int | None = None
    patron: str = ""
    padre: int | None = None

    @classmethod
    def por_defecto(cls, **cambios) -> "Filtros":
        periodo = Periodo.ultimos(DIAS_POR_DEFECTO)
        return cls(desde=periodo.desde, hasta=periodo.hasta, **cambios)

    @property
    def periodo(self) -> Periodo:
        return Periodo(self.desde, self.hasta)

    def con(self, **cambios) -> "Filtros":
        return replace(self, **cambios)

    def parametros(self, **cambios) -> dict:
        """Los parámetros que difieren de los valores por defecto, para armar un enlace."""
        filtros = self.con(**cambios) if cambios else self
        salida = {"desde": filtros.desde.isoformat(), "hasta": filtros.hasta.isoformat()}
        for campo in fields(self):
            if campo.name in ("desde", "hasta"):
                continue
            valor = getattr(filtros, campo.name)
            if valor not in ("", None) and valor != campo.default:
                salida[campo.name] = valor
        if filtros.origen != "consultas":
            salida["origen"] = filtros.origen
        return salida

    def enlace(self, **cambios) -> str:
        return urlencode(self.parametros(**cambios))

    @property
    def activos(self) -> list[tuple[str, str]]:
        """Los filtros activos además del período, con su nombre y su valor legibles."""
        salida = []
        if self.tipo:
            salida.append(("Tipo", etiquetas.nombre(etiquetas.TIPOS, self.tipo)))
        if self.origen != "consultas":
            salida.append(("Filas", dict(ORIGENES)[self.origen]))
        if self.nivel:
            salida.append(("Resultado", dict(NIVELES)[self.nivel]))
        if self.estado:
            salida.append(("Estado", etiquetas.nombre(etiquetas.ESTADOS, self.estado)))
        for nombre, valor in (("Entidad", self.marca), ("Dominio contiene", self.dominio),
                              ("Web", self.web), ("Búsqueda", self.q), ("Patrón", self.patron)):
            if valor:
                salida.append((nombre, valor))
        if self.modalidad:
            salida.append(("Modalidad", etiquetas.nombre(etiquetas.MODALIDAD, self.modalidad)))
        if self.departamento:
            salida.append(("Departamento", self.departamento))
        if self.cache:
            salida.append(("Desde la caché", "Sí" if self.cache == "si" else "No"))
        if self.senal:
            salida.append(("Señal", nombre_de_senal(self.senal)))
        if self.fuente:
            estado = etiquetas.nombre(etiquetas.ESTADOS_FUENTE, self.fuente_estado)
            salida.append(("Fuente", f"{self.fuente}{f', {estado}' if self.fuente_estado else ''}"))
        if self.campana:
            salida.append(("Campaña", f"n.° {self.campana}"))
        if self.reportes:
            salida.append(("Reportes", dict(REPORTES)[self.reportes]))
        if self.con_qr:
            salida.append(("Trae un QR", "Sí" if self.con_qr == "si" else "No"))
        if self.direccion:
            salida.append(("Dirección exacta", f"n.° {self.direccion}"))
        if self.padre:
            salida.append(("Enlaces del análisis", f"n.° {self.padre}"))
        return salida


def nombre_de_senal(codigo: str) -> str:
    tipo, _, valor = codigo.partition(":")
    if tipo == "h":
        return etiquetas.nombre(etiquetas.HEURISTICAS, valor)
    if tipo == "r":
        return etiquetas.nombre(etiquetas.REGLAS, valor)
    if tipo == "c":
        return etiquetas.nombre(etiquetas.CATEGORIAS, valor)
    return codigo


def opciones_de_senal() -> list[tuple[str, str]]:
    return [
        ("", "Todas"),
        *((f"r:{c}", f"Regla: {n}") for c, n in etiquetas.REGLAS.items()),
        *((f"h:{c}", f"Dirección: {n}") for c, n in etiquetas.HEURISTICAS.items()),
        *((f"c:{c}", f"Texto: {n}") for c, n in etiquetas.CATEGORIAS.items()),
    ]


class FormularioFiltros(forms.Form):
    rango = forms.ChoiceField(choices=(("", "Personalizado"), *RANGOS), required=False)
    desde = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    tipo = forms.ChoiceField(
        choices=(("", "Todos"), *etiquetas.TIPOS.items()), required=False, label="Tipo de entrada",
    )
    origen = forms.ChoiceField(choices=ORIGENES, required=False, label="Filas")
    nivel = forms.ChoiceField(choices=NIVELES, required=False, label="Resultado")
    estado = forms.ChoiceField(
        choices=(("", "Todos"), *((e.value, etiquetas.ESTADOS[e.value]) for e in Estado)),
        required=False, label="Estado del análisis",
    )
    marca = forms.CharField(max_length=MAX_TEXTO, required=False, label="Entidad suplantada")
    dominio = forms.CharField(max_length=MAX_TEXTO, required=False, label="Dominio contiene")
    web = forms.CharField(max_length=255, required=False, label="Web exacta")
    modalidad = forms.ChoiceField(
        choices=(("", "Todas"), *etiquetas.MODALIDAD.items()), required=False,
    )
    departamento = forms.ChoiceField(
        choices=(("", "Todos"), *((d, d) for d in etiquetas.DEPARTAMENTOS)), required=False,
    )
    cache = forms.ChoiceField(choices=SI_NO, required=False, label="Desde la caché")
    senal = forms.ChoiceField(choices=(), required=False, label="Señal o regla")
    fuente = forms.CharField(max_length=60, required=False)
    fuente_estado = forms.ChoiceField(
        choices=(("", "Cualquier estado"), *etiquetas.ESTADOS_FUENTE.items()), required=False,
    )
    campana = forms.IntegerField(min_value=1, required=False)
    reportes = forms.ChoiceField(choices=REPORTES, required=False)
    q = forms.CharField(max_length=MAX_TEXTO, required=False, label="Buscar")
    con_qr = forms.ChoiceField(choices=SI_NO, required=False, label="Trae un QR")
    direccion = forms.IntegerField(min_value=1, required=False)
    patron = forms.CharField(max_length=120, required=False)
    padre = forms.IntegerField(min_value=1, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["senal"].choices = opciones_de_senal()

    def clean(self):
        datos = super().clean()
        hoy = hoy_en_lima()
        rango = datos.get("rango")
        if rango:
            dias = int(rango)
            datos["desde"], datos["hasta"] = hoy - timedelta(days=dias - 1), hoy
        desde, hasta = datos.get("desde"), datos.get("hasta")
        if desde is None and hasta is None:
            periodo = Periodo.ultimos(DIAS_POR_DEFECTO, hoy)
            desde, hasta = periodo.desde, periodo.hasta
        elif desde is None:
            desde = hasta - timedelta(days=DIAS_POR_DEFECTO - 1)
        elif hasta is None:
            hasta = min(hoy, desde + timedelta(days=DIAS_POR_DEFECTO - 1))
        if desde > hasta:
            raise forms.ValidationError("La fecha inicial es posterior a la final.")
        if (hasta - desde).days + 1 > MAX_DIAS:
            raise forms.ValidationError(f"El período puede tener hasta {MAX_DIAS} días.")
        datos["desde"], datos["hasta"] = desde, hasta
        return datos


def leer(datos, **por_defecto) -> tuple[FormularioFiltros, Filtros]:
    """El formulario y los filtros de una solicitud GET.

    Un valor inválido vuelve al valor por defecto y el formulario guarda el error para
    mostrarlo. `por_defecto` cambia los valores por defecto de una sección.
    """
    base = Filtros.por_defecto(**por_defecto)
    formulario = FormularioFiltros(datos)
    formulario.is_valid()
    limpios = getattr(formulario, "cleaned_data", {})
    cambios = {}
    for campo in fields(Filtros):
        nombre = campo.name
        if nombre in formulario.errors or limpios.get(nombre) in ("", None):
            continue
        cambios[nombre] = limpios[nombre]
    if formulario.errors.get("__all__"):
        cambios.pop("desde", None)
        cambios.pop("hasta", None)
    return formulario, replace(base, **cambios)


def aplicar(consulta, filtros: Filtros, *, periodo: bool = True, origen: bool = True,
            puede_ver_direcciones: bool = False):
    """Aplica los filtros a una consulta de `Analisis`."""
    if periodo:
        consulta = consulta.filter(fecha__gte=filtros.periodo.inicio, fecha__lt=filtros.periodo.fin)
    if origen:
        if filtros.origen == "consultas":
            consulta = consulta.filter(origen__isnull=True)
        elif filtros.origen == "derivados":
            consulta = consulta.filter(origen__isnull=False)
    if filtros.tipo:
        consulta = consulta.filter(tipo_entrada=filtros.tipo)
    consulta = _por_nivel(consulta, filtros.nivel)
    if filtros.estado:
        consulta = consulta.filter(estado=filtros.estado)
    if filtros.marca:
        consulta = consulta.filter(marca_suplantada__iexact=filtros.marca)
    if filtros.dominio:
        consulta = consulta.filter(
            Q(dominio__icontains=filtros.dominio) | Q(dominio_origen__icontains=filtros.dominio)
        )
    if filtros.web:
        consulta = consulta.filter(dominio=filtros.web)
    if filtros.modalidad:
        consulta = consulta.filter(modalidad=filtros.modalidad)
    if filtros.departamento:
        consulta = consulta.filter(departamento=filtros.departamento)
    if filtros.cache:
        consulta = consulta.filter(desde_cache=filtros.cache == "si")
    consulta = _por_senal(consulta, filtros.senal)
    if filtros.fuente:
        condicion = {"titulo": filtros.fuente}
        if filtros.fuente_estado:
            condicion["estado"] = filtros.fuente_estado
        consulta = consulta.filter(fuentes__contains=[condicion])
    if filtros.campana:
        consulta = consulta.filter(observacion_campana__campana_id=filtros.campana)
    if filtros.reportes == "con":
        consulta = consulta.filter(reportes__isnull=False).distinct()
    elif filtros.reportes == "pendientes":
        consulta = consulta.filter(reportes__estado="pendiente").distinct()
    if filtros.con_qr == "si":
        consulta = consulta.filter(contenido__qr__0__isnull=False)
    elif filtros.con_qr == "no":
        consulta = consulta.exclude(contenido__qr__0__isnull=False)
    if filtros.direccion:
        consulta = consulta.filter(
            Q(direccion_recibida_id=filtros.direccion) | Q(direccion_final_id=filtros.direccion)
        )
    if filtros.patron:
        consulta = consulta.filter(direccion_recibida__patron=filtros.patron)
    if filtros.padre:
        consulta = consulta.filter(origen_id=filtros.padre)
    if filtros.q:
        busqueda = (
            Q(dominio__icontains=filtros.q) | Q(dominio_origen__icontains=filtros.q)
            | Q(marca_suplantada__icontains=filtros.q)
        )
        if filtros.q.isdigit():
            busqueda |= Q(pk=int(filtros.q))
        if puede_ver_direcciones:
            busqueda |= Q(direccion_recibida__url__icontains=filtros.q)
            busqueda |= Q(direccion_final__url__icontains=filtros.q)
        consulta = consulta.filter(busqueda)
    return consulta


def _por_nivel(consulta, nivel: str):
    if not nivel:
        return consulta
    if nivel == "sin":
        return consulta.filter(nivel__isnull=True)
    if nivel == "con":
        return consulta.filter(nivel__isnull=False)
    if nivel == "riesgo":
        return consulta.filter(nivel__gte=2)
    return consulta.filter(nivel=int(nivel))


def _por_senal(consulta, senal: str):
    tipo, _, codigo = senal.partition(":")
    if not codigo:
        return consulta
    if tipo == "h":
        return consulta.filter(senales__heuristicas__contains=[codigo])
    if tipo == "r":
        return consulta.filter(reglas__contains=[codigo])
    if tipo == "c":
        return consulta.filter(contenido__categorias__contains=[codigo])
    return consulta
