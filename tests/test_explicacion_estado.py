"""La explicación según el estado del análisis (motor.estado): sin nivel y con nivel parcial."""

import itertools

import pytest

from motor import estado as e
from motor import explicacion as ex
from motor.estado import Estado, nivel_visible
from motor.explicacion import (
    MAXIMO_MOTIVOS,
    MINIMO_MOTIVOS,
    Marca,
    Recorrido,
    RecursoAjeno,
    explicar,
    terminos_prohibidos,
)
from motor.legibilidad import INDICE_MINIMO, indice
from motor.riesgo import Nivel, Senales, calcular

SIN_EVIDENCIA = calcular(Senales(heuristicas=(), marca=0))
LIMPIA = calcular(Senales(heuristicas=(), marca=0, fuentes=0, edad_dias=4000))
IMITA_EN_WEB_NUEVA = calcular(
    Senales(heuristicas=("marca_en_subdominio",), marca=100, edad_dias=4)
)
TELEGRAM = RecursoAjeno("Telegram", "grupo_o_canal")
MARCA = Marca("Banco de Prueba")
TIPOS = tuple(ex.NOMBRE_RECURSO)


def _textos_nuevos():
    yield from ex.TITULAR_SIN_NIVEL.values()
    yield from ex.MOTIVO_DE_ACCESO.values()
    yield from ex.MOTIVO_DE_ESTADO.values()
    yield from ex.QUIEN_PUBLICA.values()
    yield from ex.AVISO_DE_ESTADO.values()
    yield from ex.DETALLE_ACCESO.values()
    yield from ex.ETIQUETA_POR_ACCESO.values()
    yield from ex.ACCION_POR_ACCESO.values()
    yield from ex.ACCION_POR_RECURSO.values()
    for acciones in ex.ACCIONES_SIN_NIVEL.values():
        yield from acciones
    for nombres in ex.NOMBRE_RECURSO.values():
        yield from nombres
    yield from (
        ex.TITULAR_SUPLANTA, ex.TITULAR_MARCA_EN_RECURSO, ex.TITULAR_FORMULARIO_CLAVE,
        ex.TITULAR_FORMULARIO_TARJETA, ex.TITULAR_YA_NO_EXISTE, ex.TITULAR_YA_NO_ESTA,
        ex.TITULAR_YA_NO_EXISTE_REPORTADA, ex.TITULAR_YA_NO_ESTA_REPORTADA, ex.ETIQUETA_TERCEROS,
        ex.TITULAR_TERCEROS, ex.TITULAR_ALOJADA, ex.TITULAR_TERCEROS_RETIRADO,
        ex.PUEDE_ESTAR_MAL_ESCRITA, ex.REPUTACION_NO_GARANTIZA, ex.NOTA_ACCESO,
        ex.NOTA_PLATAFORMA, ex.NOTA_PIDE, ex.EDAD_NO_APLICA, ex.ENVIA_A_OTRA_WEB,
        ex.MOTIVOS_SENAL["marca_en_ruta"], ex.MOTIVOS_SENAL["formulario_imita_marca"],
        ex.MOTIVOS_REGLA["marca_en_recurso"], ex.MOTIVOS_REGLA["formulario_imita_marca"],
    )


def test_ningun_texto_nuevo_usa_jerga_ni_rayas():
    for texto in _textos_nuevos():
        assert terminos_prohibidos(texto) == [], texto
        assert "—" not in texto and "–" not in texto, texto
        assert "·" not in texto and "•" not in texto, texto


def test_cada_acceso_tiene_su_motivo_y_su_detalle():
    assert set(e.ESTADO_DE_ACCESO) - {e.ACCESIBLE} <= set(ex.MOTIVO_DE_ACCESO)
    assert set(e.ESTADO_DE_ACCESO) <= set(ex.DETALLE_ACCESO)


def test_cada_tipo_de_recurso_tiene_sus_textos():
    from analisis.plataformas import TIPOS_DE_TERCEROS

    assert set(TIPOS_DE_TERCEROS) == set(ex.NOMBRE_RECURSO) == set(ex.QUIEN_PUBLICA)
    assert set(TIPOS_DE_TERCEROS) == set(ex.ACCIONES_DE_TERCEROS)


def _casos_sin_nivel():
    accesos = [(Estado.NO_ENCONTRADO, e.DOMINIO_INEXISTENTE), (Estado.NO_DISPONIBLE, "")]
    accesos += [
        (e.ESTADO_DE_ACCESO[acceso], acceso)
        for acceso in e.ESTADO_DE_ACCESO
        if acceso != e.ACCESIBLE
    ]
    accesos += [(Estado.INACCESIBLE, ""), (Estado.INSUFICIENTE, e.ACCESIBLE)]
    veredictos = [
        SIN_EVIDENCIA,
        calcular(Senales(heuristicas=("acortador",))),
        calcular(Senales(heuristicas=(), marca=0, fuentes=0)),
    ]
    recursos = [None, *(RecursoAjeno("Google Drive", tipo) for tipo in TIPOS)]
    for (estado, acceso), veredicto, recurso in itertools.product(accesos, veredictos, recursos):
        yield estado, acceso, veredicto, recurso


@pytest.mark.parametrize(("estado", "acceso", "veredicto", "recurso"), list(_casos_sin_nivel()))
def test_sin_nivel_de_1_a_3_motivos_sin_aclaracion_y_faciles_de_leer(
    estado, acceso, veredicto, recurso
):
    assert nivel_visible(estado, veredicto) is None
    fuentes = (("Lista A", "desconocido"),) if veredicto.valores.get("fuentes") == 0 else ()
    explicacion = explicar(
        veredicto, "web.example", fuentes=fuentes, estado=estado, acceso=acceso, recurso=recurso
    )
    assert 1 <= len(explicacion.motivos) <= 3
    assert len(set(explicacion.motivos)) == len(explicacion.motivos)
    assert 1 <= len(explicacion.acciones) <= 3
    assert explicacion.aclaracion is None
    assert explicacion.etiqueta
    assert explicacion.marca is None and explicacion.modalidad is None
    texto = " ".join([explicacion.titular, *explicacion.motivos, *explicacion.acciones])
    assert terminos_prohibidos(texto) == [], texto
    assert indice(texto) >= INDICE_MINIMO, texto
    # Sin nivel no se habla de seguridad ni se rellena con consejos genéricos.
    assert "segura" not in explicacion.titular
    for relleno in ex.RESPALDO.values():
        assert not set(relleno) & set(explicacion.motivos)


def test_un_dominio_inexistente():
    explicacion = explicar(
        SIN_EVIDENCIA, "no-existe.example", estado=Estado.NO_ENCONTRADO,
        acceso=e.DOMINIO_INEXISTENTE,
    )
    assert explicacion.etiqueta == "Dominio no encontrado"
    assert explicacion.titular == (
        "No encontramos el dominio ingresado. Comprueba que la dirección esté escrita "
        "correctamente."
    )
    assert explicacion.motivos[0] == "No existe ninguna web con el nombre no-existe.example."


def test_una_falla_pasajera_del_dns_nunca_dice_que_el_dominio_no_existe():
    explicacion = explicar(
        SIN_EVIDENCIA, "web.example", estado=Estado.INACCESIBLE, acceso=e.DNS_TEMPORAL
    )
    texto = " ".join([explicacion.etiqueta, explicacion.titular, *explicacion.motivos])
    assert "Vuelve a analizarlo en unos minutos." in explicacion.acciones
    assert "No existe" not in texto and "no encontrado" not in texto.lower()
    assert explicacion.titular == "No pudimos acceder a la página para verificar su contenido."


@pytest.mark.parametrize(
    ("acceso", "texto"),
    [
        (e.PAGINA_NO_ENCONTRADA, "Es el error 404."),
        (e.PAGINA_ELIMINADA, "fue retirada"),
    ],
)
def test_una_pagina_que_no_esta(acceso, texto):
    explicacion = explicar(
        SIN_EVIDENCIA, "web.example", estado=Estado.NO_DISPONIBLE, acceso=acceso
    )
    assert explicacion.titular == (
        "El dominio existe, pero la página solicitada no está disponible."
    )
    assert texto in explicacion.motivos[0]


@pytest.mark.parametrize(
    ("acceso", "texto", "etiqueta"),
    [
        (e.ERROR_TLS, "certificado de seguridad", "Certificado no válido"),
        (e.TIEMPO_AGOTADO, "tardó demasiado", "Sin acceso a la página"),
        (e.SIN_CONEXION, "rechazó la conexión", "Sin acceso a la página"),
        (e.ACCESO_RESTRINGIDO, "no dejó entrar a nuestro servidor", "Acceso restringido"),
        (e.ERROR_DEL_SERVIDOR, "error de su servidor", "Sin acceso a la página"),
    ],
)
def test_una_pagina_inaccesible_dice_la_causa(acceso, texto, etiqueta):
    explicacion = explicar(SIN_EVIDENCIA, "web.example", estado=Estado.INACCESIBLE, acceso=acceso)
    assert texto in explicacion.motivos[0]
    assert explicacion.etiqueta == etiqueta


def test_el_contenido_de_terceros_sin_evidencia():
    explicacion = explicar(
        LIMPIA, "t.me", estado=Estado.INSUFICIENTE, acceso=e.ACCESIBLE, recurso=TELEGRAM
    )
    assert explicacion.etiqueta == "Contenido no verificado"
    assert explicacion.titular == (
        "El enlace pertenece a Telegram, pero no hemos podido verificar el contenido del "
        "grupo o canal."
    )
    assert "Que Telegram sea conocida no dice nada de lo que publica cada persona." in (
        explicacion.motivos
    )
    acciones = " ".join(explicacion.acciones)
    assert "No descargues archivos" in acciones
    assert "No entregues códigos" in acciones
    assert ("Plataforma", "Telegram, un grupo o canal", ex.NOTA_PLATAFORMA) in explicacion.detalle


def test_una_pagina_en_un_alojamiento_gratuito():
    explicacion = explicar(
        SIN_EVIDENCIA, "estafa.netlify.app", estado=Estado.INSUFICIENTE,
        recurso=RecursoAjeno("Netlify", "pagina_alojada"),
    )
    assert explicacion.titular == (
        "La página está publicada en Netlify, pero no hemos podido verificar su contenido."
    )


def test_un_archivo_retirado_de_una_plataforma():
    explicacion = explicar(
        SIN_EVIDENCIA, "drive.google.com", estado=Estado.NO_DISPONIBLE,
        acceso=e.PAGINA_NO_ENCONTRADA, recurso=RecursoAjeno("Google Drive", "archivo"),
    )
    assert explicacion.titular == (
        "El enlace pertenece a Google Drive, pero el archivo ya no está disponible."
    )


# --- Con nivel y algo que no se pudo revisar ---------------------------------------------


def test_sin_estado_la_explicacion_es_la_de_siempre():
    assert explicar(SIN_EVIDENCIA, "web.example") == explicar(
        SIN_EVIDENCIA, "web.example", estado=Estado.COMPLETO
    )


def test_la_web_que_ya_no_existe_conserva_la_evidencia():
    explicacion = explicar(
        IMITA_EN_WEB_NUEVA, "banco-de-prueba.pe.falso.example", marca=MARCA,
        estado=Estado.NO_ENCONTRADO, acceso=e.DOMINIO_INEXISTENTE,
    )
    assert explicacion.etiqueta is None
    assert explicacion.titular == (
        "No encontramos esa web, pero su dirección imita a Banco de Prueba."
    )
    assert "No encontramos esa web, así que no pudimos revisar su contenido." in explicacion.motivos
    assert "Imita a Banco de Prueba en una web creada hace 4 días." in explicacion.motivos
    assert MINIMO_MOTIVOS <= len(explicacion.motivos) <= MAXIMO_MOTIVOS


def test_una_web_reportada_que_ya_no_esta_lo_dice():
    reportada = calcular(Senales(fuentes=100, fuentes_con_deteccion=1))
    explicacion = explicar(
        reportada, "web.example", Recorrido(None), (("Lista A", "deteccion"),),
        estado=Estado.NO_DISPONIBLE, acceso=e.PAGINA_NO_ENCONTRADA,
    )
    assert explicacion.titular == (
        "La página ya no está disponible, pero estaba reportada como peligrosa."
    )


def test_una_web_inaccesible_con_evidencia_dice_que_no_se_pudo_abrir_y_por_que():
    explicacion = explicar(
        IMITA_EN_WEB_NUEVA, "x.example", marca=MARCA, estado=Estado.INACCESIBLE,
        acceso=e.TIEMPO_AGOTADO,
    )
    assert (
        "No pudimos abrir la página para revisar su contenido. La web tardó demasiado en "
        "responder."
    ) in explicacion.motivos
    assert len(explicacion.motivos) <= MAXIMO_MOTIVOS


def test_un_servicio_que_no_respondio_en_un_resultado_peligroso_se_dice():
    explicacion = explicar(
        IMITA_EN_WEB_NUEVA, "x.example", fuentes=(("Lista A", "fallo"),), marca=MARCA,
        estado=Estado.PARCIAL,
    )
    assert ex.AVISO_DE_ESTADO[Estado.PARCIAL] in explicacion.motivos


def test_un_servicio_sin_cupo_no_se_repite_en_el_aviso():
    explicacion = explicar(
        SIN_EVIDENCIA, "x.example", fuentes=(("Lista A", "sin_cupo"),), estado=Estado.PARCIAL
    )
    assert ex.AVISO_DE_ESTADO[Estado.PARCIAL] not in explicacion.motivos


def test_la_suplantacion_se_dice_con_el_nombre_de_la_marca():
    veredicto = calcular(Senales(heuristicas=("dominio_parecido",), marca=100, edad_dias=900))
    explicacion = explicar(veredicto, "bancodeprueva.example", marca=MARCA)
    assert explicacion.titular == (
        "La dirección intenta parecerse al sitio de Banco de Prueba, pero no coincide con sus "
        "canales oficiales."
    )


def test_el_formulario_que_imita_a_una_marca_se_dice_en_el_titular():
    veredicto = calcular(Senales(heuristicas=("formulario_imita_marca",), marca=100))
    clave = explicar(veredicto, "x.example", marca=MARCA, pagina=("pide_contrasena",))
    tarjeta = explicar(veredicto, "x.example", marca=MARCA, pagina=("pide_tarjeta",))
    assert clave.titular == (
        "La página pide tu contraseña y usa el nombre de Banco de Prueba, pero no está en su "
        "web oficial."
    )
    assert tarjeta.titular.startswith("La página pide los datos de tu tarjeta")
    # El motivo de la regla ya cuenta la señal: no se repite.
    assert not any(motivo.startswith("La página pide claves") for motivo in clave.motivos)


def test_la_marca_en_un_grupo_de_terceros():
    veredicto = calcular(
        Senales(heuristicas=("marca_en_ruta",), marca=100, contenido_de_terceros=True)
    )
    assert "marca_en_recurso" in veredicto.reglas
    explicacion = explicar(
        veredicto, "t.me", marca=MARCA, estado=Estado.INSUFICIENTE, acceso=e.ACCESIBLE,
        recurso=TELEGRAM,
    )
    assert explicacion.titular == (
        "Usa el nombre de Banco de Prueba en Telegram, pero no coincide con sus canales "
        "oficiales."
    )
    assert any("un grupo o canal de Telegram" in motivo for motivo in explicacion.motivos)
    assert any(motivo.startswith("No podemos ver el contenido") for motivo in explicacion.motivos)
    texto = " ".join([explicacion.titular, *explicacion.motivos, *explicacion.acciones])
    assert indice(texto) >= INDICE_MINIMO, texto
    assert terminos_prohibidos(texto) == []


def test_la_marca_en_una_ruta_cualquiera_no_tiene_piso():
    veredicto = calcular(Senales(heuristicas=("palabras_sospechosas", "marca_en_ruta"), marca=100))
    assert "marca_en_recurso" not in veredicto.reglas


@pytest.mark.parametrize(
    "senales",
    [
        Senales(heuristicas=("marca_en_ruta",), marca=100, contenido_de_terceros=True),
        Senales(heuristicas=("formulario_imita_marca",), marca=100, edad_dias=5),
        Senales(heuristicas=("palabras_sospechosas", "marca_en_ruta"), marca=100, edad_dias=3),
    ],
)
@pytest.mark.parametrize(
    "estado", [Estado.COMPLETO, Estado.PARCIAL, Estado.INSUFICIENTE, Estado.NO_ENCONTRADO]
)
def test_con_nivel_siguen_de_3_a_5_motivos(senales, estado):
    veredicto = calcular(senales)
    explicacion = explicar(
        veredicto, "x.example", marca=MARCA, estado=estado, recurso=TELEGRAM,
        pagina=("pide_contrasena", "envia_a_otra_web"),
    )
    assert nivel_visible(estado, veredicto) is not None
    assert MINIMO_MOTIVOS <= len(explicacion.motivos) <= MAXIMO_MOTIVOS
    assert len(set(explicacion.motivos)) == len(explicacion.motivos)
    texto = " ".join([explicacion.titular, *explicacion.motivos, *explicacion.acciones])
    assert indice(texto) >= INDICE_MINIMO, texto
    assert terminos_prohibidos(texto) == []
    assert veredicto.nivel >= Nivel.TEN_CUIDADO
