"""Llena una base local con análisis inventados para medir la consola con volumen.

Solo corre con DEBUG (config.settings.dev) y con --base igual al nombre de la base
conectada: así no se puede lanzar por error contra Dev o Prod, que corren sin DEBUG.
Todas las filas llevan `senales.sintetico = true` y `--borrar` las quita.

Las direcciones y dominios usan `.example`, y las marcas son las del catálogo de pruebas.
Nada sale de una consulta real.

    python manage.py datos_sinteticos --base alerta_escala --cantidad 100000 --dias 365
"""

import hashlib
import random
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from analisis.models import Analisis, Direccion
from core.models import ContadorDiario
from motor.estado import Estado

LOTE = 5000
MARCAS = ("BCP", "Interbank", "BBVA", "Scotiabank", "Yape", "SUNAT", "Banco de la Nación")
PATRONES = ("/verificar/{n}/clave", "/login/{x}", "/bono/{n}", "/pago", "/desbloqueo", "/")
ESTADOS_SIN_NIVEL = (Estado.IRRELEVANTE, Estado.INSUFICIENTE, Estado.NO_ENCONTRADO,
                     Estado.NO_DISPONIBLE, Estado.INACCESIBLE)
FUENTES = ("Google Safe Browsing", "URLhaus", "VirusTotal", "urlscan.io")
DEPARTAMENTOS = ("Lima", "Lima", "Lima", "Arequipa", "La Libertad", "Piura", "Cusco", "")


class Command(BaseCommand):
    help = "Crea análisis sintéticos en una base local para medir la consola."

    def add_arguments(self, parser):
        parser.add_argument("--base", required=True,
                            help="Nombre de la base conectada, como confirmación.")
        parser.add_argument("--cantidad", type=int, default=10000,
                            help="Consultas a crear; los enlaces derivados van aparte.")
        parser.add_argument("--dias", type=int, default=365)
        parser.add_argument("--semilla", type=int, default=7)
        parser.add_argument("--borrar", action="store_true",
                            help="Borra las filas sintéticas en lugar de crearlas.")

    def handle(self, *args, base, cantidad, dias, semilla, borrar, **opciones):
        if not settings.DEBUG:
            raise CommandError("Solo corre en local, con DEBUG: nunca en Dev ni en Prod.")
        if connection.settings_dict["NAME"] != base:
            raise CommandError("--base no coincide con la base conectada.")
        if borrar:
            borradas, _ = Analisis.objects.filter(senales__sintetico=True).delete()
            self.stdout.write(f"Se borraron {borradas} filas sintéticas.")
            return
        azar = random.Random(semilla)
        direcciones = self._direcciones(azar, max(cantidad // 3, 50))
        ahora = timezone.now()
        creadas = derivadas = 0
        pendientes: list[tuple[Analisis, list[Analisis]]] = []
        for numero in range(cantidad):
            fecha = ahora - timedelta(seconds=azar.uniform(0, dias * 86400))
            padre, hijos = self._consulta(azar, fecha, direcciones)
            pendientes.append((padre, hijos))
            if len(pendientes) >= LOTE or numero == cantidad - 1:
                derivadas += self._guardar(pendientes)
                creadas += len(pendientes)
                pendientes = []
                self.stdout.write(f"{creadas} consultas y {derivadas} enlaces derivados")
        self._contadores(azar, ahora, dias)

    # --- Piezas -------------------------------------------------------------------------

    def _direcciones(self, azar, cantidad):
        filas = []
        for numero in range(cantidad):
            dominio = f"web{numero % 4000}.example"
            patron = azar.choice(PATRONES)
            url = f"https://{dominio}{patron.replace('{n}', str(numero)).replace('{x}', 'a')}" \
                  f"?token=t{numero}"
            filas.append(Direccion(
                huella=hashlib.sha256(f"sintetico:{url}".encode()).hexdigest(), url=url,
                dominio=dominio, patron=patron,
                huella_normalizada=hashlib.sha256(url.encode()).hexdigest(),
            ))
        Direccion.objects.bulk_create(filas, batch_size=LOTE, ignore_conflicts=True)
        huellas = [f.huella for f in filas]
        return list(Direccion.objects.filter(huella__in=huellas).values_list(
            "pk", "dominio", "patron"))

    def _base(self, azar, fecha, tipo):
        nivel = azar.choices((0, 1, 2, 3, None), weights=(35, 30, 15, 5, 15))[0]
        return Analisis(
            tipo_entrada=tipo, fecha=fecha, fecha_analisis=fecha, nivel=nivel,
            estado=(Estado.COMPLETO if nivel is not None else azar.choice(ESTADOS_SIN_NIVEL)),
            puntaje=azar.randint(0, 100), cobertura=azar.choice((40.0, 75.0, 90.0, 100.0)),
            version_reglas="3", senales={"sintetico": True, "heuristicas": azar.sample(
                ("acortador", "palabras_sensibles", "marca_combinada", "subdominios"),
                k=azar.randint(0, 2))},
            reglas=[], marca_suplantada=(azar.choice(MARCAS) if azar.random() < 0.25 else ""),
            departamento=azar.choice(DEPARTAMENTOS), dominio="",
        )

    def _enlace(self, azar, fecha, direcciones, origen=None):
        analisis = self._base(azar, fecha, Analisis.Tipo.ENLACE)
        pk, dominio, patron = azar.choice(direcciones)
        analisis.dominio = dominio
        analisis.direccion_recibida_id = analisis.direccion_final_id = pk
        analisis.desde_cache = azar.random() < 0.25
        analisis.fuentes = [
            {"fuente": f.lower(), "titulo": f,
             "estado": azar.choices(("sin_hallazgos", "deteccion", "error"),
                                    weights=(85, 10, 5))[0]}
            for f in FUENTES
        ]
        if analisis.nivel is not None and analisis.nivel >= 2:
            analisis.url = f"https://{dominio}{patron.replace('{n}', '[DATO]')}"
            analisis.patron_ruta = patron
        analisis.origen = origen
        return analisis

    def _consulta(self, azar, fecha, direcciones):
        tipo = azar.choices(
            (Analisis.Tipo.ENLACE, Analisis.Tipo.CAPTURA, Analisis.Tipo.TEXTO, Analisis.Tipo.QR),
            weights=(60, 18, 12, 10))[0]
        if tipo == Analisis.Tipo.ENLACE:
            return self._enlace(azar, fecha, direcciones), []
        padre = self._base(azar, fecha, tipo)
        if tipo == Analisis.Tipo.TEXTO:
            padre.contenido = {"categorias": azar.sample(
                ("urgencia", "credenciales", "premio", "pago"), k=azar.randint(0, 2))}
        else:
            padre.contenido = {
                "qr": (["enlace"] if tipo == Analisis.Tipo.QR else
                       azar.choice(([], [], ["enlace"], ["pago"]))),
                "modelo": {"estado": azar.choices(
                    ("ok", "apagado", "ocupado", "tiempo_agotado"), weights=(80, 5, 10, 5))[0],
                    "segundos": round(azar.uniform(1, 30), 1), "tipo": "mensaje_o_chat",
                    "indicadores": []},
            }
        hijos = [self._enlace(azar, fecha, direcciones)
                 for _ in range(azar.choices((0, 1, 2, 3), weights=(55, 30, 10, 5))[0])]
        return padre, hijos

    @transaction.atomic
    def _guardar(self, pendientes):
        padres = Analisis.objects.bulk_create([p for p, _ in pendientes], batch_size=LOTE)
        hijos = []
        for padre, suyos in zip(padres, (h for _, h in pendientes), strict=True):
            for hijo in suyos:
                hijo.origen_id = padre.pk
                hijos.append(hijo)
        Analisis.objects.bulk_create(hijos, batch_size=LOTE)
        return len(hijos)

    def _contadores(self, azar, ahora, dias):
        hoy = timezone.localdate(ahora)
        filas = [
            ContadorDiario(dia=hoy - timedelta(days=d), evento=evento, valor=valor,
                           cantidad=azar.randint(0, 40))
            for d in range(min(dias, 30))
            for evento, valor in (("guia_apertura", "clic"), ("guia_apertura", "pago"),
                                  ("guia_plan", "exposicion"), ("tiempo_enlace", "1-3 s"),
                                  ("limite_429", "analisis"))
        ]
        ContadorDiario.objects.bulk_create(filas, ignore_conflicts=True)
