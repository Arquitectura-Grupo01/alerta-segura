"""Departamento aproximado por IP, con la base local de DB-IP. La IP no se guarda."""
import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from analisis import orquestador
from analisis.models import Analisis
from core import ubicacion
from inteligencia import fuentes as modulo_fuentes
from motor.riesgo import Nivel
from tests.test_orquestador import Contada

LIMA = "2.23.232.10"
LAMBAYEQUE = "190.237.74.5"
IPV6_LIMA = "2001:470:416f::1"


@pytest.mark.parametrize(("ip", "esperado"), [
    (LIMA, "Lima Metropolitana"),
    (LAMBAYEQUE, "Lambayeque"),
    (IPV6_LIMA, "Lima Metropolitana"),
    ("::ffff:" + LAMBAYEQUE, "Lambayeque"),
    ("8.8.8.8", ""),
    ("10.0.0.1", ""),
    ("127.0.0.1", ""),
    ("::1", ""),
    ("no es una ip", ""),
    ("", ""),
])
def test_departamento_de_una_ip(ip, esperado):
    assert ubicacion.departamento_de(ip) == esperado


def test_el_archivo_se_carga_una_sola_vez(monkeypatch):
    ubicacion.departamento_de(LIMA)
    monkeypatch.setattr(ubicacion, "ARCHIVO", "/no/existe")
    assert ubicacion.departamento_de(LAMBAYEQUE) == "Lambayeque"


def test_el_archivo_pesa_menos_de_un_mega():
    assert ubicacion.ARCHIVO.stat().st_size < 1024 * 1024


@pytest.mark.django_db
def test_el_registro_guarda_solo_el_dominio_y_el_departamento(monkeypatch):
    monkeypatch.setattr(orquestador, "edad_en_dias", lambda dominios: 4000)
    monkeypatch.setattr(modulo_fuentes, "_FUENTES", [
        Contada(lambda f: f.sin_detecciones(timezone.now()))
    ])
    cliente = Client(REMOTE_ADDR=LAMBAYEQUE)
    respuesta = cliente.post(
        reverse("analizar"), {"enlace": "https://ejemplo.pe/confirmar?token=abc123"}
    )
    assert respuesta.status_code == 302
    analisis = Analisis.objects.get()
    assert analisis.nivel == Nivel.SEGURO
    assert analisis.dominio == "ejemplo.pe"
    assert analisis.url == ""
    assert analisis.departamento == "Lambayeque"
    for valor in vars(analisis).values():
        assert "abc123" not in str(valor)
        assert LAMBAYEQUE not in str(valor)


@pytest.mark.django_db
def test_una_ip_fuera_de_peru_deja_el_departamento_vacio():
    cliente = Client(REMOTE_ADDR="8.8.8.8")
    cliente.post(reverse("analizar"), {"enlace": "https://ejemplo.pe/x"})
    assert Analisis.objects.get().departamento == ""
