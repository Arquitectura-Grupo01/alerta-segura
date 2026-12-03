"""Pasa las direcciones completas que ya están guardadas a su forma mínima.

    python manage.py minimizar_urls            # solo cuenta lo que cambiaría
    python manage.py minimizar_urls --aplicar  # guarda los cambios

Hasta esta versión, un análisis Peligroso o Peligro alto guardaba la dirección completa,
que puede traer el DNI, el correo o un token de la víctima. Este comando calcula la huella
de cada dirección completa (para que la curación siga confirmando la dirección exacta) y la
reemplaza por `core.enmascarado.url_para_guardar`. Toca solo `Analisis.url` y
`Analisis.huella_url`; no borra análisis ni otros datos.

Sin --aplicar no escribe nada. En producción se corre solo con la autorización del equipo
y después de un respaldo, porque el cambio no se puede deshacer: la dirección completa deja
de existir en la base. No alcanza a los respaldos ya tomados ni a los registros de Render.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from analisis.models import Analisis
from core.auditoria import registrar_evento
from core.enmascarado import url_para_guardar
from core.models import TipoEvento
from motor.reputacion import huella

LOTE = 500


class Command(BaseCommand):
    help = "Reemplaza las direcciones completas guardadas por su forma mínima y su huella."

    def add_arguments(self, parser):
        parser.add_argument("--aplicar", action="store_true", help="Guarda los cambios.")

    def handle(self, *args, **opciones):
        aplicar = opciones["aplicar"]
        revisados = cambiados = 0
        pendientes = []
        consulta = Analisis.objects.exclude(url="").only("pk", "url", "huella_url").order_by("pk")
        for analisis in consulta.iterator(chunk_size=LOTE):
            revisados += 1
            minima = url_para_guardar(analisis.url)
            nueva_huella = analisis.huella_url or huella(analisis.url)
            if minima == analisis.url and nueva_huella == analisis.huella_url:
                continue
            cambiados += 1
            analisis.url, analisis.huella_url = minima, nueva_huella
            pendientes.append(analisis)
            if aplicar and len(pendientes) >= LOTE:
                self._guardar(pendientes)
                pendientes = []
        if aplicar and pendientes:
            self._guardar(pendientes)
        if aplicar and cambiados:
            registrar_evento(
                TipoEvento.PURGA_DATOS, objeto="analisis.Analisis.url",
                motivo="Direcciones guardadas pasadas a su forma mínima",
                detalle={"revisados": revisados, "cambiados": cambiados},
            )
        verbo = "Se cambiaron" if aplicar else "Cambiarían"
        self.stdout.write(f"{revisados} direcciones guardadas. {verbo} {cambiados}.")
        if not aplicar and cambiados:
            self.stdout.write("Para guardar los cambios, corre de nuevo con --aplicar.")

    @staticmethod
    def _guardar(analisis):
        # bulk_update no pasa por Analisis.save(): no toca el nivel ni las demás columnas.
        with transaction.atomic():
            Analisis.objects.bulk_update(analisis, ["url", "huella_url"])
