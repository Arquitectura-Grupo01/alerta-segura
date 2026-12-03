"""Exportaciones de la consola (CSV y XLSX), su CSP y el CSS compilado.

- Respetan los filtros y el permiso; dicen el período, la zona horaria y los filtros.
- Ninguna celda se ejecuta como fórmula, ni en el CSV ni en el XLSX.
- La dirección completa sale solo con permiso y deja un evento en la auditoría.
- Más filas que el tope devuelven al explorador con un mensaje.
"""

import csv
import io
import re
import zipfile
from dataclasses import asdict

import pytest
from django.urls import reverse
from django.utils import timezone

from analisis.direcciones import registrar_direccion
from analisis.models import Analisis
from consola import exportar
from consola.estilos import huella
from core.cuentas import crear_cuenta_interna
from core.models import EventoAuditoria, TipoEvento
from core.roles import ADMINISTRADOR, ANALISTA
from motor.riesgo import VERSION_INICIAL, Nivel, Senales

pytestmark = pytest.mark.django_db

CLAVE = "clave-de-prueba-larga"
FORMULA = "=HYPERLINK(\"https://malo.example\",\"clic\")"
DIRECCION = "https://banco-falso.example/clave?token=Xa91kLm2"


@pytest.fixture
def administrador(ingresar_consola):
    cuenta, _, _ = crear_cuenta_interna("admin-exp", CLAVE, ADMINISTRADOR)
    return ingresar_consola(cuenta)


@pytest.fixture
def analista():
    """En otro cliente, para usarlo junto al administrador en el mismo test."""
    from django.test import Client
    from django_otp import DEVICE_ID_SESSION_KEY
    from django_otp.plugins.otp_totp.models import TOTPDevice

    cuenta, _, _ = crear_cuenta_interna("ana-exp", CLAVE, ANALISTA)
    dispositivo = TOTPDevice.objects.create(user=cuenta, name="Pruebas", confirmed=True)
    cliente = Client()
    cliente.force_login(cuenta)
    sesion = cliente.session
    sesion[DEVICE_ID_SESSION_KEY] = dispositivo.persistent_id
    sesion.save()
    return cliente


def analisis(**extra):
    senales = {**asdict(Senales(fuentes=0, edad_dias=4000, marca=0)), "heuristicas": []}
    datos = {"tipo_entrada": Analisis.Tipo.ENLACE, "dominio": "ejemplo.pe",
             "nivel": Nivel.PELIGROSO, "puntaje": 70, "cobertura": 90,
             "version_reglas": VERSION_INICIAL.numero, "senales": senales,
             "fecha": timezone.now()}
    datos.update(extra)
    return Analisis.objects.create(**datos)


def filas_csv(respuesta):
    texto = b"".join(respuesta.streaming_content).decode("utf-8-sig")
    filas = list(csv.reader(io.StringIO(texto)))
    encabezado = [f for f in filas if f and f[0].startswith("#")]
    datos = [f for f in filas if f and not f[0].startswith("#")]
    return encabezado, datos[0], datos[1:]


def hojas_xlsx(respuesta) -> dict[str, str]:
    contenido = b"".join(respuesta.streaming_content)
    with zipfile.ZipFile(io.BytesIO(contenido)) as libro:
        nombres = re.findall(r'<sheet name="([^"]+)"', libro.read("xl/workbook.xml").decode())
        return {nombre: libro.read(f"xl/worksheets/sheet{i}.xml").decode()
                for i, nombre in enumerate(nombres, start=1)}


def test_el_csv_no_ejecuta_formulas_y_dice_periodo_y_zona(administrador):
    analisis(marca_suplantada=FORMULA)
    encabezado, columnas, filas = filas_csv(administrador.get(reverse("admin:consola_csv")))
    assert ["# Zona horaria", exportar.ZONA] in encabezado
    assert any(f[0] == "# Período" for f in encabezado)
    celda = filas[0][columnas.index("Entidad suplantada")]
    assert celda == "'" + FORMULA


def test_el_csv_respeta_los_filtros(administrador):
    analisis(dominio="uno.example")
    analisis(dominio="dos.example", nivel=Nivel.SEGURO)
    _, columnas, filas = filas_csv(administrador.get(reverse("admin:consola_csv"), {"nivel": "2"}))
    assert [f[columnas.index("Web de destino")] for f in filas] == ["uno.example"]


def test_el_xlsx_trae_resumen_detalle_dias_y_definiciones_sin_formulas(administrador):
    analisis(marca_suplantada=FORMULA)
    respuesta = administrador.get(reverse("admin:consola_xlsx"))
    assert respuesta.status_code == 200
    assert "no-store" in respuesta["Cache-Control"]
    hojas = hojas_xlsx(respuesta)
    assert list(hojas) == ["Resumen", "Análisis", "Por día", "Definiciones"]
    assert "<f>" not in "".join(hojas.values())


def test_la_direccion_completa_sale_solo_con_permiso_y_queda_auditada(administrador, analista):
    analisis(direccion_recibida=registrar_direccion(DIRECCION))
    normal = b"".join(administrador.get(reverse("admin:consola_csv")).streaming_content)
    assert b"Xa91kLm2" not in normal
    assert b"token=[DATO]" in normal
    del_analista = b"".join(analista.get(reverse("admin:consola_csv"),
                                         {"direcciones": "1"}).streaming_content)
    assert b"Xa91kLm2" not in del_analista
    completa = b"".join(administrador.get(reverse("admin:consola_csv"),
                                          {"direcciones": "1"}).streaming_content)
    assert b"Xa91kLm2" in completa
    eventos = EventoAuditoria.objects.filter(tipo=TipoEvento.EXPORTACION)
    assert eventos.filter(detalle__direcciones_completas=True).count() == 1
    # El evento no guarda la dirección, solo cuántas filas y con qué alcance.
    assert all("Xa91kLm2" not in str(e.detalle) for e in eventos)


def test_mas_filas_que_el_tope_vuelve_al_explorador(administrador, monkeypatch):
    monkeypatch.setattr(exportar, "MAX_FILAS_XLSX", 1)
    analisis()
    analisis()
    respuesta = administrador.get(reverse("admin:consola_xlsx"))
    assert respuesta.status_code == 302
    assert respuesta["Location"].startswith(reverse("admin:consola_explorador"))
    assert not EventoAuditoria.objects.filter(tipo=TipoEvento.EXPORTACION).exists()


def test_las_paginas_de_la_consola_respetan_la_csp(administrador):
    analisis()
    for ruta in ("admin:index", "admin:consola_explorador", "admin:consola_direcciones",
                 "admin:consola_operacion", "admin:consola_informe"):
        respuesta = administrador.get(reverse(ruta))
        html = respuesta.content.decode()
        assert "unsafe-inline" not in respuesta["Content-Security-Policy"]
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), ruta
        assert "<style" not in html, ruta
        assert not re.search(r"\sstyle=", html), ruta
        assert not re.search(r"\son[a-z]+=", html), ruta


def test_la_consola_no_carga_nada_de_otro_dominio(administrador):
    html = administrador.get(reverse("admin:index")).content.decode()
    assert not re.search(r'(?:src|href)="https?://', html)


def test_la_web_publica_no_carga_el_css_de_la_consola(client):
    assert "consola/consola.css" not in client.get(reverse("inicio")).content.decode()


def test_el_css_compilado_esta_al_dia():
    """Si falla, corre `sh scripts/construir_consola.sh` y sube static/consola/consola.css."""
    assert huella.huella_guardada() == huella.huella()


def test_cada_metrica_del_diccionario_esta_documentada():
    from pathlib import Path

    from consola.diccionario import METRICAS

    texto = (Path(__file__).resolve().parent.parent / "docs" / "consola-metricas.md").read_text(
        encoding="utf-8")
    for metrica in METRICAS:
        assert f"### {metrica.nombre}" in texto, metrica.clave
        assert f"`{metrica.clave}`" in texto, metrica.clave
