"""Carga el catálogo de marcas, dominios y canales desde un archivo revisado en el repo.

    python manage.py cargar_catalogo --solicitante <cuenta-administradora> [--revisar]

Se puede correr las veces que haga falta: lo que ya está registrado no se toca ni se
duplica. Todo entra por los servicios del catálogo, así que cada cambio deja su historial y
su evento de auditoría a nombre del solicitante.

Nada queda aprobado: cada dominio y cada canal nuevo espera a que otro administrador lo
apruebe desde la consola con su código TOTP («Aprobar en lote» en Canales oficiales). Un
dato aprobado tampoco se cambia desde aquí: si el archivo trae otro valor, el comando lo
avisa y la corrección se hace en la consola, con su motivo.
"""

import json
from datetime import date
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from catalogo import canales, servicios
from catalogo.models import CanalOficial, DominioOficial, Marca, validar_dominio
from core.roles import es_administrador

ARCHIVO = Path(__file__).resolve().parents[2] / "datos" / "peru.json"
MOTIVO = "Carga del catálogo {version} (catalogo/datos)"
CAMPOS_MARCA = {"clave", "nombre", "tipo", "supervision", "fuente_registro", "fecha_registro",
                "dominios", "canales", "nota"}
CAMPOS_CANAL = {"tipo", "valor", "finalidad", "fuente", "fecha", "etiqueta", "alcance",
                "disponibilidad", "restricciones", "metodo"}


class Command(BaseCommand):
    help = "Carga marcas, dominios y canales del archivo del catálogo como solicitudes pendientes."

    def add_arguments(self, parser):
        parser.add_argument("--solicitante", required=True,
                            help="Cuenta administradora que firma las solicitudes.")
        parser.add_argument("--archivo", default=str(ARCHIVO))
        parser.add_argument("--revisar", action="store_true",
                            help="Muestra lo que haría sin guardar nada.")

    def handle(self, *args, **opciones):
        try:
            usuario = get_user_model().objects.get(username=opciones["solicitante"])
        except get_user_model().DoesNotExist:
            raise CommandError("No existe esa cuenta.") from None
        if not es_administrador(usuario):
            raise CommandError("El solicitante debe ser una cuenta administradora activa.")
        datos = leer(Path(opciones["archivo"]))
        motivo = MOTIVO.format(version=datos["version"])
        cuenta = {"marcas_nuevas": 0, "marcas_registradas": 0, "dominios": 0, "canales": 0,
                  "sin_cambios": 0}
        avisos: list[str] = []
        with transaction.atomic():
            for fila in datos["marcas"]:
                cargar_marca(fila, usuario, motivo, cuenta, avisos)
            if opciones["revisar"]:
                transaction.set_rollback(True)
        for aviso in avisos:
            self.stdout.write(f"Aviso: {aviso}")
        prefijo = "Revisión, sin guardar: " if opciones["revisar"] else ""
        self.stdout.write(
            f"{prefijo}{cuenta['marcas_nuevas']} marcas nuevas, {cuenta['marcas_registradas']} "
            f"con su registro actualizado, {cuenta['dominios']} dominios y {cuenta['canales']} "
            f"canales solicitados, {cuenta['sin_cambios']} datos sin cambios."
        )
        if cuenta["dominios"] or cuenta["canales"]:
            self.stdout.write("Otro administrador debe aprobarlos desde la consola con su TOTP.")


def leer(ruta: Path) -> dict:
    """El archivo, validado antes de tocar la base: un error no deja una carga a medias."""
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise CommandError(f"No se pudo leer el archivo: {type(error).__name__}") from None
    if not isinstance(datos, dict) or not isinstance(datos.get("marcas"), list):
        raise CommandError("El archivo no tiene la lista de marcas.")
    claves, nombres, dominios, canales_vistos = set(), set(), set(), set()
    tipos, supervisiones = set(Marca.Tipo.values), set(Marca.Supervision.values)
    for fila in datos["marcas"]:
        if not isinstance(fila, dict) or not set(fila) <= CAMPOS_MARCA:
            raise CommandError(f"Marca con campos desconocidos: {fila!r:.80}")
        clave, nombre = fila.get("clave"), fila.get("nombre")
        if not clave or not nombre or clave in claves or nombre.lower() in nombres:
            raise CommandError(f"Marca sin clave o repetida: {clave}")
        claves.add(clave)
        nombres.add(nombre.lower())
        if fila.get("tipo") not in tipos or fila.get("supervision") not in supervisiones:
            raise CommandError(f"{clave}: tipo o supervisión inválidos")
        for dominio in fila.get("dominios", []):
            nombre_dominio = dominio.get("dominio", "")
            try:
                validar_dominio(nombre_dominio)
            except ValidationError:
                raise CommandError(f"{clave}: dominio inválido {nombre_dominio}") from None
            if nombre_dominio in dominios or not dominio.get("fuente", "").startswith("https://"):
                raise CommandError(f"{clave}: dominio repetido o sin fuente https")
            dominios.add(nombre_dominio)
        for canal in fila.get("canales", []):
            if not set(canal) <= CAMPOS_CANAL:
                raise CommandError(f"{clave}: canal con campos desconocidos")
            llave = (clave, canal.get("tipo"), canal.get("valor"), canal.get("finalidad"))
            if (
                llave in canales_vistos
                or canal.get("tipo") not in CanalOficial.Tipo.values
                or canal.get("finalidad") not in CanalOficial.Finalidad.values
                or canal.get("metodo", "lectura") not in CanalOficial.Metodo.values
                or not str(canal.get("fuente", "")).startswith("https://")
            ):
                raise CommandError(f"{clave}: canal inválido o repetido {canal.get('valor')}")
            try:
                date.fromisoformat(canal.get("fecha", ""))
            except ValueError:
                raise CommandError(f"{clave}: canal sin fecha de verificación") from None
            canales_vistos.add(llave)
    return datos


def cargar_marca(fila: dict, usuario, motivo: str, cuenta: dict, avisos: list[str]) -> None:
    clave = fila["clave"]
    marca = Marca.objects.filter(clave=clave).first()
    if marca is None:
        marca = Marca.objects.filter(nombre__iexact=fila["nombre"]).first()
        if marca is not None and marca.clave:
            avisos.append(f"{clave}: «{marca.nombre}» ya tiene la clave {marca.clave}")
            return
    if marca is None:
        marca = servicios.crear_marca(
            nombre=fila["nombre"], tipo=fila["tipo"], usuario=usuario, motivo=motivo
        )
        cuenta["marcas_nuevas"] += 1
    elif marca.tipo != fila["tipo"]:
        avisos.append(f"{clave}: el tipo guardado es {marca.tipo}; cámbialo en la consola")
    registro = (
        clave, fila["supervision"], fila.get("fuente_registro", ""),
        date.fromisoformat(fila["fecha_registro"]) if fila.get("fecha_registro") else None,
    )
    if (marca.clave, marca.supervision, marca.fuente_registro, marca.fecha_registro) != registro:
        canales.actualizar_registro_de_marca(
            marca_id=marca.pk, clave=registro[0], supervision=registro[1],
            fuente_registro=registro[2], fecha_registro=registro[3], usuario=usuario,
            motivo=motivo,
        )
        cuenta["marcas_registradas"] += 1
    else:
        cuenta["sin_cambios"] += 1
    for dominio in fila.get("dominios", []):
        existente = DominioOficial.objects.filter(dominio=dominio["dominio"]).first()
        if existente is None:
            servicios.solicitar_dominio_oficial(
                marca_id=marca.pk, dominio=dominio["dominio"],
                fuente_verificacion=dominio["fuente"], usuario=usuario, motivo=motivo,
            )
            cuenta["dominios"] += 1
        elif existente.marca_id != marca.pk:
            avisos.append(f"{clave}: {dominio['dominio']} ya es de otra marca")
        else:
            cuenta["sin_cambios"] += 1
    for canal in fila.get("canales", []):
        existente = CanalOficial.objects.filter(
            marca=marca, tipo=canal["tipo"], valor=canal["valor"], finalidad=canal["finalidad"]
        ).first()
        if existente is not None:
            cuenta["sin_cambios"] += 1
            if existente.fuente_verificacion != canal["fuente"]:
                avisos.append(f"{clave}: {canal['valor']} tiene otra fuente en la consola")
            continue
        canales.solicitar_canal(
            marca_id=marca.pk, tipo=canal["tipo"], valor=canal["valor"],
            finalidad=canal["finalidad"], fuente_verificacion=canal["fuente"],
            fecha_verificacion=date.fromisoformat(canal["fecha"]), usuario=usuario,
            motivo=motivo, etiqueta=canal.get("etiqueta", ""), alcance=canal.get("alcance", ""),
            disponibilidad=canal.get("disponibilidad", ""),
            restricciones=canal.get("restricciones", ""),
            metodo=canal.get("metodo", CanalOficial.Metodo.LECTURA),
        )
        cuenta["canales"] += 1
