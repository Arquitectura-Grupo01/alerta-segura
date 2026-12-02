"""Carga la versión inicial de reglas del motor si no hay ninguna activa."""

from django.core.management.base import BaseCommand

from motor.versiones import cargar_inicial


class Command(BaseCommand):
    help = (
        "Deja activa la versión inicial de reglas de motor/riesgo.py si la base no tiene "
        "ninguna activa. Se corre después de migrate y no reemplaza una versión calibrada."
    )

    def handle(self, *args, **opciones):
        fila, activada = cargar_inicial()
        if activada:
            self.stdout.write(f"Versión {fila.numero} activa.")
        else:
            self.stdout.write(f"Sin cambios: la versión activa es la {fila.numero}.")
