"""Guía del caso: lo que se sabe del análisis y lo que cuenta la persona, convertido en pasos.

Desde un resultado de Ten cuidado o más, la persona pulsa «Ya hice clic», «Entregué datos» o
«Pagué». La página del resultado lleva un contexto firmado con lo mínimo del análisis: la
entidad del catálogo y qué tan seguro es que la imitaban, el nivel y unos códigos de señales.
No lleva la dirección, el texto, la imagen ni el identificador del análisis, así que la guía
no puede usarse para leer un análisis ajeno y nada de lo que viaja identifica a alguien.

Con ese contexto y unas respuestas cerradas (qué pasó, en qué equipo, con qué entidad) las
reglas de este módulo arman el plan: las acciones obligatorias y su orden, los canales
aprobados del catálogo y el texto para el soporte. El plan sale completo sin el modelo de
lenguaje. El modelo (`analisis.redaccion`) solo elige y ordena entre opciones revisadas que
este módulo ya filtró por los hechos confirmados.

Nada de aquí se guarda: ni las respuestas ni el plan. Lo único que vive en el servidor es
la redacción del modelo en la caché, por categorías y sin datos de nadie.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from django import forms
from django.core import signing

from analisis.models import Analisis
from catalogo.canales import canales_vencidos, canales_vigentes
from catalogo.models import CanalOficial, Marca
from core import guia
from core.guia.modelo import AHORA, CUANDO, PASOS_DE, TODOS, Accion
from motor.riesgo import Nivel

# --- Contexto del análisis ------------------------------------------------------------------

SAL = "alerta.guia.caso"
VERSION_CONTEXTO = 1
# Lo que dura el contexto firmado de un resultado. Pasado el plazo se vuelve a la guía
# general: la página del resultado entrega uno nuevo cada vez que se abre.
VIGENCIA_SEGUNDOS = 12 * 60 * 60
LARGO_MAXIMO_TOKEN = 600

IDENTIFICADA = "identificada"
POSIBLE = "posible"
DESCONOCIDA = "desconocida"
CERTEZAS = (IDENTIFICADA, POSIBLE, DESCONOCIDA)
MAXIMO_CANDIDATAS = 3

# Una marca vista en el nombre de la web cuenta como evidencia; en la ruta, como sospecha.
HEURISTICAS_DE_MARCA = frozenset({
    "marca_en_subdominio", "marca_en_dominio", "homografo_de_marca", "dominio_parecido",
    "marca_en_usuario", "formulario_imita_marca",
})

# Señales que el contexto puede llevar, en este orden. Son códigos: ni un texto del mensaje
# ni una parte de la dirección pasa a la guía.
SENALES = {
    "imita_marca": "La dirección se hace pasar por la web de {entidad}.",
    "pide_claves": "La página o el mensaje pedía claves o códigos.",
    "pide_tarjeta": "La página pedía datos de tarjeta.",
    "pide_pago": "El mensaje pedía un pago o una transferencia.",
    "urgencia": "El mensaje te apuraba o te amenazaba.",
    "premio": "El mensaje ofrecía un premio, un bono o un préstamo.",
    "web_reportada": "Una fuente de seguridad reporta esa web como peligrosa.",
    "web_nueva": "La web se creó hace menos de 30 días.",
    "qr_de_pago": "El código QR abría otra app o un pago.",
}


@dataclass(frozen=True)
class Entidad:
    clave: str
    nombre: str
    tipo: str


@dataclass(frozen=True)
class Contexto:
    tipo_entrada: str
    nivel: int | None
    entidad: Entidad | None
    certeza: str
    # Otras entidades nombradas, para elegir si no se sabe cuál era.
    candidatas: tuple[Entidad, ...] = ()
    # El enlace llevaba a la web oficial de la entidad: no la imitaba.
    oficial: bool = False
    senales: tuple[str, ...] = ()
    modalidad: str = ""


def clave_de(marca: Marca) -> str:
    """La clave estable de la marca. Una marca anterior a las claves usa su número."""
    return marca.clave or f"marca-{marca.pk}"


def _entidad(marca: Marca | None) -> Entidad | None:
    if marca is None:
        return None
    return Entidad(clave_de(marca), marca.nombre, marca.tipo)


def _marca_por_nombre(nombre: str) -> Marca | None:
    if not nombre:
        return None
    return Marca.objects.filter(nombre=nombre, activa=True).first()


def marca_por_clave(clave: str) -> Marca | None:
    if not clave:
        return None
    if clave.startswith("marca-") and clave[6:].isdigit():
        return Marca.objects.filter(pk=int(clave[6:]), clave__isnull=True, activa=True).first()
    return Marca.objects.filter(clave=clave, activa=True).first()


def _senales_de_enlace(analisis: Analisis) -> list[str]:
    senales = analisis.senales if isinstance(analisis.senales, dict) else {}
    heuristicas = set(senales.get("heuristicas") or ())
    contenido = analisis.contenido if isinstance(analisis.contenido, dict) else {}
    pagina = set(contenido.get("pagina") or ())
    salida = []
    if heuristicas & HEURISTICAS_DE_MARCA and analisis.marca_suplantada:
        salida.append("imita_marca")
    if "pide_contrasena" in pagina:
        salida.append("pide_claves")
    if "pide_tarjeta" in pagina:
        salida.append("pide_tarjeta")
    if (senales.get("fuentes_con_deteccion") or 0) > 0:
        salida.append("web_reportada")
    edad = senales.get("edad_dias")
    if isinstance(edad, int) and edad < 30:
        salida.append("web_nueva")
    return salida


def _senales_de_contenido(analisis: Analisis, hijos) -> list[str]:
    contenido = analisis.contenido if isinstance(analisis.contenido, dict) else {}
    categorias = set(contenido.get("categorias") or ())
    salida = []
    for hijo in hijos:
        salida += _senales_de_enlace(hijo)
    if "credenciales" in categorias:
        salida.append("pide_claves")
    if "pago" in categorias:
        salida.append("pide_pago")
    if categorias & {"urgencia", "amenaza"}:
        salida.append("urgencia")
    if "premio" in categorias:
        salida.append("premio")
    if contenido.get("qr_abre_app"):
        salida.append("qr_de_pago")
    return salida


def contexto_de(analisis: Analisis) -> Contexto:
    """Lo mínimo del análisis para la guía. Una marca nombrada sola no confirma la entidad."""
    contenido = analisis.contenido if isinstance(analisis.contenido, dict) else {}
    entidad, certeza, candidatas, oficial = None, DESCONOCIDA, [], False
    if analisis.tipo_entrada == Analisis.Tipo.ENLACE:
        senales = _senales_de_enlace(analisis)
        imitada = _marca_por_nombre(analisis.marca_suplantada)
        if imitada is not None:
            entidad = _entidad(imitada)
            certeza = IDENTIFICADA if "imita_marca" in senales else POSIBLE
        elif contenido.get("oficial"):
            # La web oficial de una marca: la persona estuvo en el sitio real.
            entidad = _entidad(_marca_por_nombre(contenido["oficial"]))
            certeza, oficial = POSIBLE, True
    else:
        hijos = list(analisis.enlaces.all())
        senales = _senales_de_contenido(analisis, hijos)
        confirmadas = [
            hijo.marca_suplantada for hijo in hijos
            if hijo.marca_suplantada and "imita_marca" in _senales_de_enlace(hijo)
        ]
        nombradas = [
            nombre for nombre in (contenido.get("marcas") or ()) if isinstance(nombre, str)
        ]
        if confirmadas:
            entidad, certeza = _entidad(_marca_por_nombre(confirmadas[0])), IDENTIFICADA
        elif nombradas:
            entidad, certeza = _entidad(_marca_por_nombre(nombradas[0])), POSIBLE
        candidatas = [
            _entidad(_marca_por_nombre(nombre)) for nombre in dict.fromkeys(nombradas)
        ]
    if entidad is None:
        certeza = DESCONOCIDA
    candidatas = tuple(
        c for c in candidatas if c is not None and (entidad is None or c.clave != entidad.clave)
    )[:MAXIMO_CANDIDATAS]
    if candidatas and certeza == IDENTIFICADA:
        # Si el mensaje nombra a otras, la evidencia no basta para descartarlas.
        certeza = POSIBLE
    return Contexto(
        tipo_entrada=analisis.tipo_entrada,
        nivel=analisis.nivel,
        entidad=entidad,
        certeza=certeza,
        candidatas=candidatas,
        oficial=oficial,
        senales=tuple(s for s in SENALES if s in senales),
        modalidad=analisis.modalidad if analisis.tipo_entrada == Analisis.Tipo.ENLACE else "",
    )


def firmar(contexto: Contexto) -> str:
    """El contexto firmado con la SECRET_KEY. Sin datos de la persona ni del análisis."""
    datos = {
        "v": VERSION_CONTEXTO,
        "t": contexto.tipo_entrada,
        "n": contexto.nivel,
        "e": contexto.entidad.clave if contexto.entidad else "",
        "c": contexto.certeza,
        "o": [c.clave for c in contexto.candidatas],
        "f": contexto.oficial,
        "s": list(contexto.senales),
        "m": contexto.modalidad,
    }
    return signing.dumps(datos, salt=SAL, compress=True)


class ContextoInvalido(Exception):
    """El contexto falta, está alterado o venció."""


def leer(token: str) -> Contexto:
    """El contexto de un token firmado. Lanza ContextoInvalido si no vale."""
    if not isinstance(token, str) or not token or len(token) > LARGO_MAXIMO_TOKEN:
        raise ContextoInvalido
    try:
        datos = signing.loads(token, salt=SAL, max_age=VIGENCIA_SEGUNDOS)
    except signing.BadSignature:
        raise ContextoInvalido from None
    if not isinstance(datos, dict) or datos.get("v") != VERSION_CONTEXTO:
        raise ContextoInvalido
    entidad = _entidad(marca_por_clave(datos.get("e", "")))
    certeza = datos.get("c") if datos.get("c") in CERTEZAS else DESCONOCIDA
    nivel = datos.get("n")
    return Contexto(
        tipo_entrada=datos.get("t") if datos.get("t") in Analisis.Tipo.values else "",
        nivel=nivel if isinstance(nivel, int) and nivel in {int(n) for n in Nivel} else None,
        entidad=entidad,
        certeza=certeza if entidad else DESCONOCIDA,
        candidatas=tuple(
            e
            for e in (_entidad(marca_por_clave(c)) for c in datos.get("o", [])[:MAXIMO_CANDIDATAS])
            if e is not None
        ),
        oficial=bool(datos.get("f")) and entidad is not None,
        senales=tuple(s for s in SENALES if s in (datos.get("s") or ())),
        modalidad=str(datos.get("m") or "")[:40],
    )


# --- Respuestas cerradas --------------------------------------------------------------------

HECHOS = {
    "abri": "Solo abrí el enlace o la página",
    "clave": "Escribí una contraseña o clave",
    "tarjeta": "Entregué datos de mi tarjeta",
    "codigo": "Compartí un código de verificación",
    "pago": "Hice un pago o una transferencia",
    "descarga": "Descargué un archivo",
    "instalacion": "Instalé una app o di acceso remoto a mi equipo",
}
INICIOS = {
    "clic": ("abri",),
    "datos": (),
    "pago": ("pago",),
}
EQUIPOS = {
    "android": "Celular Android",
    "iphone": "iPhone o iPad",
    "windows": "Computadora con Windows",
    "mac": "Computadora Mac",
    "no-se": "No estoy seguro",
}
CELULARES = frozenset({"android", "iphone"})
CODIGOS_DE = {
    "banco": "De mi banco, caja o tarjeta",
    "yape": "De Yape",
    "whatsapp": "De WhatsApp",
    "correo": "De mi correo o de una red social",
    "no-se": "No sé de qué era",
}
MEDIOS = {
    "yape": "Con Yape",
    "plin": "Con Plin",
    "transferencia": "Con una transferencia desde mi banco",
    "tarjeta": "Con mi tarjeta",
    "deposito": "Con un depósito en un agente o en el banco",
    "otro": "De otra forma, como una recarga o con criptomonedas",
}
CUANDO_PAGO = {"hoy": "Hoy o hace unas horas", "antes": "Hace días o más"}
PUEDE_ENTRAR = {
    "si": "Sí, todavía entro",
    "no": "No, ya no puedo entrar",
    "no-se": "No lo he probado",
}
NO_SE = "no-se"
OTRA = "otra"
# Las que pueden ser el banco, la caja o la app desde la que se pagó o cuya clave se dio.
TIPOS_FINANCIEROS = (
    Marca.Tipo.BANCO, Marca.Tipo.CAJA, Marca.Tipo.FINANCIERA, Marca.Tipo.BILLETERA,
    Marca.Tipo.FINTECH,
)


def entidades_financieras() -> list[Entidad]:
    marcas = Marca.objects.filter(activa=True, tipo__in=TIPOS_FINANCIEROS).order_by("nombre")
    return [_entidad(marca) for marca in marcas]


@dataclass(frozen=True)
class Respuestas:
    hechos: frozenset[str] = frozenset()
    equipo: str = ""
    # La entidad que imitaban, confirmada por la persona: una clave, OTRA o NO_SE.
    entidad: str = ""
    # La entidad de la clave, la tarjeta o el pago, si es otra o la persona la eligió.
    afectada: str = ""
    medio: str = ""
    cuando: str = ""
    codigo_de: str = ""
    puede_entrar: str = ""


def _opciones(diccionario: dict[str, str]) -> list[tuple[str, str]]:
    return list(diccionario.items())


# Mensajes fijos: el de Django repite el valor recibido, y ahí podría venir un dato personal.
ERRORES = {
    "invalid_choice": "Elige una de las opciones de la lista.",
    "invalid_list": "Elige una de las opciones de la lista.",
    "required": "Elige una opción.",
}


class FormularioCaso(forms.Form):
    """Las respuestas, todas cerradas. Ningún campo acepta texto libre ni datos de la persona."""

    contexto = forms.CharField(max_length=LARGO_MAXIMO_TOKEN, widget=forms.HiddenInput)
    hechos = forms.MultipleChoiceField(
        error_messages=ERRORES,
        label="¿Qué hiciste?", choices=_opciones(HECHOS), widget=forms.CheckboxSelectMultiple,
        help_text="Marca todo lo que pasó.",
    )
    equipo = forms.ChoiceField(
        error_messages=ERRORES,
        label="¿En qué equipo pasó?", choices=_opciones(EQUIPOS), widget=forms.RadioSelect,
        help_text="Puede ser distinto del equipo en el que lees esto.",
    )
    entidad = forms.ChoiceField(
        error_messages=ERRORES,
        label="¿A qué entidad imitaban?", required=False, widget=forms.RadioSelect,
    )
    afectada = forms.ChoiceField(
        error_messages=ERRORES,
        label="¿De qué banco, caja o app era la clave, la tarjeta o el pago?", required=False,
    )
    medio = forms.ChoiceField(
        error_messages=ERRORES,
        label="¿Cómo pagaste?", required=False, choices=_opciones(MEDIOS),
        widget=forms.RadioSelect,
    )
    cuando = forms.ChoiceField(
        error_messages=ERRORES,
        label="¿Cuándo pagaste?", required=False, choices=_opciones(CUANDO_PAGO),
        widget=forms.RadioSelect,
    )
    codigo_de = forms.ChoiceField(
        error_messages=ERRORES,
        label="¿De qué era el código?", required=False, choices=_opciones(CODIGOS_DE),
        widget=forms.RadioSelect,
    )
    puede_entrar = forms.ChoiceField(
        error_messages=ERRORES,
        label="¿Todavía puedes entrar a esa cuenta?", required=False,
        choices=_opciones(PUEDE_ENTRAR), widget=forms.RadioSelect,
    )

    def __init__(self, *args, contexto: Contexto | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        sugeridas = []
        if contexto is not None and contexto.entidad is not None:
            sugeridas.append(contexto.entidad)
        if contexto is not None:
            sugeridas += list(contexto.candidatas)
        self.fields["entidad"].choices = [
            *((e.clave, e.nombre) for e in sugeridas),
            (OTRA, "Otra entidad"),
            (NO_SE, "No sé"),
        ]
        self.fields["afectada"].choices = [
            ("", "Elige una"),
            *((e.clave, e.nombre) for e in entidades_financieras()),
            (NO_SE, "No sé o no está en la lista"),
        ]

    def respuestas(self) -> Respuestas:
        datos = self.cleaned_data
        return Respuestas(
            hechos=frozenset(datos.get("hechos") or ()),
            equipo=datos.get("equipo") or "",
            entidad=datos.get("entidad") or "",
            afectada=datos.get("afectada") or "",
            medio=datos.get("medio") or "",
            cuando=datos.get("cuando") or "",
            codigo_de=datos.get("codigo_de") or "",
            puede_entrar=datos.get("puede_entrar") or "",
        )


def faltan(respuestas: Respuestas, contexto: Contexto) -> tuple[str, ...]:
    """Las preguntas que todavía hacen falta para este caso, y solo esas."""
    hechos = respuestas.hechos
    salida = []
    if "codigo" in hechos and not respuestas.codigo_de:
        salida.append("codigo_de")
    if "pago" in hechos and not respuestas.medio:
        salida.append("medio")
    if "pago" in hechos and not respuestas.cuando:
        salida.append("cuando")
    if _pide_afectada(respuestas, contexto) and not respuestas.afectada:
        salida.append("afectada")
    pide_entrar = "clave" in hechos or respuestas.codigo_de in ("whatsapp", "correo")
    if pide_entrar and not respuestas.puede_entrar:
        salida.append("puede_entrar")
    return tuple(salida)


def _pide_afectada(respuestas: Respuestas, contexto: Contexto) -> bool:
    """Si hace falta saber de qué entidad era la clave, la tarjeta o el pago."""
    hechos = respuestas.hechos
    financiero = bool(hechos & {"clave", "tarjeta"}) or respuestas.codigo_de == "banco"
    if "pago" in hechos and respuestas.medio in ("plin", "transferencia", "tarjeta"):
        financiero = True
    return financiero


# --- Plan -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class CanalVista:
    etiqueta: str
    tipo: str
    valor: str
    alcance: str
    disponibilidad: str
    restricciones: str
    fuente: str
    verificado: str
    a_mano: bool
    # Solo dígitos y «+», para el enlace tel: de un teléfono. Vacío en lo demás.
    marcar: str
    # El host de la fuente, para nombrarla.
    sitio: str = ""
    # La dirección de un canal web aprobado, para abrirla. Vacío en lo demás.
    enlace: str = ""


@dataclass(frozen=True)
class Contacto:
    """A quién avisar en un paso: la entidad y sus canales aprobados, o qué hacer sin ellos."""

    nombre: str
    canales: tuple[CanalVista, ...]
    # Sin canales vigentes: el texto que los reemplaza.
    sin_canal: str = ""


@dataclass(frozen=True)
class Paso:
    accion: Accion
    titulo: str
    obligatorio: bool
    cuando: str
    prioridad: int
    contacto: Contacto | None = None
    nota: str = ""


@dataclass(frozen=True)
class Plan:
    pasos: tuple[Paso, ...]
    sabemos: tuple[str, ...]
    incierto: tuple[str, ...]
    guion: tuple[str, ...]
    gravedad: str
    # Los sistemas cuyos pasos se muestran; None muestra los de todos.
    sistemas: tuple[str, ...] | None
    equipo: str
    # Hechos confirmados y opciones que el modelo puede elegir u ordenar.
    hechos: frozenset[str] = field(default_factory=frozenset)

    @property
    def ahora(self) -> tuple[Paso, ...]:
        return tuple(p for p in self.pasos if p.cuando == AHORA)

    @property
    def despues(self) -> tuple[Paso, ...]:
        return tuple(p for p in self.pasos if p.cuando != AHORA)

    @property
    def opcionales(self) -> tuple[str, ...]:
        return tuple(p.accion.id for p in self.pasos if not p.obligatorio)


ORDEN_MOMENTO = tuple(CUANDO)
GRAVEDAD_POR_HECHO = {
    "abri": "sospecha",
    "descarga": "sospecha",
    "clave": "exposicion",
    "tarjeta": "exposicion",
    "codigo": "compromiso",
    "pago": "exposicion",
    "instalacion": "compromiso",
}
TITULO_GRAVEDAD = {
    "sospecha": "Es poco probable que te hayan robado algo",
    "exposicion": "Tus datos o tu dinero quedaron a la vista de otros",
    "compromiso": "Otra persona pudo tomar el control de una cuenta o de tu equipo",
}


def sistemas_de(equipo: str) -> tuple[str, ...] | None:
    return PASOS_DE.get(equipo)


COMPUTADORAS = frozenset({"windows", "mac"})
TELEFONOS = frozenset({"android", "iphone"})


def _grupo(accion: Accion) -> frozenset[str] | None:
    """Los sistemas a los que sirve una acción con pasos solo de computadora o solo de celular.

    «Desconecta la computadora» trae pasos para todos y para Windows y Mac: en un celular no
    va. None si sirve en cualquier equipo.
    """
    propios = set(accion.pasos) - {TODOS}
    for grupo in (COMPUTADORAS, TELEFONOS):
        if propios and propios <= grupo:
            return grupo
    return None


def _tiene_pasos(accion: Accion, sistemas: tuple[str, ...] | None) -> bool:
    if sistemas is None:
        return True
    grupo = _grupo(accion)
    if grupo is not None and not grupo & set(sistemas):
        return False
    return bool({TODOS, *sistemas} & set(accion.pasos))


def entidad_confirmada(respuestas: Respuestas, contexto: Contexto) -> Entidad | None:
    """La entidad imitada que la persona confirmó o que el análisis identificó."""
    if respuestas.entidad in (OTRA, NO_SE):
        return None
    if respuestas.entidad:
        for entidad in (contexto.entidad, *contexto.candidatas):
            if entidad is not None and entidad.clave == respuestas.entidad:
                return entidad
        return None
    return contexto.entidad if contexto.certeza == IDENTIFICADA else None


def entidad_afectada(respuestas: Respuestas, contexto: Contexto) -> Entidad | None:
    """La entidad de la clave, la tarjeta o el pago. Sin respuesta, la imitada confirmada."""
    if respuestas.afectada == NO_SE:
        return None
    if respuestas.afectada:
        return _entidad(marca_por_clave(respuestas.afectada))
    confirmada = entidad_confirmada(respuestas, contexto)
    if confirmada is not None and confirmada.tipo in TIPOS_FINANCIEROS and not contexto.oficial:
        return confirmada
    return None


def _vista(canal: CanalOficial) -> CanalVista:
    marcar = ""
    if canal.tipo == CanalOficial.Tipo.TELEFONO:
        digitos = "".join(c for c in canal.valor if c.isdigit() or c == "+")
        marcar = digitos if 3 <= len(digitos) <= 15 else ""
    return CanalVista(
        etiqueta=canal.etiqueta or canal.get_tipo_display(),
        tipo=canal.get_tipo_display(),
        valor=canal.valor,
        alcance=canal.alcance,
        disponibilidad=canal.disponibilidad,
        restricciones=canal.restricciones,
        fuente=canal.fuente_verificacion,
        verificado=canal.fecha_verificacion.date().isoformat() if canal.fecha_verificacion else "",
        a_mano=canal.metodo == CanalOficial.Metodo.MANUAL,
        marcar=marcar,
        sitio=(urlsplit(canal.fuente_verificacion).hostname or "").removeprefix("www."),
        enlace=canal.valor if canal.tipo == CanalOficial.Tipo.WEB
        and canal.valor.startswith("https://") else "",
    )


SIN_CANAL = (
    "No tenemos un número confirmado y vigente de {nombre}. Llama al número del reverso de tu "
    "tarjeta o abre la app oficial de {nombre}. Nunca uses el número que vino en el mensaje."
)
SIN_CANAL_VENCIDO = (
    "El número que teníamos de {nombre} pasó su fecha de revisión y ya no lo mostramos. Llama "
    "al número del reverso de tu tarjeta o abre la app oficial de {nombre}."
)
# Una billetera, una fintech o una empresa de servicios no emite la tarjeta de la persona:
# para ellas no se habla del reverso de la tarjeta.
SIN_CANAL_APP = (
    "No tenemos un número confirmado y vigente de {nombre}. Abre su app oficial o escribe tú "
    "mismo su dirección y busca la opción de ayuda. Nunca uses el número que vino en el mensaje."
)
SIN_CANAL_APP_VENCIDO = (
    "El número que teníamos de {nombre} pasó su fecha de revisión y ya no lo mostramos. Abre su "
    "app oficial o escribe tú mismo su dirección y busca la opción de ayuda."
)
CON_TARJETA = frozenset({"banco", "caja", "financiera"})


def _sin_canal(entidad: Entidad, vencido: bool = False) -> str:
    if entidad.tipo in CON_TARJETA:
        texto = SIN_CANAL_VENCIDO if vencido else SIN_CANAL
    else:
        texto = SIN_CANAL_APP_VENCIDO if vencido else SIN_CANAL_APP
    return texto.format(nombre=entidad.nombre)
SIN_ENTIDAD = (
    "Llama al número del reverso de tu tarjeta o abre la app oficial de tu banco o caja. "
    "Nunca uses el número que vino en el mensaje."
)
MAXIMO_CANALES = 4


def _contacto(entidad: Entidad | None, finalidades: tuple[str, ...]) -> Contacto:
    if entidad is None:
        return Contacto("tu banco o caja", (), SIN_ENTIDAD)
    marca = marca_por_clave(entidad.clave)
    if marca is None:
        return Contacto(entidad.nombre, (), _sin_canal(entidad))
    por_marca = canales_vigentes([marca])
    canales = por_marca.get(marca.pk, [])
    utiles = [c for c in canales if c.finalidad in finalidades] or canales
    if not utiles:
        vencidos = canales_vencidos([marca]).get(marca.pk, 0)
        return Contacto(entidad.nombre, (), _sin_canal(entidad, bool(vencidos)))
    vistas, vistos = [], set()
    for canal in utiles:
        if (canal.tipo, canal.valor) in vistos:
            continue
        vistos.add((canal.tipo, canal.valor))
        vistas.append(_vista(canal))
    return Contacto(entidad.nombre, tuple(vistas[:MAXIMO_CANALES]))


BLOQUEO = (CanalOficial.Finalidad.BLOQUEO, CanalOficial.Finalidad.FRAUDE)
FRAUDE = (CanalOficial.Finalidad.FRAUDE, CanalOficial.Finalidad.BLOQUEO,
          CanalOficial.Finalidad.RECLAMO)


@dataclass
class _Armado:
    """Las acciones que van sumando las reglas, sin repetir, con lo más fuerte de cada una."""

    sistemas: tuple[str, ...] | None
    pasos: dict[str, dict] = field(default_factory=dict)

    def sumar(self, accion_id: str, obligatorio: bool = True, *, prioridad: int | None = None,
              titulo: str = "", contacto: Contacto | None = None, nota: str = "",
              cuando: str = "") -> None:
        accion = guia.ACCIONES[accion_id]
        if not _tiene_pasos(accion, self.sistemas):
            return
        previo = self.pasos.get(accion_id)
        nuevo = {
            "accion": accion,
            "titulo": titulo or accion.titulo,
            "obligatorio": obligatorio,
            "cuando": cuando or accion.cuando,
            "prioridad": accion.prioridad if prioridad is None else prioridad,
            "contacto": contacto,
            "nota": nota,
        }
        if previo is None:
            self.pasos[accion_id] = nuevo
            return
        previo["obligatorio"] = previo["obligatorio"] or obligatorio
        previo["prioridad"] = min(previo["prioridad"], nuevo["prioridad"])
        if ORDEN_MOMENTO.index(nuevo["cuando"]) < ORDEN_MOMENTO.index(previo["cuando"]):
            previo["cuando"] = nuevo["cuando"]
        for clave in ("titulo", "contacto", "nota"):
            if nuevo[clave] and (clave != "titulo" or titulo):
                previo[clave] = nuevo[clave]

    def pasos_ordenados(self) -> tuple[Paso, ...]:
        orden = sorted(
            self.pasos.values(),
            key=lambda p: (ORDEN_MOMENTO.index(p["cuando"]), not p["obligatorio"], p["prioridad"]),
        )
        return tuple(Paso(**p) for p in orden)


def armar_plan(contexto: Contexto, respuestas: Respuestas) -> Plan:
    """El plan del caso con reglas fijas: acciones, prioridad, canales y texto para el soporte.

    Las acciones obligatorias no dependen del modelo de lenguaje y van siempre primero en su
    momento. La prioridad cambia con lo que pasó: con una app instalada, cortar la conexión va
    antes que llamar; con un pago de hoy, avisar a la entidad del pago va antes que las claves.
    """
    hechos = respuestas.hechos or frozenset({"abri"})
    equipo = respuestas.equipo if respuestas.equipo in EQUIPOS else NO_SE
    sistemas = sistemas_de(equipo)
    armado = _Armado(sistemas)
    imitada = entidad_confirmada(respuestas, contexto)
    afectada = entidad_afectada(respuestas, contexto)
    instalo = "instalacion" in hechos
    en_celular = equipo in CELULARES
    desde_otro = " desde otro teléfono" if instalo else ""

    # Dejar de responder va después de los avisos urgentes (prioridad 12 a 15) y antes de lo
    # demás: avisar a la entidad a tiempo pesa más.
    armado.sumar("no-responder", "abri" not in hechos or len(hechos) > 1, prioridad=18)
    if "abri" in hechos:
        armado.sumar("cerrar-pagina")
        armado.sumar("analizar-antes", False)

    if instalo:
        # Primero se corta el acceso de la otra persona; después se llama, desde otro equipo.
        for accion_id in ("desconectar-computadora", "modo-avion", "cerrar-acceso-remoto",
                          "cortar-pantalla"):
            armado.sumar(accion_id, prioridad=10)
        for accion_id in ("desinstalar-app", "quitar-administrador", "quitar-accesibilidad",
                          "quitar-perfil", "revisar-programas", "analizar-computadora",
                          "analizar-celular"):
            armado.sumar(accion_id)
        armado.sumar("cambiar-claves", nota="Cámbialas desde otro equipo, no desde el que "
                     "tuvo la app o el acceso remoto.")
        armado.sumar("revisar-extensiones", False)

    if "descarga" in hechos and not instalo:
        armado.sumar("borrar-descarga")
        armado.sumar("analizar-celular" if en_celular else "analizar-computadora", False)

    pide_bloqueo = bool(hechos & {"clave", "tarjeta"}) or respuestas.codigo_de in ("banco", NO_SE)
    if pide_bloqueo or (instalo and afectada is not None):
        nombre = afectada.nombre if afectada else "tu banco o caja"
        que = _que_bloquear(hechos, respuestas)
        armado.sumar(
            "llamar-al-banco", prioridad=15,
            titulo=f"Llama a {nombre}{desde_otro} y pide {que}",
            contacto=_contacto(afectada, BLOQUEO),
        )
    if "clave" in hechos:
        armado.sumar("cambiar-claves")
        armado.sumar("cerrar-sesiones", False)
        armado.sumar("activar-dos-pasos", False)
    if hechos & {"clave", "tarjeta"}:
        armado.sumar("vigilar-movimientos")

    if "codigo" in hechos:
        if respuestas.codigo_de == "yape":
            armado.sumar("reclamar-yape", prioridad=15, contacto=_contacto_yape())
            armado.sumar("vigilar-movimientos")
        elif respuestas.codigo_de == "whatsapp":
            if respuestas.puede_entrar != "si":
                armado.sumar("recuperar-whatsapp", prioridad=15)
            armado.sumar("revisar-dispositivos-whatsapp", prioridad=15)
            armado.sumar("proteger-whatsapp")
            armado.sumar("avisar-contactos", False)
        elif respuestas.codigo_de == "correo":
            armado.sumar("cambiar-claves")
            armado.sumar("cerrar-sesiones")
            armado.sumar("activar-dos-pasos", False)
            armado.sumar("avisar-contactos", False)
        elif respuestas.codigo_de in ("banco", NO_SE):
            armado.sumar("vigilar-movimientos")
            armado.sumar("cambiar-claves", respuestas.codigo_de == NO_SE)

    if "pago" in hechos:
        _sumar_pago(armado, respuestas, afectada, desde_otro)

    graves = hechos & {"clave", "tarjeta", "codigo", "pago", "instalacion"}
    armado.sumar("guardar-pruebas", bool(graves))
    if graves:
        armado.sumar("denunciar", "pago" in hechos)

    pasos = armado.pasos_ordenados()
    gravedad = max(
        (GRAVEDAD_POR_HECHO[h] for h in hechos), key=("sospecha", "exposicion", "compromiso").index
    )
    return Plan(
        pasos=pasos,
        sabemos=tuple(_sabemos(contexto, respuestas, imitada, equipo)),
        incierto=tuple(_incierto(contexto, respuestas, imitada, afectada, pasos, equipo)),
        guion=tuple(guion(contexto, respuestas, imitada, afectada)),
        gravedad=gravedad,
        sistemas=sistemas,
        equipo=equipo,
        hechos=hechos,
    )


def _que_bloquear(hechos: frozenset[str], respuestas: Respuestas, quien: str = "tu") -> str:
    """Qué bloqueo pedir. `quien` es «tu» en los pasos y «mi» en el texto para el soporte."""
    if "tarjeta" in hechos and ("clave" in hechos or respuestas.codigo_de == "banco"):
        return f"el bloqueo de {quien} tarjeta y de {quien} acceso"
    if "tarjeta" in hechos:
        return f"el bloqueo de {quien} tarjeta"
    return f"el bloqueo de {quien} acceso a la banca por internet"


def _contacto_yape() -> Contacto:
    return _contacto(_entidad(marca_por_clave("yape")) or Entidad("yape", "Yape", "billetera"),
                     FRAUDE)


def _sumar_pago(armado: _Armado, respuestas: Respuestas, afectada: Entidad | None,
                desde_otro: str) -> None:
    hoy = respuestas.cuando != "antes"
    prioridad = 12 if hoy else 20
    medio = respuestas.medio
    if medio == "yape":
        armado.sumar("reclamar-yape", prioridad=prioridad, contacto=_contacto_yape())
    elif medio == "plin":
        nombre = afectada.nombre if afectada else "tu banco o caja"
        armado.sumar(
            "reclamar-plin", prioridad=prioridad,
            titulo=f"Reclama el plin en {nombre}{desde_otro}",
            contacto=_contacto(afectada, FRAUDE),
        )
    elif medio in ("transferencia", "tarjeta"):
        nombre = afectada.nombre if afectada else "tu banco"
        que = "la transferencia" if medio == "transferencia" else "el cargo en tu tarjeta"
        armado.sumar(
            "llamar-al-banco", prioridad=prioridad,
            titulo=f"Llama a {nombre}{desde_otro} y reporta {que} como fraude",
            contacto=_contacto(afectada, FRAUDE),
        )
    elif medio == "deposito":
        armado.sumar("reclamar-deposito", prioridad=prioridad)
    elif not medio:
        # Todavía no dijo cómo pagó: lo urgente es avisar a la entidad del pago.
        nombre = afectada.nombre if afectada else "la entidad desde la que pagaste"
        armado.sumar(
            "llamar-al-banco", prioridad=prioridad,
            titulo=f"Avisa ya a {nombre}{desde_otro}: banco, caja, Yape o Plin",
            contacto=_contacto(afectada, FRAUDE) if afectada else Contacto(
                "tu banco o caja", (), SIN_ENTIDAD
            ),
        )
    armado.sumar("guardar-pruebas")
    armado.sumar("denunciar")
    armado.sumar("desconfiar-recuperadores")
    armado.sumar("vigilar-movimientos", not hoy)


def _sabemos(contexto: Contexto, respuestas: Respuestas, imitada: Entidad | None,
             equipo: str) -> list[str]:
    salida = []
    if contexto.nivel is not None:
        salida.append(f"El análisis salió {Nivel(contexto.nivel).texto}.")
    if contexto.oficial and contexto.entidad:
        salida.append(f"El enlace llevaba a la web oficial de {contexto.entidad.nombre}.")
    elif imitada and contexto.certeza == IDENTIFICADA and respuestas.entidad in ("", imitada.clave):
        salida.append(f"Imitaba a {imitada.nombre}.")
    elif imitada:
        salida.append(f"Confirmaste que imitaba a {imitada.nombre}.")
    for senal in contexto.senales:
        if senal == "imita_marca" and not imitada:
            continue
        salida.append(SENALES[senal].format(entidad=imitada.nombre if imitada else ""))
    hechos = [HECHOS[h].lower() for h in HECHOS if h in respuestas.hechos]
    if hechos:
        salida.append("Nos contaste: " + _enumerar(hechos) + ".")
    if equipo != NO_SE:
        salida.append(f"Pasó en: {EQUIPOS[equipo]}.")
    return salida


def _incierto(contexto: Contexto, respuestas: Respuestas, imitada: Entidad | None,
              afectada: Entidad | None, pasos: tuple[Paso, ...], equipo: str) -> list[str]:
    salida = []
    hechos = respuestas.hechos
    if hechos & {"clave", "tarjeta", "codigo", "pago", "instalacion"}:
        salida.append("No sabemos si alguien ya usó tus datos o tu dinero.")
    if "pago" in hechos:
        salida.append("No sabemos si el pago se puede detener: depende de la entidad y del "
                      "tiempo que pasó.")
    if imitada is None and not contexto.oficial:
        if contexto.certeza == POSIBLE and contexto.entidad and respuestas.entidad != OTRA:
            salida.append(f"No está confirmado que imitaran a {contexto.entidad.nombre}. Que el "
                          "mensaje la nombre no basta.")
        else:
            salida.append("No sabemos qué entidad imitaban.")
    if imitada and afectada and imitada.clave != afectada.clave:
        salida.append(f"Imitaban a {imitada.nombre}, pero lo tuyo es de {afectada.nombre}: "
                      f"el aviso va a {afectada.nombre}.")
    for paso in pasos:
        if paso.contacto and paso.contacto.sin_canal and paso.contacto.nombre != "tu banco o caja":
            salida.append(f"No tenemos un número confirmado de {paso.contacto.nombre}.")
    if equipo == NO_SE:
        salida.append("No sabemos en qué equipo pasó: te mostramos los pasos de cada uno.")
    return list(dict.fromkeys(salida))


def _enumerar(partes: list[str]) -> str:
    if len(partes) == 1:
        return partes[0]
    return ", ".join(partes[:-1]) + " y " + partes[-1]


VERBO_PAGO = {
    "yape": "Hice un yapeo",
    "plin": "Envié un plin",
    "transferencia": "Hice una transferencia",
    "tarjeta": "Hice un pago con mi tarjeta",
    "deposito": "Hice un depósito",
    "otro": "Hice un pago",
}


def guion(contexto: Contexto, respuestas: Respuestas, imitada: Entidad | None,
          afectada: Entidad | None) -> list[str]:
    """Lo que la persona puede decirle al soporte. Solo lo que confirmó.

    No dice que la cuenta está bloqueada ni que le robaron dinero: pide un bloqueo y cuenta
    lo que hizo. No lleva montos, números de cuenta ni claves.
    """
    hechos = respuestas.hechos
    salida = ["Hola. Quiero reportar un posible fraude."]
    como = {
        Analisis.Tipo.QR: "Escaneé un código QR",
        Analisis.Tipo.CAPTURA: "Recibí un mensaje",
        Analisis.Tipo.TEXTO: "Recibí un mensaje",
    }.get(contexto.tipo_entrada, "Abrí un enlace")
    if imitada and respuestas.entidad == imitada.clave:
        salida.append(f"{como} que se hacía pasar por {imitada.nombre}.")
    elif imitada and contexto.certeza == IDENTIFICADA and not respuestas.entidad:
        salida.append(f"{como} que se hacía pasar por {imitada.nombre}.")
    else:
        salida.append(f"{como} sospechoso.")
    de_afectada = f" de {afectada.nombre}" if afectada else ""
    # Desde un mensaje o una captura no sabemos si hubo una página: no se la nombra.
    en_pagina = contexto.tipo_entrada == Analisis.Tipo.ENLACE
    if "clave" in hechos:
        donde = "en esa página" if en_pagina else "donde me indicaron"
        salida.append(f"Escribí mi clave{de_afectada} {donde}.")
    if "tarjeta" in hechos:
        salida.append(f"Entregué los datos de mi tarjeta{de_afectada}.")
    if "codigo" in hechos:
        origenes = {"banco": de_afectada or " de mi banco", "yape": " de Yape",
                    "whatsapp": " de WhatsApp", "correo": " de mi correo"}
        origen = origenes.get(respuestas.codigo_de, "")
        salida.append(f"Compartí un código de verificación{origen} que me llegó por mensaje.")
    if "pago" in hechos:
        verbo = VERBO_PAGO.get(respuestas.medio, "Hice un pago")
        desde = f" desde {afectada.nombre}" if afectada and respuestas.medio != "yape" else ""
        cuando = {"hoy": " hoy", "antes": " hace unos días"}.get(respuestas.cuando, "")
        salida.append(f"{verbo}{desde}{cuando} por indicación de esa persona.")
    if "descarga" in hechos:
        salida.append("Descargué un archivo de esa página." if en_pagina
                      else "Descargué un archivo que me enviaron.")
    if "instalacion" in hechos:
        salida.append("Instalé una aplicación o di acceso remoto a mi equipo porque me lo "
                      "pidieron.")
    if respuestas.puede_entrar == "no":
        salida.append("Ahora no puedo entrar a mi cuenta.")
    pedidos = []
    if hechos & {"clave", "tarjeta"} or respuestas.codigo_de == "banco":
        pedidos.append("Quiero solicitar " + _que_bloquear(hechos, respuestas, "mi") + ".")
    if "pago" in hechos:
        pedidos.append("Quiero que revisen si la operación se puede detener y que la registren "
                       "como fraude.")
    if pedidos:
        salida += pedidos
        salida.append("¿Me pueden dar un número de reclamo o de atención?")
    return salida


def ocultos(respuestas: Respuestas) -> list[tuple[str, str]]:
    """Las respuestas como campos ocultos, para el paso siguiente y para la redacción."""
    salida = [("hechos", hecho) for hecho in HECHOS if hecho in respuestas.hechos]
    for nombre in ("equipo", "entidad", "afectada", "medio", "cuando", "codigo_de",
                   "puede_entrar"):
        valor = getattr(respuestas, nombre)
        if valor:
            salida.append((nombre, valor))
    return salida
