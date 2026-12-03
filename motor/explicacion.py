"""Motor de explicación: traduce un veredicto a motivos y acciones en español cotidiano.

Todos los textos que ve la persona están en este módulo, para poder cambiarlos
después de la prueba de comprensión sin buscarlos por el código.

Cada motivo cuenta algo que se encontró o se comprobó y que a la persona le sirve
para decidir. Empiezan por lo que decidió el nivel, con nombres y números cuando los
hay (qué servicios la reportan, cuántos antivirus, a quién imita), siguen con las
señales de la dirección y terminan con lo que se revisó. Un dato que faltó en una
revisión completa solo se dice cuando explica por qué el resultado no es Seguro: en un
resultado peligroso, ese dato no le sirve a nadie.

Los textos se muestran con el autoescapado de Django: el dominio que se inserta
en un motivo nunca se marca como seguro.

Cuando el análisis no permite dar un nivel (`motor.estado`), como con un dominio que no
existe o un grupo de Telegram que no se puede ver, la explicación dice qué pasó y qué
hacer, en 1 a 3 motivos y sin la aclaración de Seguro. Si hay nivel pero algo no se pudo
revisar, un motivo lo dice y la evidencia se conserva.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType

from motor import estado as acc
from motor.estado import ETIQUETA, Estado, nivel_visible
from motor.modalidades import POR_CLAVE as MODALIDADES
from motor.riesgo import (
    EDAD,
    FUENTES,
    HEURISTICAS,
    MARCA,
    NIVEL_DE_REGLA,
    SENALES_DE_MARCA,
    Nivel,
    Veredicto,
)

MINIMO_MOTIVOS = 3
# Con menos días que estos, una web es nueva. Es el valor de la versión de reglas.
DIAS_WEB_NUEVA = 30
MAXIMO_MOTIVOS = 5

# Términos que no se usan con la persona, con lo que se dice en su lugar.
TERMINOS_PROHIBIDOS = MappingProxyType({
    "phishing": "página falsa",
    "malware": "programa dañino",
    "dominio reciente": "web creada hace 3 días",
    "subdominio": "palabras antes del nombre de la web",
    "punycode": "letras especiales",
    "url": "enlace o dirección",
    "100 % seguro": "una orientación, no una garantía",
    "100% seguro": "una orientación, no una garantía",
})

MOTIVOS_REGLA = MappingProxyType({
    "dos_fuentes_confirman": "Varias listas de seguridad la tienen reportada como página falsa "
    "o peligrosa.",
    "fuente_y_suplantacion": "Una lista de seguridad la tiene reportada y además imita a una "
    "marca conocida.",
    "analista_confirma": "Nuestro equipo revisó esta web y confirmó que es una estafa.",
    "una_fuente_confirma": "Una lista de seguridad la tiene reportada como página falsa o "
    "peligrosa.",
    "suplantacion_en_web_nueva": "Imita a {marca} en una web creada hace {edad}.",
    "credenciales_con_urgencia": "Te pide claves o un pago con prisa o con amenazas.",
    "suplantacion_con_pedido": "Usa el nombre de una marca, te pide claves o un pago y su "
    "enlace no lleva a la web oficial.",
    "formulario_imita_marca": "Tiene un formulario para escribir claves o datos de tarjeta, y "
    "{dominio} no es una web de {marca}.",
    "marca_en_recurso": "Usa el nombre de {marca} en {donde}, donde cualquiera puede publicar "
    "con el nombre que quiera.",
    "marca_disfrazada": "Usa el nombre de {marca} y un truco para esconder la web a la que "
    "lleva.",
    "premio_con_pedido": "Te ofrece un premio o dinero fácil y te pide datos o un pago a "
    "cambio.",
    "imita_una_marca": "Que la web tenga años o que nadie la haya reportado no la vuelve "
    "oficial.",
    "truco_para_disfrazar": "La dirección esconde a qué web lleva de verdad. Las webs serias "
    "no lo hacen.",
    "senales_de_engano": "El mensaje usa trucos que se repiten en las estafas.",
    "web_nueva": "La web se creó hace {edad}. Muchas estafas usan webs recién creadas.",
    "fuente_no_concluyente": "Un servicio de seguridad la marca como peligrosa, pero no dice "
    "de qué tipo. No alcanza para confirmarlo.",
    "instrucciones_ocultas": "Trae órdenes escondidas para engañar a programas como este. "
    "Un mensaje normal no las tiene.",
    "cobertura_baja": "Todavía no tenemos datos suficientes para decir que es segura.",
    # La misma regla cuando no se encontró nada en contra: no debe sonar a acusación.
    "cobertura_baja_sin_hallazgos": "No encontramos nada malo, pero nos falta información "
    "para decir que es segura.",
})

# Un motivo que ya cuenta lo mismo que otro lo reemplaza.
REEMPLAZA = MappingProxyType({
    "fuente_y_suplantacion": frozenset({"una_fuente_confirma"}),
    "marca_disfrazada": frozenset({"imita_una_marca", "truco_para_disfrazar"}),
    "suplantacion_en_web_nueva": frozenset({"web_nueva"}),
})

# Reglas cuyo motivo ya dice la edad de la web.
EDAD_YA_CONTADA = frozenset({"web_nueva", "suplantacion_en_web_nueva"})

# Señales cuyo motivo ya cuenta una regla activa: no se repiten.
SENAL_CONTADA_POR_REGLA = MappingProxyType({
    "formulario_imita_marca": "formulario_imita_marca",
    "marca_en_ruta": "marca_en_recurso",
})

MOTIVOS_SENAL = MappingProxyType({
    "ip_como_dominio": "La dirección es una serie de números y no el nombre de una web. "
    "Los bancos y las tiendas no usan direcciones así.",
    "ip_alternativa": "La dirección es un número escrito de una forma rara para esconder a "
    "dónde lleva.",
    # Solo aparece si no se pudo ver el destino: cuando se ve, lo cuenta LLEVA_A.
    "acortador": "Es un enlace acortado y no pudimos ver a qué web lleva.",
    "punycode": "El nombre de la web usa letras especiales que pueden imitar a las normales.",
    "alfabetos_mezclados": "El nombre de la web mezcla letras de otros alfabetos que se ven "
    "iguales a las nuestras.",
    "usuario_en_url": "El enlace pone un nombre al inicio para confundir, pero en realidad "
    "abre {dominio}.",
    "barra_invertida": "El enlace usa la barra «\\» para confundir sobre la web que abre.",
    "caracteres_de_control": "El enlace trae caracteres invisibles que el navegador borra al "
    "abrirlo.",
    "punto_final": "El nombre de la web termina en un punto, un truco para pasar algunos "
    "filtros.",
    "muchos_subdominios": "La dirección pone muchas palabras antes del nombre real de la web "
    "para esconderlo.",
    "palabras_sospechosas": "La dirección usa palabras como «verifica» o «login», típicas de "
    "las páginas falsas que piden claves.",
    "marca_en_subdominio": "Usa el nombre de {marca}, pero la web que abre es {dominio}.",
    "homografo_de_marca": "Escribe el nombre de {marca} con letras de otro alfabeto que se "
    "ven iguales. La web que abre es otra.",
    "marca_en_usuario": "Pone {marca} antes de una «@», pero la web que abre es {dominio}.",
    "marca_en_dominio": "Pone el nombre de {marca} dentro de {dominio}, que no es su web "
    "oficial.",
    "dominio_parecido": "Su nombre se parece mucho al de {marca}, pero no es su web oficial.",
    "marca_en_ruta": "La dirección usa el nombre de {marca}, pero lleva a {dominio}, que no es "
    "su web oficial.",
    "formulario_imita_marca": "La página pide claves o datos de tarjeta con el nombre de "
    "{marca}, pero {dominio} no es su web oficial.",
})

# Nombre y explicación de una línea de cada señal, para el detalle técnico.
DETALLE_SENAL = MappingProxyType({
    "ip_como_dominio": ("IP en lugar de nombre", "La dirección usa números en vez de un nombre."),
    "ip_alternativa": (
        "IP disfrazada",
        "Un número que el navegador convierte en una dirección de internet.",
    ),
    "acortador": ("Enlace acortado", "Un servicio que esconde la dirección real detrás de otra."),
    "punycode": ("Letras especiales", "El nombre usa letras fuera del alfabeto común."),
    "alfabetos_mezclados": (
        "Alfabetos mezclados",
        "Letras de otro alfabeto, como el cirílico, que imitan a las nuestras.",
    ),
    "usuario_en_url": (
        "Texto antes de «@»",
        "El navegador ignora lo que va antes de «@» y abre lo que sigue.",
    ),
    "barra_invertida": (
        "Barra invertida",
        "El navegador lee «\\» como «/» y eso cambia la web que abre.",
    ),
    "caracteres_de_control": (
        "Caracteres invisibles",
        "Saltos de línea o tabulaciones que el navegador borra.",
    ),
    "punto_final": ("Punto al final del nombre", "Un punto final que algunos filtros no esperan."),
    "muchos_subdominios": (
        "Muchas partes antes del nombre",
        "Más de 3 partes antes del nombre real de la web.",
    ),
    "palabras_sospechosas": (
        "Palabras para pedir claves",
        "Palabras como «login» o «verifica» en la dirección.",
    ),
    "marca_en_subdominio": (
        "Marca delante de otra web",
        "El nombre de una marca puesto delante del nombre real de la web.",
    ),
    "homografo_de_marca": (
        "Letras de otro alfabeto",
        "El nombre de una marca escrito con letras que se ven iguales, pero son otras.",
    ),
    "marca_en_usuario": (
        "Marca antes de la arroba",
        "El nombre de una marca antes de una «@». El navegador abre lo que va después.",
    ),
    "marca_en_dominio": (
        "Marca dentro del nombre",
        "El nombre de una marca junto a otras palabras, como en bcp-validacion.com.",
    ),
    "dominio_parecido": (
        "Nombre parecido a una marca",
        "A 1 o 2 letras del nombre de una web oficial.",
    ),
    "marca_en_ruta": (
        "Marca en la dirección",
        "El nombre de una marca en la ruta o en el nombre de un grupo, perfil o archivo.",
    ),
    "formulario_imita_marca": (
        "Formulario con nombre de marca",
        "La página pide claves o datos de tarjeta y usa el nombre de una marca que no es "
        "dueña de la web.",
    ),
})

# Señales que salen de la página y no de la dirección.
SENALES_DE_PAGINA = frozenset({"formulario_imita_marca"})

# `{dominio}` es la web que abre el enlace.
ACCIONES = MappingProxyType({
    Nivel.SEGURO: (
        "Puedes abrirla. Antes de escribir una clave, mira que la dirección de arriba diga "
        "{dominio}.",
        "Si la página te apura para pagar o te pide un código que llegó a tu celular, ciérrala.",
    ),
    Nivel.TEN_CUIDADO: (
        "No escribas claves, códigos ni los datos de tu tarjeta en esa web.",
        "Si dice ser de tu banco o de una tienda, entra tú mismo desde su app o escribiendo su "
        "dirección oficial.",
        "Pregunta a quien te lo envió, por otro medio, si de verdad lo mandó.",
    ),
    Nivel.PELIGROSO: (
        "No abras el enlace ni respondas el mensaje.",
        "No entregues datos ni hagas pagos que te pidan desde ahí.",
        "Avisa a quien te lo envió: puede que le hayan robado la cuenta.",
    ),
    Nivel.PELIGRO_ALTO: (
        "No abras el enlace, no respondas y borra el mensaje.",
        "Bloquea el número o la cuenta que te lo envió.",
        "Si ya diste tus claves o pagaste, llama a tu banco con el número de tu tarjeta o de su "
        "app.",
    ),
})

# Una frase bajo el nivel que resume el resultado.
TITULAR = MappingProxyType({
    Nivel.SEGURO: "No encontramos señales de estafa en esta web.",
    Nivel.TEN_CUIDADO: "Tiene señales que suelen usar las estafas.",
    Nivel.PELIGROSO: "Su dirección tiene varios trucos que usan las estafas. No la abras.",
    Nivel.PELIGRO_ALTO: "Varias pruebas confirman que es peligrosa. No la abras.",
})
TITULAR_SIN_HALLAZGOS = "No podemos confirmar que sea segura."
# Seguro por puntaje, pero con algún truco en la dirección: el titular no lo niega.
TITULAR_SEGURO_CON_SENALES = "Ningún servicio la reporta, pero su dirección tiene algo raro."
TITULAR_IMITA = "Imita a una marca en una web recién creada. No la abras."
TITULAR_ANALISTA = "Nuestro equipo confirmó que es una estafa. No la abras."
MARCA_SIN_NOMBRE = "una marca conocida"
# La modalidad sale de las palabras de la dirección: es una pista, y se dice así.
PISTA_MODALIDAD = "Por las palabras de su dirección, puede ser la estafa «{titulo}»."
USA_CANAL_OFICIAL = "Si querías entrar a {marca}, usa solo sus canales oficiales: los ves abajo."
ESCRIBE_LA_OFICIAL = "Si querías entrar a {marca}, escribe tú su dirección oficial o usa su app."
# El titular solo afirma lo que la evidencia respalda.
TITULAR_REPORTADA = "Está reportada como peligrosa. No la abras."
TITULAR_EN_DUDA = "Los servicios de seguridad no se ponen de acuerdo sobre esta web."
TITULAR_WEB_NUEVA = "Es una web recién creada."
MOTORES_SIN_TIPO = (
    "{cantidad} de {total} antivirus de {nombre} la marcan como peligrosa, pero ninguno dice "
    "de qué tipo. No alcanza para confirmarlo."
)
LOS_OTROS_NO = "Los otros {cantidad} servicios de seguridad que consultamos no la tienen reportada."
EL_OTRO_NO = "El otro servicio de seguridad que consultamos no la tiene reportada."

# Motivos con lo que dijeron los servicios de seguridad.
REPORTA_UNO = "{nombres} la tiene reportada como {tipo}."
REPORTAN_VARIOS = "{nombres} la tienen reportada como {tipo}."
TIPO_SIN_DETALLE = "página falsa o peligrosa"
ADEMAS_IMITA = "Además, imita el nombre de una marca conocida."
SE_HACE_PASAR = "Se hace pasar por {marcas}."
ANTIVIRUS_LA_MARCAN = "{cantidad} de {total} antivirus la marcan como peligrosa."
# Qué quiere decir el reporte para quien recibió el enlace.
SIGNIFICADO = MappingProxyType({
    "pagina_falsa": "Una página falsa copia a una web real para robarte claves o dinero.",
    "programa_danino": "Puede instalar un programa dañino en tu celular o computadora.",
    # Sin el tipo no se afirma qué hace la web.
    "": "No dicen de qué tipo es la amenaza, solo que es peligrosa.",
})
NADIE_LA_REPORTA = (
    "Ninguno de los {cantidad} servicios de seguridad que consultamos la tiene reportada."
)
UNO_NO_LA_REPORTA = "El servicio de seguridad que consultamos no la tiene reportada."
LISTAS_NO_LA_REPORTAN = "Las listas de seguridad que consultamos no la tienen reportada."
NADIE_LA_REVISO = "Ninguno la revisó hace poco, así que no pueden confirmar que esté limpia."
ANTIVIRUS_LIMPIA = "{nombre} la revisó con {total} antivirus y ninguno la marca como peligrosa."
WEB_ANTIGUA = "La web existe hace {edad}. Las estafas suelen usar webs creadas hace pocos días."
WEB_DE_MESES = "La web se creó hace {edad}."
NO_IMITA_MARCAS = "No imita el nombre de los bancos y tiendas que tenemos registrados."
IMITA_SIN_SENAL = "Usa el nombre de {marca}, pero no es su web oficial."
DIRECCION_NORMAL = (
    "La dirección está escrita de forma normal, sin trucos para parecerse a otra web."
)
# Si aun así faltan motivos, estos completan el mínimo. Son consejos, no hallazgos.
RESPALDO = MappingProxyType({
    Nivel.SEGURO: (
        "Una web puede cambiar: si algo te parece raro, vuelve a analizarla.",
        "Revisamos la dirección y la web que abre, no lo que te piden dentro.",
    ),
    Nivel.TEN_CUIDADO: (
        "Si no esperabas este enlace, desconfía aunque venga de un contacto.",
        "Una web puede ser nueva o poco conocida y ser legítima, pero conviene confirmarlo.",
    ),
    Nivel.PELIGROSO: (
        "El resultado vale para esta dirección, no para todas las páginas de la misma web.",
        "La revisamos nosotros: el enlace no se abrió en tu celular.",
    ),
    Nivel.PELIGRO_ALTO: (
        "El resultado vale para esta dirección, no para todas las páginas de la misma web.",
        "La revisamos nosotros: el enlace no se abrió en tu celular.",
    ),
})

ACLARACION_SEGURO = "Es una orientación, no una garantía: una web puede cambiar después de hoy."

NOTA_REDIRECCIONES = (
    "Veces que el enlace pasa a otra dirección antes de llegar. Las seguimos nosotros y el "
    "enlace nunca se abre en tu celular."
)
SIN_DESTINO = "No pudimos seguir el enlace"
# Motivo cuando el enlace redirige a otra web, como un acortador: qué web se revisó.
LLEVA_A = "El enlace pasa por {desde} y lleva a {dominio}. Esa es la web que revisamos."
OCUPADO = "Estamos revisando muchos enlaces a la vez. Espera unos segundos y vuelve a intentarlo."

AVISO = (
    "Revisé en Alerta Segura un enlace que me llegó y salió «{nivel}». Lleva a {dominio}. "
    "Si te llega a ti, {accion}"
)

# Estado de cada servicio de seguridad consultado, con los códigos de `inteligencia`.
ESTADO_FUENTE = MappingProxyType({
    "deteccion": "La tiene reportada",
    "sospecha": "La marca como sospechosa",
    "no_concluyente": "La marca como peligrosa, sin decir de qué tipo",
    "sin_detecciones": "La revisó hace poco y no encontró nada",
    "desconocido": "No tiene datos de esta web",
    "fallo": "No respondió",
    "sin_cupo": "Llegó a su límite de consultas por ahora",
})
# Estados en que el servicio no dijo nada de la web.
NO_RESPONDIO = frozenset({"fallo", "sin_cupo"})
SIN_CUPO = (
    "{nombres} llegó a su límite de consultas. Vuelve a analizarla en unos minutos para un "
    "resultado más completo."
)
SIN_CUPO_VARIOS = (
    "{nombres} llegaron a su límite de consultas. Vuelve a analizarla en unos minutos para un "
    "resultado más completo."
)
# Un servicio sin reporte que igual contó algo, como dónde está alojada la web.
SIN_REPORTE = "No la tiene reportada"
NOTA_FUENTES = (
    "Si un servicio no responde o no tiene datos, eso no cuenta como web limpia. Lo que "
    "cuenta cada uno se muestra durante un día."
)
# Los servicios se muestran en tres grupos, en este orden.
GRUPOS_DE_FUENTES = (
    ("Con evidencia", frozenset({"deteccion", "sospecha", "no_concluyente", "sin_detecciones"})),
    ("Sin reportes", frozenset({"desconocido"})),
    ("No respondieron", NO_RESPONDIO),
)

# Cómo se nombra cada tipo de amenaza que informa un servicio.
TIPOS_DE_AMENAZA = MappingProxyType({
    "pagina_falsa": "página falsa",
    "programa_danino": "programa dañino",
    "programa_no_deseado": "programa no deseado",
    "aplicacion_riesgosa": "aplicación riesgosa",
})

# Frases del detalle de un servicio. Cada una sale solo si el servicio trajo ese dato.
DATOS_FUENTE = MappingProxyType({
    "tipos": "La clasifica como {lista}.",
    "motores": "{cantidad} de {total} antivirus la marcan como peligrosa.",
    "un_motor": "1 de {total} antivirus la marca como peligrosa.",
    "ningun_motor": "Ninguno de sus {total} antivirus la marca como peligrosa.",
    "motores_sin_total": "{cantidad} antivirus la marcan como peligrosa.",
    "motores_sospechosa": "{cantidad} antivirus la marcan como sospechosa.",
    "un_motor_sospechosa": "1 antivirus la marca como sospechosa.",
    "sin_categoria": "Ninguno de esos antivirus dice de qué tipo es la amenaza.",
    "puntaje": "Le da {cantidad} de 100 puntos de riesgo.",
    "marcas": "Dice que imita a {lista}.",
    "amenazas": "Nombre que le dan los antivirus: {lista}.",
    "familias": "Etiquetas del reporte: {lista}.",
    "archivos": "Entrega {cantidad} archivos dañinos conocidos.",
    "un_archivo": "Entrega 1 archivo dañino conocido.",
    "dada_de_baja": "La dirección figura como dada de baja.",
    "agregada": "La reportaron el {fecha}.",
    "analizado": "Última revisión: {fecha}.",
    "revision_antigua": "Última revisión: {fecha}. Es muy antigua para decir que está limpia.",
    "por_la_web": "Nadie revisó hace poco esta dirección exacta. Vale la revisión de la web "
    "completa.",
    "web_limpia": "Ninguno de sus {total} antivirus marca la web completa como peligrosa.",
    "web_marcada": "{cantidad} de {total} antivirus marcan la web completa como peligrosa o "
    "sospechosa.",
    "en_ranking": "Figura en las listas de las webs más visitadas.",
    "de_otra_pagina": "Estos datos son de otra página de la misma web.",
    "primera_vez": "La vio por primera vez el {fecha}.",
    "votos": "Votos de su comunidad: peligrosa {peligrosa}, confiable {confiable}.",
    "votos_peligrosa": "Votos de su comunidad: peligrosa {peligrosa}.",
    "votos_confiable": "Votos de su comunidad: confiable {confiable}.",
    "ip": "Número del servidor: {ip}.",
    "pais": "El servidor está en {pais}.",
    "proveedor": "Lo aloja {proveedor}.",
    "red_tor": "El servidor es una salida de la red Tor, que oculta de dónde viene alguien.",
    "reportes": "{cantidad} reportes de abuso contra ese servidor en los últimos {dias} días.",
    "un_reporte": "1 reporte de abuso contra ese servidor en los últimos {dias} días.",
    "personas": "Los enviaron {cantidad} personas distintas.",
    "confianza": "Nivel de abuso: {cantidad} de 100.",
    "ultimo_reporte": "Último reporte: {fecha}.",
    "lista_blanca": "El servidor está en su lista de servidores de confianza.",
    "edad_web": "Según este servicio, la web existe hace {edad}.",
    "conocida": "Este servicio conoce la web hace {edad}.",
    "certificado": "Su certificado de seguridad se emitió hace {edad}.",
})

MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
    "octubre", "noviembre", "diciembre",
)

# Código de país de dos letras y su nombre. Uno que no está aquí se muestra con su código.
PAISES = MappingProxyType({
    "AR": "Argentina", "AU": "Australia", "BG": "Bulgaria", "BO": "Bolivia", "BR": "Brasil",
    "CA": "Canadá", "CH": "Suiza", "CL": "Chile", "CN": "China", "CO": "Colombia",
    "CZ": "República Checa", "DE": "Alemania", "EC": "Ecuador", "ES": "España",
    "FI": "Finlandia", "FR": "Francia", "GB": "Reino Unido", "HK": "Hong Kong",
    "ID": "Indonesia", "IE": "Irlanda", "IN": "India", "IR": "Irán", "IT": "Italia",
    "JP": "Japón", "KR": "Corea del Sur", "LT": "Lituania", "LV": "Letonia", "MD": "Moldavia",
    "MX": "México", "MY": "Malasia", "NL": "Países Bajos", "PA": "Panamá", "PE": "Perú",
    "PL": "Polonia", "PT": "Portugal", "RO": "Rumania", "RU": "Rusia", "SC": "Seychelles",
    "SE": "Suecia", "SG": "Singapur", "TH": "Tailandia", "TR": "Turquía", "TW": "Taiwán",
    "UA": "Ucrania", "US": "Estados Unidos", "UY": "Uruguay", "VE": "Venezuela",
    "VN": "Vietnam", "ZA": "Sudáfrica",
})
FUENTES_CAIDAS = "No pudimos consultar los servicios de seguridad."
FUENTES_SOSPECHAN = "Varios servicios de seguridad la marcan como sospechosa."
UNA_SOLA_SOSPECHA = (
    "Un solo servicio de seguridad la marca como sospechosa. Hacen falta dos para contarlo."
)

# --- Lo que muestra la evidencia sobre la marca imitada ----------------------------------

TITULAR_SUPLANTA = (
    "La dirección intenta parecerse al sitio de {marca}, pero no coincide con sus canales "
    "oficiales."
)
TITULAR_MARCA_EN_RECURSO = (
    "Usa el nombre de {marca} en {plataforma}, pero no coincide con sus canales oficiales."
)
TITULAR_FORMULARIO_CLAVE = (
    "La página pide tu contraseña y usa el nombre de {marca}, pero no está en su web oficial."
)
TITULAR_FORMULARIO_TARJETA = (
    "La página pide los datos de tu tarjeta y usa el nombre de {marca}, pero no está en su "
    "web oficial."
)
# La web ya no se puede abrir, pero lo que se vio de ella basta para el nivel.
# El nombre no existe en el DNS: pudo no existir nunca. Lo que imita está en el nombre.
TITULAR_YA_NO_EXISTE = "No encontramos esa web, pero su dirección imita a {marca}."
TITULAR_YA_NO_ESTA = "La página ya no está disponible, pero imitaba a {marca}."
TITULAR_YA_NO_EXISTE_REPORTADA = "La web ya no existe, pero estaba reportada como peligrosa."
TITULAR_YA_NO_ESTA_REPORTADA = (
    "La página ya no está disponible, pero estaba reportada como peligrosa."
)

# --- Cuando el análisis no permite dar un nivel (motor.estado) ---------------------------

# Palabra de la cabecera más precisa que la del estado, cuando la hay.
ETIQUETA_TERCEROS = "Contenido no verificado"
ETIQUETA_POR_ACCESO = MappingProxyType({
    acc.ERROR_TLS: "Certificado no válido",
    acc.ACCESO_RESTRINGIDO: "Acceso restringido",
})

TITULAR_SIN_NIVEL = MappingProxyType({
    Estado.NO_ENCONTRADO: "No encontramos el dominio ingresado. Comprueba que la dirección "
    "esté escrita correctamente.",
    Estado.NO_DISPONIBLE: "El dominio existe, pero la página solicitada no está disponible.",
    Estado.INACCESIBLE: "No pudimos acceder a la página para verificar su contenido.",
    Estado.INSUFICIENTE: "Revisamos el enlace, pero no alcanza para saber qué muestra.",
})
TITULAR_TERCEROS = (
    "El enlace pertenece a {plataforma}, pero no hemos podido verificar el contenido {del_}."
)
TITULAR_ALOJADA = (
    "La página está publicada en {plataforma}, pero no hemos podido verificar su contenido."
)
TITULAR_TERCEROS_RETIRADO = "El enlace pertenece a {plataforma}, pero {el} ya no está disponible."

# Qué pasó, según cómo terminó el intento de abrir el enlace. `{dominio}` es la web.
MOTIVO_DE_ACCESO = MappingProxyType({
    acc.DOMINIO_INEXISTENTE: "No existe ninguna web con el nombre {dominio}.",
    acc.SIN_DIRECCION: "El nombre {dominio} existe, pero no tiene ninguna web funcionando.",
    acc.PAGINA_NO_ENCONTRADA: "La web {dominio} responde, pero avisa que esa página no existe. "
    "Es el error 404.",
    acc.PAGINA_ELIMINADA: "La web {dominio} responde, pero avisa que esa página fue retirada.",
    acc.ERROR_TLS: "El certificado de seguridad de la web no es válido. Tu navegador te "
    "avisaría.",
    acc.TIEMPO_AGOTADO: "La web tardó demasiado en responder.",
    acc.SIN_CONEXION: "La web rechazó la conexión o no respondió.",
    acc.ACCESO_RESTRINGIDO: "La web no dejó entrar a nuestro servidor, así que no pudimos ver "
    "la página.",
    acc.ERROR_DEL_SERVIDOR: "La web respondió con un error de su servidor.",
    acc.DNS_TEMPORAL: "Hubo una falla pasajera al buscar el nombre de la web. Eso no quiere "
    "decir que no exista.",
    acc.DESTINO_BLOQUEADO: "La dirección lleva a una red privada, y esas no las abrimos.",
    acc.DEMASIADAS_REDIRECCIONES: "El enlace salta por demasiadas webs antes de llegar.",
    acc.ACORTADOR_SIN_DESTINO: "El acortador {dominio} mostró una página propia y no nos "
    "dejó ver a qué web lleva el enlace.",
})
# Si el estado no dice más, como en un resultado guardado antes de saber el acceso.
MOTIVO_DE_ESTADO = MappingProxyType({
    Estado.NO_ENCONTRADO: "No existe ninguna web con el nombre {dominio}.",
    Estado.NO_DISPONIBLE: "La web {dominio} existe, pero esa página no está disponible.",
    Estado.INACCESIBLE: "No pudimos abrir la página.",
    Estado.INSUFICIENTE: "Lo que pudimos revisar no alcanza para juzgar este enlace.",
})
PUEDE_ESTAR_MAL_ESCRITA = (
    "Puede que la dirección esté mal escrita o que la web haya dejado de existir."
)
REPUTACION_NO_GARANTIZA = (
    "Que {plataforma} sea conocida no dice nada de lo que publica cada persona."
)
# Quién publica cada tipo de recurso. Los códigos son los de `analisis.plataformas`.
QUIEN_PUBLICA = MappingProxyType({
    "grupo_o_canal": "Cualquiera puede crear un grupo o canal y ponerle el nombre que quiera.",
    "invitacion_privada": "Es una invitación a un grupo privado. Lo que hay adentro solo se ve "
    "al entrar.",
    "chat": "Abre un chat con una persona o un negocio que no podemos comprobar.",
    "formulario": "Cualquiera puede crear un formulario y pedir ahí tus datos.",
    "archivo": "Cualquiera puede subir un archivo y compartirlo con un enlace.",
    "documento": "Cualquiera puede crear un documento y compartirlo con un enlace.",
    "repositorio": "Cualquiera puede subir código o archivos a un repositorio.",
    "perfil_o_publicacion": "Cualquiera puede crear un perfil con el nombre que quiera.",
    "pagina_alojada": "Cualquiera puede publicar una página ahí en pocos minutos.",
    "pagina_de_enlaces": "Cualquiera puede crear una página de enlaces con el nombre que quiera.",
    "aplicacion": "Cualquiera puede publicar una aplicación con el nombre que quiera.",
})
# Cómo se nombra cada tipo de recurso: con «un», con «del» y con «el».
NOMBRE_RECURSO = MappingProxyType({
    "grupo_o_canal": ("un grupo o canal", "del grupo o canal", "el grupo o canal"),
    "invitacion_privada": (
        "una invitación a un grupo privado", "del grupo al que invita", "la invitación",
    ),
    "chat": ("un chat", "del chat", "el chat"),
    "formulario": ("un formulario", "del formulario", "el formulario"),
    "archivo": ("un archivo compartido", "del archivo", "el archivo"),
    "documento": ("un documento compartido", "del documento", "el documento"),
    "repositorio": ("un repositorio", "del repositorio", "el repositorio"),
    "perfil_o_publicacion": (
        "un perfil o una publicación", "del perfil o la publicación", "el perfil o la publicación",
    ),
    "pagina_alojada": ("una página publicada", "de la página", "la página"),
    "pagina_de_enlaces": ("una página de enlaces", "de la página de enlaces", "la página"),
    "aplicacion": ("una aplicación", "de la aplicación", "la aplicación"),
})
RECURSO_SIN_NOMBRE = ("una plataforma", "del enlace", "el contenido")

ACCIONES_SIN_NIVEL = MappingProxyType({
    Estado.NO_ENCONTRADO: (
        "Revisa letra por letra que la dirección esté bien escrita.",
        "Si buscabas una web conocida, entra desde su app o escribe tú su dirección oficial.",
    ),
    Estado.NO_DISPONIBLE: (
        "Si esperabas esa página, entra desde la web o la app oficial de quien te la mandó.",
        "Si te llegó en un mensaje que no esperabas, pregunta a quien te lo envió por otro "
        "medio.",
    ),
    Estado.INACCESIBLE: (
        "Vuelve a analizarlo en unos minutos.",
        "Mientras tanto, no pongas tu clave ni tu tarjeta en esa página.",
    ),
    Estado.INSUFICIENTE: (
        "No descargues archivos ni instales nada que te pidan desde ahí.",
        "No escribas tu clave ni los datos de tu tarjeta si ese enlace te los pide.",
        "No entregues códigos que te lleguen por SMS, aunque digan ser de tu banco.",
    ),
})
_NO_DESCARGUES = "No descargues archivos ni instales nada que te pidan desde ahí."
_NO_DES_CODIGOS = "No entregues códigos que te lleguen por SMS, aunque digan ser de tu banco."
_NO_DES_CLAVES = "No escribas tu clave ni los datos de tu tarjeta si ese enlace te los pide."
# Las dos acciones que más sirven ante cada tipo de recurso de terceros que no se pudo ver.
# Los códigos son los de `analisis.plataformas`.
ACCIONES_DE_TERCEROS = MappingProxyType({
    "grupo_o_canal": (_NO_DESCARGUES, _NO_DES_CODIGOS),
    "invitacion_privada": ("Si no conoces a quien te invitó, no entres al grupo.", _NO_DES_CODIGOS),
    "chat": (
        "No des tus datos ni tus códigos en ese chat.",
        "Si te piden un pago, confírmalo antes por otro medio.",
    ),
    "formulario": (
        "No escribas tu clave ni los datos de tu tarjeta en ese formulario.",
        "Si dice ser de una empresa, haz el trámite en su web oficial.",
    ),
    "archivo": ("No abras el archivo si no lo esperabas.", "No instales nada que venga en él."),
    "documento": (_NO_DES_CLAVES, _NO_DESCARGUES),
    "repositorio": (_NO_DESCARGUES, _NO_DES_CLAVES),
    "perfil_o_publicacion": (_NO_DES_CLAVES, _NO_DES_CODIGOS),
    "pagina_alojada": (_NO_DES_CLAVES, _NO_DESCARGUES),
    "pagina_de_enlaces": (_NO_DES_CLAVES, _NO_DESCARGUES),
    "aplicacion": (
        "Antes de instalarla, busca en la web oficial de la empresa cuál es su aplicación.",
        _NO_DESCARGUES,
    ),
})
# Sin nivel bastan dos acciones: la explicación debe leerse de un vistazo.
MAXIMO_ACCIONES_SIN_NIVEL = 2
# Una acción más, primero, cuando el acceso o el recurso la piden.
# Una web oficial del catálogo que no dejó entrar a nuestro servidor, como suelen hacer los
# bancos con las visitas automáticas. Sin ver la página no hay nivel, pero tampoco se la
# presenta como una web cualquiera. Un certificado inválido o una red privada no entran.
ACCESOS_OFICIAL_SIN_REVISAR = frozenset({
    acc.ACCESO_RESTRINGIDO, acc.TIEMPO_AGOTADO, acc.SIN_CONEXION, acc.ERROR_DEL_SERVIDOR,
})
ETIQUETA_OFICIAL_SIN_REVISAR = "Web oficial sin revisar"
WEB_OFICIAL = "Lleva a {dominio}, la web oficial de {marca} según nuestro catálogo."
OFICIAL_NO_DEJA_ENTRAR = (
    "{marca} no deja entrar a nuestro servidor, así que no pudimos revisar la página."
)
ACCION_OFICIAL_SIN_REVISAR = (
    "Para entrar, escribe tú mismo {dominio} en tu navegador o abre la app de {marca}."
)
ACCION_POR_ACCESO = MappingProxyType({
    acc.ERROR_TLS: "Si tu navegador te avisa, no sigas.",
})
ACCION_POR_RECURSO = MappingProxyType({
    "invitacion_privada": "Si no conoces a quien te invitó, no entres al grupo.",
    "chat": "No des tus datos ni tus códigos en ese chat.",
    "archivo": "No abras el archivo si no lo esperabas.",
    "formulario": "No escribas tu clave ni los datos de tu tarjeta en ese formulario.",
    "aplicacion": "Antes de instalarla, busca en la web oficial de la empresa cuál es su "
    "aplicación.",
})
MAXIMO_MOTIVOS_SIN_NIVEL = 3

# Con nivel, lo que no se pudo revisar va en un motivo. La evidencia se conserva.
AVISO_DE_ESTADO = MappingProxyType({
    Estado.PARCIAL: "Algún servicio de seguridad no respondió. El resultado usa lo que sí "
    "pudimos revisar.",
    Estado.NO_ENCONTRADO: "No encontramos esa web, así que no pudimos revisar su contenido.",
    Estado.NO_DISPONIBLE: "La página ya no está disponible, así que no pudimos revisar su "
    "contenido.",
    Estado.INACCESIBLE: "No pudimos abrir la página para revisar su contenido.",
    Estado.INSUFICIENTE: "No podemos ver el contenido {del_}, y que {plataforma} sea conocida "
    "no lo garantiza.",
})

# Cómo terminó el intento de abrir el enlace, para el detalle técnico.
DETALLE_ACCESO = MappingProxyType({
    acc.ACCESIBLE: "Abrió sin problemas",
    acc.DOMINIO_INEXISTENTE: "El nombre no existe",
    acc.SIN_DIRECCION: "El nombre no tiene una web",
    acc.DNS_TEMPORAL: "Falla pasajera al buscar el nombre",
    acc.PAGINA_NO_ENCONTRADA: "Página no encontrada, error 404",
    acc.PAGINA_ELIMINADA: "Página retirada, error 410",
    acc.ACCESO_RESTRINGIDO: "Acceso restringido",
    acc.ERROR_DEL_SERVIDOR: "Error del servidor",
    acc.ERROR_TLS: "Certificado no válido",
    acc.TIEMPO_AGOTADO: "Tardó demasiado",
    acc.SIN_CONEXION: "No respondió",
    acc.DESTINO_BLOQUEADO: "Lleva a una red privada",
    acc.DEMASIADAS_REDIRECCIONES: "Demasiadas redirecciones",
    acc.ACORTADOR_SIN_DESTINO: "El acortador no mostró el destino",
})
NOTA_ACCESO = "Lo que pasó cuando intentamos abrir la página, sin abrirla en tu celular."
NOTA_PLATAFORMA = (
    "La web donde alguien publicó lo que abre el enlace. Su fama no dice nada de lo que "
    "publica cada persona."
)
NOTA_PIDE = "Campos para escribir claves o tarjetas que vimos en la página, sin ejecutarla."
PIDE_EN_PAGINA = MappingProxyType({
    ("pide_contrasena",): "Contraseña",
    ("pide_tarjeta",): "Datos de tarjeta",
    ("pide_contrasena", "pide_tarjeta"): "Contraseña y datos de tarjeta",
})
EDAD_NO_APLICA = "No aplica al contenido de terceros"
# Lo que se vio en la página, con nivel: el formulario manda lo escrito a otra web.
ENVIA_A_OTRA_WEB = "Lo que escribas en su formulario se envía a otra web."


@dataclass(frozen=True)
class Recorrido:
    """Lo que pasó al seguir el enlace hasta la web donde termina."""

    # Redirecciones seguidas; None si no se pudo llegar al destino.
    saltos: int | None
    # Web del enlace que pegó la persona, si el destino está en otra.
    desde: str = ""


@dataclass(frozen=True)
class Marca:
    """La marca que imita la web, con sus canales oficiales verificados del catálogo."""

    nombre: str
    # (tipo de canal, valor), por ejemplo («Aplicación móvil», «App de Banco de Prueba»).
    canales: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class RecursoAjeno:
    """El grupo, archivo o página que alguien publicó en una plataforma ajena.

    Lo arma quien llama desde `analisis.plataformas`: este módulo no importa de `analisis`.
    """

    # Nombre visible de la plataforma, como «Telegram».
    plataforma: str
    # Tipo de recurso, con los códigos de `analisis.plataformas`, como «grupo_o_canal».
    tipo: str


@dataclass(frozen=True)
class FuenteConsultada:
    nombre: str
    estado: str
    # Lo que el servicio contó, una frase por dato. Vacío si no contó nada o ya venció.
    datos: tuple[str, ...] = ()


@dataclass(frozen=True)
class GrupoDeFuentes:
    titulo: str
    fuentes: tuple[FuenteConsultada, ...]


@dataclass(frozen=True)
class Explicacion:
    # Frase que resume el resultado, bajo el nivel.
    titular: str
    motivos: tuple[str, ...]
    acciones: tuple[str, ...]
    # Solo en Seguro.
    aclaracion: str | None
    # (nombre, explicación) de cada señal encontrada.
    senales: tuple[tuple[str, str], ...]
    # (término, valor, explicación) de lo que se revisó.
    detalle: tuple[tuple[str, str, str], ...]
    # (término, valor, explicación) de cómo se llegó al nivel.
    calculo: tuple[tuple[str, str, str], ...] = ()
    # Servicios de seguridad consultados. Un grupo sin servicios no aparece.
    fuentes: tuple[GrupoDeFuentes, ...] = ()
    # (clave, frase) de la modalidad que sugiere la dirección, si se muestra.
    modalidad: tuple[str, str] | None = None
    # La marca imitada y sus canales oficiales, si se muestran.
    marca: Marca | None = None
    # Palabra de la cabecera cuando el análisis no da nivel (`motor.estado.nivel_visible`),
    # como «Dominio no encontrado». None si hay nivel: la cabecera muestra el nivel.
    etiqueta: str | None = None


def explicar(
    veredicto: Veredicto,
    dominio: str,
    recorrido: Recorrido | None = None,
    fuentes: tuple[tuple[str, str], ...] = (),
    detalles: Mapping[str, dict] | None = None,
    modalidad: str = "",
    marca: Marca | None = None,
    *,
    estado: str | None = None,
    acceso: str = "",
    recurso: RecursoAjeno | None = None,
    pagina: tuple[str, ...] = (),
    oficial: str = "",
) -> Explicacion:
    """Arma la explicación de un veredicto.

    `dominio` es la web donde termina el enlace en el navegador. Con `recorrido`, el
    detalle técnico dice cuántas redirecciones hubo. `fuentes` trae el nombre y el
    estado de cada servicio de seguridad consultado, y `detalles`, lo que contó cada
    uno, por nombre. Los detalles duran un día: sin ellos queda solo el estado.

    `modalidad` es la clave de `motor.modalidades` que sugiere la dirección y `marca`, la
    marca del catálogo que imita. Solo se muestran desde Ten cuidado y con algún hallazgo:
    en un resultado sin nada en contra serían una acusación sin pruebas.

    `estado` es el de `motor.estado`; sin él, todo resultado tiene nivel, como antes de
    existir los estados. `acceso` dice cómo terminó el intento de abrir el enlace, con
    los códigos de `motor.estado`; `recurso`, el grupo o archivo de terceros que abre, y
    `pagina`, los códigos de `analisis.pagina` de lo que se vio en ella. `oficial` es la
    marca del catálogo cuya web oficial es `dominio`, si la tiene.
    """
    detalles = detalles or {}
    nivel = veredicto.nivel if estado is None else nivel_visible(estado, veredicto)
    senales = tuple(
        DETALLE_SENAL[codigo] for codigo in veredicto.senales.heuristicas if codigo in DETALLE_SENAL
    )
    detalle = (
        _redirecciones(recorrido)
        + _acceso_y_plataforma(acceso, recurso, pagina)
        + _detalle(veredicto, fuentes, recurso)
    )
    if nivel is None:
        return _explicar_sin_nivel(
            veredicto, dominio, Estado(estado), acceso, recurso, fuentes, detalles,
            oficial=oficial,
            senales=senales,
            detalle=detalle,
            calculo=_calculo(veredicto),
            grupos=_grupos_de_fuentes(fuentes, detalles),
        )

    con_hallazgos = veredicto.nivel >= Nivel.TEN_CUIDADO and _hay_hallazgos(veredicto)
    elegida = MODALIDADES.get(modalidad) if con_hallazgos else None
    marca = marca if con_hallazgos and marca and marca.nombre else None
    nombre_marca = marca.nombre if marca else MARCA_SIN_NOMBRE
    acciones = [accion.format(dominio=dominio) for accion in ACCIONES[veredicto.nivel]]
    if elegida:
        acciones.insert(1, elegida.accion)
    if marca:
        aviso = USA_CANAL_OFICIAL if marca.canales else ESCRIBE_LA_OFICIAL
        acciones.insert(1, aviso.format(marca=marca.nombre))
    estado_visto = Estado(estado) if estado is not None else Estado.COMPLETO
    motivos = _motivos(
        veredicto, dominio, fuentes, detalles, nombre_marca, donde=_donde(recurso),
        recorrido=recorrido,
    )
    if veredicto.nivel >= Nivel.TEN_CUIDADO and "envia_a_otra_web" in pagina and (
        {"pide_contrasena", "pide_tarjeta"} & set(pagina)
    ):
        motivos = _con_motivo(motivos, ENVIA_A_OTRA_WEB, al_final=True)
    motivos = _con_aviso(motivos, estado_visto, acceso, recurso)
    return Explicacion(
        titular=_titular(
            veredicto, marca.nombre if marca else "", estado_visto, recurso, pagina
        ),
        motivos=motivos,
        acciones=tuple(acciones),
        modalidad=(
            (elegida.clave, PISTA_MODALIDAD.format(titulo=elegida.titulo)) if elegida else None
        ),
        marca=marca,
        aclaracion=ACLARACION_SEGURO if veredicto.nivel == Nivel.SEGURO else None,
        senales=senales,
        detalle=detalle,
        calculo=_calculo(veredicto),
        fuentes=_grupos_de_fuentes(fuentes, detalles),
    )


def _explicar_sin_nivel(
    veredicto: Veredicto,
    dominio: str,
    estado: Estado,
    acceso: str,
    recurso: RecursoAjeno | None,
    fuentes: tuple[tuple[str, str], ...],
    detalles: Mapping[str, dict],
    *,
    oficial: str = "",
    senales: tuple[tuple[str, str], ...],
    detalle: tuple[tuple[str, str, str], ...],
    calculo: tuple[tuple[str, str, str], ...],
    grupos: tuple[GrupoDeFuentes, ...],
) -> Explicacion:
    """Lo que pasó y qué hacer cuando el análisis no permite dar un nivel.

    Sin nivel no hay aclaración de Seguro, ni marca, ni modalidad: serían una opinión sin
    pruebas. Van de 1 a 3 motivos, sin consejos de relleno.
    """
    terceros = recurso is not None and estado == Estado.INSUFICIENTE
    if terceros:
        etiqueta = ETIQUETA_TERCEROS
    else:
        etiqueta = ETIQUETA_POR_ACCESO.get(acceso) or ETIQUETA[estado]
    acciones = list(ACCIONES_SIN_NIVEL.get(estado, ACCIONES_SIN_NIVEL[Estado.INACCESIBLE]))
    if terceros and recurso.tipo in ACCIONES_DE_TERCEROS:
        acciones = list(ACCIONES_DE_TERCEROS[recurso.tipo])
    else:
        extra = ACCION_POR_ACCESO.get(acceso) or (
            ACCION_POR_RECURSO.get(recurso.tipo) if recurso else None
        )
        if extra:
            acciones.insert(0, extra)
    oficial = oficial if _oficial_sin_revisar(estado, acceso, recurso) else ""
    if oficial:
        etiqueta = ETIQUETA_OFICIAL_SIN_REVISAR
        acciones = [ACCION_OFICIAL_SIN_REVISAR.format(dominio=dominio, marca=oficial)]
    return Explicacion(
        titular=_titular_sin_nivel(estado, recurso),
        motivos=_motivos_sin_nivel(
            veredicto, dominio, estado, acceso, recurso, fuentes, detalles, oficial=oficial
        ),
        acciones=tuple(_sin_repetir(acciones)[:MAXIMO_ACCIONES_SIN_NIVEL]),
        aclaracion=None,
        etiqueta=etiqueta,
        senales=senales,
        detalle=detalle,
        calculo=calculo,
        fuentes=grupos,
    )


def _titular_sin_nivel(estado: Estado, recurso: RecursoAjeno | None) -> str:
    if recurso is not None and estado == Estado.INSUFICIENTE:
        if recurso.tipo == "pagina_alojada":
            return TITULAR_ALOJADA.format(plataforma=recurso.plataforma)
        return TITULAR_TERCEROS.format(
            plataforma=recurso.plataforma, del_=_nombre_recurso(recurso)[1]
        )
    if recurso is not None and estado == Estado.NO_DISPONIBLE:
        return TITULAR_TERCEROS_RETIRADO.format(
            plataforma=recurso.plataforma, el=_nombre_recurso(recurso)[2]
        )
    return TITULAR_SIN_NIVEL.get(estado, TITULAR_SIN_HALLAZGOS)


def _motivos_sin_nivel(
    veredicto: Veredicto,
    dominio: str,
    estado: Estado,
    acceso: str,
    recurso: RecursoAjeno | None,
    fuentes: tuple[tuple[str, str], ...],
    detalles: Mapping[str, dict],
    *,
    oficial: str = "",
) -> tuple[str, ...]:
    """Primero qué pasó; después lo que sí se comprobó, si sirve para decidir.

    En contenido de terceros solo se dice qué no se pudo ver y quién publica ahí. Que la
    dirección sea normal o que ninguna fuente la tenga reportada habla de la plataforma, no
    del recurso, y se leería como una garantía. Eso queda en el detalle técnico.
    """
    if recurso is not None and estado == Estado.INSUFICIENTE:
        principales = [REPUTACION_NO_GARANTIZA.format(plataforma=recurso.plataforma)]
        if recurso.tipo in QUIEN_PUBLICA:
            principales.append(QUIEN_PUBLICA[recurso.tipo])
        return tuple(principales)
    elif oficial:
        no_entro = (
            OFICIAL_NO_DEJA_ENTRAR.format(marca=oficial)
            if acceso == acc.ACCESO_RESTRINGIDO
            else MOTIVO_DE_ACCESO[acceso].format(dominio=dominio)
        )
        principales = [WEB_OFICIAL.format(dominio=dominio, marca=oficial), no_entro]
    else:
        texto = MOTIVO_DE_ACCESO.get(acceso) or MOTIVO_DE_ESTADO.get(
            estado, MOTIVO_DE_ESTADO[Estado.INACCESIBLE]
        )
        principales = [texto.format(dominio=dominio)]
        if estado == Estado.NO_ENCONTRADO:
            principales.append(PUEDE_ESTAR_MAL_ESCRITA)

    datos = {"dominio": dominio, "edad": _edad(veredicto.senales.edad_dias),
             "marca": MARCA_SIN_NOMBRE, "donde": _donde(recurso)}
    revisado = [
        MOTIVOS_SENAL[codigo].format(**datos)
        for codigo in veredicto.senales.heuristicas
        if codigo in MOTIVOS_SENAL and codigo not in SENALES_DE_MARCA
    ]
    # Que una fuente no la tenga reportada no se dice aquí: sobre una página que no se
    # pudo abrir se leería como una garantía. Queda en el detalle técnico.
    if not veredicto.senales.heuristicas:
        revisado.append(DIRECCION_NORMAL)
    # Un solo dato comprobado basta: sin nivel, la explicación debe leerse de un vistazo.
    elegidos = _sin_repetir(principales) + [t for t in revisado if t not in principales][:1]
    return tuple(elegidos[:MAXIMO_MOTIVOS_SIN_NIVEL])


def _oficial_sin_revisar(estado: Estado, acceso: str, recurso: RecursoAjeno | None) -> bool:
    """La web oficial no dejó entrar a nuestro servidor o no respondió, y no es de terceros."""
    return (
        estado == Estado.INACCESIBLE
        and recurso is None
        and acceso in ACCESOS_OFICIAL_SIN_REVISAR
    )


def _nombre_recurso(recurso: RecursoAjeno | None) -> tuple[str, str, str]:
    if recurso is None:
        return RECURSO_SIN_NOMBRE
    return NOMBRE_RECURSO.get(recurso.tipo, RECURSO_SIN_NOMBRE)


def _donde(recurso: RecursoAjeno | None) -> str:
    """«un grupo o canal de Telegram», para decir dónde se usó el nombre de una marca."""
    if recurso is None:
        return RECURSO_SIN_NOMBRE[0]
    return f"{_nombre_recurso(recurso)[0]} de {recurso.plataforma}"


def _con_motivo(motivos: tuple[str, ...], motivo: str, al_final: bool = False) -> tuple[str, ...]:
    """Agrega un motivo sin pasar del máximo: si no cabe, reemplaza al último."""
    if motivo in motivos:
        return motivos
    lista = list(motivos)
    if al_final:
        lista = lista[: MAXIMO_MOTIVOS - 1] + [motivo]
    else:
        lista.insert(1 if lista else 0, motivo)
    return tuple(lista[:MAXIMO_MOTIVOS])


def _con_aviso(
    motivos: tuple[str, ...], estado: Estado, acceso: str, recurso: RecursoAjeno | None
) -> tuple[str, ...]:
    """Con nivel y algo sin revisar, un motivo dice qué faltó. La evidencia se conserva."""
    if estado not in AVISO_DE_ESTADO:
        return motivos
    if estado == Estado.PARCIAL:
        # Ya lo dice el motivo de los servicios que no respondieron o se quedaron sin cupo.
        if {FUENTES_CAIDAS, NADIE_LA_REVISO} & set(motivos) or any(
            "límite de consultas" in motivo for motivo in motivos
        ):
            return motivos
        return _con_motivo(motivos, AVISO_DE_ESTADO[estado], al_final=True)
    plataforma = recurso.plataforma if recurso else RECURSO_SIN_NOMBRE[0]
    aviso = AVISO_DE_ESTADO[estado].format(del_=_nombre_recurso(recurso)[1], plataforma=plataforma)
    if estado == Estado.INACCESIBLE and acceso in MOTIVO_DE_ACCESO:
        aviso = f"{aviso} {MOTIVO_DE_ACCESO[acceso]}"
    return _con_motivo(motivos, aviso)


def _grupos_de_fuentes(
    fuentes: tuple[tuple[str, str], ...], detalles: Mapping[str, dict]
) -> tuple[GrupoDeFuentes, ...]:
    grupos = []
    for titulo, estados in GRUPOS_DE_FUENTES:
        del_grupo = tuple(
            _fuente_consultada(nombre, estado, detalles.get(nombre))
            for nombre, estado in fuentes
            if estado in estados
        )
        if del_grupo:
            grupos.append(GrupoDeFuentes(titulo, del_grupo))
    return tuple(grupos)


def _fuente_consultada(nombre: str, estado: str, datos) -> FuenteConsultada:
    # De un servicio que no respondió no hay nada que contar.
    frases = datos_de_fuente(datos, estado) if estado not in NO_RESPONDIO else ()
    texto = SIN_REPORTE if estado == "desconocido" and frases else ESTADO_FUENTE[estado]
    return FuenteConsultada(nombre, texto, frases)


def datos_de_fuente(datos, estado: str = "") -> tuple[str, ...]:
    """Las frases del detalle de un servicio. Un dato que falta o no sirve no deja frase."""
    if not isinstance(datos, Mapping):
        return ()
    frases = []

    def agregar(clave: str, **valores) -> None:
        frases.append(DATOS_FUENTE[clave].format(**valores))

    tipos = [
        TIPOS_DE_AMENAZA[tipo]
        for tipo in _lista(datos.get("tipos"))
        if tipo in TIPOS_DE_AMENAZA
    ]
    if tipos:
        agregar("tipos", lista=_enumerar(tipos))

    peligrosa = _cuenta(datos.get("motores_peligrosa"))
    total = _cuenta(datos.get("motores_total"))
    if peligrosa is not None and total and peligrosa <= total:
        clave = {0: "ningun_motor", 1: "un_motor"}.get(peligrosa, "motores")
        agregar(clave, cantidad=peligrosa, total=total)
    elif peligrosa:
        agregar("motores_sin_total", cantidad=peligrosa)
    if datos.get("sin_categoria") is True and peligrosa:
        agregar("sin_categoria")
    sospechosa = _cuenta(datos.get("motores_sospechosa"))
    if sospechosa:
        clave = "un_motor_sospechosa" if sospechosa == 1 else "motores_sospechosa"
        agregar(clave, cantidad=sospechosa)

    web_total = _cuenta(datos.get("web_total"))
    web_marcada = _cuenta(datos.get("web_peligrosa"))
    if datos.get("por_la_web") is True:
        agregar("por_la_web")
    if web_total and web_marcada is not None:
        web_marcada += _cuenta(datos.get("web_sospechosa")) or 0
        if web_marcada == 0:
            agregar("web_limpia", total=web_total)
        elif web_marcada <= web_total:
            agregar("web_marcada", cantidad=web_marcada, total=web_total)
    if datos.get("en_ranking") is True:
        agregar("en_ranking")

    puntaje = _cuenta(datos.get("puntaje"))
    if puntaje and puntaje <= 100:
        agregar("puntaje", cantidad=puntaje)
    for clave in ("marcas", "amenazas", "familias"):
        lista = _lista(datos.get(clave))
        if lista:
            agregar(clave, lista=", ".join(lista))
    archivos = _cuenta(datos.get("archivos"))
    if archivos:
        agregar("un_archivo" if archivos == 1 else "archivos", cantidad=archivos)
    if datos.get("dada_de_baja") is True:
        agregar("dada_de_baja")
    for clave in ("agregada", "primera_vez"):
        fecha = _fecha(datos.get(clave))
        if fecha:
            agregar(clave, fecha=fecha)

    votos_peligrosa = _cuenta(datos.get("votos_peligrosa"))
    votos_confiable = _cuenta(datos.get("votos_confiable"))
    if votos_peligrosa and votos_confiable:
        agregar("votos", peligrosa=votos_peligrosa, confiable=votos_confiable)
    elif votos_peligrosa:
        agregar("votos_peligrosa", peligrosa=votos_peligrosa)
    elif votos_confiable:
        agregar("votos_confiable", confiable=votos_confiable)

    reportes = _cuenta(datos.get("reportes"))
    dias = _cuenta(datos.get("periodo_dias"))
    if reportes and dias:
        agregar("un_reporte" if reportes == 1 else "reportes", cantidad=reportes, dias=dias)
        personas = _cuenta(datos.get("personas"))
        if personas and 1 < personas <= reportes:
            agregar("personas", cantidad=personas)
        confianza = _cuenta(datos.get("confianza"))
        if confianza is not None and confianza <= 100:
            agregar("confianza", cantidad=confianza)
        fecha = _fecha(datos.get("ultimo_reporte"))
        if fecha:
            agregar("ultimo_reporte", fecha=fecha)

    ip = datos.get("ip")
    if isinstance(ip, str) and ip:
        agregar("ip", ip=ip)
    pais = datos.get("pais")
    if isinstance(pais, str) and len(pais) == 2 and pais.isalpha():
        agregar("pais", pais=PAISES.get(pais.upper(), f"el país de código {pais.upper()}"))
    proveedor = datos.get("proveedor")
    if isinstance(proveedor, str) and proveedor.strip(". "):
        agregar("proveedor", proveedor=proveedor.strip(". "))
    if datos.get("red_tor") is True:
        agregar("red_tor")
    if datos.get("lista_blanca") is True:
        agregar("lista_blanca")
    for clave, dato in (
        ("edad_web", "edad_web_dias"),
        ("conocida", "conocida_dias"),
        ("certificado", "certificado_dias"),
    ):
        dias_de_edad = _cuenta(datos.get(dato))
        if dias_de_edad is not None:
            agregar(clave, edad=_edad_larga(dias_de_edad))

    fecha = _fecha(datos.get("analizado"))
    if fecha:
        # Un análisis sin hallazgos que no llegó a «sin detecciones» es de más de un día.
        antigua = estado == "desconocido" and peligrosa == 0 and total
        agregar("revision_antigua" if antigua else "analizado", fecha=fecha)
    if frases and datos.get("de_otra_pagina") is True:
        agregar("de_otra_pagina")
    return tuple(frases)


def _cuenta(valor) -> int | None:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        return None
    return valor


def _lista(valor) -> list[str]:
    if not isinstance(valor, list | tuple):
        return []
    return [elemento for elemento in valor if isinstance(elemento, str) and elemento]


def _enumerar(textos: list[str]) -> str:
    if len(textos) == 1:
        return textos[0]
    return ", ".join(textos[:-1]) + " y " + textos[-1]


def _fecha(valor) -> str:
    """«12 de noviembre de 2026», desde una fecha ISO. Vacío si no se puede leer."""
    if not isinstance(valor, str):
        return ""
    try:
        fecha = datetime.fromisoformat(valor)
    except ValueError:
        return ""
    return f"{fecha.day} de {MESES[fecha.month - 1]} de {fecha.year}"


def _edad_larga(dias: int) -> str:
    """La edad en años cuando pasa de dos: «9 años» se entiende mejor que «3525 días»."""
    if dias >= 730:
        return f"{dias // 365} años"
    return _edad(dias)


def aviso_para_compartir(veredicto: Veredicto, dominio: str) -> str:
    """Texto que la persona manda a un familiar. Vacío en Seguro: no hay de qué avisar.

    El dominio va desactivado (`ejemplo[.]com`) para que el chat no lo vuelva un enlace,
    y nunca lleva la dirección del resultado.
    """
    if veredicto.nivel == Nivel.SEGURO:
        return ""
    accion = ACCIONES[veredicto.nivel][0].format(dominio=dominio)
    return AVISO.format(
        nivel=veredicto.nivel.texto,
        dominio=dominio.replace(".", "[.]").replace(":", "[:]"),
        accion=accion[:1].lower() + accion[1:],
    )


def hace_cuanto(segundos: float) -> str:
    """«hace 5 minutos», para decir cuándo se analizó un resultado que ya estaba guardado."""
    minutos = int(segundos // 60)
    if minutos < 1:
        return "hace menos de un minuto"
    if minutos < 60:
        return "hace 1 minuto" if minutos == 1 else f"hace {minutos} minutos"
    horas = minutos // 60
    if horas < 24:
        return "hace 1 hora" if horas == 1 else f"hace {horas} horas"
    dias = horas // 24
    return "hace 1 día" if dias == 1 else f"hace {dias} días"


def terminos_prohibidos(texto: str) -> list[str]:
    """Devuelve los términos prohibidos que aparecen en el texto."""
    return [
        termino
        for termino in TERMINOS_PROHIBIDOS
        if re.search(rf"(?<!\w){re.escape(termino)}(?!\w)", texto, re.IGNORECASE)
    ]


# Reglas que se explican con lo que dijeron los servicios de seguridad.
REGLAS_DE_FUENTES = frozenset({
    "dos_fuentes_confirman", "fuente_y_suplantacion", "una_fuente_confirma",
})


def _sin_hallazgos(veredicto: Veredicto) -> bool:
    """Ten cuidado solo por falta de información: no se encontró nada en contra."""
    return (
        veredicto.nivel == Nivel.TEN_CUIDADO
        and veredicto.puntaje == 0
        and not veredicto.senales.heuristicas
        and not {"web_nueva", "fuente_no_concluyente"} & set(veredicto.reglas)
    )


def _hay_hallazgos(veredicto: Veredicto) -> bool:
    """Algo concreto en contra: una señal, una web nueva, una suplantación o un reporte."""
    senales = veredicto.senales
    return bool(
        senales.heuristicas
        or senales.fuentes_con_deteccion
        or senales.confirmado_por_analista
        or (senales.marca or 0) > 0
        or (veredicto.valores.get(FUENTES) or 0) > 0
        or "web_nueva" in veredicto.reglas
    )


def _titular(
    veredicto: Veredicto,
    marca: str = "",
    estado: Estado = Estado.COMPLETO,
    recurso: RecursoAjeno | None = None,
    pagina: tuple[str, ...] = (),
) -> str:
    """La frase que resume el resultado. Solo afirma lo que la evidencia respalda.

    `marca` es el nombre de la marca imitada, si se muestra. Una web que ya no se puede
    abrir conserva lo que se sabía de ella: «La web ya no existe, pero imitaba a BCP».
    """
    if _sin_hallazgos(veredicto):
        return TITULAR_SIN_HALLAZGOS
    if veredicto.nivel == Nivel.SEGURO and veredicto.senales.heuristicas:
        return TITULAR_SEGURO_CON_SENALES
    if veredicto.senales.confirmado_por_analista and not veredicto.senales.fuentes_con_deteccion:
        return TITULAR_ANALISTA
    heuristicas = set(veredicto.senales.heuristicas)
    imita = bool(marca) and bool(SENALES_DE_MARCA & heuristicas)
    if estado in (Estado.NO_ENCONTRADO, Estado.NO_DISPONIBLE):
        ya_no_existe = estado == Estado.NO_ENCONTRADO
        if imita:
            plantilla = TITULAR_YA_NO_EXISTE if ya_no_existe else TITULAR_YA_NO_ESTA
            return plantilla.format(marca=marca)
        if veredicto.senales.fuentes_con_deteccion:
            return TITULAR_YA_NO_EXISTE_REPORTADA if ya_no_existe else TITULAR_YA_NO_ESTA_REPORTADA
    if veredicto.nivel == Nivel.PELIGROSO and veredicto.senales.fuentes_con_deteccion:
        return TITULAR_REPORTADA
    if imita and "formulario_imita_marca" in heuristicas:
        clave = "pide_contrasena" in pagina or "pide_tarjeta" not in pagina
        plantilla = TITULAR_FORMULARIO_CLAVE if clave else TITULAR_FORMULARIO_TARJETA
        return plantilla.format(marca=marca)
    if veredicto.nivel == Nivel.PELIGROSO and "suplantacion_en_web_nueva" in veredicto.reglas:
        return TITULAR_IMITA
    if imita and veredicto.nivel >= Nivel.TEN_CUIDADO:
        if recurso is not None and "marca_en_recurso" in veredicto.reglas:
            return TITULAR_MARCA_EN_RECURSO.format(marca=marca, plataforma=recurso.plataforma)
        return TITULAR_SUPLANTA.format(marca=marca)
    if veredicto.nivel == Nivel.TEN_CUIDADO and not veredicto.senales.heuristicas:
        if "fuente_no_concluyente" in veredicto.reglas:
            return TITULAR_EN_DUDA
        if "web_nueva" in veredicto.reglas:
            return TITULAR_WEB_NUEVA
    return TITULAR[veredicto.nivel]


def _motivos(
    veredicto: Veredicto,
    dominio: str,
    fuentes: tuple[tuple[str, str], ...] = (),
    detalles: Mapping[str, dict] | None = None,
    marca: str = MARCA_SIN_NOMBRE,
    donde: str = RECURSO_SIN_NOMBRE[0],
    recorrido: Recorrido | None = None,
) -> tuple[str, ...]:
    detalles = detalles or {}
    datos = {
        "dominio": dominio, "edad": _edad(veredicto.senales.edad_dias), "marca": marca,
        "donde": donde,
    }
    reemplazadas = {
        reemplazada
        for regla in veredicto.reglas
        for reemplazada in REEMPLAZA.get(regla, ())
    }
    # Las reglas del mismo nivel que el resultado van primero si subieron el nivel y, si el
    # puntaje ya llegaba a ese nivel, después de las señales.
    del_nivel = [
        regla
        for regla in veredicto.reglas
        if NIVEL_DE_REGLA[regla] == veredicto.nivel and regla not in reemplazadas
    ]
    subieron_el_nivel = veredicto.nivel_puntaje < veredicto.nivel
    textos_reglas = []
    for regla in del_nivel:
        textos_reglas += _motivos_de_regla(regla, veredicto, datos, fuentes, detalles)
    textos_senales = [
        MOTIVOS_SENAL[codigo].format(**datos)
        for codigo in veredicto.senales.heuristicas
        if codigo in MOTIVOS_SENAL and SENAL_CONTADA_POR_REGLA.get(codigo) not in del_nivel
    ]
    if subieron_el_nivel:
        candidatos = textos_reglas + textos_senales
    else:
        candidatos = textos_senales + textos_reglas
    contar_edad = not EDAD_YA_CONTADA & set(del_nivel)
    candidatos += _lleva_a(recorrido, dominio)
    candidatos += _lo_revisado(veredicto, datos, contar_edad, fuentes, detalles)
    motivos = _sin_repetir(candidatos)

    # Si faltan motivos, las reglas de nivel menor también explican el resultado.
    if len(motivos) < MINIMO_MOTIVOS:
        menores = []
        # En un resultado peligroso, que falte información no explica nada.
        omitidas = {"cobertura_baja"} if veredicto.nivel >= Nivel.PELIGROSO else set()
        for regla in veredicto.reglas:
            if regla not in del_nivel and regla not in reemplazadas | omitidas:
                menores += _motivos_de_regla(regla, veredicto, datos, fuentes, detalles)
        motivos = _sin_repetir(motivos + menores)
    if len(motivos) < MINIMO_MOTIVOS:
        motivos = _sin_repetir(motivos + list(RESPALDO[veredicto.nivel]))
    return tuple(motivos[:MAXIMO_MOTIVOS])


def _lleva_a(recorrido: Recorrido | None, dominio: str) -> list[str]:
    """A qué web lleva un enlace que redirige a otra, como el de un acortador.

    Nada si no hubo redirección, si no se supo el destino o si solo cambió el subdominio,
    como de example.com a www.example.com.
    """
    if recorrido is None or not recorrido.saltos or not recorrido.desde or not dominio:
        return []
    desde = recorrido.desde
    if desde == dominio or dominio.endswith("." + desde) or desde.endswith("." + dominio):
        return []
    return [LLEVA_A.format(desde=desde, dominio=dominio)]


def _sin_repetir(textos: list[str]) -> list[str]:
    return list(dict.fromkeys(textos))


def _motivos_de_regla(
    regla: str,
    veredicto: Veredicto,
    datos: dict[str, str],
    fuentes: tuple[tuple[str, str], ...],
    detalles: Mapping[str, dict],
) -> list[str]:
    if regla == "cobertura_baja" and _sin_hallazgos(veredicto):
        return [MOTIVOS_REGLA["cobertura_baja_sin_hallazgos"]]
    if regla == "fuente_no_concluyente":
        # Las dos mitades de la contradicción van juntas: quién la marca y quién no.
        return (_motivos_sin_tipo(fuentes, detalles) or [MOTIVOS_REGLA[regla]]) + _los_demas(
            fuentes
        )
    reportan = [nombre for nombre, estado in fuentes if estado == "deteccion"]
    if regla not in REGLAS_DE_FUENTES or not reportan:
        return [MOTIVOS_REGLA[regla].format(**datos)]
    return _motivos_de_reportes(reportan, detalles, regla == "fuente_y_suplantacion")


def _motivos_de_reportes(
    reportan: list[str], detalles: Mapping[str, dict], con_suplantacion: bool
) -> list[str]:
    """Quién la reporta, como qué, cuántos antivirus, a quién imita y qué significa."""
    contado = [
        detalles[nombre] for nombre in reportan if isinstance(detalles.get(nombre), Mapping)
    ]
    tipos = _sin_repetir([
        tipo
        for datos in contado
        for tipo in _lista(datos.get("tipos"))
        if tipo in TIPOS_DE_AMENAZA
    ])
    tipo = _enumerar([TIPOS_DE_AMENAZA[t] for t in tipos]) if tipos else TIPO_SIN_DETALLE
    frase = REPORTA_UNO if len(reportan) == 1 else REPORTAN_VARIOS
    motivos = [frase.format(nombres=_enumerar(reportan), tipo=tipo)]
    for datos in contado:
        peligrosa = _cuenta(datos.get("motores_peligrosa"))
        total = _cuenta(datos.get("motores_total"))
        if peligrosa and total and 1 < peligrosa <= total:
            motivos.append(ANTIVIRUS_LA_MARCAN.format(cantidad=peligrosa, total=total))
            break
    marcas = _sin_repetir([marca for datos in contado for marca in _lista(datos.get("marcas"))])
    if marcas:
        motivos.append(SE_HACE_PASAR.format(marcas=_enumerar(marcas)))
    elif con_suplantacion:
        motivos.append(ADEMAS_IMITA)
    motivos.append(SIGNIFICADO.get(tipos[0] if tipos else "", SIGNIFICADO[""]))
    return motivos


def _motivos_sin_tipo(
    fuentes: tuple[tuple[str, str], ...], detalles: Mapping[str, dict]
) -> list[str]:
    """Cuántos antivirus la marcan sin decir el tipo, con el nombre del servicio."""
    motivos = []
    for nombre, estado in fuentes:
        contado = detalles.get(nombre)
        if estado != "no_concluyente" or not isinstance(contado, Mapping):
            continue
        peligrosa = _cuenta(contado.get("motores_peligrosa"))
        total = _cuenta(contado.get("motores_total"))
        if peligrosa and total and peligrosa <= total:
            motivos.append(MOTORES_SIN_TIPO.format(cantidad=peligrosa, total=total, nombre=nombre))
    return motivos


def _los_demas(fuentes: tuple[tuple[str, str], ...]) -> list[str]:
    """Lo que dicen los servicios que respondieron y no la marcan."""
    if any(estado == "sospecha" for _, estado in fuentes):
        return []
    otros = sum(
        1 for _, estado in fuentes if estado not in NO_RESPONDIO and estado != "no_concluyente"
    )
    if otros < 1:
        return []
    return [EL_OTRO_NO if otros == 1 else LOS_OTROS_NO.format(cantidad=otros)]


def _lo_revisado(
    veredicto: Veredicto,
    datos: dict[str, str],
    contar_edad: bool,
    consultadas: tuple[tuple[str, str], ...] = (),
    detalles: Mapping[str, dict] | None = None,
) -> list[str]:
    """Motivos con lo que se comprobó de cada categoría.

    En Peligroso y Peligro alto solo entra lo que suma a la alerta. Lo que no se encontró
    («no imita marcas», «la dirección es normal») y lo que no se pudo revisar quedan
    para Seguro y Ten cuidado, donde explican el resultado.
    """
    detalles = detalles or {}
    valores = veredicto.valores
    peligro = veredicto.nivel >= Nivel.PELIGROSO
    motivos = []

    if FUENTES in valores:
        motivos += _motivos_de_fuentes(veredicto, consultadas, detalles, peligro)

    edad_dias = veredicto.senales.edad_dias
    if EDAD in valores and contar_edad and edad_dias is not None:
        if edad_dias < DIAS_WEB_NUEVA:
            motivos.append(MOTIVOS_REGLA["web_nueva"].format(**datos))
        elif edad_dias <= 365:
            motivos.append(WEB_DE_MESES.format(**datos))
        elif not peligro:
            motivos.append(WEB_ANTIGUA.format(edad=_antiguedad(edad_dias)))

    if MARCA in valores:
        marca = valores[MARCA]
        if marca == 0 and not peligro:
            motivos.append(NO_IMITA_MARCAS)
        elif marca and not SENALES_DE_MARCA & set(veredicto.senales.heuristicas):
            motivos.append(IMITA_SIN_SENAL.format(**datos))

    if valores.get(HEURISTICAS) == 0 and not peligro:
        motivos.append(DIRECCION_NORMAL)
    return motivos


def _motivos_de_fuentes(
    veredicto: Veredicto,
    consultadas: tuple[tuple[str, str], ...],
    detalles: Mapping[str, dict],
    peligro: bool,
) -> list[str]:
    fuentes = veredicto.valores[FUENTES]
    respondieron = [nombre for nombre, estado in consultadas if estado not in NO_RESPONDIO]
    en_duda = [nombre for nombre, estado in consultadas if estado == "no_concluyente"]
    if en_duda and not veredicto.senales.fuentes_con_deteccion:
        # Ya lo cuenta la regla «fuente_no_concluyente», con lo que dicen los demás.
        return []
    if fuentes is not None and fuentes > 0:
        sospecha = veredicto.senales.fuentes_con_deteccion == 0
        return [FUENTES_SOSPECHAN] if sospecha else []
    if any(estado == "sospecha" for _, estado in consultadas):
        return [UNA_SOLA_SOSPECHA]
    if peligro:
        return []
    # Sin cupo no es una falla: con esperar unos minutos el resultado mejora. Solo se
    # dice cuando ese servicio habría podido cambiar el resultado.
    sin_cupo = [nombre for nombre, estado in consultadas if estado == "sin_cupo"]
    aviso = []
    if sin_cupo and fuentes is None:
        frase = SIN_CUPO if len(sin_cupo) == 1 else SIN_CUPO_VARIOS
        aviso = [frase.format(nombres=_enumerar(sin_cupo))]
    if not respondieron:
        # Sin servicios configurados no hay nada que contar; si todos fallaron, se dice.
        if aviso:
            return aviso
        return [FUENTES_CAIDAS] if consultadas else (
            [LISTAS_NO_LA_REPORTAN] if fuentes == 0 else []
        )
    nadie = (
        UNO_NO_LA_REPORTA
        if len(respondieron) == 1
        else NADIE_LA_REPORTA.format(cantidad=len(respondieron))
    )
    if fuentes is None:
        return [*aviso, nadie] if aviso else [nadie, NADIE_LA_REVISO]
    motivos = [nadie]
    for nombre in respondieron:
        contado = detalles.get(nombre)
        if not isinstance(contado, Mapping):
            continue
        total = _cuenta(contado.get("web_total")) or _cuenta(contado.get("motores_total"))
        marcada = (_cuenta(contado.get("motores_peligrosa")) or 0) + (
            _cuenta(contado.get("web_peligrosa")) or 0
        )
        if total and not marcada:
            motivos.append(ANTIVIRUS_LIMPIA.format(nombre=nombre, total=total))
            break
    return motivos


def _redirecciones(recorrido: Recorrido | None) -> tuple[tuple[str, str, str], ...]:
    if recorrido is None:
        return ()
    if recorrido.saltos is None:
        valor = SIN_DESTINO
    elif recorrido.saltos == 0:
        valor = "Ninguna"
    elif recorrido.desde:
        valor = f"{recorrido.saltos}, desde {recorrido.desde}"
    else:
        valor = str(recorrido.saltos)
    return (("Redirecciones", valor, NOTA_REDIRECCIONES),)


def _acceso_y_plataforma(
    acceso: str, recurso: RecursoAjeno | None, pagina: tuple[str, ...]
) -> tuple[tuple[str, str, str], ...]:
    """Cómo respondió la web, en qué plataforma está y qué pide la página."""
    filas = []
    if acceso in DETALLE_ACCESO:
        filas.append(("Respuesta de la web", DETALLE_ACCESO[acceso], NOTA_ACCESO))
    if recurso is not None:
        nombre = _nombre_recurso(recurso)[0]
        filas.append(("Plataforma", f"{recurso.plataforma}, {nombre}", NOTA_PLATAFORMA))
    pide = tuple(codigo for codigo in ("pide_contrasena", "pide_tarjeta") if codigo in pagina)
    if pide:
        filas.append(("Lo que pide la página", PIDE_EN_PAGINA[pide], NOTA_PIDE))
    return tuple(filas)


def _detalle(
    veredicto: Veredicto,
    consultadas: tuple[tuple[str, str], ...] = (),
    recurso: RecursoAjeno | None = None,
) -> tuple[tuple[str, str, str], ...]:
    """Lo que se revisó y qué salió, una fila por cosa."""
    valores = veredicto.valores
    senales = veredicto.senales
    filas = []

    if FUENTES in valores:
        respondieron = sum(1 for _, estado in consultadas if estado not in NO_RESPONDIO)
        reportan = sum(1 for _, estado in consultadas if estado == "deteccion")
        if reportan:
            valor = f"La reportan {reportan} de {respondieron}"
        elif senales.fuentes_con_deteccion:
            valor = f"La reportan {senales.fuentes_con_deteccion}"
        elif respondieron:
            valor = f"Ninguno de {respondieron} la reporta"
        elif consultadas:
            valor = "No respondieron"
        else:
            valor = "No la reportan" if valores[FUENTES] is not None else "Sin consultar"
        filas.append((
            "Servicios de seguridad",
            valor,
            "Reúnen páginas falsas y webs con virus que otras personas ya reportaron.",
        ))

    if EDAD in valores:
        if senales.edad_dias is not None:
            edad = _antiguedad(senales.edad_dias)
        elif recurso is not None or senales.contenido_de_terceros:
            edad = EDAD_NO_APLICA
        else:
            edad = "No se pudo saber"
        filas.append(("Edad de la web", edad, "Muchas estafas usan webs creadas hace pocos días."))

    cantidad = len([
        codigo
        for codigo in senales.heuristicas
        if codigo in DETALLE_SENAL and codigo not in SENALES_DE_PAGINA
    ])
    filas.append((
        "Trucos en la dirección",
        {0: "Ninguno", 1: "1 encontrado"}.get(cantidad, f"{cantidad} encontrados"),
        "Formas de escribir una dirección para que parezca la de otra web.",
    ))

    # Sin marcas registradas no hubo comparación: la fila no aparece.
    if valores.get(MARCA) is not None:
        filas.append((
            "Imita a una marca",
            "Sí" if valores[MARCA] else "No",
            "Comparamos el nombre con las webs oficiales de bancos y tiendas.",
        ))
    return tuple(filas)


def _calculo(veredicto: Veredicto) -> tuple[tuple[str, str, str], ...]:
    """Cómo se llegó al nivel: puntaje, información disponible y versión de reglas."""
    return (
        (
            "Puntaje de riesgo",
            f"{veredicto.puntaje} de 100",
            "Hasta 20 es Seguro, hasta 50 Ten cuidado, hasta 80 Peligroso y desde 81 Peligro "
            "alto. Una prueba clara de estafa sube el nivel aunque el puntaje sea menor.",
        ),
        (
            "Información disponible",
            f"{round(veredicto.cobertura)} %",
            "Cuánto de lo que usamos para decidir pudimos revisar. Con menos de 70 % nunca "
            "decimos Seguro.",
        ),
        (
            "Versión de reglas",
            veredicto.version,
            "Con la misma versión y las mismas señales, el resultado es siempre el mismo.",
        ),
    )


def _antiguedad(dias: int) -> str:
    """La edad de una web como la diría una persona: «3 días», «más de un año», «26 años»."""
    if dias >= 730:
        return f"{dias // 365} años"
    if dias > 365:
        return "más de un año"
    return _edad(dias)


def _edad(edad_dias: int | None) -> str:
    if edad_dias is None:
        return ""
    if edad_dias < 1:
        return "menos de un día"
    if edad_dias == 1:
        return "1 día"
    return f"{edad_dias} días"
