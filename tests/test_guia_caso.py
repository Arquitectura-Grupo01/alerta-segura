"""Guía del caso: contexto firmado, preguntas cerradas y plan con reglas (analisis/caso.py).

Las entidades, los teléfonos y los análisis de estas pruebas son ficticios.
"""

import itertools
import json
import re
from datetime import timedelta

import pytest
from django.apps import apps
from django.core import signing
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from analisis import caso
from analisis.caso import Contexto, Entidad, Respuestas, armar_plan
from analisis.models import Analisis
from catalogo.models import CanalOficial, DominioOficial, Marca
from motor.riesgo import Nivel

HOY = timezone.localdate()
VIGENTE = HOY + timedelta(days=90)
VENCIDO = HOY - timedelta(days=1)


def _marca(nombre, clave, tipo=Marca.Tipo.BANCO, dominio=None):
    marca = Marca.objects.create(nombre=nombre, clave=clave, tipo=tipo)
    if dominio:
        DominioOficial.objects.create(
            marca=marca, dominio=dominio, estado=DominioOficial.Estado.APROBADO,
            fuente_verificacion=f"https://{dominio}/",
        )
    return marca


def _canal(marca, valor, finalidad, *, estado=CanalOficial.Estado.APROBADO, vence=VIGENTE,
           tipo=CanalOficial.Tipo.TELEFONO, etiqueta="Banca por teléfono"):
    return CanalOficial.objects.create(
        marca=marca, tipo=tipo, valor=valor, finalidad=finalidad, etiqueta=etiqueta,
        estado=estado, activo=estado == CanalOficial.Estado.APROBADO, revisar_antes=vence,
        fuente_verificacion=f"https://{marca.clave}.example/ayuda",
        fecha_verificacion=timezone.now(),
    )


@pytest.fixture
def catalogo(db):
    ficticio = _marca("Banco Ficticio", "banco-ficticio", dominio="bancoficticio.example")
    _canal(ficticio, "(01) 555-0101", CanalOficial.Finalidad.BLOQUEO)
    _canal(ficticio, "(01) 555-0177", CanalOficial.Finalidad.BLOQUEO,
           estado=CanalOficial.Estado.PENDIENTE)
    _canal(ficticio, "(01) 555-0199", CanalOficial.Finalidad.FRAUDE, vence=VENCIDO)
    otro = _marca("Otro Banco", "otro-banco")
    viejo = _marca("Banco Viejo", "banco-viejo")
    _canal(viejo, "(01) 555-0300", CanalOficial.Finalidad.BLOQUEO, vence=VENCIDO)
    yape = _marca("Yape", "yape", tipo=Marca.Tipo.BILLETERA)
    _canal(yape, "+51 900 000 001", CanalOficial.Finalidad.FRAUDE,
           tipo=CanalOficial.Tipo.WHATSAPP, etiqueta="WhatsApp oficial")
    return {"ficticio": ficticio, "otro": otro, "viejo": viejo, "yape": yape}


def _entidad(marca):
    return Entidad(marca.clave, marca.nombre, marca.tipo)


def _contexto(catalogo, certeza=caso.IDENTIFICADA, entidad="ficticio", **extra):
    marca = catalogo[entidad] if entidad else None
    return Contexto(
        tipo_entrada=Analisis.Tipo.ENLACE, nivel=int(Nivel.PELIGROSO),
        entidad=_entidad(marca) if marca else None,
        certeza=certeza if marca else caso.DESCONOCIDA, **extra,
    )


def _ids(plan, momento=None):
    pasos = plan.pasos if momento is None else [p for p in plan.pasos if p.cuando == momento]
    return [p.accion.id for p in pasos]


def _paso(plan, accion_id):
    return next(p for p in plan.pasos if p.accion.id == accion_id)


# --- Contexto firmado ---------------------------------------------------------------------


def _analizar_peligroso(client, monkeypatch, catalogo, enlace):
    from analisis import orquestador
    from inteligencia import fuentes as modulo_fuentes
    from inteligencia.fuentes import Fuente

    class Detecta(Fuente):
        nombre = "detecta"
        titulo = "Lista de prueba"

        def _consultar(self, url):
            return self.deteccion()

    monkeypatch.setattr(modulo_fuentes, "_FUENTES", [Detecta()])
    monkeypatch.setattr(orquestador, "edad_en_dias", lambda dominios: 3)
    respuesta = client.post(reverse("analizar"), {"enlace": enlace}, follow=True)
    return respuesta.content.decode()


@pytest.mark.django_db
def test_el_resultado_lleva_un_contexto_firmado_sin_datos_del_analisis(
    client, monkeypatch, catalogo
):
    enlace = "https://bancoficticio.example.ingreso-seguro.example/clave?dni=45678912&t=Ab12Cd34Ef"
    html = _analizar_peligroso(client, monkeypatch, catalogo, enlace)
    analisis = Analisis.objects.get()
    token = re.search(r'name="contexto" value="([^"]+)"', html).group(1)
    datos = signing.loads(token, salt=caso.SAL)
    assert set(datos) == {"v", "t", "n", "e", "c", "o", "f", "s", "m"}
    texto = json.dumps(datos)
    for dato in ("45678912", "Ab12Cd34Ef", "ingreso-seguro", str(analisis.publico), "dni"):
        assert dato not in texto
    assert datos["e"] == "banco-ficticio"
    assert datos["c"] == caso.IDENTIFICADA


@pytest.mark.django_db
def test_un_contexto_alterado_o_vencido_no_abre_el_caso(client, catalogo, monkeypatch):
    token = caso.firmar(_contexto(catalogo))
    alterado = token[:-3] + ("aaa" if not token.endswith("aaa") else "bbb")
    respuesta = client.post(reverse("guia_caso"), {"contexto": alterado, "inicio": "pago"})
    assert respuesta.status_code == 400
    assert "No pudimos abrir tu caso" in respuesta.content.decode()
    monkeypatch.setattr(caso, "VIGENCIA_SEGUNDOS", -1)
    assert client.post(
        reverse("guia_caso"), {"contexto": token, "inicio": "pago"}
    ).status_code == 400


@pytest.mark.django_db
def test_otro_contexto_firmado_con_otra_sal_no_vale(client, catalogo):
    falso = signing.dumps({"v": 1, "e": "banco-ficticio", "c": "identificada"}, salt="otra")
    respuesta = client.post(reverse("guia_caso"), {"contexto": falso, "inicio": "clic"})
    assert respuesta.status_code == 400


@pytest.mark.django_db
def test_la_guia_del_caso_exige_post_y_csrf(catalogo):
    token = caso.firmar(_contexto(catalogo))
    estricto = Client(enforce_csrf_checks=True)
    assert estricto.get(reverse("guia_caso")).status_code == 405
    assert estricto.post(
        reverse("guia_caso"), {"contexto": token, "inicio": "pago"}
    ).status_code == 403
    assert estricto.post(reverse("guia_caso_redaccion"), {"contexto": token}).status_code == 403


@pytest.mark.django_db
def test_la_guia_del_caso_no_queda_en_caches_y_tiene_rate_limit(client, catalogo):
    token = caso.firmar(_contexto(catalogo))
    codigos = []
    for _ in range(42):
        respuesta = client.post(reverse("guia_caso"), {"contexto": token, "inicio": "clic"})
        codigos.append(respuesta.status_code)
        assert respuesta["Cache-Control"] == "no-store"
    assert codigos[:40] == [200] * 40 and codigos[40:] == [429, 429]


# --- Primera página: lo urgente y las preguntas ------------------------------------------


@pytest.mark.django_db
def test_pague_muestra_lo_urgente_antes_de_preguntar(client, catalogo):
    token = caso.firmar(_contexto(catalogo))
    html = client.post(reverse("guia_caso"), {"contexto": token, "inicio": "pago"}).content.decode()
    urgente = html.index("Haz esto ya, mientras respondes")
    assert urgente < html.index("¿Qué hiciste?")
    assert "Avisa ya a Banco Ficticio" in html
    assert "(01) 555-0101" in html
    # Marca de antemano lo que dijo el botón.
    assert re.search(r'value="pago"[^>]*checked', html)


@pytest.mark.django_db
def test_las_preguntas_son_cerradas_y_no_piden_datos(client, catalogo):
    token = caso.firmar(_contexto(catalogo))
    html = client.post(
        reverse("guia_caso"), {"contexto": token, "inicio": "datos"}
    ).content.decode()
    inicio = html.index('class="caso-seccion caso-form"')
    formulario = html[inicio:html.index("</form>", inicio)]
    tipos = set(re.findall(r'<input[^>]*type="([a-z]+)"', formulario))
    assert tipos <= {"hidden", "checkbox", "radio"}
    assert "<textarea" not in formulario
    for prohibido in ("dni", "tarjeta_numero", "cuenta", "codigo_sms", "password", "file"):
        assert f'name="{prohibido}"' not in formulario
    assert "No te pedimos claves, DNI, números de tarjeta o de cuenta, códigos ni capturas" in html
    # Ya no dice que todo queda en el equipo: explica qué viaja y que no se guarda.
    assert "No lo guardamos" in html


@pytest.mark.django_db
def test_una_entidad_desconocida_no_se_pregunta(client, catalogo):
    token = caso.firmar(_contexto(catalogo, entidad=None))
    html = client.post(reverse("guia_caso"), {"contexto": token, "inicio": "clic"}).content.decode()
    assert "¿A qué entidad imitaban?" not in html


@pytest.mark.django_db
def test_una_marca_ambigua_se_confirma_o_se_elige_no_se(client, catalogo):
    contexto = _contexto(catalogo, certeza=caso.POSIBLE,
                         candidatas=(_entidad(catalogo["otro"]),))
    html = client.post(
        reverse("guia_caso"), {"contexto": caso.firmar(contexto), "inicio": "clic"}
    ).content.decode()
    assert "¿A qué entidad imitaban?" in html
    for opcion in ("Banco Ficticio", "Otro Banco", "Otra entidad", "No sé"):
        assert opcion in html
    # Con certeza solo posible, ninguna queda marcada de antemano.
    assert not re.search(r'name="entidad" value="banco-ficticio"[^>]*checked', html)


# --- Flujo completo -----------------------------------------------------------------------


def _conteo_de_filas():
    """Filas por tabla, sin los contadores diarios: guardan totales de una lista cerrada,
    nunca una respuesta (test_consola_direcciones.py)."""
    return {modelo._meta.label: modelo.objects.count() for modelo in apps.get_models()
            if modelo._meta.label != "core.ContadorDiario"}


@pytest.mark.django_db
def test_el_flujo_completo_pregunta_solo_lo_necesario_y_no_guarda_nada(client, catalogo):
    token = caso.firmar(_contexto(catalogo))
    antes = _conteo_de_filas()
    client.post(reverse("guia_caso"), {"contexto": token, "inicio": "datos"})
    detalle = client.post(reverse("guia_caso"), {
        "contexto": token, "paso": "preguntas", "hechos": ["clave", "pago"],
        "equipo": "android", "entidad": "banco-ficticio",
    }).content.decode()
    preguntas = re.findall(r"<legend>(.*?)</legend>", detalle)
    assert preguntas == [
        "¿Cómo pagaste?", "¿Cuándo pagaste?",
        "¿De qué banco, caja o app era la clave, la tarjeta o el pago?",
        "¿Todavía puedes entrar a esa cuenta?",
    ]
    plan = client.post(reverse("guia_caso"), {
        "contexto": token, "paso": "detalle", "hechos": ["clave", "pago"], "equipo": "android",
        "entidad": "banco-ficticio", "medio": "transferencia", "cuando": "hoy",
        "afectada": "banco-ficticio", "puede_entrar": "si",
    })
    html = plan.content.decode()
    assert plan.status_code == 200 and plan["Cache-Control"] == "no-store"
    for seccion in ("Qué sabemos de tu caso", "Qué no sabemos todavía", "Haz esto ahora, en orden",
                    "Por qué este orden", "Qué decir cuando te atiendan", "Qué vigilar estos días"):
        assert seccion in html
    assert "Llama a Banco Ficticio y reporta la transferencia como fraude" in html
    assert "bancoficticio.example" not in html or "Fuente" in html
    assert _conteo_de_filas() == antes


@pytest.mark.django_db
def test_sin_preguntas_pendientes_va_directo_al_plan(client, catalogo):
    token = caso.firmar(_contexto(catalogo))
    html = client.post(reverse("guia_caso"), {
        "contexto": token, "paso": "preguntas", "hechos": ["abri"], "equipo": "windows",
    }).content.decode()
    assert "Tus pasos, en orden" in html
    assert "Cierra la página sin escribir nada" in html


@pytest.mark.django_db
def test_una_respuesta_fuera_de_la_lista_no_se_acepta(client, catalogo):
    token = caso.firmar(_contexto(catalogo))
    respuesta = client.post(reverse("guia_caso"), {
        "contexto": token, "paso": "preguntas", "hechos": ["clave", "mi DNI es 45678912"],
        "equipo": "android",
    })
    assert respuesta.status_code == 400
    assert "45678912" not in respuesta.content.decode()


# --- Plan: acciones, prioridad y canales ---------------------------------------------------


@pytest.mark.django_db
def test_banco_identificado_y_clave_da_su_canal_aprobado_y_vigente(catalogo):
    plan = armar_plan(_contexto(catalogo), Respuestas(
        hechos=frozenset({"clave", "tarjeta"}), equipo="android", puede_entrar="si",
    ))
    llamar = _paso(plan, "llamar-al-banco")
    assert llamar.obligatorio and llamar.cuando == "ahora"
    assert llamar.titulo == "Llama a Banco Ficticio y pide el bloqueo de tu tarjeta y de tu acceso"
    valores = [canal.valor for canal in llamar.contacto.canales]
    assert valores == ["(01) 555-0101"]
    assert "(01) 555-0177" not in valores and "(01) 555-0199" not in valores
    assert llamar.contacto.canales[0].marcar == "015550101"


@pytest.mark.django_db
def test_solo_clic_no_pide_llamar_al_banco(catalogo):
    plan = armar_plan(_contexto(catalogo), Respuestas(hechos=frozenset({"abri"}), equipo="iphone"))
    assert "llamar-al-banco" not in _ids(plan)
    assert _ids(plan, "ahora")[0] == "cerrar-pagina"
    assert plan.gravedad == "sospecha"


@pytest.mark.parametrize("hechos, primera, incluidas, gravedad", [
    ({"clave"}, "llamar-al-banco", {"cambiar-claves", "vigilar-movimientos"}, "exposicion"),
    ({"tarjeta"}, "llamar-al-banco", {"vigilar-movimientos"}, "exposicion"),
    ({"instalacion"}, "modo-avion", {"desinstalar-app", "cambiar-claves"}, "compromiso"),
    ({"descarga"}, "no-responder", {"borrar-descarga"}, "sospecha"),
])
@pytest.mark.django_db
def test_cada_situacion_cambia_las_acciones_y_su_prioridad(
    catalogo, hechos, primera, incluidas, gravedad
):
    plan = armar_plan(_contexto(catalogo), Respuestas(
        hechos=frozenset(hechos), equipo="android", puede_entrar="si",
    ))
    assert _ids(plan, "ahora")[0] == primera
    assert incluidas <= set(_ids(plan))
    assert plan.gravedad == gravedad


@pytest.mark.django_db
def test_con_una_app_instalada_cortar_el_acceso_va_antes_de_llamar_y_desde_otro_telefono(catalogo):
    plan = armar_plan(_contexto(catalogo), Respuestas(
        hechos=frozenset({"instalacion", "clave"}), equipo="android", puede_entrar="si",
    ))
    ahora = _ids(plan, "ahora")
    assert ahora.index("modo-avion") < ahora.index("llamar-al-banco")
    assert "desde otro teléfono" in _paso(plan, "llamar-al-banco").titulo
    assert "desde otro equipo" in _paso(plan, "cambiar-claves").nota


@pytest.mark.django_db
def test_el_codigo_de_whatsapp_pide_recuperar_la_cuenta(catalogo):
    plan = armar_plan(_contexto(catalogo, entidad=None), Respuestas(
        hechos=frozenset({"codigo"}), codigo_de="whatsapp", equipo="android", puede_entrar="no",
    ))
    assert {"recuperar-whatsapp", "revisar-dispositivos-whatsapp"} <= set(_ids(plan, "ahora"))
    assert "llamar-al-banco" not in _ids(plan)
    assert plan.gravedad == "compromiso"


@pytest.mark.django_db
def test_un_yapeo_de_hoy_va_a_yape_con_su_canal(catalogo):
    plan = armar_plan(_contexto(catalogo), Respuestas(
        hechos=frozenset({"pago"}), medio="yape", cuando="hoy", equipo="android",
    ))
    primero = plan.ahora[0]
    assert primero.accion.id == "reclamar-yape"
    assert [c.valor for c in primero.contacto.canales] == ["+51 900 000 001"]
    assert {"guardar-pruebas", "denunciar", "desconfiar-recuperadores"} <= set(_ids(plan))


@pytest.mark.django_db
def test_la_entidad_imitada_y_la_del_pago_se_distinguen(catalogo):
    contexto = _contexto(catalogo)
    plan = armar_plan(contexto, Respuestas(
        hechos=frozenset({"pago"}), medio="transferencia", cuando="hoy",
        afectada="otro-banco", entidad="banco-ficticio", equipo="windows",
    ))
    llamar = _paso(plan, "llamar-al-banco")
    assert llamar.titulo == "Llama a Otro Banco y reporta la transferencia como fraude"
    assert not llamar.contacto.canales
    assert "No tenemos un número confirmado y vigente de Otro Banco" in llamar.contacto.sin_canal
    distintas = "Imitaban a Banco Ficticio, pero lo tuyo es de Otro Banco"
    assert any(distintas in t for t in plan.incierto)
    pago = "Hice una transferencia desde Otro Banco hoy por indicación de esa persona."
    assert pago in plan.guion


@pytest.mark.django_db
def test_una_marca_posible_no_se_da_por_confirmada(catalogo):
    contexto = _contexto(catalogo, certeza=caso.POSIBLE)
    plan = armar_plan(contexto, Respuestas(hechos=frozenset({"clave"}), equipo="android",
                                           puede_entrar="si"))
    assert not any("Imitaba a" in linea for linea in plan.sabemos)
    assert any("No está confirmado que imitaran a Banco Ficticio" in t for t in plan.incierto)
    assert plan.guion[1] == "Abrí un enlace sospechoso."
    assert _paso(plan, "llamar-al-banco").titulo.startswith("Llama a tu banco o caja")


@pytest.mark.django_db
def test_si_la_persona_dice_que_era_otra_entidad_no_se_nombra_la_detectada(catalogo):
    plan = armar_plan(_contexto(catalogo), Respuestas(
        hechos=frozenset({"tarjeta"}), entidad=caso.OTRA, equipo="android",
    ))
    assert "Banco Ficticio" not in " ".join(plan.guion + plan.sabemos)
    assert any("No sabemos qué entidad imitaban." == t for t in plan.incierto)


@pytest.mark.django_db
def test_una_entidad_desconocida_lleva_al_numero_de_la_tarjeta(catalogo):
    plan = armar_plan(_contexto(catalogo, entidad=None), Respuestas(
        hechos=frozenset({"tarjeta"}), equipo="android",
    ))
    llamar = _paso(plan, "llamar-al-banco")
    assert llamar.contacto.sin_canal == caso.SIN_ENTIDAD
    assert "reverso de tu tarjeta" in llamar.contacto.sin_canal


@pytest.mark.django_db
def test_un_canal_vencido_no_se_muestra_y_se_dice_por_que(catalogo):
    plan = armar_plan(_contexto(catalogo, entidad="viejo"), Respuestas(
        hechos=frozenset({"tarjeta"}), equipo="android",
    ))
    llamar = _paso(plan, "llamar-al-banco")
    assert not llamar.contacto.canales
    assert "pasó su fecha de revisión" in llamar.contacto.sin_canal


@pytest.mark.django_db
def test_sin_canal_de_una_billetera_no_se_habla_de_la_tarjeta(catalogo):
    CanalOficial.objects.filter(marca=catalogo["yape"]).update(
        estado=CanalOficial.Estado.PENDIENTE, activo=False,
    )
    plan = armar_plan(_contexto(catalogo, entidad=None), Respuestas(
        hechos=frozenset({"pago"}), medio="yape", cuando="hoy", equipo="android",
    ))
    texto = plan.ahora[0].contacto.sin_canal
    assert "No tenemos un número confirmado y vigente de Yape" in texto
    assert "tarjeta" not in texto and "app oficial" in texto


@pytest.mark.django_db
def test_un_canal_pendiente_o_retirado_no_se_muestra(catalogo):
    CanalOficial.objects.filter(estado=CanalOficial.Estado.APROBADO,
                                marca=catalogo["ficticio"]).update(
        estado=CanalOficial.Estado.RETIRADO, activo=False,
    )
    plan = armar_plan(_contexto(catalogo), Respuestas(hechos=frozenset({"tarjeta"}),
                                                      equipo="android"))
    llamar = _paso(plan, "llamar-al-banco")
    assert not llamar.contacto.canales
    assert "No tenemos un número confirmado" in llamar.contacto.sin_canal


@pytest.mark.django_db
def test_el_equipo_afectado_decide_los_pasos_y_no_el_que_se_usa_para_leer(client, catalogo):
    token = caso.firmar(_contexto(catalogo))
    datos = {"contexto": token, "paso": "preguntas", "hechos": ["instalacion"],
             "entidad": "banco-ficticio"}
    android = client.post(reverse("guia_caso"), {**datos, "equipo": "android"},
                          HTTP_USER_AGENT="Mozilla/5.0 (Windows NT 10.0)").content.decode()
    windows = client.post(reverse("guia_caso"), {**datos, "equipo": "windows"},
                          HTTP_USER_AGENT="Mozilla/5.0 (Linux; Android 14)").content.decode()
    assert "Pon el celular en modo avión" in android
    assert "Desconecta la computadora de internet" not in android
    assert "Desconecta la computadora de internet" in windows
    assert "Pon el celular en modo avión" not in windows


# --- Texto para el soporte ------------------------------------------------------------------

PROHIBIDAS = re.compile(
    r"me bloquearon|est[aá] bloquead|me robaron|robo|hackearon|perd[ií] mi dinero|"
    r"me vaciaron|\d{3}|soles|monto|S/",
    re.IGNORECASE,
)


@pytest.mark.django_db
def test_el_texto_para_el_soporte_solo_dice_lo_confirmado(catalogo):
    contexto = _contexto(catalogo)
    hechos_posibles = ("abri", "clave", "tarjeta", "codigo", "pago", "descarga", "instalacion")
    for cantidad in (1, 2, 3):
        for hechos in itertools.combinations(hechos_posibles, cantidad):
            for medio in ("", "yape", "transferencia"):
                respuestas = Respuestas(hechos=frozenset(hechos), equipo="android",
                                        medio=medio if "pago" in hechos else "",
                                        codigo_de="banco" if "codigo" in hechos else "",
                                        cuando="hoy" if "pago" in hechos else "")
                guion = " ".join(armar_plan(contexto, respuestas).guion)
                assert not PROHIBIDAS.search(guion), (hechos, guion)
                assert ("clave" in hechos) == ("Escribí mi clave" in guion)
                assert ("tarjeta" in hechos) == ("Entregué los datos de mi tarjeta" in guion)
                assert ("pago" in hechos) == ("por indicación de esa persona" in guion)
                if "tarjeta" in hechos or "clave" in hechos:
                    assert "Quiero solicitar el bloqueo de mi" in guion


@pytest.mark.parametrize("tipo, inicio, clave", [
    (Analisis.Tipo.ENLACE, "Abrí un enlace", "Escribí mi clave en esa página."),
    (Analisis.Tipo.CAPTURA, "Recibí un mensaje", "Escribí mi clave donde me indicaron."),
    (Analisis.Tipo.TEXTO, "Recibí un mensaje", "Escribí mi clave donde me indicaron."),
    (Analisis.Tipo.QR, "Escaneé un código QR", "Escribí mi clave donde me indicaron."),
])
@pytest.mark.django_db
def test_el_texto_para_el_soporte_cuenta_lo_que_se_analizo(catalogo, tipo, inicio, clave):
    contexto = Contexto(tipo_entrada=tipo, nivel=int(Nivel.PELIGROSO), entidad=None,
                        certeza=caso.DESCONOCIDA)
    plan = armar_plan(contexto, Respuestas(hechos=frozenset({"clave"}), equipo="android"))
    assert plan.guion[1].startswith(inicio)
    assert clave in plan.guion


@pytest.mark.django_db
def test_no_poder_entrar_se_cuenta_sin_decir_que_bloquearon_la_cuenta(catalogo):
    plan = armar_plan(_contexto(catalogo), Respuestas(
        hechos=frozenset({"clave"}), equipo="android", puede_entrar="no",
    ))
    assert "Ahora no puedo entrar a mi cuenta." in plan.guion
    assert not PROHIBIDAS.search(" ".join(plan.guion))


# --- Página y accesibilidad --------------------------------------------------------------


@pytest.mark.django_db
def test_la_pagina_del_plan_es_accesible_y_sin_scripts_en_linea(client, catalogo):
    token = caso.firmar(_contexto(catalogo))
    html = client.post(reverse("guia_caso"), {
        "contexto": token, "paso": "preguntas", "hechos": ["abri"], "equipo": "android",
    }).content.decode()
    assert re.findall(r"<script[^>]*>", html, flags=re.IGNORECASE) == [
        '<script src="/static/js/accesibilidad.js">',
        '<script src="/static/js/pwa.js" defer>',
        '<script src="/static/js/caso.js" defer>',
    ]
    assert not re.search(r"<style|\sstyle=|\son[a-z]+=", html, flags=re.IGNORECASE)
    assert len(re.findall(r"<h1>", html)) == 1
    assert 'role="status" aria-live="polite"' in html
    assert "{%" not in html and "{#" not in html


def test_caso_js_no_guarda_nada_ni_arma_html():
    from pathlib import Path

    codigo = (Path(__file__).resolve().parent.parent / "static/js/caso.js").read_text("utf-8")
    for prohibido in ("localStorage", "sessionStorage", "document.cookie", "innerHTML",
                      "outerHTML", "insertAdjacentHTML", "eval(", "new Function", "indexedDB"):
        assert prohibido not in codigo, prohibido
    assert "textContent" in codigo and "FormData" in codigo


@pytest.mark.django_db
def test_los_textos_de_la_guia_del_caso_siguen_las_reglas_de_redaccion(catalogo):
    from analisis import redaccion, vistas_caso
    from motor.explicacion import terminos_prohibidos

    textos = [*caso.HECHOS.values(), *caso.EQUIPOS.values(), *caso.CODIGOS_DE.values(),
              *caso.MEDIOS.values(), *caso.SENALES.values(), *caso.TITULO_GRAVEDAD.values(),
              caso.SIN_CANAL, caso.SIN_CANAL_VENCIDO, caso.SIN_CANAL_APP,
              caso.SIN_CANAL_APP_VENCIDO, caso.SIN_ENTIDAD,
              *vistas_caso.TEXTOS.values()]
    textos += [t.texto for t in (*redaccion.EXPLICACIONES, *redaccion.VIGILAR)]
    for texto in textos:
        assert not re.search("[—–·•]", texto), texto
        assert not terminos_prohibidos(texto), texto
        assert not re.search(r"\d{3}", texto), texto


@pytest.mark.django_db
def test_el_resultado_seguro_no_ofrece_la_guia_del_caso(client, monkeypatch, catalogo):
    from analisis import views

    analisis = Analisis.objects.create(
        tipo_entrada=Analisis.Tipo.ENLACE, dominio="ejemplo.example", nivel=int(Nivel.SEGURO),
        puntaje=0, cobertura=1, version_reglas="3", senales={},
    )
    assert views._contexto_caso(analisis, Nivel.SEGURO) == ""
    assert views._contexto_caso(analisis, None) == ""
