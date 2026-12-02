"""PR de demostración de la tarea 59: NO SE INTEGRA. Arma SQL concatenando texto del usuario.

Bandit y Semgrep deben rechazarlo en el job `sast`. Se cierra el PR y se borra la rama.
"""

from django.db import connection


def buscar_dominio(dominio: str):
    with connection.cursor() as cursor:
        cursor.execute("SELECT id FROM analisis_analisis WHERE dominio = '" + dominio + "'")
        return cursor.fetchall()
