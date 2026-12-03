"""Contenido de la guía para el celular, sea Android, iPhone o iPad. Ver core/guia/modelo.py.

Los caminos de Android cambian según la marca. Se escribe el más común y cómo buscarlo con la
lupa de Ajustes. Cada enlace se leyó en el sitio oficial en la fecha de `VERIFICADO`.
"""

from core.guia.comunes import (
    OSIPTEL_SIN_SERVICIO,
    PREGUNTAS_DATOS,
    PREGUNTAS_PAGO,
    VERIFICADO,
)
from core.guia.modelo import (
    AHORA,
    CELULAR,
    COMPROMISO,
    DESPUES,
    EXPOSICION,
    PREVENIR,
    SOSPECHA,
    Accion,
    Enlace,
    Opcion,
    Pregunta,
    Situacion,
)


def _enlace(texto: str, url: str) -> Enlace:
    return Enlace(texto, url, VERIFICADO)


SITIOS: frozenset[str] = frozenset({
    "support.google.com",
    "support.apple.com",
    "www.osiptel.gob.pe",
})

SOLO_CELULAR = frozenset({CELULAR})

PLAY_PROTECT = _enlace(
    "Ayuda de Google sobre Play Protect",
    "https://support.google.com/googleplay/answer/2812853?hl=es-419",
)
QUITAR_DANINO = _enlace(
    "Ayuda de Google para quitar apps dañinas en Android",
    "https://support.google.com/accounts/answer/9924802?hl=es-419&co=GENIE.Platform%3DAndroid",
)
CONFIGURACION_RESTRINGIDA = _enlace(
    "Ayuda de Google sobre la configuración restringida",
    "https://support.google.com/android/answer/12623953?hl=es-419",
)
PERMISOS_ANDROID = _enlace(
    "Ayuda de Google para cambiar los permisos de una app",
    "https://support.google.com/android/answer/9431959?hl=es-419",
)
MODO_SEGURO = _enlace(
    "Ayuda de Google para buscar apps problemáticas en modo seguro",
    "https://support.google.com/android/answer/7665064?hl=es-419",
)
ANUNCIOS_CHROME = _enlace(
    "Ayuda de Google para quitar anuncios y ventanas emergentes",
    "https://support.google.com/chrome/answer/2765944?hl=es-419&co=GENIE.Platform%3DAndroid",
)
VENTANAS_CHROME = _enlace(
    "Ayuda de Google para bloquear ventanas emergentes en Chrome",
    "https://support.google.com/chrome/answer/95472?hl=es-419&co=GENIE.Platform%3DAndroid",
)
ACTUALIZAR_ANDROID = _enlace(
    "Ayuda de Google para actualizar Android",
    "https://support.google.com/android/answer/7680439?hl=es-419",
)
PERFILES_IPHONE = _enlace(
    "Ayuda de Apple para revisar y eliminar perfiles",
    "https://support.apple.com/es-lamr/guide/personal-safety/ips327569a75/web",
)
VENTANAS_SAFARI = _enlace(
    "Ayuda de Apple para bloquear ventanas emergentes en Safari",
    "https://support.apple.com/es-lamr/102524",
)
CALENDARIOS_IPHONE = _enlace(
    "Ayuda de Apple para eliminar calendarios",
    "https://support.apple.com/es-lamr/102444",
)
ACTUALIZAR_IPHONE = _enlace(
    "Ayuda de Apple para actualizar el iPhone o el iPad",
    "https://support.apple.com/es-lamr/118575",
)

# --- Acciones -----------------------------------------------------------------------------

ACCIONES: tuple[Accion, ...] = (
    Accion(
        id="modo-avion",
        titulo="Pon el celular en modo avión",
        por_que="Así la app, o quien la maneja, se queda sin conexión mientras sigues los "
        "pasos.",
        cuando=AHORA,
        prioridad=10,
        pasos={
            "todos": (
                "Si sigues en una llamada con quien te pidió instalar la app, cuelga primero.",
                "Si más adelante necesitas internet para un paso, actívalo solo para eso.",
            ),
            "android": ("Desliza desde la parte de arriba de la pantalla y toca Modo avión.",),
            "iphone": (
                "Desliza hacia abajo desde la esquina de arriba a la derecha y toca el avión. "
                "Si tu iPhone tiene botón de inicio, desliza desde abajo.",
            ),
        },
    ),
    Accion(
        id="cortar-pantalla",
        titulo="Corta la llamada y deja de compartir la pantalla",
        por_que="Mientras compartes la pantalla, la otra persona ve todo lo que abres, también "
        "tus claves y los códigos que te llegan.",
        cuando=AHORA,
        prioridad=10,
        pasos={
            "todos": (
                "Cuelga la llamada o la videollamada.",
                "Si instalaste una app para que te vieran, sigue con los pasos para "
                "desinstalarla.",
            ),
            "android": (
                "Desliza desde arriba y, en el aviso de que compartes la pantalla, toca "
                "Detener.",
            ),
            "iphone": (
                "Toca el indicador rojo de la parte de arriba de la pantalla y luego Detener.",
            ),
        },
    ),
    Accion(
        id="llamar-operador",
        titulo="Llama a tu empresa de telefonía desde otro celular",
        por_que="Si alguien sacó un duplicado de tu chip, recibe tus SMS y tus llamadas. La "
        "empresa debe suspender la línea apenas se lo pidas por teléfono o en persona.",
        cuando=AHORA,
        prioridad=10,
        pasos={
            "todos": (
                "Reinicia tu celular. Si sigue sin señal y no tienes deudas con tu empresa, "
                "sigue estos pasos.",
                "Desde otro teléfono, llama a tu empresa con el número de su web oficial, o ve "
                "a uno de sus centros de atención.",
                "Di que no pediste un chip nuevo y pide que suspendan tu línea.",
                "Pide la fecha, la hora y el lugar donde se pidió el chip. La empresa debe "
                "dártelos en ese momento.",
                "Para recuperar tu línea, ve en persona con tu DNI a un centro de atención.",
                "OSIPTEL recomienda denunciarlo también a la Policía.",
            ),
        },
        enlaces=(OSIPTEL_SIN_SERVICIO,),
    ),
    Accion(
        id="quitar-administrador",
        titulo="Quítale a la app el permiso de administrador",
        por_que="Una app con ese permiso puede impedir que la desinstales o bloquear tu "
        "pantalla.",
        cuando=AHORA,
        prioridad=40,
        pasos={
            "android": (
                "Abre Ajustes o Configuración y toca la lupa. Busca «administración» o "
                "«administrador».",
                "Entra a Apps de administración del dispositivo. Suele estar en Seguridad, "
                "dentro de Más ajustes de seguridad.",
                "Desactiva la app que no reconozcas. Deja solo las que conoces, como la de "
                "encontrar tu dispositivo.",
                "Después vuelve a intentar desinstalarla.",
            ),
        },
    ),
    Accion(
        id="quitar-accesibilidad",
        titulo="Quítale a la app el permiso de accesibilidad",
        por_que="Con ese permiso, una app puede leer lo que aparece en tu pantalla y tocar "
        "botones por ti, también en la app de tu banco.",
        cuando=AHORA,
        prioridad=41,
        pasos={
            "android": (
                "Abre Ajustes o Configuración y entra a Accesibilidad. Si no la ves, búscala "
                "con la lupa.",
                "Busca la lista de apps instaladas o descargadas.",
                "Toca la app que no reconozcas y desactívala.",
                "Si alguien te pidió tocar Permitir configuración restringida, no lo vuelvas a "
                "hacer. Google aconseja permitirla solo si confías en quien creó la app.",
            ),
        },
        enlaces=(CONFIGURACION_RESTRINGIDA,),
    ),
    Accion(
        id="desinstalar-app",
        titulo="Desinstala la app que te enviaron",
        por_que="Mientras siga instalada, la app puede seguir viendo lo que pasa en tu celular.",
        cuando=AHORA,
        prioridad=42,
        pasos={
            "android": (
                "Abre Ajustes o Configuración y toca Aplicaciones. En algunos celulares se "
                "llama Apps.",
                "Busca la app. Si no recuerdas su nombre, busca la que no reconozcas o la que "
                "instalaste ese día.",
                "Tócala y luego Desinstalar.",
                "Si el botón Desinstalar está gris, primero quítale el permiso de "
                "administrador.",
                "Si la app no aparece o vuelve a aparecer, reinicia en modo seguro y "
                "desinstálala desde ahí.",
            ),
            "iphone": (
                "Mantén presionado el ícono de la app y toca Eliminar app.",
                "Si no está en la pantalla de inicio, búscala en la Biblioteca de apps.",
                "Si además instalaste un perfil, bórralo también.",
            ),
        },
        enlaces=(QUITAR_DANINO,),
    ),
    Accion(
        id="quitar-perfil",
        titulo="Borra el perfil que instalaste en el iPhone",
        por_que="Un perfil puede cambiar cómo se conecta tu iPhone a internet o dejar que otra "
        "persona lo administre.",
        cuando=AHORA,
        prioridad=42,
        pasos={
            "iphone": (
                "Abre Configuración y toca General.",
                "Toca VPN y administración de dispositivos. Si no aparece ningún perfil, no "
                "tienes perfiles instalados.",
                "Toca el perfil que no reconozcas, luego Eliminar perfil, y sigue las "
                "instrucciones.",
                "Reinicia el iPhone.",
                "Si el iPhone es de tu trabajo o de tu colegio, consulta antes con quien lo "
                "administra.",
            ),
        },
        enlaces=(PERFILES_IPHONE,),
    ),
    Accion(
        id="analizar-celular",
        titulo="Revisa el celular en busca de apps dañinas",
        por_que="Una app dañina puede esconderse con otro nombre. La revisión de la tienda "
        "oficial ayuda a encontrarla.",
        cuando=DESPUES,
        prioridad=40,
        pasos={
            "android": (
                "Hazlo después de desinstalar la app. Para analizar necesitas internet.",
                "Abre Play Store, toca tu foto, entra a Play Protect y toca Analizar.",
                "Si encuentra una app dañina, tócala y elige Desinstalar.",
                "En la configuración de Play Protect, deja activado Analizar las apps con Play "
                "Protect. Si instalaste apps fuera de Play Store, activa también la opción para "
                "mejorar la detección.",
            ),
            "iphone": (
                "Actualiza el iPhone y borra las apps y los perfiles que no reconozcas.",
                "No instales apps de antivirus que te ofrezcan en anuncios o ventanas "
                "emergentes.",
            ),
        },
        enlaces=(PLAY_PROTECT, QUITAR_DANINO),
        cuidado="Que la revisión no encuentre nada no garantiza que el celular esté limpio. Si "
        "algo sigue raro, pide ayuda.",
    ),
    Accion(
        id="bloquear-ventanas",
        titulo="Bloquea las ventanas emergentes del navegador",
        por_que="Las ventanas que se abren solas suelen llevar a páginas falsas o a avisos de "
        "virus inventados.",
        cuando=DESPUES,
        prioridad=40,
        pasos={
            "todos": (
                "Si un anuncio no se cierra, no toques sus botones. Algunos tienen una X falsa. "
                "Cierra la pestaña o el navegador.",
            ),
            "android": (
                "Abre Chrome, toca los tres puntos y luego Configuración.",
                "Entra a Configuración de sitios y luego a Ventanas emergentes y "
                "redireccionamientos.",
                "Desactiva Ventanas emergentes y redireccionamientos. Así quedan bloqueadas.",
            ),
            "iphone": (
                "Abre Configuración, toca Apps y luego Safari. En versiones anteriores, Safari "
                "aparece directo en Configuración.",
                "Activa Bloquear ventanas y la advertencia de sitio web fraudulento.",
            ),
        },
        enlaces=(VENTANAS_CHROME, VENTANAS_SAFARI),
    ),
    Accion(
        id="quitar-calendario",
        titulo="Borra los calendarios que no agregaste tú",
        por_que="Algunas páginas te suscriben a un calendario que llena el iPhone de avisos "
        "falsos de virus o de premios.",
        cuando=DESPUES,
        prioridad=41,
        pasos={
            "iphone": (
                "Abre la app Calendario y toca Calendarios.",
                "Toca el botón de información junto al calendario que no reconozcas.",
                "Toca Cancelar suscripción o Eliminar calendario, y confírmalo.",
                "Si un evento llegó de alguien que no conoces, ábrelo y toca Reportar como no "
                "deseado.",
            ),
        },
        enlaces=(CALENDARIOS_IPHONE,),
    ),
    Accion(
        id="revisar-permisos",
        titulo="Revisa qué permisos tienen tus apps",
        por_que="Una app que puede leer tus SMS o tus notificaciones también puede ver los "
        "códigos que te manda el banco.",
        cuando=DESPUES,
        prioridad=42,
        pasos={
            "android": (
                "Abre Ajustes o Configuración, toca Seguridad y privacidad, luego Privacidad y "
                "Administrador de permisos. Si no lo ves, búscalo con la lupa.",
                "Revisa SMS, Cámara, Micrófono y Ubicación. Quita el permiso a la app que no "
                "reconozcas o que no lo necesite.",
                "Busca también con la lupa «Acceso a notificaciones» y desactiva las apps que "
                "no reconozcas.",
            ),
            "iphone": (
                "Abre Configuración y toca Privacidad y seguridad.",
                "Revisa Cámara, Micrófono, Fotos y Ubicación. Quita el permiso a la app que no "
                "reconozcas o que no lo necesite.",
            ),
        },
        enlaces=(PERMISOS_ANDROID,),
    ),
    Accion(
        id="buscar-app-culpable",
        titulo="Busca con el modo seguro la app que causa los anuncios",
        por_que="En modo seguro no funcionan las apps que instalaste tú. Si los anuncios "
        "desaparecen, la culpable es una de ellas.",
        cuando=DESPUES,
        prioridad=44,
        pasos={
            "android": (
                "Mantén presionado el botón de encendido. Luego mantén presionado Apagar y "
                "confirma que quieres reiniciar en modo seguro.",
                "Usa el celular un rato. Si los anuncios no salen, la culpable es una app que "
                "instalaste.",
                "Reinicia normal y desinstala una por una las apps que bajaste hace poco. "
                "Después de cada una, revisa si los anuncios siguen.",
                "En algunas marcas el modo seguro se activa de otra forma. Búscalo en la ayuda "
                "de tu marca.",
            ),
        },
        enlaces=(ANUNCIOS_CHROME, MODO_SEGURO),
    ),
    Accion(
        id="ayuda-celular",
        titulo="Si algo sigue raro, pide ayuda antes de borrar el celular",
        por_que="Restablecer de fábrica borra todo lo que tiene el celular. Es el último "
        "recurso, y conviene hacerlo con ayuda y con una copia de tus fotos y contactos.",
        cuando=DESPUES,
        prioridad=48,
        pasos={
            "android": (
                "Si después de desinstalar la app y analizar el celular siguen pasando cosas "
                "raras, llévalo al servicio técnico autorizado de tu marca.",
                "Si te recomiendan restablecerlo, guarda antes tus fotos y contactos en tu "
                "cuenta de Google.",
                "Después, no vuelvas a instalar la app que te enviaron.",
            ),
            "iphone": (
                "Si después de borrar la app y el perfil siguen pasando cosas raras, pide ayuda "
                "en un servicio técnico autorizado de Apple.",
                "Si te recomiendan restablecerlo, haz antes una copia en iCloud o en tu "
                "computadora.",
            ),
        },
        cuidado="Mientras tanto, no entres a tu banco desde ese celular.",
    ),
    Accion(
        id="actualizar-celular",
        titulo="Mantén el celular actualizado",
        por_que="Las actualizaciones cierran fallas que usan las apps dañinas para entrar.",
        cuando=PREVENIR,
        prioridad=70,
        pasos={
            "todos": ("Conéctate a una red Wi-Fi y carga la batería antes de actualizar.",),
            "android": (
                "Abre Ajustes o Configuración, toca Sistema y luego Actualizaciones de "
                "software. Si no lo ves, busca «actualización» con la lupa.",
                "Actualiza también tus apps desde Play Store.",
            ),
            "iphone": (
                "Abre Configuración, toca General y luego Actualización de software.",
                "Si hay una versión nueva, toca Descargar e instalar.",
            ),
        },
        enlaces=(ACTUALIZAR_ANDROID, ACTUALIZAR_IPHONE),
    ),
    Accion(
        id="solo-tiendas-oficiales",
        titulo="Instala apps solo desde Play Store o App Store",
        por_que="Las apps que llegan por WhatsApp, por SMS o por un enlace no pasan la revisión "
        "de las tiendas. Tu banco tiene su app en la tienda y no necesita mandártela.",
        cuando=PREVENIR,
        prioridad=72,
        pasos={
            "todos": (
                "Antes de instalar, busca la app en la tienda y revisa que la publique la "
                "empresa que conoces.",
            ),
            "android": (
                "No abras archivos que terminan en .apk, aunque digan ser del banco, de una "
                "entrega o de una multa.",
                "Si el celular te pide permitir apps de origen desconocido o la configuración "
                "restringida, cancela.",
            ),
            "iphone": (
                "No instales perfiles ni apps que te pidan instalar desde un enlace. Usa solo "
                "App Store.",
            ),
        },
    ),
)

# --- Situaciones --------------------------------------------------------------------------

_QUITAR_CONTROL = ("quitar-administrador", "quitar-accesibilidad")
_PROTEGER_CUENTAS = ("llamar-al-banco", "cambiar-claves", "cerrar-sesiones", "vigilar-movimientos")
_INSTALO_DESDE_AVISO = ("modo-avion", *_QUITAR_CONTROL, "desinstalar-app", "analizar-celular")

SITUACIONES: tuple[Situacion, ...] = (
    Situacion(
        id="instale-una-app",
        titulo="Instalé una app que me enviaron",
        grupos=SOLO_CELULAR,
        orden=40,
        gravedad=EXPOSICION,
        acciones=(
            "modo-avion",
            "desinstalar-app",
            "analizar-celular",
            "guardar-pruebas",
            "actualizar-celular",
            "solo-tiendas-oficiales",
        ),
        resumen="Una app que llega por un enlace, por WhatsApp o como archivo puede leer tus "
        "mensajes y ver lo que escribes. Sigue los pasos en orden.",
        primera="que-pidio-la-app",
        preguntas=(
            Pregunta(
                id="que-pidio-la-app",
                texto="¿Qué te pidió la app cuando la abriste?",
                ayuda="Si te pidió varias cosas, elige la que esté más arriba.",
                opciones=(
                    Opcion(
                        "control",
                        "Activar Accesibilidad, hacerla administradora o permitir la "
                        "configuración restringida",
                        (*_QUITAR_CONTROL, *_PROTEGER_CUENTAS, "ayuda-celular"),
                        COMPROMISO,
                    ),
                    Opcion(
                        "perfil",
                        "En el iPhone, instalar un perfil",
                        ("quitar-perfil", *_PROTEGER_CUENTAS, "ayuda-celular"),
                        COMPROMISO,
                    ),
                    Opcion(
                        "mensajes",
                        "Leer mis SMS o mis notificaciones, o ver mi pantalla",
                        ("revisar-permisos", *_PROTEGER_CUENTAS, "ayuda-celular"),
                        COMPROMISO,
                    ),
                    Opcion(
                        "datos",
                        "Escribir mis claves o los datos de mi tarjeta",
                        ("llamar-al-banco", "cambiar-claves", "vigilar-movimientos"),
                        EXPOSICION,
                    ),
                    Opcion("nada", "Nada, o no llegué a abrirla"),
                    Opcion(
                        "no-se",
                        "No me acuerdo",
                        (*_QUITAR_CONTROL, "quitar-perfil", "revisar-permisos",
                         *_PROTEGER_CUENTAS),
                        EXPOSICION,
                    ),
                ),
            ),
        ),
    ),
    Situacion(
        id="acceso-remoto-celular",
        titulo="Dejé que alguien viera o manejara mi celular",
        grupos=SOLO_CELULAR,
        orden=42,
        gravedad=EXPOSICION,
        acciones=("cortar-pantalla", "no-responder", "guardar-pruebas", "denunciar"),
        resumen="Quien ve tu pantalla ve también tus claves y los códigos que te llegan. Tu "
        "banco no necesita ver tu pantalla para ayudarte.",
        primera="como-te-vieron",
        preguntas=(
            Pregunta(
                id="como-te-vieron",
                texto="¿Cómo te vieron o manejaron el celular?",
                opciones=(
                    Opcion(
                        "compartir",
                        "Compartí la pantalla en una videollamada",
                        (),
                        EXPOSICION,
                        "que-se-vio",
                    ),
                    Opcion(
                        "app",
                        "Instalé una app que me pidieron, como AnyDesk o TeamViewer",
                        (
                            "modo-avion",
                            *_QUITAR_CONTROL,
                            "desinstalar-app",
                            "revisar-permisos",
                            "analizar-celular",
                            "ayuda-celular",
                        ),
                        COMPROMISO,
                        "que-se-vio",
                    ),
                ),
            ),
            Pregunta(
                id="que-se-vio",
                texto="Mientras te veían, ¿abriste tu banco o tu correo, o escribiste un "
                "código?",
                opciones=(
                    Opcion(
                        "banco",
                        "Abrí mi banco, Yape o Plin, o escribí un código",
                        _PROTEGER_CUENTAS,
                        COMPROMISO,
                    ),
                    Opcion(
                        "correo",
                        "Abrí mi correo o mis redes",
                        ("cambiar-claves", "cerrar-sesiones", "activar-dos-pasos"),
                        EXPOSICION,
                    ),
                    Opcion("nada", "No abrí nada de eso"),
                    Opcion("no-se", "No estoy seguro", _PROTEGER_CUENTAS, EXPOSICION),
                ),
            ),
        ),
    ),
    Situacion(
        id="sin-senal",
        titulo="Mi celular se quedó sin señal de pronto",
        grupos=SOLO_CELULAR,
        orden=44,
        gravedad=SOSPECHA,
        acciones=("llamar-operador", "guardar-pruebas", "vigilar-identidad"),
        resumen="Si no debes nada a tu empresa de telefonía, alguien pudo pedir un duplicado "
        "de tu chip para recibir tus códigos. También puede ser una falla de la red. "
        "Confírmalo rápido.",
        primera="avisos-de-cambios",
        preguntas=(
            Pregunta(
                id="avisos-de-cambios",
                texto="¿Te llegaron correos o avisos de cambios que no hiciste, como una clave "
                "nueva o un inicio de sesión?",
                ayuda="Revisa tu correo desde otro equipo. Busca avisos del banco, de Google, "
                "de WhatsApp o de tus redes.",
                opciones=(
                    Opcion(
                        "si",
                        "Sí",
                        (*_PROTEGER_CUENTAS, "recuperar-whatsapp", "denunciar"),
                        COMPROMISO,
                    ),
                    Opcion("no", "No, solo me quedé sin señal"),
                    Opcion(
                        "no-se",
                        "Todavía no lo he revisado",
                        ("llamar-al-banco", "cerrar-sesiones"),
                        EXPOSICION,
                    ),
                ),
            ),
        ),
    ),
    Situacion(
        id="notificaciones-de-una-pagina",
        titulo="Acepté notificaciones de una página y me llegan avisos",
        grupos=SOLO_CELULAR,
        orden=46,
        gravedad=SOSPECHA,
        acciones=("quitar-notificaciones", "bloquear-ventanas", "analizar-antes"),
        resumen="Recibir avisos de virus, premios o pagos pendientes no quiere decir que tu "
        "celular tenga un virus. Casi siempre son falsos.",
        primera="tocaste-un-aviso",
        preguntas=(
            Pregunta(
                id="tocaste-un-aviso",
                texto="¿Tocaste alguno de esos avisos?",
                opciones=(
                    Opcion("no", "No, solo me llegan"),
                    Opcion(
                        "datos",
                        "Sí, y escribí datos o claves",
                        (),
                        EXPOSICION,
                        "que-datos",
                    ),
                    Opcion(
                        "pague",
                        "Sí, y pagué algo",
                        ("guardar-pruebas", "denunciar", "desconfiar-recuperadores"),
                        EXPOSICION,
                        "como-pagaste",
                    ),
                    Opcion(
                        "instale",
                        "Sí, e instalé algo",
                        _INSTALO_DESDE_AVISO,
                        EXPOSICION,
                    ),
                ),
            ),
            *PREGUNTAS_DATOS,
            *PREGUNTAS_PAGO,
        ),
    ),
    Situacion(
        id="anuncios-extranos",
        titulo="Me salen anuncios o ventanas extrañas en el celular",
        grupos=SOLO_CELULAR,
        orden=48,
        gravedad=SOSPECHA,
        acciones=(
            "bloquear-ventanas",
            "quitar-notificaciones",
            "quitar-calendario",
            "analizar-celular",
            "actualizar-celular",
            "solo-tiendas-oficiales",
        ),
        resumen="Suelen venir de una app que instalaste hace poco o de notificaciones que "
        "aceptaste en una página.",
        primera="donde-salen",
        preguntas=(
            Pregunta(
                id="donde-salen",
                texto="¿Dónde te salen?",
                opciones=(
                    Opcion("navegador", "Solo cuando uso el navegador"),
                    Opcion(
                        "fuera",
                        "También fuera del navegador, encima de otras apps o al desbloquear",
                        (
                            "buscar-app-culpable",
                            "desinstalar-app",
                            "revisar-permisos",
                            "ayuda-celular",
                        ),
                    ),
                ),
            ),
        ),
    ),
)
