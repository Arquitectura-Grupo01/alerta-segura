"""Contenido de la guía que vale para la computadora y el celular. Ver core/guia/modelo.py.

Cuentas, dinero, códigos QR, WhatsApp, pruebas y denuncia. Cada enlace se leyó en el sitio
oficial en la fecha de `VERIFICADO`. Quedan fuera porque no se pudieron verificar los teléfonos
de la DIVINDAT, de INDECOPI y de la SBS, y las páginas de ayuda de Facebook e Instagram, que no
se dejaron leer. Plin no tiene un canal de reclamos propio, porque el reclamo lo atiende el banco.
"""

from core.guia.modelo import (
    AHORA,
    CELULAR,
    COMPROMISO,
    COMPUTADORA,
    DESPUES,
    EXPOSICION,
    PREVENIR,
    SOSPECHA,
    Accion,
    Canal,
    Enlace,
    Opcion,
    Pregunta,
    Situacion,
)

VERIFICADO = "2026-12-02"
TODOS_LOS_EQUIPOS = frozenset({COMPUTADORA, CELULAR})


def _enlace(texto: str, url: str) -> Enlace:
    return Enlace(texto, url, VERIFICADO)


SITIOS: frozenset[str] = frozenset({
    "www.gob.pe",
    "enlinea.indecopi.gob.pe",
    "www.osiptel.gob.pe",
    "checatuslineas.osiptel.gob.pe",
    "www.yape.com.pe",
    "plin.pe",
    "faq.whatsapp.com",
    "support.google.com",
    "support.apple.com",
    "support.microsoft.com",
})

# --- Enlaces oficiales --------------------------------------------------------------------

YAPE_CONTACTO = _enlace(
    "WhatsApp oficial de Yape, en su centro de ayuda",
    "https://www.yape.com.pe/preguntas-frecuentes/temas-urgentes/"
    "cual-es-el-numero-de-contacto-de-yape",
)
YAPE_NO_RECONOZCO = _enlace(
    "Ayuda de Yape si no reconoces una operación",
    "https://www.yape.com.pe/preguntas-frecuentes/in-app/no-reconozco-una-operacion",
)
PLIN = _enlace("Bancos y cajas donde funciona Plin", "https://plin.pe/")
INDECOPI = _enlace("Reclama Virtual de INDECOPI", "https://enlinea.indecopi.gob.pe/reclamavirtual/")
CUD_INFORMATICOS = _enlace(
    "Denunciar delitos informáticos en el Ministerio del Interior",
    "https://www.gob.pe/114031-central-unica-de-denuncias-cud-denunciar-delitos-informaticos",
)
MINISTERIO_PUBLICO = _enlace(
    "Denuncia por internet en el Ministerio Público",
    "https://www.gob.pe/11324-presentar-denuncia-ante-el-ministerio-publico",
)
PNP = _enlace("Página oficial de la Policía Nacional", "https://www.gob.pe/pnp")
SBS_CONSULTAS = _enlace(
    "Consultas a la SBS sobre bancos y cajas",
    "https://www.gob.pe/635-consultar-a-la-sbs-sobre-los-servicios-de-las-empresas-del-"
    "sistema-financiero-de-seguros-y-afp",
)
SBS_DEUDAS = _enlace(
    "Reporte de deudas de la SBS",
    "https://www.gob.pe/576-acceder-a-reporte-de-deuda-en-el-sistema-financiero",
)
OSIPTEL_SIN_SERVICIO = _enlace(
    "OSIPTEL explica qué hacer si te quedaste sin servicio",
    "https://www.osiptel.gob.pe/portal-del-usuario/preguntas-frecuentes/"
    "te-quedaste-sin-servicio-y-no-sabes-que-ocurrio/",
)
OSIPTEL_LINEAS = _enlace(
    "Checa tus líneas, de OSIPTEL", "https://checatuslineas.osiptel.gob.pe/"
)
WHATSAPP_RECUPERAR = _enlace(
    "Ayuda de WhatsApp para recuperar una cuenta",
    "https://faq.whatsapp.com/1131652977717250?locale=es_LA",
)
WHATSAPP_DOS_PASOS = _enlace(
    "Ayuda de WhatsApp sobre la verificación en dos pasos",
    "https://faq.whatsapp.com/1278661612895630?locale=es_LA",
)
WHATSAPP_DISPOSITIVOS = _enlace(
    "Ayuda de WhatsApp sobre dispositivos vinculados",
    "https://faq.whatsapp.com/1428782138011916/?locale=es_LA",
)
GOOGLE_HACKEADA = _enlace(
    "Ayuda de Google si alguien entró a tu cuenta",
    "https://support.google.com/accounts/answer/6294825?hl=es-419",
)
GOOGLE_RECUPERAR = _enlace(
    "Ayuda de Google para recuperar tu cuenta",
    "https://support.google.com/accounts/answer/7682439?hl=es-419",
)
GOOGLE_DISPOSITIVOS = _enlace(
    "Ayuda de Google sobre los dispositivos con tu cuenta",
    "https://support.google.com/accounts/answer/3067630?hl=es-419",
)
GOOGLE_DOS_PASOS = _enlace(
    "Ayuda de Google sobre la verificación en 2 pasos",
    "https://support.google.com/accounts/answer/185839?hl=es-419",
)
MICROSOFT_HACKEADA = _enlace(
    "Ayuda de Microsoft si alguien entró a tu cuenta",
    "https://support.microsoft.com/es-es/accounts-billing/manage/"
    "how-to-recover-a-hacked-or-compromised-microsoft-account",
)
MICROSOFT_SESIONES = _enlace(
    "Ayuda de Microsoft para cerrar la sesión en todas partes",
    "https://support.microsoft.com/es-es/accounts-billing/manage/"
    "how-to-sign-out-of-your-microsoft-account-everywhere",
)
MICROSOFT_DOS_PASOS = _enlace(
    "Ayuda de Microsoft sobre la verificación en dos pasos",
    "https://support.microsoft.com/es-es/accounts-billing/security/"
    "how-to-use-two-step-verification-with-your-microsoft-account",
)
APPLE_EN_RIESGO = _enlace(
    "Ayuda de Apple si tu cuenta está en riesgo", "https://support.apple.com/es-lamr/102560"
)
APPLE_DISPOSITIVOS = _enlace(
    "Ayuda de Apple sobre los dispositivos con tu cuenta", "https://support.apple.com/es-lamr/102649"
)
APPLE_DOS_FACTORES = _enlace(
    "Ayuda de Apple sobre la autenticación de dos factores", "https://support.apple.com/es-lamr/102660"
)
APPLE_ENGANOS = _enlace(
    "Ayuda de Apple para reconocer mensajes y llamadas falsas", "https://support.apple.com/es-lamr/102568"
)

# --- Acciones -----------------------------------------------------------------------------

ACCIONES: tuple[Accion, ...] = (
    Accion(
        id="no-responder",
        titulo="Deja de responder y no sigas sus instrucciones",
        por_que="Quien te engañó suele volver con otra excusa para pedirte más datos o más "
        "dinero.",
        cuando=AHORA,
        prioridad=10,
        pasos={
            "todos": (
                "No contestes el mensaje ni la llamada. Si te llaman diciendo que son del "
                "banco, cuelga y llama tú al número de tu tarjeta.",
                "No abras más enlaces del mismo mensaje.",
                "No borres la conversación. La necesitas como prueba.",
                "Cuando tengas las capturas, bloquea el número o el perfil.",
            ),
        },
    ),
    Accion(
        id="cerrar-pagina",
        titulo="Cierra la página sin escribir nada",
        por_que="Mientras siga abierta, la página puede insistir con avisos falsos para que "
        "escribas o instales algo.",
        cuando=AHORA,
        prioridad=10,
        pasos={
            "todos": (
                "Cierra la pestaña donde se abrió la página.",
                "Si aparece un aviso de virus, de premio o de bloqueo, no toques sus botones. "
                "Suelen ser trampas para que escribas o instales algo.",
                "Si la página no te deja salir, cierra el navegador completo.",
            ),
            "windows": ("Para cerrar la pestaña, presiona a la vez Ctrl y W.",),
            "mac": ("Para cerrar la pestaña, presiona a la vez Comando y W.",),
            "android": (
                "En Chrome, toca el cuadrado con el número de pestañas y cierra esa pestaña.",
            ),
            "iphone": (
                "En Safari, mantén presionado el botón de pestañas y toca Cerrar esta pestaña.",
            ),
        },
    ),
    Accion(
        id="revisar-dispositivos-whatsapp",
        titulo="Cierra tu WhatsApp en los dispositivos que no reconoces",
        por_que="Si escaneaste un QR que te pidieron, otra persona pudo abrir tu WhatsApp en su "
        "computadora y leer tus chats sin que lo notes.",
        cuando=AHORA,
        prioridad=10,
        pasos={
            "todos": (
                "En tu celular, abre WhatsApp y entra a Dispositivos vinculados.",
                "Toca cada dispositivo que no reconozcas y luego Cerrar sesión.",
                "Si no usas WhatsApp en la computadora, cierra todos.",
            ),
            "android": ("En Android, Dispositivos vinculados está en el menú de los tres puntos.",),
            "iphone": (
                "En iPhone, Dispositivos vinculados está en Configuración. En algunas versiones "
                "esa pestaña se llama Tú.",
            ),
        },
        enlaces=(WHATSAPP_DISPOSITIVOS,),
    ),
    Accion(
        id="llamar-al-banco",
        titulo="Llama a tu banco y pide que bloqueen tu tarjeta y tu acceso",
        por_que="El banco puede bloquear tu tarjeta y tu banca por internet, y a veces detener "
        "una operación si le avisas rápido.",
        cuando=AHORA,
        prioridad=20,
        pasos={
            "todos": (
                "Busca el número en el reverso de tu tarjeta o en la app oficial de tu banco. "
                "Nunca uses el número que vino en el mensaje o en la llamada.",
                "Si la app de tu banco tiene la opción de bloquear la tarjeta, úsala mientras "
                "esperas.",
                "Si pusiste tu celular en modo avión, llama desde otro teléfono.",
                "Di que fue un fraude y cuenta qué diste o qué pagaste.",
                "Pide que bloqueen tu tarjeta y tu acceso a la banca por internet.",
                "Si hay un cargo o una transferencia que no hiciste, pide que lo registren como "
                "operación no reconocida.",
                "Anota el número de reclamo, la fecha y la hora.",
                "Si tu Yape también está en riesgo, avisa además por su WhatsApp oficial.",
            ),
        },
        enlaces=(YAPE_CONTACTO,),
        cuidado="Nadie del banco necesita tus claves ni los códigos que te llegan por mensaje. "
        "Si te los piden, cuelga.",
    ),
    Accion(
        id="reclamar-yape",
        titulo="Avisa a Yape por su WhatsApp oficial",
        por_que="Yape atiende a toda hora las estafas y las operaciones que no reconoces, y "
        "pide pruebas para revisar cada caso.",
        cuando=AHORA,
        prioridad=20,
        pasos={
            "todos": (
                "Abre el centro de ayuda de Yape con el enlace de abajo. Ahí está su número de "
                "WhatsApp oficial. No uses números que te pasen por chat o por redes.",
                "Escribe que fue una estafa. Ten a mano la fecha, la hora, el monto y el nombre "
                "que te mostró Yape al pagar.",
                "Yape pide capturas de la conversación con quien te engañó. Tómalas antes de "
                "bloquear a esa persona.",
                "Si diste tu clave de Yape o alguien entró a tu cuenta, dilo para que la "
                "protejan.",
                "Pregunta si tu caso puede revisarse con el seguro Dinero más seguro. Para eso "
                "pueden pedirte la denuncia policial.",
            ),
        },
        enlaces=(YAPE_CONTACTO, YAPE_NO_RECONOZCO),
        cuidado="Un yapeo llega al instante. Cuanto antes avises, mejor.",
    ),
    Accion(
        id="reclamar-plin",
        titulo="Reclama el plin en tu banco o caja",
        por_que="Plin funciona dentro de la app de tu banco o caja, así que el reclamo lo "
        "atiende la entidad desde la que enviaste.",
        cuando=AHORA,
        prioridad=20,
        pasos={
            "todos": (
                "Llama a tu banco o caja con el número de tu tarjeta o de su app oficial.",
                "Di que enviaste un plin por una estafa. Da la fecha, la hora, el monto y el "
                "celular al que lo enviaste.",
                "Pide que registren tu reclamo y anota su número.",
                "Si no te responden o no estás de acuerdo con la respuesta, puedes reclamar en "
                "INDECOPI.",
            ),
        },
        enlaces=(PLIN, INDECOPI),
    ),
    Accion(
        id="reclamar-deposito",
        titulo="Avisa al banco de la cuenta donde depositaste",
        por_que="El voucher dice a qué cuenta fue tu dinero. Con ese dato el banco puede "
        "revisar la cuenta y la denuncia tiene por dónde empezar.",
        cuando=AHORA,
        prioridad=22,
        pasos={
            "todos": (
                "Guarda el voucher o la constancia del agente y tómale una foto.",
                "Llama al banco de esa cuenta con el número de su web oficial.",
                "Di que el depósito fue por una estafa y da el número de operación.",
                "Pide un número de reclamo y anótalo.",
            ),
        },
    ),
    Accion(
        id="recuperar-whatsapp",
        titulo="Recupera tu WhatsApp con un código nuevo",
        por_que="Cuando registras tu número otra vez, WhatsApp cierra la sesión de la otra "
        "persona en todos sus dispositivos.",
        cuando=AHORA,
        prioridad=30,
        pasos={
            "todos": (
                "Abre WhatsApp en tu celular y registra tu número otra vez.",
                "Escribe el código de 6 dígitos que te llega por SMS o por llamada.",
                "Si te pide un PIN de verificación en dos pasos que no creaste tú, la otra "
                "persona lo activó. WhatsApp indica esperar 7 días y volver a intentarlo.",
                "Mientras no recuperes la cuenta, avisa a tus contactos por otro medio.",
                "Intenta recuperarla antes de reportarla. Según WhatsApp, reportarla puede "
                "hacer que la bloqueen.",
            ),
        },
        enlaces=(WHATSAPP_RECUPERAR,),
        cuidado="No compartas el código nuevo con nadie, tampoco con un amigo o un familiar "
        "que te lo pida por chat.",
    ),
    Accion(
        id="recuperar-google",
        titulo="Recupera tu cuenta de Google o tu Gmail",
        por_que="Con tu correo se pueden recuperar casi todas tus otras cuentas, por eso va "
        "primero.",
        cuando=AHORA,
        prioridad=30,
        pasos={
            "todos": (
                "Desde un equipo en el que confíes, intenta entrar a tu cuenta.",
                "Si todavía puedes entrar, cambia la clave.",
                "Si no puedes, abre la recuperación de Google desde el enlace de abajo y "
                "responde lo mejor que puedas. Una respuesta equivocada no te saca del "
                "proceso.",
                "Ya dentro, revisa tu número y tu correo de recuperación. Corrige lo que no "
                "pusiste tú.",
                "En Gmail, borra los filtros y el reenvío de correos que no creaste.",
            ),
        },
        enlaces=(GOOGLE_HACKEADA, GOOGLE_RECUPERAR),
        cuidado="Google no atiende la recuperación por teléfono. Si alguien te llama "
        "ofreciéndola, cuelga.",
    ),
    Accion(
        id="recuperar-microsoft",
        titulo="Recupera tu cuenta de Outlook o Hotmail",
        por_que="Con tu correo se pueden recuperar casi todas tus otras cuentas, por eso va "
        "primero.",
        cuando=AHORA,
        prioridad=30,
        pasos={
            "todos": (
                "Si usas una computadora, analízala antes de cambiar la clave, como recomienda "
                "Microsoft.",
                "Si todavía puedes entrar, cambia la clave.",
                "Si no puedes entrar, usa la opción para restablecer la clave que está en la "
                "página de Microsoft del enlace.",
                "Ya dentro, revisa las cuentas conectadas, el reenvío de correos y las "
                "respuestas automáticas. Quita lo que no pusiste tú.",
            ),
        },
        enlaces=(MICROSOFT_HACKEADA,),
    ),
    Accion(
        id="recuperar-apple",
        titulo="Recupera tu cuenta de Apple",
        por_que="Tu cuenta de Apple guarda tus fotos, tus copias de seguridad y la ubicación de "
        "tus equipos.",
        cuando=AHORA,
        prioridad=30,
        pasos={
            "todos": (
                "Cambia la contraseña de tu cuenta de Apple. Si ya no la sabes, restablécela.",
                "Si no puedes entrar ni restablecerla, empieza la recuperación en "
                "iforgot.apple.com. Apple te devuelve el acceso después de un tiempo de "
                "espera.",
                "En account.apple.com, revisa tu correo y tus números de confianza. Corrige lo "
                "que no reconozcas.",
                "Confirma con tu empresa de telefonía que nadie desvía tus SMS a otro número.",
            ),
            "iphone": (
                "En el iPhone, abre Configuración, toca tu nombre y baja hasta la lista de "
                "dispositivos. Toca el que no reconozcas y luego Eliminar de la cuenta.",
            ),
            "mac": (
                "En la Mac, abre Configuración del Sistema, haz clic en tu nombre y revisa la "
                "lista de dispositivos. Quita el que no reconozcas.",
            ),
        },
        enlaces=(APPLE_EN_RIESGO, APPLE_DISPOSITIVOS),
        cuidado="Apple nunca te pide tus códigos de verificación. Si te llaman diciendo que son "
        "de Apple, cuelga.",
    ),
    Accion(
        id="recuperar-red-social",
        titulo="Recupera tu red social desde su propia ayuda",
        por_que="Cada red social tiene su forma de recuperar una cuenta tomada, y solo funciona "
        "desde su app o su web oficial.",
        cuando=AHORA,
        prioridad=30,
        pasos={
            "todos": (
                "Abre la app oficial y toca la opción para recuperar la contraseña o la ayuda "
                "para cuando alguien más entró a tu cuenta.",
                "Si te llegó un correo de un cambio que no hiciste, no uses sus enlaces. Entra "
                "tú mismo a la app y revisa el aviso desde ahí.",
                "Cuando recuperes la cuenta, cambia la clave y revisa tu correo y tu número.",
                "Borra las publicaciones o mensajes que la otra persona envió con tu nombre.",
            ),
        },
        cuidado="Nadie que te escriba por chat puede recuperar tu cuenta a cambio de dinero.",
    ),
    Accion(
        id="cambiar-claves",
        titulo="Cambia tus claves desde un equipo en el que confíes",
        por_que="Si una clave llegó a otra persona, cambiarla deja inútil la que se llevó.",
        cuando=AHORA,
        prioridad=32,
        pasos={
            "todos": (
                "Usa un equipo que no haya tenido nada raro. Si tu celular o tu computadora "
                "pudo quedar afectado, usa otro.",
                "Entra tú mismo a la app oficial o escribe la dirección de la web. No uses el "
                "enlace del mensaje.",
                "Cambia primero la clave de tu correo, porque con él se recuperan las demás. "
                "Después la del banco y las de tus redes.",
                "Si usaste la misma clave en otros sitios, cámbiala también ahí.",
                "Si guardas tus claves en tu cuenta de Google o de Apple, quien entró a esa "
                "cuenta pudo verlas. Cambia también esas.",
                "Usa una clave distinta para cada cuenta. Una frase larga es más fácil de "
                "recordar.",
            ),
        },
        cuidado="No le dictes tu clave nueva a nadie, aunque diga ser del banco o de soporte.",
    ),
    Accion(
        id="cerrar-sesiones",
        titulo="Cierra la sesión en los equipos que no reconoces",
        por_que="Cambiar la clave no siempre saca a quien ya entró. Tu cuenta puede estar "
        "abierta en varios celulares y computadoras a la vez, y todos ven lo mismo.",
        cuando=AHORA,
        prioridad=34,
        pasos={
            "todos": (
                "Hazlo en cada cuenta que pudo quedar expuesta, como tu correo, tus redes y "
                "tu banco.",
                "En tu cuenta de Google o Gmail, abre myaccount.google.com, entra a la "
                "sección de seguridad y luego a tus dispositivos. Elige el que no reconozcas "
                "y toca Salir.",
                "En tu cuenta de Microsoft u Outlook, abre account.microsoft.com, entra a "
                "Seguridad, "
                "busca Cerrar sesión en todas partes y confírmalo. Puede tardar hasta 24 "
                "horas.",
                "En tus redes sociales, busca en la configuración la lista de inicios de sesión y "
                "cierra los que no reconozcas.",
                "En WhatsApp, revisa Dispositivos vinculados.",
                "Tu cuenta de Google o de Apple sincroniza fotos, contactos y claves "
                "guardadas en todos tus equipos. Revisa la lista completa, también la tablet.",
            ),
            "android": (
                "En el celular, abre Ajustes o Configuración, toca Google y luego Administrar "
                "tu Cuenta de Google. En la pestaña de seguridad están tus dispositivos.",
            ),
            "iphone": (
                "En tu cuenta de Apple, abre Configuración, toca tu nombre, toca el dispositivo "
                "que no reconoces y luego Eliminar de la cuenta.",
            ),
            "mac": (
                "En tu cuenta de Apple, abre Configuración del Sistema, haz clic en tu nombre "
                "y quita de la lista el dispositivo que no reconoces.",
            ),
        },
        enlaces=(GOOGLE_DISPOSITIVOS, MICROSOFT_SESIONES, APPLE_DISPOSITIVOS),
    ),
    Accion(
        id="proteger-whatsapp",
        titulo="Activa la verificación en dos pasos de WhatsApp",
        por_que="Con este PIN, nadie puede abrir tu WhatsApp en otro celular aunque consiga el "
        "código que llega por SMS.",
        cuando=AHORA,
        prioridad=36,
        pasos={
            "todos": (
                "Crea un PIN de 6 números que puedas recordar.",
                "Agrega tu correo. Así puedes recuperar el PIN si lo olvidas.",
                "No le des ese PIN a nadie.",
            ),
            "android": (
                "Abre WhatsApp, toca los tres puntos y entra a Ajustes, luego a Cuenta y a "
                "Verificación en dos pasos. Toca Activar.",
            ),
            "iphone": (
                "Abre WhatsApp, toca Configuración o Tú, luego Cuenta y Verificación en dos "
                "pasos. Toca Activar.",
            ),
        },
        enlaces=(WHATSAPP_DOS_PASOS,),
    ),
    Accion(
        id="guardar-pruebas",
        titulo="Guarda las pruebas",
        por_que="Tu banco, Yape y la policía te las van a pedir. Si borras el chat, se pierden.",
        cuando=AHORA,
        prioridad=50,
        pasos={
            "todos": (
                "Toma capturas del chat completo, del número o perfil que te escribió y de la "
                "página falsa.",
                "Anota la fecha, la hora, el monto y el número de operación.",
                "No borres el chat ni bloquees a la persona hasta tener las capturas.",
                "Antes de enviar una captura, tapa tus claves y los códigos que te llegaron.",
            ),
            "windows": (
                "Para tomar una captura, presiona a la vez la tecla Windows, Mayús y S, y elige "
                "la parte de la pantalla.",
            ),
            "mac": ("Para tomar una captura, presiona a la vez Mayúsculas, Comando y 3.",),
            "android": (
                "Para tomar una captura, presiona a la vez el botón de encendido y el de bajar "
                "volumen.",
            ),
            "iphone": (
                "Para tomar una captura, presiona a la vez el botón lateral y el de subir "
                "volumen. Si tu iPhone tiene botón de inicio, presiona el lateral y el de "
                "inicio.",
            ),
        },
    ),
    Accion(
        id="avisar-contactos",
        titulo="Avisa a tu familia y a tus amigos",
        por_que="Quien toma una cuenta suele escribir a tus contactos con tu nombre para "
        "pedirles dinero o códigos.",
        cuando=AHORA,
        prioridad=60,
        pasos={
            "todos": (
                "Avísales por otro medio, como una llamada o desde otra red social.",
                "Diles que no envíen dinero ni códigos a quien les escriba con tu nombre, "
                "aunque parezca urgente.",
                "Si alguien ya pagó, que guarde las capturas y llame a su banco.",
            ),
        },
    ),
    Accion(
        id="activar-dos-pasos",
        titulo="Activa la verificación en dos pasos en tus cuentas",
        por_que="Así una clave robada no basta para entrar. También hace falta un código o una "
        "confirmación en tu celular.",
        cuando=DESPUES,
        prioridad=30,
        pasos={
            "todos": (
                "Empieza por tu correo, porque con él se recuperan las demás cuentas.",
                "En Google, abre myaccount.google.com, entra a la sección de seguridad y "
                "activa la Verificación en 2 pasos.",
                "En Microsoft, abre account.microsoft.com, entra a Seguridad, luego a "
                "Administrar cómo inicio sesión, y activa la verificación en dos pasos.",
                "En tus redes sociales y otras apps, búscala en la configuración, en la parte "
                "de seguridad.",
            ),
            "iphone": (
                "En tu cuenta de Apple, abre Configuración, toca tu nombre y entra a Inicio de "
                "sesión y seguridad. Activa la autenticación de dos factores.",
            ),
            "mac": (
                "En tu cuenta de Apple, abre Configuración del Sistema, haz clic en tu nombre y "
                "entra a Inicio de sesión y seguridad. Activa la autenticación de dos "
                "factores.",
            ),
        },
        enlaces=(GOOGLE_DOS_PASOS, MICROSOFT_DOS_PASOS, APPLE_DOS_FACTORES),
        cuidado="Los códigos que te lleguen son solo para ti. No los compartas con nadie.",
    ),
    Accion(
        id="denunciar",
        titulo="Denuncia lo que pasó",
        por_que="La denuncia sirve para investigar a quien te engañó. El banco o Yape también "
        "pueden pedírtela.",
        cuando=DESPUES,
        prioridad=60,
        pasos={
            "todos": (
                "Para avisar en línea, usa la Central Única de Denuncias del Ministerio del "
                "Interior. Puedes dar tu nombre o no, y al final recibes un código para seguir "
                "el caso.",
                "Para una denuncia penal, preséntala en la web del Ministerio Público con tu "
                "DNI, o acude a una comisaría.",
                "Lleva tus pruebas y el número de reclamo del banco, de Yape o de la empresa.",
                "Si le compraste a una tienda que existe y no te cumplió, reclama también en "
                "INDECOPI.",
            ),
        },
        enlaces=(CUD_INFORMATICOS, MINISTERIO_PUBLICO, INDECOPI),
    ),
    Accion(
        id="vigilar-movimientos",
        titulo="Revisa tus movimientos en los próximos días",
        por_que="Si alguien usa tus datos, lo notarás primero en un cargo o una transferencia "
        "que no hiciste.",
        cuando=DESPUES,
        prioridad=70,
        pasos={
            "todos": (
                "Entra cada día a la app de tu banco y de Yape o Plin, y mira los movimientos "
                "de las próximas semanas.",
                "Activa en la app de tu banco los avisos de cada compra y transferencia.",
                "Fíjate en los correos y SMS que avisan de una clave nueva o de un equipo "
                "nuevo.",
                "Si ves algo que no hiciste, llama al banco con el número de tu tarjeta y "
                "reclama.",
            ),
        },
    ),
    Accion(
        id="vigilar-identidad",
        titulo="Revisa que nadie use tu DNI",
        por_que="Con una foto de tu DNI, otra persona puede intentar sacar una línea de celular "
        "o un crédito a tu nombre.",
        cuando=DESPUES,
        prioridad=70,
        pasos={
            "todos": (
                "En Checa tus líneas de OSIPTEL, mira qué líneas de celular están a tu nombre. "
                "Si hay una que no contrataste, reclama a esa empresa.",
                "En el reporte de deudas de la SBS, revisa si aparece un crédito que no "
                "pediste. Es gratis.",
                "Si encuentras algo, guarda una captura y denuncia.",
                "Si además enviaste una foto o un video de tu cara, cuéntaselo a tu banco.",
            ),
        },
        enlaces=(OSIPTEL_LINEAS, SBS_DEUDAS),
    ),
    Accion(
        id="desconfiar-recuperadores",
        titulo="No pagues a quien ofrezca recuperar tu dinero",
        por_que="Después de una estafa aparecen supuestos abogados, técnicos o funcionarios que "
        "cobran por recuperar lo perdido. Es una segunda estafa.",
        cuando=DESPUES,
        prioridad=72,
        pasos={
            "todos": (
                "Nadie legítimo te cobra por adelantado para devolverte dinero robado.",
                "La policía, tu banco, Yape e INDECOPI no te escriben por redes para pedirte "
                "un pago.",
                "Si alguien te lo ofrece, no respondas y guarda la captura como prueba.",
            ),
        },
        cuidado="Alerta Segura tampoco puede recuperar tu dinero, y nunca te pedirá un pago.",
    ),
    Accion(
        id="analizar-antes",
        titulo="Analiza los enlaces y los QR antes de abrirlos",
        por_que="Revisar un enlace antes de abrirlo te da tiempo de pensar y te muestra las "
        "señales de engaño.",
        cuando=PREVENIR,
        prioridad=70,
        pasos={
            "todos": (
                "Copia el enlace que te llegó y pégalo en el inicio de Alerta Segura.",
                "Si es un QR, tómale una foto o una captura y súbela antes de abrirlo.",
                "Desconfía de los mensajes con prisa, premios, multas o amenazas, aunque usen "
                "el nombre de tu banco.",
                "Si dudas, entra tú mismo a la app oficial o llama al número de tu tarjeta.",
            ),
        },
        enlaces=(APPLE_ENGANOS,),
    ),
)

# --- Preguntas que se repiten en varias situaciones ---------------------------------------

_EN_DINERO = ("llamar-al-banco", "vigilar-movimientos", "denunciar")

QUE_DATOS = Pregunta(
    id="que-datos",
    texto="¿Qué escribiste o entregaste?",
    ayuda="Si fueron varias cosas, elige «Varias de estas o no estoy seguro».",
    opciones=(
        Opcion(
            "clave-banco",
            "La clave de mi banco o de su app",
            ("llamar-al-banco", "cambiar-claves", "vigilar-movimientos", "denunciar"),
            EXPOSICION,
        ),
        Opcion(
            "clave-yape",
            "La clave de Yape",
            ("reclamar-yape", "cambiar-claves", "vigilar-movimientos", "denunciar"),
            EXPOSICION,
        ),
        Opcion(
            "tarjeta",
            "Los datos de mi tarjeta, como el número, la fecha o el código de atrás",
            _EN_DINERO,
            EXPOSICION,
        ),
        Opcion(
            "correo",
            "La clave de mi correo o de una red social",
            ("cambiar-claves", "cerrar-sesiones", "activar-dos-pasos", "avisar-contactos"),
            EXPOSICION,
        ),
        Opcion("codigo", "Un código que me llegó por mensaje", (), EXPOSICION, "de-que-codigo"),
        Opcion(
            "dni",
            "Mi DNI, fotos mías u otros datos personales",
            ("vigilar-identidad", "vigilar-movimientos", "denunciar"),
            EXPOSICION,
        ),
        Opcion(
            "varias",
            "Varias de estas o no estoy seguro",
            (
                "llamar-al-banco",
                "cambiar-claves",
                "cerrar-sesiones",
                "activar-dos-pasos",
                "vigilar-movimientos",
                "vigilar-identidad",
                "denunciar",
            ),
            EXPOSICION,
        ),
    ),
)

DE_QUE_CODIGO = Pregunta(
    id="de-que-codigo",
    texto="¿De qué era el código?",
    ayuda="El mensaje que trajo el código suele decir de dónde viene.",
    opciones=(
        Opcion("banco", "De mi banco o de Plin", _EN_DINERO, COMPROMISO),
        Opcion(
            "yape",
            "De Yape",
            ("reclamar-yape", "vigilar-movimientos", "denunciar"),
            COMPROMISO,
        ),
        Opcion(
            "whatsapp",
            "De WhatsApp",
            (
                "recuperar-whatsapp",
                "revisar-dispositivos-whatsapp",
                "proteger-whatsapp",
                "avisar-contactos",
            ),
            COMPROMISO,
        ),
        Opcion(
            "correo",
            "De mi correo o de una red social",
            ("cambiar-claves", "cerrar-sesiones", "activar-dos-pasos", "avisar-contactos"),
            COMPROMISO,
        ),
        Opcion(
            "no-se",
            "No sé de qué era",
            ("llamar-al-banco", "cambiar-claves", "cerrar-sesiones", "vigilar-movimientos"),
            EXPOSICION,
        ),
    ),
)

COMO_PAGASTE = Pregunta(
    id="como-pagaste",
    texto="¿Cómo pagaste?",
    ayuda="Si pagaste de varias formas, elige la del pago más grande.",
    opciones=(
        Opcion("yape", "Con Yape", ("reclamar-yape",), EXPOSICION, "cuando-pagaste"),
        Opcion("plin", "Con Plin", ("reclamar-plin",), EXPOSICION, "cuando-pagaste"),
        Opcion(
            "transferencia",
            "Con una transferencia desde mi banco",
            ("llamar-al-banco",),
            EXPOSICION,
            "cuando-pagaste",
        ),
        Opcion(
            "tarjeta",
            "Con mi tarjeta en una página o una app",
            ("llamar-al-banco", "vigilar-movimientos"),
            EXPOSICION,
            "cuando-pagaste",
        ),
        Opcion(
            "deposito",
            "Con un depósito en un agente o en el banco",
            ("reclamar-deposito",),
            EXPOSICION,
            "cuando-pagaste",
        ),
        Opcion(
            "otro",
            "De otra forma, como una recarga o con criptomonedas",
            (),
            EXPOSICION,
            "cuando-pagaste",
        ),
    ),
)

CUANDO_PAGASTE = Pregunta(
    id="cuando-pagaste",
    texto="¿Cuándo pagaste?",
    ayuda="Si fue hoy, cada minuto cuenta. Avisa primero y lee el resto después.",
    opciones=(
        Opcion("hoy", "Hoy o hace unas horas"),
        Opcion("antes", "Hace días o más", ("vigilar-movimientos",)),
    ),
)

PREGUNTAS_DATOS = (QUE_DATOS, DE_QUE_CODIGO)
PREGUNTAS_PAGO = (COMO_PAGASTE, CUANDO_PAGASTE)
# Lo que suma «pagué» desde otra situación, para que muestre lo mismo que «Pagué o
# transferí». Sin esto, un pago con criptomonedas o una recarga no mostraba ninguna acción.
_SI_PAGO = ("guardar-pruebas", "denunciar", "desconfiar-recuperadores")

# Lo que se hace con un enlace o un QR que solo se abrió. Las dos situaciones lo comparten, para
# que «solo lo abrí» muestre lo mismo en ambas.
_SOLO_ABRIR = ("cerrar-pagina", "analizar-antes")
# Si instaló algo: en cada equipo se ven solo las acciones que tienen pasos para él.
_INSTALO_EN_CELULAR = (
    "modo-avion",
    "quitar-administrador",
    "quitar-accesibilidad",
    "desinstalar-app",
    "quitar-perfil",
    "analizar-celular",
    "cambiar-claves",
)

# --- Situaciones --------------------------------------------------------------------------

SITUACIONES: tuple[Situacion, ...] = (
    Situacion(
        id="hice-clic",
        titulo="Abrí un enlace sospechoso",
        grupos=TODOS_LOS_EQUIPOS,
        orden=10,
        gravedad=SOSPECHA,
        acciones=_SOLO_ABRIR,
        resumen="Abrir una página casi nunca basta para que te roben. El riesgo está en lo que "
        "escribas, pagues o instales después.",
        primera="despues-del-enlace",
        preguntas=(
            Pregunta(
                id="despues-del-enlace",
                texto="¿Qué pasó después de abrir el enlace?",
                ayuda="Si pasaron varias cosas, elige la que esté más abajo. Al final puedes "
                "ver todas las instrucciones.",
                opciones=(
                    Opcion("nada", "Solo la abrí y la cerré"),
                    Opcion(
                        "notificaciones",
                        "Acepté que me enviara notificaciones",
                        ("quitar-notificaciones",),
                    ),
                    Opcion(
                        "descarga",
                        "Se descargó un archivo, pero no lo abrí",
                        ("borrar-descarga",),
                    ),
                    Opcion("datos", "Escribí datos o claves", (), EXPOSICION, "que-datos"),
                    Opcion("pague", "Pagué algo", _SI_PAGO, EXPOSICION, "como-pagaste"),
                    Opcion(
                        "instale",
                        "Abrí lo que se descargó o instalé algo",
                        (
                            "desconectar-computadora",
                            "borrar-descarga",
                            "analizar-computadora",
                            "revisar-programas",
                            *_INSTALO_EN_CELULAR,
                        ),
                        COMPROMISO,
                    ),
                ),
            ),
            *PREGUNTAS_DATOS,
            *PREGUNTAS_PAGO,
        ),
    ),
    Situacion(
        id="di-mis-datos",
        titulo="Escribí mis claves o mis datos bancarios",
        grupos=TODOS_LOS_EQUIPOS,
        orden=11,
        gravedad=EXPOSICION,
        acciones=("no-responder", "guardar-pruebas", "analizar-antes"),
        resumen="Que alguien tenga tus datos no quiere decir que ya los usó. Si cambias tus "
        "claves y avisas a tu banco ahora, le cierras el paso.",
        primera="que-datos",
        preguntas=PREGUNTAS_DATOS,
    ),
    Situacion(
        id="pague",
        titulo="Pagué o transferí, también por Yape o Plin",
        grupos=TODOS_LOS_EQUIPOS,
        orden=12,
        gravedad=EXPOSICION,
        acciones=(
            "no-responder",
            "guardar-pruebas",
            "denunciar",
            "desconfiar-recuperadores",
            "analizar-antes",
        ),
        resumen="Cuanto antes avises, más posibilidades hay de detener el pago. Alerta Segura "
        "no puede recuperar tu dinero, pero tu banco y la policía sí pueden actuar.",
        primera="como-pagaste",
        preguntas=PREGUNTAS_PAGO,
    ),
    Situacion(
        id="codigo-whatsapp",
        titulo="Compartí el código de verificación de WhatsApp",
        grupos=TODOS_LOS_EQUIPOS,
        orden=13,
        gravedad=EXPOSICION,
        acciones=(
            "no-responder",
            "proteger-whatsapp",
            "guardar-pruebas",
            "avisar-contactos",
            "denunciar",
        ),
        resumen="Con ese código de 6 dígitos otra persona puede abrir tu WhatsApp en su celular "
        "y escribir a tus contactos como si fueras tú. Casi siempre puedes recuperarlo con un "
        "código nuevo.",
        primera="whatsapp-funciona",
        preguntas=(
            Pregunta(
                id="whatsapp-funciona",
                texto="¿Todavía puedes usar tu WhatsApp?",
                opciones=(
                    Opcion(
                        "si",
                        "Sí, funciona normal",
                        ("revisar-dispositivos-whatsapp",),
                        EXPOSICION,
                    ),
                    Opcion("no", "No, me sacó de mi cuenta", ("recuperar-whatsapp",), COMPROMISO),
                    Opcion(
                        "no-se",
                        "No estoy seguro",
                        ("recuperar-whatsapp", "revisar-dispositivos-whatsapp"),
                        EXPOSICION,
                    ),
                ),
            ),
        ),
    ),
    Situacion(
        id="escanee-qr",
        titulo="Escaneé un código QR",
        grupos=TODOS_LOS_EQUIPOS,
        orden=14,
        gravedad=SOSPECHA,
        acciones=_SOLO_ABRIR,
        resumen="Un QR casi siempre es un enlace escrito de otra forma. Pudo aparecer en la "
        "computadora, en un afiche o en un mensaje.",
        primera="despues-del-qr",
        pide_celular=True,
        preguntas=(
            Pregunta(
                id="despues-del-qr",
                texto="¿Qué hiciste después de escanearlo?",
                ayuda="Escanear un QR solo abre lo que tiene adentro. Importa lo que hiciste "
                "después.",
                opciones=(
                    Opcion("solo-abri", "Solo se abrió una página y la cerré"),
                    Opcion("datos", "Escribí datos o claves", (), EXPOSICION, "que-datos"),
                    Opcion(
                        "pague",
                        "Pagué con Yape, Plin u otro medio",
                        _SI_PAGO,
                        EXPOSICION,
                        "como-pagaste",
                    ),
                    Opcion(
                        "instale",
                        "Instalé una app o un perfil",
                        _INSTALO_EN_CELULAR,
                        COMPROMISO,
                    ),
                    Opcion(
                        "whatsapp",
                        "Me pidieron escanearlo desde WhatsApp",
                        ("revisar-dispositivos-whatsapp", "proteger-whatsapp", "avisar-contactos"),
                        COMPROMISO,
                    ),
                ),
            ),
            *PREGUNTAS_DATOS,
            *PREGUNTAS_PAGO,
        ),
    ),
    Situacion(
        id="cuenta-tomada",
        titulo="Alguien entró a mis cuentas",
        grupos=TODOS_LOS_EQUIPOS,
        orden=15,
        gravedad=COMPROMISO,
        acciones=("guardar-pruebas", "denunciar", "analizar-celular", "analizar-computadora"),
        resumen="Recupera primero tu correo, porque con él se recuperan las demás cuentas. "
        "Usa siempre la ayuda oficial de cada empresa.",
        primera="que-cuenta",
        preguntas=(
            Pregunta(
                id="que-cuenta",
                texto="¿A qué cuenta entraron?",
                ayuda="Si fueron varias, elige «Varias o no sé cuál».",
                opciones=(
                    Opcion(
                        "google",
                        "Mi Gmail o mi cuenta de Google",
                        (
                            "recuperar-google",
                            "cambiar-claves",
                            "cerrar-sesiones",
                            "activar-dos-pasos",
                            "avisar-contactos",
                        ),
                    ),
                    Opcion(
                        "microsoft",
                        "Mi Outlook o Hotmail",
                        (
                            "recuperar-microsoft",
                            "cambiar-claves",
                            "cerrar-sesiones",
                            "activar-dos-pasos",
                            "avisar-contactos",
                        ),
                    ),
                    Opcion(
                        "apple",
                        "Mi cuenta de Apple o iCloud",
                        (
                            "recuperar-apple",
                            "cambiar-claves",
                            "cerrar-sesiones",
                            "activar-dos-pasos",
                        ),
                    ),
                    Opcion(
                        "whatsapp",
                        "Mi WhatsApp",
                        (
                            "recuperar-whatsapp",
                            "revisar-dispositivos-whatsapp",
                            "proteger-whatsapp",
                            "avisar-contactos",
                        ),
                    ),
                    Opcion(
                        "redes",
                        "Facebook, Instagram, TikTok u otra red social",
                        (
                            "recuperar-red-social",
                            "cerrar-sesiones",
                            "activar-dos-pasos",
                            "avisar-contactos",
                        ),
                    ),
                    Opcion(
                        "banco",
                        "Mi banco o Plin",
                        ("llamar-al-banco", "cambiar-claves", "vigilar-movimientos"),
                    ),
                    Opcion(
                        "yape",
                        "Mi Yape",
                        ("reclamar-yape", "cambiar-claves", "vigilar-movimientos"),
                    ),
                    Opcion(
                        "varias",
                        "Varias o no sé cuál",
                        (
                            "llamar-al-banco",
                            "cambiar-claves",
                            "cerrar-sesiones",
                            "activar-dos-pasos",
                            "avisar-contactos",
                            "vigilar-movimientos",
                        ),
                    ),
                ),
            ),
        ),
    ),
)

# --- Dónde pedir ayuda o denunciar --------------------------------------------------------

CANALES: tuple[Canal, ...] = (
    Canal(
        "central-de-denuncias",
        "Central Única de Denuncias del Ministerio del Interior",
        "Denuncia en línea estafas y delitos informáticos, con tu nombre o sin él. Al final te "
        "dan un código para seguir el caso.",
        CUD_INFORMATICOS,
    ),
    Canal(
        "policia",
        "Policía Nacional del Perú",
        "Las estafas por internet las investiga la DIVINDAT, su división de delitos de alta "
        "tecnología. También puedes denunciar en cualquier comisaría.",
        PNP,
    ),
    Canal(
        "ministerio-publico",
        "Ministerio Público",
        "Presenta una denuncia penal por internet con tu DNI.",
        MINISTERIO_PUBLICO,
    ),
    Canal(
        "indecopi",
        "INDECOPI",
        "Si una tienda o una empresa no te cumplió, o si tu banco no resolvió tu reclamo.",
        INDECOPI,
    ),
    Canal(
        "sbs",
        "SBS",
        "Te orienta gratis sobre tus derechos frente a un banco o una caja. Una consulta no "
        "reemplaza al reclamo en tu banco.",
        SBS_CONSULTAS,
    ),
    Canal(
        "osiptel",
        "OSIPTEL",
        "Si tu celular se quedó sin señal de pronto o hay líneas a tu nombre que no "
        "contrataste.",
        OSIPTEL_SIN_SERVICIO,
    ),
    Canal(
        "yape",
        "Yape",
        "Su WhatsApp oficial atiende a toda hora las estafas y las operaciones que no "
        "reconoces.",
        YAPE_CONTACTO,
    ),
    Canal(
        "plin",
        "Plin",
        "Funciona dentro de la app de tu banco o caja. El reclamo lo atiende esa entidad.",
        PLIN,
    ),
    Canal(
        "whatsapp",
        "WhatsApp",
        "Su guía oficial para recuperar una cuenta que otra persona tomó.",
        WHATSAPP_RECUPERAR,
    ),
)

# --- Qué guardar como prueba --------------------------------------------------------------

PRUEBAS: tuple[str, ...] = (
    "Capturas del mensaje, del chat completo y de la página falsa.",
    "El número, el correo o el perfil desde donde te escribieron.",
    "La fecha y la hora en que pasó.",
    "El monto, el número de operación y el celular o la cuenta que recibió el dinero, si "
    "pagaste.",
    "El voucher o la constancia, si depositaste en un agente.",
    "El número de reclamo que te dio tu banco, Yape o la empresa.",
    "Antes de enviar una captura, tapa tus claves, los códigos que te llegaron y el número de "
    "tu tarjeta. Deja a la vista solo sus últimos cuatro números.",
    "Una copia fuera del celular, por ejemplo en tu correo, por si lo pierdes o tienes que "
    "borrarlo.",
)
