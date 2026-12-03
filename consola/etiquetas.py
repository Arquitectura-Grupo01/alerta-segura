"""Nombres legibles de los códigos que guarda cada análisis.

La consola los muestra a personas que no conocen los nombres del código. Un código que no
está aquí se muestra con sus guiones bajos cambiados por espacios, nunca se oculta.
"""

from analisis.models import Analisis
from motor.contenido import ESTADO_DEL_MODELO, INDICADOR, NOMBRE_TIPO
from motor.estado import NOMBRE_ESTADO
from motor.modalidades import MODALIDADES
from motor.riesgo import Nivel

TIPOS = {
    Analisis.Tipo.ENLACE: "Enlace",
    Analisis.Tipo.CAPTURA: "Captura",
    Analisis.Tipo.QR: "Código QR",
    Analisis.Tipo.TEXTO: "Texto",
}
TIPOS_LARGOS = {Analisis.Tipo.ENLACE: "Enlace pegado", **NOMBRE_TIPO}
NIVELES = {nivel.value: nivel.texto for nivel in Nivel}
CLAVES_NIVEL = {nivel.value: nivel.clave for nivel in Nivel}
ESTADOS = {estado.value: nombre for estado, nombre in NOMBRE_ESTADO.items()}
MODALIDAD = {modalidad.clave: modalidad.titulo for modalidad in MODALIDADES}

HEURISTICAS = {
    "ip_como_dominio": "Usa una IP en lugar de un nombre",
    "ip_alternativa": "IP escrita de forma disfrazada",
    "acortador": "Enlace acortado sin destino a la vista",
    "punycode": "Nombre con caracteres especiales (punycode)",
    "alfabetos_mezclados": "Mezcla letras de otros alfabetos",
    "usuario_en_url": "Lleva un usuario antes de una @",
    "barra_invertida": "Usa barras invertidas",
    "caracteres_de_control": "Trae caracteres invisibles",
    "punto_final": "Termina el nombre en punto",
    "muchos_subdominios": "Más de 3 subdominios",
    "palabras_sospechosas": "Palabras como «verifica» o «login» en la ruta",
    "marca_en_subdominio": "Marca en un subdominio ajeno",
    "marca_en_dominio": "Marca junto a otra palabra en el nombre",
    "homografo_de_marca": "Imita una marca con letras parecidas",
    "dominio_parecido": "A una o dos letras de una web oficial",
    "marca_en_usuario": "Marca antes de una @",
    "marca_en_ruta": "Marca en la ruta de un recurso ajeno",
    "formulario_imita_marca": "Formulario que pide la clave con el nombre de una marca",
}

REGLAS = {
    "dos_fuentes_confirman": "Dos fuentes confirman",
    "fuente_y_suplantacion": "Una fuente confirma y además imita una marca",
    "analista_confirma": "Un administrador confirmó el fraude",
    "una_fuente_confirma": "Una fuente confirma",
    "suplantacion_en_web_nueva": "Imita una marca en una web nueva",
    "credenciales_con_urgencia": "Pide claves con urgencia",
    "suplantacion_con_pedido": "Usa una marca, pide claves o un pago y lleva a otra web",
    "formulario_imita_marca": "Página pide la clave con el nombre de una marca",
    "fuente_no_concluyente": "Fuente marca sin decir el tipo de amenaza",
    "instrucciones_ocultas": "Trae órdenes para programas automáticos",
    "marca_disfrazada": "Marca junto a un truco que esconde el destino",
    "premio_con_pedido": "Ofrece un premio y pide datos o un pago",
    "imita_una_marca": "La dirección imita una marca",
    "truco_para_disfrazar": "Truco que esconde a qué web lleva",
    "senales_de_engano": "Mensaje con señales de engaño",
    "marca_en_recurso": "Recurso de terceros con el nombre de una marca",
    "web_nueva": "Web creada hace menos de 30 días",
    "cobertura_baja": "Faltó información para decir que es segura",
}

CATEGORIAS = {
    "urgencia": "Urgencia",
    "amenaza": "Amenaza",
    "premio": "Premio o dinero fácil",
    "suplantacion": "Se hace pasar por una entidad",
    "credenciales": "Pide claves o códigos",
    "pago": "Pide un pago",
}

PATRONES = {
    "yapeo_por_error": "Yapeo por error",
    "codigo_whatsapp": "Pide el código de WhatsApp",
    "retiro_afp": "Retiro de AFP",
    "prestamo_sin_aval": "Préstamo sin aval",
    "trabajo_por_likes": "Trabajo por likes",
}

TIPOS_QR = {
    "enlace": "Enlace",
    "pago": "Pago (QR de cobro)",
    "texto": "Texto",
}

TIPOS_IMAGEN = {
    "mensaje_o_chat": "Chat, SMS o notificación",
    "pagina_o_app": "Página web o app",
    "correo": "Correo",
    "comprobante": "Comprobante de pago",
    "codigo_qr": "Código QR",
    "anuncio": "Anuncio u oferta",
    "documento": "Documento en papel",
    "foto_sin_texto": "Foto sin mensaje",
    "meme_o_decorativa": "Meme o imagen decorativa",
    "ilegible": "Ilegible",
}

ESTADOS_MODELO = dict(ESTADO_DEL_MODELO)
INDICADORES = dict(INDICADOR)

ACCESOS = {
    "accesible": "Abrió",
    "dominio_inexistente": "El dominio no existe",
    "dns_temporal": "Falla pasajera del DNS",
    "sin_direccion": "El nombre no tiene dirección",
    "pagina_no_encontrada": "Página no encontrada (404)",
    "pagina_eliminada": "Página eliminada (410)",
    "acceso_restringido": "Acceso restringido (401, 403 o 429)",
    "error_del_servidor": "Error del servidor (5xx)",
    "error_tls": "Certificado inválido",
    "tiempo_agotado": "Tiempo agotado",
    "sin_conexion": "Conexión rechazada",
    "destino_bloqueado": "Destino bloqueado por la política de red",
    "demasiadas_redirecciones": "Demasiadas redirecciones",
    "acortador_sin_destino": "Acortador sin destino a la vista",
}

ESTADOS_FUENTE = {
    "deteccion": "Detección",
    "sospecha": "Sospecha",
    "no_concluyente": "No concluyente",
    "sin_detecciones": "Sin detecciones",
    "desconocido": "Sin información",
    "sin_cupo": "Sin cupo",
    "fallo": "No respondió",
}

GRAVEDADES = {
    "sospecha": "Solo abrió o descargó",
    "exposicion": "Entregó datos o pagó",
    "compromiso": "Compartió un código o instaló algo",
}

CANAL_EN_PLAN = {
    "con_canal": "Con un canal aprobado",
    "sin_canal": "Entidad sin canal aprobado vigente",
    "sin_contacto": "El plan no pide contactar a nadie",
}

APERTURAS = {
    "clic": "«Ya hice clic»",
    "datos": "«Entregué datos»",
    "pago": "«Pagué»",
}

REDACCION = {
    "modelo": "Elegida por el modelo",
    "modelo_cache": "Elección del modelo guardada",
    "reglas": "Reglas, sin el modelo",
}

MOTIVOS_REDACCION = {
    "apagado": "Modelo apagado para la guía",
    "en_curso": "Otra consulta igual en curso",
    "dormido": "Modelo dormido (no se despierta)",
    "ocupado": "Modelo ocupado con una imagen",
    "presupuesto": "Tope diario alcanzado",
    "tiempo_agotado": "El modelo tardó demasiado",
    "fallo": "El modelo no respondió",
    "respuesta_invalida": "Respuesta fuera de formato",
}

POLITICAS = {
    "analisis": "Análisis (30 cada 10 min)",
    "reportes": "Reportes (10 por hora)",
    "ingreso": "Ingreso a la consola",
    "guia": "Guía del caso",
    "guia_ia": "Redacción de la guía",
}


def nombre(diccionario: dict, codigo) -> str:
    """El nombre del código, o el código legible si no está en el diccionario."""
    if codigo in (None, ""):
        return "Sin dato"
    return diccionario.get(codigo) or str(codigo).replace("_", " ").capitalize()


# Los que puede guardar el registro (scripts/generar_ip_departamento.py), en orden alfabético.
DEPARTAMENTOS = (
    "Amazonas", "Áncash", "Apurímac", "Arequipa", "Ayacucho", "Cajamarca", "Callao", "Cusco",
    "Huancavelica", "Huánuco", "Ica", "Junín", "La Libertad", "Lambayeque", "Lima Metropolitana",
    "Lima provincias", "Loreto", "Madre de Dios", "Moquegua", "Pasco", "Piura", "Puno",
    "San Martín", "Tacna", "Tumbes", "Ucayali",
)
