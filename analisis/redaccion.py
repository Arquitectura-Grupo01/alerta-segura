"""Redacción del caso con el modelo local: elige y ordena entre textos revisados.

La guía del caso (`analisis.caso`) sale completa con reglas. Lo que agrega el modelo es
elegir, entre las explicaciones y vigilancias que las reglas ya filtraron por los hechos
confirmados, las que más pesan en esta combinación, y destacar hasta tres pasos opcionales.
Las combinaciones posibles son demasiadas para escribir a mano una explicación de cada una;
las frases sí se pueden revisar una por una.

Qué recibe el modelo: códigos de lo que pasó (hechos, equipo, tipo y nombre de la entidad
del catálogo, certeza, señales del análisis) y las listas cerradas de ids con su texto. Nunca
el mensaje, la imagen, la dirección ni algo escrito por la persona: lo analizado no llega
aquí, así que no puede dictarle nada al modelo.

Qué devuelve: solo ids. El esquema JSON los limita a los permitidos y el backend lo vuelve a
comprobar: un id desconocido, repetido, de un paso obligatorio o un campo de más descarta la
respuesta entera y queda la redacción de las reglas. El modelo no escribe teléfonos, enlaces
ni frases: no tiene cómo inventar un número, una consecuencia o una acción peligrosa, ni
cambiar el veredicto, que no está entre lo que devuelve.

Costo y espera: la página muestra antes el plan de las reglas y pide la redacción aparte. Se
consulta una vez por combinación de categorías: la respuesta se guarda 24 h y vale para
cualquier persona con el mismo caso, porque no tiene datos de nadie. Hay un tope diario, un
plazo corto y nunca se espera el turno del modelo: si está leyendo una imagen, la guía sigue
con las reglas.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.core.cache import caches
from django.utils import timezone

from analisis import modelo
from analisis.caso import (
    CELULARES,
    NO_SE,
    POSIBLE,
    Contexto,
    Plan,
    Respuestas,
    entidad_afectada,
    entidad_confirmada,
)
from core.net import ModeloNoDisponible, pedir_modelo

logger = logging.getLogger(__name__)

VERSION_TEXTOS = "1"
MAXIMO_ELEGIDAS = 3
VIGENCIA_CACHE_SEGUNDOS = 24 * 60 * 60
MAX_TOKENS = 200
CACHE_TECNICA = "tecnica"

MODELO = "modelo"
REGLAS = "reglas"
# Por qué la redacción salió de las reglas.
APAGADO = "apagado"
PRESUPUESTO = "presupuesto"
OCUPADO = "ocupado"
EN_CURSO = "en_curso"
DORMIDO = "dormido"


@dataclass(frozen=True)
class Hechos:
    """Lo confirmado del caso, en la forma que leen los requisitos de cada texto."""

    hechos: frozenset[str]
    codigo_de: str
    medio: str
    cuando: str
    puede_entrar: str
    en_celular: bool
    certeza: str
    imitada: str
    posible: str
    afectada: str
    oficial: bool
    senales: frozenset[str]


@dataclass(frozen=True)
class Texto:
    id: str
    texto: str
    requiere: Callable[[Hechos], bool]


def _h(*nombres) -> Callable[[Hechos], bool]:
    return lambda h: all(nombre in h.hechos for nombre in nombres)


# Cada texto se muestra solo si sus requisitos se cumplen con lo que la persona confirmó o
# lo que el análisis encontró. Así ninguno afirma más de lo que se sabe.
EXPLICACIONES: tuple[Texto, ...] = (
    Texto("clave_y_codigo", "Con tu clave y un código de verificación, alguien podría entrar a "
          "tu cuenta y confirmar operaciones. Por eso pedir el bloqueo va primero.",
          _h("clave", "codigo")),
    Texto("solo_clave", "Con tu clave, alguien podría intentar entrar a tu cuenta. Pedir el "
          "bloqueo del acceso y cambiar la clave le cierran el paso.",
          lambda h: "clave" in h.hechos and "codigo" not in h.hechos),
    Texto("tarjeta", "Con los datos de una tarjeta se pueden intentar compras por internet. "
          "Bloquearla evita cargos nuevos.", _h("tarjeta")),
    Texto("codigo_banco", "Un código de tu banco sirve para confirmar operaciones o registrar "
          "un equipo nuevo. Por eso conviene avisar al banco cuanto antes.",
          lambda h: h.codigo_de == "banco"),
    Texto("codigo_whatsapp", "Con el código de WhatsApp otra persona puede abrir tu cuenta en "
          "su celular y escribir a tus contactos. Registrar tu número otra vez la saca.",
          lambda h: h.codigo_de == "whatsapp"),
    Texto("codigo_correo", "Con un código de tu correo alguien puede cambiar la clave y "
          "recuperar otras cuentas desde ahí. Por eso el correo va primero.",
          lambda h: h.codigo_de == "correo"),
    Texto("pago_hoy", "Si avisas hoy, la entidad puede revisar si la operación todavía se "
          "puede detener. No lo garantiza, pero esperar lo hace más difícil.",
          lambda h: "pago" in h.hechos and h.cuando == "hoy"),
    Texto("pago_antes", "Aunque hayan pasado días, el reclamo y la denuncia sirven para que la "
          "entidad y la policía revisen el caso.",
          lambda h: "pago" in h.hechos and h.cuando == "antes"),
    Texto("pago_otra_entidad", "Te escribieron haciéndose pasar por {imitada}, pero lo tuyo es "
          "de {afectada}. Por eso el aviso y el reclamo van a {afectada}.",
          lambda h: bool(h.imitada and h.afectada and h.imitada != h.afectada)
          and bool(h.hechos & {"pago", "clave", "tarjeta"})),
    Texto("yape", "Yape atiende las estafas por su WhatsApp oficial y pide capturas de la "
          "conversación. Tómalas antes de bloquear a quien te escribió.",
          lambda h: h.medio == "yape" or h.codigo_de == "yape"),
    Texto("plin", "Plin funciona dentro de la app de tu banco o caja, así que el reclamo lo "
          "atiende la entidad desde la que enviaste.", lambda h: h.medio == "plin"),
    Texto("deposito", "El voucher dice a qué cuenta fue el dinero. Con ese dato el banco de esa "
          "cuenta puede revisarla.", lambda h: h.medio == "deposito"),
    Texto("instalacion", "Una app desconocida o un acceso remoto puede ver lo que escribes. Por "
          "eso primero cortas su acceso y después llamas desde otro teléfono.",
          _h("instalacion")),
    Texto("instalacion_celular", "En el celular, una app así puede leer tus mensajes y tus "
          "códigos. El modo avión la deja sin conexión mientras la quitas.",
          lambda h: "instalacion" in h.hechos and h.en_celular),
    Texto("descarga", "Si no abriste el archivo, borrarlo suele bastar. El riesgo aparece al "
          "abrirlo o instalarlo.",
          lambda h: "descarga" in h.hechos and "instalacion" not in h.hechos),
    Texto("solo_abrir", "Abrir una página casi nunca basta para que te roben. El riesgo está en "
          "lo que escribas, pagues o instales.", lambda h: h.hechos == frozenset({"abri"})),
    Texto("entidad_posible", "No está confirmado que el mensaje imitara a {posible}. Si tienes "
          "cuenta ahí, avisarles no te cuesta nada.",
          lambda h: bool(h.posible) and not h.imitada),
    Texto("entidad_desconocida", "No sabemos qué entidad imitaban. Avisa a la entidad de tu "
          "tarjeta o de tu cuenta, que es la que puede bloquear.",
          lambda h: not h.imitada and not h.posible and not h.oficial
          and bool(h.hechos & {"clave", "tarjeta", "pago"})),
    Texto("pidio_claves", "La página pedía claves, que es justo lo que buscan estas estafas.",
          lambda h: "pide_claves" in h.senales and "clave" in h.hechos),
    Texto("web_reportada", "Una fuente de seguridad ya reporta esa web como peligrosa.",
          lambda h: "web_reportada" in h.senales),
    Texto("no_puede_entrar", "Si ya no puedes entrar a tu cuenta, dilo al llamar: la entidad "
          "puede ayudarte a recuperar el acceso.", lambda h: h.puede_entrar == "no"),
)

VIGILAR: tuple[Texto, ...] = (
    Texto("movimientos", "Revisa los movimientos de tu cuenta y de tu tarjeta durante las "
          "próximas semanas.",
          lambda h: bool(h.hechos & {"clave", "tarjeta", "pago"}) or h.codigo_de == "banco"),
    Texto("llamadas_falsas", "Desconfía de llamadas que dicen ser de tu banco y te piden códigos "
          "o claves, aunque el número parezca el oficial.",
          lambda h: h.hechos != frozenset({"abri"})),
    Texto("sin_senal", "Si tu celular se queda sin señal de pronto, llama a tu empresa de "
          "telefonía: puede ser un duplicado de tu chip.",
          lambda h: bool(h.hechos & {"codigo", "instalacion"})),
    Texto("correos_de_cambio", "Atiende los correos de cambio de clave o de inicio de sesión que "
          "no hiciste.", lambda h: "clave" in h.hechos or h.codigo_de == "correo"),
    Texto("contactos", "Si tus contactos reciben pedidos de dinero a tu nombre, que no paguen y "
          "te avisen.", lambda h: h.codigo_de == "whatsapp"),
    Texto("recuperadores", "Nadie puede recuperar tu dinero a cambio de un pago. Quien lo "
          "ofrece suele ser otro estafador.", _h("pago")),
    Texto("apps_nuevas", "Revisa si vuelven a aparecer apps o permisos que no diste.",
          _h("instalacion")),
    Texto("deudas", "Revisa tu reporte de deudas de la SBS por si aparece un crédito que no "
          "pediste.", lambda h: bool(h.hechos & {"clave", "tarjeta"})),
    Texto("mensajes_parecidos", "Si te llega otro mensaje parecido, analízalo antes de abrirlo.",
          lambda h: True),
)

INSTRUCCIONES = (
    "Eres el módulo de orientación de Alerta Segura, un servicio peruano que ayuda a personas "
    "que cayeron en una estafa. Recibes un objeto JSON con el caso, en códigos, y tres listas "
    "cerradas con id y texto: explicaciones, pasos_opcionales y vigilar.\n\n"
    "Reglas:\n"
    "1. Responde solo con ids de esas listas. No escribas frases, números ni direcciones.\n"
    "2. En explicaciones elige de 1 a 3, empezando por la que más ayuda a entender qué hacer "
    "primero en este caso.\n"
    "3. En pasos_destacados elige hasta 3 pasos opcionales que más convienen en este caso, en "
    "orden. Puedes dejar la lista vacía.\n"
    "4. En vigilar elige de 1 a 3, empezando por lo más probable en este caso.\n"
    "5. Los textos ya están revisados y valen para el caso: elige y ordena, no los cambies.\n"
    "Responde solo con el objeto JSON del esquema."
)


@dataclass(frozen=True)
class Redaccion:
    fuente: str
    explicaciones: tuple[str, ...]
    destacados: tuple[str, ...]
    vigilar: tuple[str, ...]
    # Con la fuente REGLAS, por qué no se usó el modelo; vacío si no se intentó.
    motivo: str = ""
    segundos: float = 0.0
    # La elección del modelo vino de la caché técnica, sin consultarlo otra vez.
    desde_cache: bool = False


def hechos_de(contexto: Contexto, respuestas: Respuestas, plan: Plan) -> Hechos:
    imitada = entidad_confirmada(respuestas, contexto)
    afectada = entidad_afectada(respuestas, contexto)
    posible = ""
    if imitada is None and contexto.entidad and contexto.certeza == POSIBLE:
        posible = contexto.entidad.nombre if respuestas.entidad not in ("otra", NO_SE) else ""
    return Hechos(
        hechos=plan.hechos,
        codigo_de=respuestas.codigo_de,
        medio=respuestas.medio,
        cuando=respuestas.cuando,
        puede_entrar=respuestas.puede_entrar,
        en_celular=plan.equipo in CELULARES,
        certeza=contexto.certeza,
        imitada=imitada.nombre if imitada and not contexto.oficial else "",
        posible=posible,
        afectada=afectada.nombre if afectada else "",
        oficial=contexto.oficial,
        senales=frozenset(contexto.senales),
    )


def permitidas(hechos: Hechos, banco: tuple[Texto, ...]) -> dict[str, str]:
    """Los textos de `banco` que valen para estos hechos, con los nombres ya puestos."""
    salida = {}
    for texto in banco:
        if texto.requiere(hechos):
            salida[texto.id] = texto.texto.format(
                imitada=hechos.imitada, afectada=hechos.afectada, posible=hechos.posible,
            )
    return salida


def redaccion_de_reglas(hechos: Hechos, plan: Plan, motivo: str = "") -> Redaccion:
    """La redacción sin el modelo: los primeros textos en el orden revisado."""
    return Redaccion(
        fuente=REGLAS,
        explicaciones=tuple(permitidas(hechos, EXPLICACIONES).values())[:MAXIMO_ELEGIDAS],
        destacados=plan.opcionales[:MAXIMO_ELEGIDAS],
        vigilar=tuple(permitidas(hechos, VIGILAR).values())[:MAXIMO_ELEGIDAS],
        motivo=motivo,
    )


def _caso_para_el_modelo(contexto: Contexto, respuestas: Respuestas, hechos: Hechos) -> dict:
    """Lo único que ve el modelo del caso: códigos y nombres del catálogo."""
    return {
        "hechos": sorted(hechos.hechos),
        "equipo_afectado": "celular" if hechos.en_celular else (
            "computadora" if respuestas.equipo in ("windows", "mac") else "no_se"
        ),
        "codigo_de": respuestas.codigo_de or None,
        "medio_de_pago": respuestas.medio or None,
        "cuando_pago": respuestas.cuando or None,
        "puede_entrar": respuestas.puede_entrar or None,
        "entidad_imitada": hechos.imitada or None,
        "certeza_de_la_entidad": contexto.certeza if contexto.entidad else "desconocida",
        "entidad_afectada": hechos.afectada or None,
        "senales_del_analisis": sorted(hechos.senales),
        "modalidad": contexto.modalidad or None,
    }


def _esquema(explicaciones, opcionales, vigilar) -> dict:
    def lista(ids, minimo):
        items = {"type": "string", "enum": list(ids)} if ids else {"type": "string", "enum": [""]}
        return {"type": "array", "items": items, "minItems": minimo if ids else 0,
                "maxItems": MAXIMO_ELEGIDAS}
    return {
        "type": "object",
        "properties": {
            "explicaciones": lista(explicaciones, 1),
            "pasos_destacados": lista(opcionales, 0),
            "vigilar": lista(vigilar, 1),
        },
        "required": ["explicaciones", "pasos_destacados", "vigilar"],
    }


def pedido(caso: dict, explicaciones: dict, opcionales: dict, vigilar: dict) -> dict:
    dato = json.dumps({
        "caso": caso,
        "explicaciones": [{"id": i, "texto": t} for i, t in explicaciones.items()],
        "pasos_opcionales": [{"id": i, "titulo": t} for i, t in opcionales.items()],
        "vigilar": [{"id": i, "texto": t} for i, t in vigilar.items()],
    }, ensure_ascii=False)
    return {
        "model": settings.ALERTA_MODELO_NOMBRE,
        "stream": False,
        "format": _esquema(explicaciones, opcionales, vigilar),
        "think": False,
        "keep_alive": "30m",
        "options": {"temperature": 0, "num_predict": MAX_TOKENS, "seed": 7},
        "messages": [
            {"role": "system", "content": INSTRUCCIONES},
            {"role": "user", "content": "Elige y ordena para este caso.\n" + dato},
        ],
    }


CAMPOS = ("explicaciones", "pasos_destacados", "vigilar")


class RespuestaInvalida(ValueError):
    """La respuesta del modelo no cumple el esquema o elige algo que no estaba permitido."""


def validar(respuesta: dict, explicaciones: dict, opcionales: dict, vigilar: dict) -> dict:
    """Los ids elegidos, comprobados uno por uno. Cualquier desvío descarta todo."""
    try:
        contenido = respuesta["message"]["content"]
        datos = json.loads(contenido)
    except (KeyError, TypeError, ValueError):
        raise RespuestaInvalida("no es JSON") from None
    if not isinstance(datos, dict) or set(datos) != set(CAMPOS):
        raise RespuestaInvalida("campos distintos de los del esquema")
    salida = {}
    for campo, permitidos, minimo in (
        ("explicaciones", explicaciones, 1), ("pasos_destacados", opcionales, 0),
        ("vigilar", vigilar, 1),
    ):
        elegidos = datos[campo]
        if not isinstance(elegidos, list) or len(elegidos) > MAXIMO_ELEGIDAS:
            raise RespuestaInvalida(f"{campo}: no es una lista corta")
        if any(not isinstance(i, str) or i not in permitidos for i in elegidos):
            raise RespuestaInvalida(f"{campo}: id no permitido")
        if len(set(elegidos)) != len(elegidos):
            raise RespuestaInvalida(f"{campo}: id repetido")
        if permitidos and len(elegidos) < minimo:
            raise RespuestaInvalida(f"{campo}: vacío")
        salida[campo] = tuple(elegidos)
    return salida


def _clave(caso: dict, explicaciones, opcionales, vigilar) -> str:
    """Clave de la caché: el caso en categorías, los ids ofrecidos y las versiones."""
    base = json.dumps({
        "caso": caso,
        "ids": [sorted(explicaciones), list(opcionales), sorted(vigilar)],
        "textos": VERSION_TEXTOS,
        "modelo": settings.ALERTA_MODELO_NOMBRE,
    }, sort_keys=True, ensure_ascii=False)
    return "guia:redaccion:" + hashlib.sha256(base.encode()).hexdigest()


def habilitada() -> bool:
    return bool(settings.ALERTA_GUIA_IA) and modelo.habilitado()


def _clave_presupuesto() -> str:
    return f"guia:presupuesto:{timezone.localdate().isoformat()}"


def presupuesto_usado() -> int:
    return caches["default"].get(_clave_presupuesto(), 0)


def _gastar_presupuesto() -> bool:
    """Suma una consulta al tope del día. False si ya se llegó al tope.

    Como el rate limit (core/entrada.py), no usa incr y la cuenta puede pasarse por una o dos
    consultas con varios procesos a la vez: es un tope de gasto, no un contador exacto.
    """
    cache = caches["default"]
    clave = _clave_presupuesto()
    usado = cache.get(clave, 0)
    if usado >= settings.ALERTA_GUIA_IA_DIARIO:
        return False
    manana = timezone.localtime().replace(hour=0, minute=0, second=0) + timedelta(days=1)
    restante = math.ceil((manana - timezone.localtime()).total_seconds()) + 60
    cache.set(clave, usado + 1, timeout=restante)
    return True


def redactar(contexto: Contexto, respuestas: Respuestas, plan: Plan) -> Redaccion:
    """La redacción del caso: de la caché, del modelo o de las reglas, en ese orden."""
    hechos = hechos_de(contexto, respuestas, plan)
    explicaciones = permitidas(hechos, EXPLICACIONES)
    vigilar = permitidas(hechos, VIGILAR)
    opcionales = {p.accion.id: p.titulo for p in plan.pasos if not p.obligatorio}
    if not habilitada():
        return redaccion_de_reglas(hechos, plan, APAGADO)
    caso = _caso_para_el_modelo(contexto, respuestas, hechos)
    clave = _clave(caso, explicaciones, opcionales, vigilar)
    cache = caches[CACHE_TECNICA]
    guardada = cache.get(clave)
    if isinstance(guardada, dict):
        try:
            redaccion = _armar(guardada, explicaciones, opcionales, vigilar, MODELO)
            return Redaccion(**{**redaccion.__dict__, "desde_cache": True})
        except (KeyError, TypeError, ValueError):
            cache.delete(clave)
    # Doble clic o dos pestañas con el mismo caso: una sola consulta en curso.
    plazo = min(max(settings.ALERTA_GUIA_IA_SEGUNDOS, 2), 20)
    if not cache.add(f"{clave}:en_curso", 1, timeout=plazo + 5):
        return redaccion_de_reglas(hechos, plan, EN_CURSO)
    try:
        return _consultar(clave, caso, hechos, plan, explicaciones, opcionales, vigilar, plazo)
    finally:
        cache.delete(f"{clave}:en_curso")


def _consultar(clave, caso, hechos, plan, explicaciones, opcionales, vigilar, plazo):
    # Con el modelo apagado, despertarlo costaría el arranque y la espera hasta que se apague,
    # mucho más que la consulta. La guía no lo despierta: sigue con las reglas.
    if settings.ALERTA_GUIA_IA_SOLO_DESPIERTO and not modelo.despierto():
        return redaccion_de_reglas(hechos, plan, DORMIDO)
    # El turno es el mismo de las imágenes y nunca se espera: la imagen tiene prioridad.
    if not modelo._turnos.acquire(blocking=False):
        return redaccion_de_reglas(hechos, plan, OCUPADO)
    try:
        if not _gastar_presupuesto():
            return redaccion_de_reglas(hechos, plan, PRESUPUESTO)
        inicio = time.monotonic()
        try:
            respuesta = pedir_modelo(pedido(caso, explicaciones, opcionales, vigilar), plazo)
        except ModeloNoDisponible as error:
            logger.warning("La redacción de la guía siguió sin el modelo: %s", error.motivo)
            motivo = modelo.TIEMPO_AGOTADO if error.motivo == "tiempo_agotado" else modelo.FALLO
            return redaccion_de_reglas(hechos, plan, motivo)
        segundos = time.monotonic() - inicio
    finally:
        modelo._turnos.release()
    try:
        elegidos = validar(respuesta, explicaciones, opcionales, vigilar)
    except RespuestaInvalida as error:
        logger.warning("Redacción del modelo descartada: %s", error)
        return redaccion_de_reglas(hechos, plan, modelo.RESPUESTA_INVALIDA)
    caches[CACHE_TECNICA].set(clave, {k: list(v) for k, v in elegidos.items()},
                      timeout=VIGENCIA_CACHE_SEGUNDOS)
    redaccion = _armar(elegidos, explicaciones, opcionales, vigilar, MODELO)
    return Redaccion(**{**redaccion.__dict__, "segundos": round(segundos, 2)})


def _armar(elegidos: dict, explicaciones, opcionales, vigilar, fuente) -> Redaccion:
    """Los textos revisados de los ids elegidos. Un id que ya no vale lanza KeyError."""
    for campo, permitidos in (("explicaciones", explicaciones), ("pasos_destacados", opcionales),
                              ("vigilar", vigilar)):
        if any(i not in permitidos for i in elegidos[campo]):
            raise KeyError(campo)
    return Redaccion(
        fuente=fuente,
        explicaciones=tuple(explicaciones[i] for i in elegidos["explicaciones"]),
        destacados=tuple(elegidos["pasos_destacados"]),
        vigilar=tuple(vigilar[i] for i in elegidos["vigilar"]),
    )

