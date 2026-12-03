"""Períodos de la consola en hora de Lima y su comparación con el período anterior.

Un período va de la medianoche de Lima del primer día a la medianoche del día siguiente al
último. Si todavía no termina (incluye hoy), se compara solo hasta la misma hora: siete días
que terminan hoy a las 15:00 contra los siete anteriores que terminan a las 15:00 de hace
una semana. Así un día a medio pasar no parece una caída.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

LIMA = ZoneInfo("America/Lima")
DIAS_POR_DEFECTO = 30
MAX_DIAS = 366
# Con menos de esto en alguno de los dos períodos, el cambio se muestra en unidades y no en
# porcentaje: de 2 a 5 no es «+150 %».
MUESTRA_MINIMA = 20
MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
    "octubre", "noviembre", "diciembre",
)


def hoy_en_lima() -> date:
    return timezone.now().astimezone(LIMA).date()


def fecha_larga(dia: date) -> str:
    return f"{dia.day} de {MESES[dia.month - 1]} de {dia.year}"


def fecha_corta(dia: date) -> str:
    return f"{dia.day} {MESES[dia.month - 1][:3]}"


@dataclass(frozen=True)
class Periodo:
    desde: date
    hasta: date

    @classmethod
    def ultimos(cls, dias: int, hoy: date | None = None) -> "Periodo":
        hoy = hoy or hoy_en_lima()
        return cls(desde=hoy - timedelta(days=dias - 1), hasta=hoy)

    @property
    def inicio(self) -> datetime:
        return datetime.combine(self.desde, time.min, tzinfo=LIMA)

    @property
    def fin(self) -> datetime:
        return datetime.combine(self.hasta + timedelta(days=1), time.min, tzinfo=LIMA)

    @property
    def dias(self) -> int:
        return (self.hasta - self.desde).days + 1

    def corte(self, ahora: datetime | None = None) -> datetime:
        """Hasta dónde hay datos: el fin del período o ahora, lo que llegue antes."""
        ahora = ahora or timezone.now()
        return min(self.fin, max(ahora, self.inicio))

    def incompleto(self, ahora: datetime | None = None) -> bool:
        return self.corte(ahora) < self.fin

    def anterior(self) -> "Periodo":
        """El período de la misma duración que termina el día antes de este."""
        return Periodo(desde=self.desde - timedelta(days=self.dias),
                       hasta=self.hasta - timedelta(days=self.dias))

    def ventana_anterior(self, ahora: datetime | None = None) -> tuple[datetime, datetime]:
        """Inicio y corte del período anterior, recortado como este si está incompleto."""
        desplazamiento = timedelta(days=self.dias)
        return self.inicio - desplazamiento, self.corte(ahora) - desplazamiento

    def dias_lista(self) -> list[date]:
        return [self.desde + timedelta(days=n) for n in range(self.dias)]

    @property
    def etiqueta(self) -> str:
        if self.desde == self.hasta:
            return fecha_larga(self.desde)
        if self.desde.year == self.hasta.year:
            if self.desde.month == self.hasta.month:
                return (f"del {self.desde.day} al {self.hasta.day} de "
                        f"{MESES[self.hasta.month - 1]} de {self.hasta.year}")
            return (f"del {self.desde.day} de {MESES[self.desde.month - 1]} al "
                    f"{fecha_larga(self.hasta)}")
        return f"del {fecha_larga(self.desde)} al {fecha_larga(self.hasta)}"


@dataclass(frozen=True)
class Cambio:
    """Cómo cambió una cifra frente al período anterior, sin exagerar con pocos datos."""

    actual: int
    anterior: int

    @property
    def diferencia(self) -> int:
        return self.actual - self.anterior

    @property
    def comparable(self) -> bool:
        return self.anterior > 0

    @property
    def muestra_pequena(self) -> bool:
        return min(self.actual, self.anterior) < MUESTRA_MINIMA

    @property
    def porcentaje(self) -> float | None:
        if not self.comparable or self.muestra_pequena:
            return None
        return round(100 * self.diferencia / self.anterior, 1)

    @property
    def sentido(self) -> str:
        if self.diferencia > 0:
            return "sube"
        if self.diferencia < 0:
            return "baja"
        return "igual"

    @property
    def texto(self) -> str:
        """«+12 % (de 50 a 56)», «+3 (de 2 a 5)» o «sin datos en el período anterior»."""
        if not self.comparable:
            return "sin datos en el período anterior" if self.actual else "sin cambios"
        signo = "+" if self.diferencia > 0 else ""
        if self.porcentaje is None:
            return f"{signo}{self.diferencia} (de {self.anterior} a {self.actual})"
        porcentaje = f"{self.porcentaje:+.1f}".replace(".", ",").replace(",0", "")
        return f"{porcentaje} % (de {self.anterior} a {self.actual})"


def porcentaje(parte: int, total: int) -> float | None:
    """Parte de un total, con un decimal. None si el total es cero: no hay base."""
    if not total:
        return None
    return round(100 * parte / total, 1)
