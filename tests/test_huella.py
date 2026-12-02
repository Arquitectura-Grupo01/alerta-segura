"""Huellas para agrupar campañas sin guardar el texto (tarea 47)."""

from analisis.huella import distancia, parecidos, patron_de_ruta, simhash
from motor.riesgo import Nivel, Senales, calcular, nivel_de_contenido

MENSAJE = (
    "Estimado cliente, su cuenta fue bloqueada por seguridad. Ingrese hoy a la web para "
    "validar sus datos y evitar la suspensión definitiva de su tarjeta."
)


def test_dos_mensajes_casi_iguales_dan_huellas_cercanas():
    otro = MENSAJE.replace("Estimado cliente", "Estimada clienta").replace("hoy", "ahora")
    assert parecidos(simhash(MENSAJE), simhash(otro))


def test_mensajes_distintos_dan_huellas_lejanas():
    distinto = "Hola, te escribo para confirmar la reunión del jueves en la oficina de Miraflores."
    assert not parecidos(simhash(MENSAJE), simhash(distinto))


def test_un_dni_o_un_monto_distinto_no_cambia_la_huella():
    uno = "Su DNI 45678912 tiene una deuda de S/ 350.00 con la SUNAT. Pague hoy."
    otro = "Su DNI 12345678 tiene una deuda de S/ 1,200.00 con la SUNAT. Pague hoy."
    assert simhash(uno) == simhash(otro)


def test_la_huella_cabe_en_un_entero_con_signo_de_64_bits():
    for texto in (MENSAJE, "a", "hola mundo", "Yape " * 50):
        huella = simhash(texto)
        assert -(2**63) <= huella < 2**63


def test_un_texto_sin_palabras_no_tiene_huella():
    assert simhash("") is None
    assert simhash("¡¡¡ ... !!!") is None


def test_la_distancia_cuenta_los_bits_distintos():
    assert distancia(0, 0) == 0
    assert distancia(0b1011, 0b0001) == 2
    assert distancia(-1, 0) == 64


def test_el_patron_quita_tokens_y_numeros_de_la_ruta():
    assert patron_de_ruta("/pe/login/8f3a9c2e1b") == "/pe/login/{x}"
    assert patron_de_ruta("/pedido/123456/confirmar") == "/pedido/{n}/confirmar"
    assert patron_de_ruta("/") == ""
    assert patron_de_ruta("/a/b/c/d/e/f") == "/a/b/c/d"
    assert patron_de_ruta("/una-palabra-larguisima-que-puede-ser-un-nombre") == "/{x}"


def test_un_contenido_vale_lo_que_su_enlace_mas_riesgoso():
    propio = calcular(Senales(tipo_entrada="captura", ingenieria_social=0, marca=0))
    assert propio.nivel == Nivel.SEGURO
    nivel, puntaje = nivel_de_contenido(
        propio, ((Nivel.TEN_CUIDADO, 30), (Nivel.PELIGROSO, 70))
    )
    assert (nivel, puntaje) == (Nivel.PELIGROSO, 70)


def test_un_enlace_limpio_no_baja_un_mensaje_que_pide_claves_con_urgencia():
    propio = calcular(Senales(
        tipo_entrada="texto", ingenieria_social=50, marca=0, credenciales_con_urgencia=True,
    ))
    assert nivel_de_contenido(propio, ((Nivel.SEGURO, 0),))[0] == Nivel.PELIGROSO


def test_un_texto_sin_marca_mencionada_no_llega_a_seguro():
    """Sin marca no hay evidencia de suplantación: la cobertura queda en 50 %."""
    veredicto = calcular(Senales(tipo_entrada="texto", ingenieria_social=0))
    assert veredicto.cobertura == 50
    assert veredicto.nivel == Nivel.TEN_CUIDADO
    assert "cobertura_baja" in veredicto.reglas


def test_ordenes_para_un_programa_dan_ten_cuidado_como_minimo():
    veredicto = calcular(Senales(
        tipo_entrada="captura", ingenieria_social=0, marca=0, instrucciones_ocultas=True,
    ))
    assert veredicto.nivel == Nivel.TEN_CUIDADO
    assert veredicto.reglas == ("instrucciones_ocultas",)


def test_el_modelo_suma_como_maximo_diez_y_no_cuenta_para_la_cobertura():
    senales = Senales(tipo_entrada="captura", ingenieria_social=0)
    sin_modelo = calcular(senales)
    con_modelo = calcular(senales, aporte_modelo=50)
    assert con_modelo.puntaje == sin_modelo.puntaje + 10
    assert con_modelo.cobertura == sin_modelo.cobertura
    assert calcular(senales, aporte_modelo=-10).puntaje == sin_modelo.puntaje
