"""Servicios de los canales oficiales y del registro de cada marca, con historial y auditoría.

Un canal es lo que la guía le da a una persona que acaba de caer en una estafa: un número
equivocado la manda a otra estafa. Por eso un canal sigue las mismas reglas que un dominio
oficial (catalogo/servicios.py):

- Lo solicita un administrador con la URL exacta donde lo leyó. La fuente tiene que estar
  en una web oficial aprobada de la propia marca, o en un registro público de la lista
  `REGISTROS_OFICIALES`.
- Lo aprueba otro administrador con su código TOTP. Nadie aprueba lo que pidió.
- Vence a los `DIAS_DE_VIGENCIA_CANAL` de verificado. Vencido no se muestra como confirmado:
  la guía pide usar el número de la tarjeta o la app oficial.
- Retirar un canal lo hace un solo administrador, porque quitar un dato no expone a nadie.

Ningún servicio borra filas: el historial y la auditoría guardan cada estado anterior.
"""

from datetime import date, datetime, time
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.auditoria import registrar_evento
from core.models import TipoEvento
from core.roles import es_administrador

from .models import CanalOficial, DominioOficial, HistorialCanal, HistorialMarca, Marca
from .servicios import aplicar_aprobacion_de_dominio, verificar_totp

# Registros públicos que pueden ser la fuente de un canal de cualquier marca. El directorio
# de la SBS y la plataforma del Estado publican datos de contacto de las entidades.
REGISTROS_OFICIALES = frozenset({"gob.pe", "sbs.gob.pe", "fsd.org.pe"})
MAX_LOTE = 200


def _exigir_administrador(usuario) -> None:
    if not es_administrador(usuario):
        raise PermissionError("Se requiere un administrador autenticado.")


def _exigir_motivo(motivo) -> str:
    if not isinstance(motivo, str) or not motivo.strip():
        raise ValidationError("Debes indicar el motivo del cambio.")
    return motivo.strip()


def _pertenece(host: str, dominio: str) -> bool:
    return host == dominio or host.endswith("." + dominio)


def fuente_valida(marca: Marca, url: str, *, aprobados_solo: bool = True) -> bool:
    """True si `url` es https y está en una web oficial de la marca o en un registro público.

    Con `aprobados_solo=False` también valen los dominios de la marca que esperan aprobación,
    como al cargar el catálogo; para aprobar un canal, su web tiene que estar aprobada.
    """
    partes = urlsplit(url or "")
    host = (partes.hostname or "").lower().rstrip(".")
    if partes.scheme != "https" or not host:
        return False
    if any(_pertenece(host, registro) for registro in REGISTROS_OFICIALES):
        return True
    estados = [DominioOficial.Estado.APROBADO]
    if not aprobados_solo:
        estados.append(DominioOficial.Estado.PENDIENTE)
    dominios = DominioOficial.objects.filter(marca=marca, estado__in=estados).values_list(
        "dominio", flat=True
    )
    return any(_pertenece(host, dominio) for dominio in dominios)


def _inicio_del_dia(dia: date) -> datetime:
    return timezone.make_aware(datetime.combine(dia, time.min))


def _historial(canal: CanalOficial, accion, usuario, motivo) -> None:
    HistorialCanal.objects.create(
        canal=canal,
        valor=canal.valor,
        finalidad=canal.finalidad,
        estado=canal.estado,
        fuente_verificacion=canal.fuente_verificacion,
        fecha_verificacion=canal.fecha_verificacion,
        revisar_antes=canal.revisar_antes,
        accion=accion,
        usuario=usuario,
        motivo=motivo,
    )


def _auditar(usuario, canal: CanalOficial, accion: str, motivo: str) -> None:
    registrar_evento(
        TipoEvento.CAMBIO_CATALOGO,
        usuario=usuario,
        objeto=f"catalogo.CanalOficial:{canal.pk}",
        motivo=motivo[:200],
        detalle={"accion": accion, "canal_id": canal.pk, "marca_id": canal.marca_id},
    )


@transaction.atomic
def solicitar_canal(
    *, marca_id, tipo, valor, finalidad, fuente_verificacion, fecha_verificacion: date,
    usuario, motivo, etiqueta="", alcance="", disponibilidad="", restricciones="",
    metodo=CanalOficial.Metodo.LECTURA,
) -> CanalOficial:
    """Registra un canal pendiente. Lo aprueba otro administrador con `aprobar_canal`."""
    _exigir_administrador(usuario)
    motivo = _exigir_motivo(motivo)
    marca = Marca.objects.get(pk=marca_id)
    valor = " ".join(str(valor or "").split())
    if not valor:
        raise ValidationError("Indica el número, la app o la dirección del canal.")
    if not fuente_valida(marca, fuente_verificacion, aprobados_solo=False):
        raise ValidationError(
            "La fuente debe ser una página https de una web oficial de la marca o de un "
            "registro público."
        )
    if not isinstance(fecha_verificacion, date) or fecha_verificacion > timezone.localdate():
        raise ValidationError("Indica la fecha real en que leíste el dato.")
    if CanalOficial.objects.filter(
        marca=marca, tipo=tipo, valor=valor, finalidad=finalidad
    ).exists():
        raise ValidationError("Ese canal ya está registrado para esta marca y finalidad.")
    canal = CanalOficial(
        marca=marca, tipo=tipo, valor=valor, finalidad=finalidad, etiqueta=etiqueta.strip(),
        alcance=alcance.strip(), disponibilidad=disponibilidad.strip(),
        restricciones=restricciones.strip(), fuente_verificacion=fuente_verificacion,
        fecha_verificacion=_inicio_del_dia(fecha_verificacion),
        revisar_antes=CanalOficial.vence_desde(fecha_verificacion),
        estado=CanalOficial.Estado.PENDIENTE, activo=False, metodo=metodo,
        solicitado_por=usuario,
    )
    canal.full_clean()
    canal.save()
    _historial(canal, HistorialCanal.Accion.SOLICITUD, usuario, motivo)
    _auditar(usuario, canal, "solicitud_canal", "Solicitud de canal oficial")
    return canal


def _revisar_para_aprobar(canal: CanalOficial, usuario) -> None:
    if canal.estado != CanalOficial.Estado.PENDIENTE:
        raise ValidationError("El canal no está pendiente de aprobación.")
    if canal.solicitado_por_id is None or canal.solicitado_por_id == usuario.pk:
        raise PermissionError("No puedes aprobar tu propia solicitud.")
    if not fuente_valida(canal.marca, canal.fuente_verificacion):
        raise ValidationError(
            "La fuente no está en una web oficial aprobada de la marca. Aprueba antes su "
            "dominio oficial."
        )


def aplicar_aprobacion_de_canal(canal_id, usuario, motivo) -> CanalOficial:
    """Aprueba un canal pendiente. Corre en una transacción, después de `verificar_totp`."""
    canal = CanalOficial.objects.select_for_update().select_related("marca").get(pk=canal_id)
    _revisar_para_aprobar(canal, usuario)
    _historial(canal, HistorialCanal.Accion.APROBACION, usuario, motivo)
    canal.estado = CanalOficial.Estado.APROBADO
    canal.activo = True
    canal.aprobado_por = usuario
    canal.aprobado_en = timezone.now()
    if canal.revisar_antes is None:
        canal.revisar_antes = CanalOficial.vence_desde(canal.fecha_verificacion or timezone.now())
    canal.full_clean()
    canal.save(update_fields=["estado", "activo", "aprobado_por", "aprobado_en", "revisar_antes"])
    _auditar(usuario, canal, "aprobacion_canal", "Aprobación de canal oficial")
    return canal


def aprobar_canal(*, canal_id, usuario, codigo, motivo) -> CanalOficial:
    """Aprueba un canal con el TOTP de un administrador distinto del que lo pidió."""
    if transaction.get_connection().in_atomic_block:
        raise RuntimeError("La aprobación con TOTP se ejecuta fuera de una transacción.")
    _exigir_administrador(usuario)
    motivo = _exigir_motivo(motivo)
    canal = CanalOficial.objects.select_related("marca").get(pk=canal_id)
    # Antes de consumir el código: un error de forma no gasta el TOTP.
    _revisar_para_aprobar(canal, usuario)
    verificar_totp(usuario, codigo)
    with transaction.atomic():
        return aplicar_aprobacion_de_canal(canal_id, usuario, motivo)


def aprobar_lote(*, dominios=(), canales=(), usuario, codigo, motivo) -> tuple[int, int]:
    """Aprueba varios dominios y canales pendientes con un solo código TOTP.

    Sirve para la carga inicial del catálogo: un código TOTP vale una vez cada 30 s. Cada
    aprobación deja su historial y su evento, como una individual. Si una falla, no se
    aprueba ninguna. Los dominios van primero, porque un canal exige su web aprobada.
    """
    if transaction.get_connection().in_atomic_block:
        raise RuntimeError("La aprobación con TOTP se ejecuta fuera de una transacción.")
    _exigir_administrador(usuario)
    motivo = _exigir_motivo(motivo)
    dominios, canales = list(dict.fromkeys(dominios)), list(dict.fromkeys(canales))
    if not dominios and not canales:
        raise ValidationError("Elige al menos una solicitud.")
    if len(dominios) + len(canales) > MAX_LOTE:
        raise ValidationError(f"Aprueba como máximo {MAX_LOTE} solicitudes a la vez.")
    propias = DominioOficial.objects.filter(pk__in=dominios, solicitado_por=usuario).exists()
    propias = propias or CanalOficial.objects.filter(
        pk__in=canales, solicitado_por=usuario
    ).exists()
    if propias:
        raise PermissionError("No puedes aprobar tus propias solicitudes.")
    verificar_totp(usuario, codigo)
    with transaction.atomic():
        for dominio_id in dominios:
            aplicar_aprobacion_de_dominio(dominio_id, usuario, motivo)
        for canal_id in canales:
            aplicar_aprobacion_de_canal(canal_id, usuario, motivo)
    return len(dominios), len(canales)


@transaction.atomic
def rechazar_canal(*, canal_id, usuario, motivo) -> CanalOficial:
    _exigir_administrador(usuario)
    motivo = _exigir_motivo(motivo)
    canal = CanalOficial.objects.select_for_update().get(pk=canal_id)
    if canal.estado != CanalOficial.Estado.PENDIENTE:
        raise ValidationError("Solo se rechaza un canal pendiente.")
    _historial(canal, HistorialCanal.Accion.RECHAZO, usuario, motivo)
    canal.estado = CanalOficial.Estado.RECHAZADO
    canal.activo = False
    canal.save(update_fields=["estado", "activo"])
    _auditar(usuario, canal, "rechazo_canal", "Rechazo de canal oficial")
    return canal


@transaction.atomic
def retirar_canal(*, canal_id, usuario, motivo) -> CanalOficial:
    """Deja de mostrar un canal aprobado, por ejemplo si la entidad cambió el número."""
    _exigir_administrador(usuario)
    motivo = _exigir_motivo(motivo)
    canal = CanalOficial.objects.select_for_update().get(pk=canal_id)
    if canal.estado != CanalOficial.Estado.APROBADO:
        raise ValidationError("Solo se retira un canal aprobado.")
    _historial(canal, HistorialCanal.Accion.RETIRO, usuario, motivo)
    canal.estado = CanalOficial.Estado.RETIRADO
    canal.activo = False
    canal.save(update_fields=["estado", "activo"])
    _auditar(usuario, canal, "retiro_canal", "Retiro de canal oficial")
    return canal


def reverificar_canal(*, canal_id, fecha_verificacion: date, fuente_verificacion, usuario,
                      codigo, motivo) -> CanalOficial:
    """Renueva la vigencia de un canal aprobado que se volvió a leer en su fuente.

    El valor no cambia: un número distinto es una solicitud nueva. Renovar extiende la
    confianza en un dato, así que pide el TOTP de quien lo hace.
    """
    if transaction.get_connection().in_atomic_block:
        raise RuntimeError("La verificación con TOTP se ejecuta fuera de una transacción.")
    _exigir_administrador(usuario)
    motivo = _exigir_motivo(motivo)
    canal = CanalOficial.objects.select_related("marca").get(pk=canal_id)
    if canal.estado != CanalOficial.Estado.APROBADO:
        raise ValidationError("Solo se renueva un canal aprobado.")
    if not fuente_valida(canal.marca, fuente_verificacion):
        raise ValidationError("La fuente no está en una web oficial aprobada de la marca.")
    if not isinstance(fecha_verificacion, date) or fecha_verificacion > timezone.localdate():
        raise ValidationError("Indica la fecha real en que leíste el dato.")
    verificar_totp(usuario, codigo)
    with transaction.atomic():
        canal = CanalOficial.objects.select_for_update().get(pk=canal_id)
        _historial(canal, HistorialCanal.Accion.REVERIFICACION, usuario, motivo)
        canal.fuente_verificacion = fuente_verificacion
        canal.fecha_verificacion = _inicio_del_dia(fecha_verificacion)
        canal.revisar_antes = CanalOficial.vence_desde(fecha_verificacion)
        canal.full_clean()
        canal.save(update_fields=["fuente_verificacion", "fecha_verificacion", "revisar_antes"])
        _auditar(usuario, canal, "reverificacion_canal", "Nueva verificación de canal oficial")
    return canal


@transaction.atomic
def actualizar_registro_de_marca(
    *, marca_id, clave, supervision, fuente_registro, fecha_registro, usuario, motivo,
) -> Marca:
    """Fija la clave estable de una marca y dónde se verificó si es una entidad supervisada.

    La versión anterior queda en el historial de la marca.
    """
    _exigir_administrador(usuario)
    motivo = _exigir_motivo(motivo)
    marca = Marca.objects.select_for_update().get(pk=marca_id)
    nuevos = (clave or None, supervision, fuente_registro or "", fecha_registro)
    actuales = (marca.clave, marca.supervision, marca.fuente_registro, marca.fecha_registro)
    if nuevos == actuales:
        raise ValidationError("No hay cambios que registrar.")
    HistorialMarca.objects.create(
        marca=marca, nombre=marca.nombre, tipo=marca.tipo, activa=marca.activa,
        clave=marca.clave or "", supervision=marca.supervision,
        fuente_registro=marca.fuente_registro, accion=HistorialMarca.Accion.MODIFICACION,
        usuario=usuario, motivo=motivo,
    )
    marca.clave, marca.supervision, marca.fuente_registro, marca.fecha_registro = nuevos
    marca.full_clean()
    marca.save(update_fields=["clave", "supervision", "fuente_registro", "fecha_registro"])
    registrar_evento(
        TipoEvento.CAMBIO_CATALOGO, usuario=usuario, objeto=f"catalogo.Marca:{marca.pk}",
        motivo="Registro de marca", detalle={"accion": "registro", "marca_id": marca.pk},
    )
    return marca


def canales_vigentes(marcas, finalidades=None) -> dict[int, list[CanalOficial]]:
    """Los canales que la guía puede mostrar como confirmados, por id de marca.

    Primero los de fraude y bloqueo, que son los que sirven en el momento.
    """
    filtro = CanalOficial.objects.vigentes().filter(marca__in=marcas).select_related("marca")
    if finalidades:
        filtro = filtro.filter(finalidad__in=finalidades)
    orden = [f.value for f in (
        CanalOficial.Finalidad.BLOQUEO, CanalOficial.Finalidad.FRAUDE,
        CanalOficial.Finalidad.RECLAMO, CanalOficial.Finalidad.SOPORTE,
    )]
    salida: dict[int, list[CanalOficial]] = {}
    for canal in sorted(filtro, key=lambda c: (orden.index(c.finalidad), c.pk)):
        salida.setdefault(canal.marca_id, []).append(canal)
    return salida


def canales_vencidos(marcas) -> dict[int, int]:
    """Cuántos canales aprobados de cada marca pasaron su fecha de revisión."""
    salida: dict[int, int] = {}
    hoy = timezone.localdate()
    for canal in CanalOficial.objects.filter(
        marca__in=marcas, estado=CanalOficial.Estado.APROBADO, revisar_antes__lt=hoy,
    ):
        salida[canal.marca_id] = salida.get(canal.marca_id, 0) + 1
    return salida
