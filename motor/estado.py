"""Estado del análisis, independiente del nivel de riesgo.

El nivel dice cuánto riesgo muestra la evidencia. El estado dice qué se pudo analizar.
Que algo no se pueda analizar no es evidencia de riesgo: un dominio que no existe, una
página que no responde o una foto sin relación con estafas no reciben nivel, salvo que
haya evidencia concreta de riesgo, como una marca imitada o el reporte de una fuente.
Esa evidencia se conserva y se muestra aunque la página ya no exista.

Como `motor.riesgo`, este módulo es puro: no lee la red, la hora ni la base.
"""

from enum import StrEnum

from motor.riesgo import NIVEL_DE_REGLA, Nivel, Veredicto


class Estado(StrEnum):
    """Qué se pudo analizar. Una entrada inválida no llega aquí: la rechaza el formulario."""

    # Respondió todo lo previsto. Una fuente que no conoce la web también respondió.
    COMPLETO = "completo"
    # Hay nivel, pero algo no respondió: una fuente sin cupo, un enlace sin revisar o el
    # modelo local apagado cuando la imagen tenía otra cosa que revisar.
    PARCIAL = "parcial"
    # Se revisó, pero no alcanza para juzgar el recurso: el contenido de un grupo o un
    # archivo de terceros, o una imagen que no se pudo leer.
    INSUFICIENTE = "insuficiente"
    # No trae nada relacionado con estafas: una foto de un paisaje o un saludo.
    IRRELEVANTE = "irrelevante"
    # El nombre de la web no existe en el DNS (NXDOMAIN).
    NO_ENCONTRADO = "no_encontrado"
    # La web existe, pero la página no: 404, 410 o un nombre sin dirección.
    NO_DISPONIBLE = "no_disponible"
    # No se pudo llegar: tiempo agotado, certificado inválido, conexión rechazada, acceso
    # restringido, error del servidor o una falla pasajera del DNS.
    INACCESIBLE = "inaccesible"


# Nombre de cada estado en la consola interna y en sus estadísticas.
NOMBRE_ESTADO = {
    Estado.COMPLETO: "Completo",
    Estado.PARCIAL: "Parcial",
    Estado.INSUFICIENTE: "Información insuficiente",
    Estado.IRRELEVANTE: "Sin relación con estafas",
    Estado.NO_ENCONTRADO: "Dominio inexistente",
    Estado.NO_DISPONIBLE: "Página no disponible",
    Estado.INACCESIBLE: "Sin acceso",
}

# Lo que dice la cabecera del resultado cuando no hay nivel. La explicación puede dar una
# más precisa, como «Contenido no verificado» para un grupo de Telegram.
ETIQUETA = {
    Estado.COMPLETO: "Resultado del análisis",
    Estado.PARCIAL: "Resultado del análisis",
    Estado.INSUFICIENTE: "Sin datos suficientes",
    Estado.IRRELEVANTE: "Nada que analizar",
    Estado.NO_ENCONTRADO: "Dominio no encontrado",
    Estado.NO_DISPONIBLE: "Página no disponible",
    Estado.INACCESIBLE: "Sin acceso a la página",
}

# Con estos estados el nivel siempre se muestra. Con los demás, solo si hay evidencia.
ESTADOS_CON_NIVEL = frozenset({Estado.COMPLETO, Estado.PARCIAL})

# Cómo terminó el intento de abrir un enlace. Los códigos los produce `analisis.destino`.
ACCESIBLE = "accesible"
DOMINIO_INEXISTENTE = "dominio_inexistente"
DNS_TEMPORAL = "dns_temporal"
SIN_DIRECCION = "sin_direccion"
PAGINA_NO_ENCONTRADA = "pagina_no_encontrada"
PAGINA_ELIMINADA = "pagina_eliminada"
ACCESO_RESTRINGIDO = "acceso_restringido"
ERROR_DEL_SERVIDOR = "error_del_servidor"
ERROR_TLS = "error_tls"
TIEMPO_AGOTADO = "tiempo_agotado"
SIN_CONEXION = "sin_conexion"
DESTINO_BLOQUEADO = "destino_bloqueado"
DEMASIADAS_REDIRECCIONES = "demasiadas_redirecciones"
# El acortador respondió con una página propia, como un aviso o una vista previa, en lugar
# de mandar al destino. Esa página no es la web que abre el enlace.
ACORTADOR_SIN_DESTINO = "acortador_sin_destino"

ESTADO_DE_ACCESO = {
    ACCESIBLE: Estado.COMPLETO,
    DOMINIO_INEXISTENTE: Estado.NO_ENCONTRADO,
    SIN_DIRECCION: Estado.NO_DISPONIBLE,
    PAGINA_NO_ENCONTRADA: Estado.NO_DISPONIBLE,
    PAGINA_ELIMINADA: Estado.NO_DISPONIBLE,
    DNS_TEMPORAL: Estado.INACCESIBLE,
    ACCESO_RESTRINGIDO: Estado.INACCESIBLE,
    ERROR_DEL_SERVIDOR: Estado.INACCESIBLE,
    ERROR_TLS: Estado.INACCESIBLE,
    TIEMPO_AGOTADO: Estado.INACCESIBLE,
    SIN_CONEXION: Estado.INACCESIBLE,
    DESTINO_BLOQUEADO: Estado.INACCESIBLE,
    DEMASIADAS_REDIRECCIONES: Estado.INACCESIBLE,
    ACORTADOR_SIN_DESTINO: Estado.INACCESIBLE,
}

# Accesos que pueden cambiar en minutos. Su resultado no se guarda en la caché más que
# unos minutos y el nombre no pasa a la reputación propia.
ACCESOS_PASAJEROS = frozenset({
    DNS_TEMPORAL, TIEMPO_AGOTADO, SIN_CONEXION, ERROR_DEL_SERVIDOR, ACORTADOR_SIN_DESTINO,
})


def estado_de_enlace(acceso: str, *, contenido_de_terceros: bool, incompleto: bool) -> Estado:
    """El estado de un enlace según cómo terminó el intento de abrirlo.

    `contenido_de_terceros`: el enlace lleva a un grupo, un archivo o una página que publicó
    alguien en una plataforma ajena, como Telegram o Google Drive. La reputación de la
    plataforma no dice nada de ese recurso. `incompleto`: alguna fuente no respondió.
    Un acceso desconocido cuenta como inaccesible: nunca como completo.
    """
    estado = ESTADO_DE_ACCESO.get(acceso, Estado.INACCESIBLE)
    if estado is not Estado.COMPLETO:
        return estado
    if contenido_de_terceros:
        return Estado.INSUFICIENTE
    return Estado.PARCIAL if incompleto else Estado.COMPLETO


def nivel_por_evidencia(veredicto: Veredicto) -> Nivel:
    """El nivel que sostiene la evidencia, sin el piso por poca información.

    `cobertura_baja` existe para no decir Seguro sin datos. No es evidencia de riesgo, así
    que no cuenta aquí.
    """
    pisos = [NIVEL_DE_REGLA[regla] for regla in veredicto.reglas if regla != "cobertura_baja"]
    return max([veredicto.nivel_puntaje, *pisos])


def hay_evidencia_de_riesgo(veredicto: Veredicto) -> bool:
    return nivel_por_evidencia(veredicto) >= Nivel.TEN_CUIDADO


def nivel_visible(estado: Estado | str, veredicto: Veredicto | None) -> Nivel | None:
    """El nivel que se muestra y se guarda. None: el análisis no permite dar uno.

    Con un estado completo o parcial vale el nivel del motor, con todos sus pisos. Con los
    demás, el nivel aparece solo si la evidencia lo sostiene sin contar la poca
    información: un dominio inexistente que imitaba a un banco sigue siendo Peligroso.
    """
    if veredicto is None:
        return None
    if Estado(estado) in ESTADOS_CON_NIVEL or hay_evidencia_de_riesgo(veredicto):
        return veredicto.nivel
    return None
