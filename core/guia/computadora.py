"""Contenido de la guía: incidentes en la computadora, con Windows o Mac. Ver core/guia/modelo.py.

Los caminos de menú siguen Windows 11 y macOS en español de Latinoamérica, que es el que trae
una Mac comprada en el Perú: «Configuración del Sistema» y no «Ajustes del Sistema». Cada
enlace se leyó en el sitio oficial en la fecha de `VERIFICADO`. Los textos de Seguridad de
Windows y de la ventana de permisos se compararon además con los de Windows 11 instalado.
"""

from core.guia.modelo import (
    AHORA,
    COMPROMISO,
    COMPUTADORA,
    DESPUES,
    EXPOSICION,
    PREVENIR,
    SOSPECHA,
    TODOS,
    Accion,
    Enlace,
    Opcion,
    Pregunta,
    Situacion,
)

VERIFICADO = "2026-12-02"

SITIOS: frozenset[str] = frozenset({
    "support.microsoft.com",
    "support.apple.com",
    "support.google.com",
    "www.nomoreransom.org",
})


def _enlace(texto: str, url: str) -> Enlace:
    return Enlace(texto, url, VERIFICADO)


_GRUPO = frozenset({COMPUTADORA})

# --- Pasos que se repiten ------------------------------------------------------------------

_WIN_APPS = "Abre Inicio y entra a Configuración, Aplicaciones y Aplicaciones instaladas."
_WIN_SEGURIDAD = "Abre Inicio, escribe Seguridad de Windows y ábrela."
_MAC_CONFIG = "Haz clic en la manzana de arriba a la izquierda y elige Configuración del Sistema."
_MAC_VACIAR = "Haz clic en el basurero del Dock y luego en Vaciar, arriba a la derecha."

_CHROME_NOTIFICACIONES = (
    "En Chrome, haz clic en los tres puntos de arriba a la derecha y elige Configuración.",
    "Entra a Privacidad y seguridad, luego a Configuración de sitios y a Notificaciones.",
    "En Pueden enviar notificaciones, busca la página, haz clic en los tres puntos a su lado "
    "y elige Bloquear.",
)
_EDGE_NOTIFICACIONES = (
    "En Edge, haz clic en los tres puntos de arriba a la derecha y elige Configuración.",
    "Entra a Privacidad, búsqueda y servicios, luego a Permisos del sitio y a Todos los sitios.",
    "Abre la página que no reconoces y, en Notificaciones, elige Bloquear.",
)
_SAFARI_NOTIFICACIONES = (
    "En Safari, abre el menú Safari, elige Configuración y entra a Sitios web.",
    "Elige Notificaciones en la lista de la izquierda, busca la página y cámbiala a No permitir.",
)
_CHROME_EXTENSIONES = (
    "En Chrome, haz clic en los tres puntos de arriba a la derecha y elige Extensiones y "
    "luego Administrar extensiones.",
    "En la extensión que no reconozcas, haz clic en Quitar y confirma.",
)
_EDGE_EXTENSIONES = (
    "En Edge, haz clic en el botón Extensiones, junto a la barra de direcciones.",
    "Junto a la extensión que no reconozcas, haz clic en Más acciones y elige Quitar de "
    "Microsoft Edge. Confirma con Quitar.",
)
_SAFARI_EXTENSIONES = (
    "En Safari, abre el menú Safari, elige Configuración y entra a Extensiones.",
    "Selecciona la extensión que no reconozcas y haz clic en Desinstalar.",
)
_CHROME_RESTABLECER = (
    "En Chrome, haz clic en los tres puntos de arriba a la derecha y elige Configuración.",
    "Entra a Restablecer la configuración y elige Restablecer la configuración a los valores "
    "predeterminados originales.",
    "Confirma con Restablecer la configuración.",
)

# --- Enlaces oficiales ---------------------------------------------------------------------

_MS_EXAMEN = _enlace(
    "Guía de Microsoft sobre la protección contra virus y amenazas",
    "https://support.microsoft.com/es-es/windows/protecci%C3%B3n-antivirus-y-contra-amenazas-en-"
    "la-aplicaci%C3%B3n-seguridad-de-windows-1362f4cd-d71a-b52a-0b66-c2820032b65e",
)
_MS_SIN_CONEXION = _enlace(
    "Guía de Microsoft sobre el examen sin conexión",
    "https://support.microsoft.com/es-es/windows/ayudar-a-proteger-mi-equipo-con-microsoft-"
    "defender-sin-conexi%C3%B3n-9306d528-64bf-4668-5b80-ff533f183d6c",
)
_MS_DESINSTALAR = _enlace(
    "Guía de Microsoft para desinstalar programas",
    "https://support.microsoft.com/es-es/windows/desinstalar-o-quitar-aplicaciones-y-programas-"
    "en-windows-4b55f974-2cc6-2d2b-d092-5905080eaf98",
)
_MS_INICIO = _enlace(
    "Guía de Microsoft sobre los programas que se abren al encender",
    "https://support.microsoft.com/es-es/help/4026268/windows-10-change-startup-apps",
)
_MS_ESTAFAS = _enlace(
    "Guía de Microsoft contra las estafas de soporte técnico",
    "https://support.microsoft.com/es-es/windows/protegerse-de-estafas-de-soporte-t%C3%A9cnico-"
    "2ebf91bd-f94c-2a8a-e541-f5c800d18435",
)
_MS_EDGE_NOTIFICACIONES = _enlace(
    "Guía de Microsoft sobre las notificaciones en Edge",
    "https://support.microsoft.com/es-es/microsoft-edge/0c555609-5bf2-479d-a59d-fb30a0b80b2b",
)
_MS_EDGE_EXTENSIONES = _enlace(
    "Guía de Microsoft sobre las extensiones de Edge",
    "https://support.microsoft.com/es-es/microsoft-edge/9c0ec68c-2fbc-2f2c-9ff0-bdc76f46b026",
)
_MS_ACTUALIZAR = _enlace(
    "Guía de Microsoft para actualizar Windows",
    "https://support.microsoft.com/es-es/windows/actualizar-windows-3c5ae7fc-9fb6-9af1-1984-"
    "b5e0412c556a",
)
_MS_COPIA = _enlace(
    "Guía de Microsoft sobre Copias de seguridad de Windows",
    "https://support.microsoft.com/es-es/help/17128",
)
_MS_ONEDRIVE = _enlace(
    "Guía de Microsoft para recuperar archivos con OneDrive",
    "https://support.microsoft.com/es-es/onedrive/how-to-detect-ransomware-and-recover-files-"
    "using-onedrive",
)
_MS_TIPOS = _enlace(
    "Guía de Microsoft sobre los tipos de archivo",
    "https://support.microsoft.com/es-es/windows/extensiones-de-nombre-de-archivo-comunes-en-"
    "windows-da4a4430-8e76-89c5-59f7-1cdbbc75cb01",
)
_MS_CONTACTO = _enlace(
    "Soporte oficial de Microsoft", "https://support.microsoft.com/es-es/contactus"
)
_G_NOTIFICACIONES = _enlace(
    "Ayuda de Google sobre las notificaciones en Chrome",
    "https://support.google.com/chrome/answer/3220216?hl=es-419",
)
_G_EXTENSIONES = _enlace(
    "Ayuda de Google para quitar extensiones de Chrome",
    "https://support.google.com/chrome_webstore/answer/2664769?hl=es-419",
)
_G_PUBLICIDAD = _enlace(
    "Ayuda de Google contra la publicidad y las ventanas no deseadas",
    "https://support.google.com/chrome/answer/2765944?hl=es-419",
)
_G_RESTABLECER = _enlace(
    "Ayuda de Google para restablecer Chrome",
    "https://support.google.com/chrome/answer/3296214?hl=es-419",
)
_G_FILES = _enlace(
    "Ayuda de Google para borrar descargas con Files",
    "https://support.google.com/files/answer/9764708?hl=es-419",
)
_A_SAFARI_NOTIFICACIONES = _enlace(
    "Guía de Apple sobre las notificaciones en Safari",
    "https://support.apple.com/es-mx/guide/safari/sfri40734/mac",
)
_A_SAFARI_EXTENSIONES = _enlace(
    "Guía de Apple sobre las extensiones de Safari",
    "https://support.apple.com/es-mx/guide/safari/sfri32508/mac",
)
_A_DESINSTALAR = _enlace(
    "Guía de Apple para desinstalar apps en la Mac", "https://support.apple.com/es-lamr/102610"
)
_A_INICIO = _enlace(
    "Guía de Apple sobre los elementos de inicio",
    "https://support.apple.com/es-mx/guide/mac-help/mtusr003/mac",
)
_A_PERFILES = _enlace(
    "Guía de Apple sobre los perfiles de configuración",
    "https://support.apple.com/es-mx/guide/mac-help/mh35561/mac",
)
_A_COMPARTIR = _enlace(
    "Guía de Apple para desactivar Compartir pantalla",
    "https://support.apple.com/es-lamr/guide/mac-help/mh11848/mac",
)
_A_GRABACION = _enlace(
    "Guía de Apple sobre el permiso de grabar la pantalla",
    "https://support.apple.com/es-lamr/guide/mac-help/mchld6aa7d23/mac",
)
_A_VENTANAS = _enlace(
    "Guía de Apple contra anuncios y ventanas emergentes", "https://support.apple.com/es-lamr/102524"
)
_A_FORZAR = _enlace(
    "Guía de Apple para forzar el cierre de una app", "https://support.apple.com/es-lamr/102586"
)
_A_ACTUALIZAR = _enlace(
    "Guía de Apple para actualizar macOS", "https://support.apple.com/es-lamr/108382"
)
_A_TIME_MACHINE = _enlace(
    "Guía de Apple sobre Time Machine", "https://support.apple.com/es-lamr/104984"
)
_A_TIPOS = _enlace(
    "Guía de Apple para mostrar el tipo de archivo",
    "https://support.apple.com/es-lamr/guide/mac-help/mchlp2304/mac",
)
_A_BORRAR = _enlace(
    "Guía de Apple para eliminar archivos en la Mac",
    "https://support.apple.com/es-lamr/guide/mac-help/mchlp1093/mac",
)
_A_IPHONE_ARCHIVOS = _enlace(
    "Guía de Apple para eliminar archivos en el iPhone", "https://support.apple.com/es-lamr/104953"
)
_A_IPHONE_NOTIFICACIONES = _enlace(
    "Guía de Apple sobre las notificaciones del iPhone",
    "https://support.apple.com/es-lamr/guide/iphone/iph7c3d96bab/ios",
)
_A_IPHONE_CALENDARIO = _enlace(
    "Guía de Apple para quitar calendarios no deseados", "https://support.apple.com/es-lamr/102444"
)
_A_TERMINAL = _enlace(
    "Guía de Apple sobre el aviso al pegar en Terminal", "https://support.apple.com/es-lamr/127377"
)
_A_CONTACTO = _enlace("Soporte oficial de Apple", "https://support.apple.com/es-lamr/contact")
_NO_MORE_RANSOM = _enlace(
    "No More Ransom, de Europol y la policía de los Países Bajos",
    "https://www.nomoreransom.org/es/index.html",
)

# --- Acciones ------------------------------------------------------------------------------

ACCIONES: tuple[Accion, ...] = (
    Accion(
        id="desconectar-computadora",
        titulo="Desconecta la computadora de internet",
        por_que=(
            "Así el programa dañino o la otra persona ya no recibe órdenes ni se lleva tus "
            "datos. No hace falta apagarla."
        ),
        cuando=AHORA,
        prioridad=10,
        pasos={
            TODOS: (
                "Si está conectada con un cable de red, desconéctalo.",
                "Si es una computadora del trabajo, avisa ahora al área de sistemas.",
            ),
            "windows": (
                "Haz clic en el ícono de wifi o de red, junto a la hora.",
                "Activa Modo avión.",
            ),
            "mac": (
                "Haz clic en el ícono de wifi de la barra de menús, arriba a la derecha.",
                "Desactiva Wi-Fi.",
            ),
        },
    ),
    Accion(
        id="cerrar-acceso-remoto",
        titulo="Saca a la otra persona de tu computadora",
        por_que=(
            "Mientras el programa siga instalado, esa persona puede volver a entrar y usar tu "
            "computadora como si fueras tú."
        ),
        cuando=AHORA,
        prioridad=11,
        pasos={
            TODOS: (
                "Si la conexión sigue abierta, cierra la ventana del programa o pulsa "
                "Desconectar.",
            ),
            "windows": (
                _WIN_APPS,
                "Busca AnyDesk, TeamViewer, RustDesk u otro programa para ver la pantalla que "
                "te hayan pedido instalar.",
                "Haz clic en los tres puntos a su lado y elige Desinstalar.",
                "Si lo abriste sin instalarlo, bórralo de la carpeta Descargas.",
            ),
            "mac": (
                _MAC_CONFIG,
                "Entra a General y luego a Compartir. Desactiva Compartir pantalla y "
                "Administración remota.",
                "Entra a Privacidad y seguridad. En Accesibilidad y en Grabación de audio del "
                "sistema y pantalla, desactiva los programas que no reconozcas.",
                "Abre el Finder, entra a Aplicaciones y arrastra ese programa al basurero del "
                "Dock.",
            ),
        },
        enlaces=(_MS_ESTAFAS, _A_COMPARTIR, _A_GRABACION),
        cuidado="Si alguien te llama sin que lo pidas y quiere entrar a tu computadora, cuelga.",
    ),
    Accion(
        id="cerrar-aviso-falso",
        titulo="Cierra el aviso sin llamar ni pagar",
        por_que=(
            "Los avisos reales de Microsoft nunca traen un número de teléfono. Es una página "
            "que ocupa toda la pantalla para asustarte."
        ),
        cuando=AHORA,
        prioridad=12,
        pasos={
            TODOS: ("No llames al número ni escribas al chat que aparece.",),
            "windows": (
                "Cierra el navegador. Si no puedes con el mouse, pulsa Alt y F4 a la vez.",
                "Si el aviso sigue ahí, reinicia la computadora.",
            ),
            "mac": (
                "Pulsa Opción, Comando y Esc a la vez, elige el navegador y haz clic en "
                "Forzar salida.",
                "Si usas Safari, ábrelo de nuevo con la tecla Mayúsculas presionada, para que "
                "no vuelva a abrir esa página.",
            ),
        },
        enlaces=(_MS_ESTAFAS, _A_FORZAR, _A_VENTANAS),
    ),
    Accion(
        id="no-pagar-rescate",
        titulo="No pagues el rescate ni borres los archivos bloqueados",
        por_que=(
            "Pagar no asegura que te devuelvan los archivos. Para algunos de estos ataques "
            "existen herramientas gratuitas, y necesitan los archivos tal como están."
        ),
        cuando=AHORA,
        prioridad=20,
        pasos={
            TODOS: (
                "No escribas ni pagues a quien te pide dinero.",
                "Toma una foto con tu celular del aviso o de la nota que apareció.",
                "Si tus archivos no abren, no los borres ni borres la nota.",
                "No conectes memorias USB ni discos externos a esta computadora.",
                "Pide a un técnico que busque en No More Ransom si hay una herramienta "
                "gratuita para tu caso.",
            ),
        },
        enlaces=(_NO_MORE_RANSOM,),
        cuidado="Desconfía de quien ofrezca liberar tus archivos a cambio de un pago.",
    ),
    Accion(
        id="borrar-descarga",
        titulo="Borra el archivo sin volver a abrirlo",
        por_que=(
            "Un archivo descargado no hace nada mientras no lo abras. Borrarlo evita que lo "
            "abras por error."
        ),
        cuando=AHORA,
        prioridad=40,
        pasos={
            "windows": (
                "Abre el Explorador de archivos y entra a Descargas.",
                "Haz clic derecho sobre el archivo y elige Eliminar.",
                "Haz clic derecho en la Papelera de reciclaje del escritorio y elige Vaciar "
                "Papelera de reciclaje.",
            ),
            "mac": (
                "Abre el Finder y entra a Descargas.",
                "Arrastra el archivo al basurero del Dock.",
                _MAC_VACIAR,
            ),
            "android": (
                "Abre Files de Google, toca Menú y elige Borrar.",
                "En Borrar archivos descargados, toca Seleccionar archivos, marca el archivo y "
                "muévelo a la papelera.",
                "Para borrarlo del todo, toca Menú, entra a Papelera, elige el archivo y toca "
                "Borrar.",
            ),
            "iphone": (
                "Abre la app Archivos y toca Explorar.",
                "Entra a la ubicación donde está el archivo, casi siempre Descargas.",
                "Mantén presionado el archivo y toca Eliminar.",
                "Para borrarlo del todo, entra a Eliminados recientemente y elimínalo ahí "
                "también.",
            ),
        },
        enlaces=(_A_BORRAR, _G_FILES, _A_IPHONE_ARCHIVOS),
        cuidado="No lo abras para ver qué era.",
    ),
    Accion(
        id="quitar-notificaciones",
        titulo="Quita el permiso de notificaciones a esa página",
        por_que=(
            "Con ese permiso, la página te envía avisos aunque la tengas cerrada. Al quitarlo, "
            "dejan de llegar."
        ),
        cuando=AHORA,
        prioridad=40,
        pasos={
            "windows": _CHROME_NOTIFICACIONES + _EDGE_NOTIFICACIONES,
            "mac": _SAFARI_NOTIFICACIONES + _CHROME_NOTIFICACIONES,
            "android": (
                "Abre Chrome, toca los tres puntos y luego Configuración.",
                "Toca Configuración de sitios y luego Notificaciones.",
                "Toca la página que no reconoces y bloquea sus notificaciones.",
                "Si el aviso trae la opción Anular suscripción, también puedes tocarla.",
            ),
            "iphone": (
                "Abre Configuración y toca Notificaciones.",
                "Debajo de Estilo de notificaciones, toca el nombre de la página y desactiva "
                "Permitir notificaciones.",
                "Si los avisos llegan como eventos del Calendario, abre Calendario y toca "
                "Calendarios.",
                "Toca el botón de información junto al calendario que no reconoces y elige "
                "Cancelar suscripción.",
            ),
        },
        enlaces=(
            _G_NOTIFICACIONES,
            _MS_EDGE_NOTIFICACIONES,
            _A_SAFARI_NOTIFICACIONES,
            _A_IPHONE_NOTIFICACIONES,
            _A_IPHONE_CALENDARIO,
        ),
    ),
    Accion(
        id="revisar-extensiones",
        titulo="Quita las extensiones del navegador que no reconozcas",
        por_que="Una extensión puede ver las páginas que abres y lo que escribes en ellas.",
        cuando=AHORA,
        prioridad=41,
        pasos={
            TODOS: ("Si una extensión no se deja quitar, pide ayuda a un técnico.",),
            "windows": _CHROME_EXTENSIONES + _EDGE_EXTENSIONES,
            "mac": _SAFARI_EXTENSIONES + _CHROME_EXTENSIONES,
        },
        enlaces=(_G_EXTENSIONES, _MS_EDGE_EXTENSIONES, _A_SAFARI_EXTENSIONES),
    ),
    Accion(
        id="analizar-computadora",
        titulo="Analiza la computadora con Seguridad de Windows",
        por_que=(
            "Seguridad de Windows viene incluida y puede encontrar y quitar programas "
            "dañinos. El examen completo revisa todos los archivos."
        ),
        cuando=DESPUES,
        prioridad=40,
        pasos={
            "windows": (
                _WIN_SEGURIDAD,
                "Entra a Protección contra virus y amenazas y luego a Opciones de examen.",
                "Elige Examen completo y haz clic en Examinar ahora. Puede tardar más de una "
                "hora.",
                "Si encuentra amenazas, haz clic en Iniciar acciones.",
            ),
        },
        enlaces=(_MS_EXAMEN,),
        cuidado="Si tu computadora tiene otro antivirus, haz el examen completo con ese.",
    ),
    Accion(
        id="analisis-sin-conexion",
        titulo="Haz el examen sin conexión de Microsoft Defender",
        por_que=(
            "Algunos programas dañinos se esconden mientras Windows está encendido. Este "
            "examen los busca antes de que Windows arranque."
        ),
        cuando=DESPUES,
        prioridad=41,
        pasos={
            "windows": (
                "Guarda lo que tengas abierto, porque la computadora se reiniciará.",
                _WIN_SEGURIDAD,
                "Entra a Protección contra virus y amenazas y luego a Opciones de examen.",
                "Elige «Antivirus de Microsoft Defender (examen sin conexión)» y haz clic en "
                "Examinar ahora.",
                "Tarda unos 15 minutos. Al terminar, Windows vuelve a abrirse solo.",
                "Para ver lo que encontró, abre Seguridad de Windows y entra a Historial de "
                "protección.",
            ),
        },
        enlaces=(_MS_SIN_CONEXION,),
    ),
    Accion(
        id="revisar-programas",
        titulo="Desinstala los programas que no reconozcas",
        por_que=(
            "Un programa dañino puede instalar otros, que siguen funcionando aunque borres el "
            "archivo que abriste."
        ),
        cuando=DESPUES,
        prioridad=42,
        pasos={
            TODOS: (
                "Busca también programas para ver la pantalla a distancia, como AnyDesk o "
                "TeamViewer, si no los instalaste tú.",
                "Si dudas de un programa, no lo toques y pregunta a alguien de confianza.",
            ),
            "windows": (
                _WIN_APPS,
                "En Ordenar por, elige Fecha de instalación para ver primero los más nuevos.",
                "En el que no reconozcas, haz clic en los tres puntos y elige Desinstalar.",
            ),
            "mac": (
                "Abre el Finder y entra a Aplicaciones.",
                "Si el programa trae su propio desinstalador, úsalo.",
                "Si no lo trae, arrastra el programa al basurero del Dock.",
                _MAC_VACIAR,
            ),
        },
        enlaces=(_MS_DESINSTALAR, _A_DESINSTALAR),
    ),
    Accion(
        id="revisar-inicio",
        titulo="Quita los programas que se abren solos al encender",
        por_que=(
            "Así un programa dañino no vuelve a arrancar cada vez que enciendes la computadora."
        ),
        cuando=DESPUES,
        prioridad=43,
        pasos={
            "windows": (
                "Abre Inicio y entra a Configuración, Aplicaciones e Inicio.",
                "Desactiva los programas que no reconozcas.",
            ),
            "mac": (
                _MAC_CONFIG,
                "Entra a General y luego a Elementos de inicio y extensiones.",
                "En Abrir al iniciar sesión, selecciona el que no reconozcas y haz clic en "
                "Eliminar.",
                "Más abajo, desactiva las apps que trabajan en segundo plano y no reconozcas.",
            ),
        },
        enlaces=(_MS_INICIO, _A_INICIO),
    ),
    Accion(
        id="revisar-perfiles",
        titulo="Borra los perfiles que no instalaste",
        por_que=(
            "Un perfil puede cambiar la configuración de la Mac y del navegador sin que lo "
            "notes."
        ),
        cuando=DESPUES,
        prioridad=44,
        pasos={
            "mac": (
                _MAC_CONFIG,
                "Entra a General y luego a Administración de dispositivos.",
                "Si ves un perfil que no instalaste, selecciónalo y haz clic en Eliminar.",
                "Si la Mac es del trabajo o del colegio, pregunta antes a quien la administra.",
            ),
        },
        enlaces=(_A_PERFILES,),
    ),
    Accion(
        id="restablecer-navegador",
        titulo="Devuelve el navegador a su configuración original",
        por_que=(
            "Algunos programas cambian la página de inicio o el buscador para mostrarte "
            "publicidad. Restablecer deshace esos cambios y conserva tus favoritos y claves "
            "guardadas."
        ),
        cuando=DESPUES,
        prioridad=45,
        pasos={
            "windows": _CHROME_RESTABLECER,
            "mac": (
                "Si usas Safari, ciérralo y ábrelo de nuevo con la tecla Mayúsculas "
                "presionada, para que no abra las ventanas anteriores.",
                *_CHROME_RESTABLECER,
            ),
        },
        enlaces=(_G_RESTABLECER, _G_PUBLICIDAD, _A_VENTANAS),
    ),
    Accion(
        id="revisar-otros-equipos",
        titulo="Revisa tus otros equipos con la misma cuenta",
        por_que=(
            "Si el navegador tiene tu cuenta iniciada, la extensión pudo instalarse también "
            "en tus otros equipos."
        ),
        cuando=DESPUES,
        prioridad=46,
        pasos={
            TODOS: (
                "En cada computadora donde uses Chrome o Edge con la misma cuenta, revisa las "
                "extensiones y quita la que no reconozcas.",
            ),
            "mac": (
                "Si en las extensiones de Safari está activado Compartir entre dispositivos, "
                "revisa también tu iPhone, tu iPad y tus otras Mac.",
            ),
        },
        enlaces=(_A_SAFARI_EXTENSIONES,),
    ),
    Accion(
        id="ayuda-especializada",
        titulo="Pide ayuda a un técnico de confianza",
        por_que=(
            "Algunos programas dañinos se esconden bien. Una persona con experiencia puede "
            "revisar a fondo la computadora y recuperar lo que se pueda."
        ),
        cuando=DESPUES,
        prioridad=48,
        pasos={
            TODOS: (
                "Busca un servicio técnico que conozcas o que te recomiende alguien de "
                "confianza.",
                "Cuéntale qué pasó, cuándo pasó y qué pasos ya hiciste.",
                "También puedes escribir al soporte oficial de Microsoft o de Apple desde los "
                "enlaces de abajo.",
                "No llames a números que aparezcan en ventanas, avisos o anuncios.",
            ),
        },
        enlaces=(_MS_CONTACTO, _A_CONTACTO),
        cuidado=(
            "Microsoft no llama sin que lo pidas para arreglar tu computadora, y sus avisos "
            "nunca traen un número de teléfono."
        ),
    ),
    Accion(
        id="recuperar-desde-copia",
        titulo="Recupera tus archivos desde una copia, después de revisar la computadora",
        por_que=(
            "Si la computadora sigue infectada, los archivos que recuperes pueden volver a "
            "bloquearse."
        ),
        cuando=DESPUES,
        prioridad=49,
        pasos={
            TODOS: (
                "Espera a que un técnico revise la computadora antes de conectar tu disco de "
                "copias.",
            ),
            "windows": (
                "Si guardas tus archivos en OneDrive, entra a tu cuenta desde otro equipo. "
                "OneDrive puede devolverlos a como estaban antes del ataque.",
            ),
            "mac": (
                "Si tienes una copia en Time Machine, pide al técnico que la use cuando la "
                "Mac esté revisada.",
            ),
        },
        enlaces=(_MS_ONEDRIVE, _A_TIME_MACHINE),
    ),
    Accion(
        id="actualizar-computadora",
        titulo="Mantén la computadora actualizada",
        por_que=(
            "Las actualizaciones cierran fallas que usan los programas dañinos y renuevan la "
            "protección incluida."
        ),
        cuando=PREVENIR,
        prioridad=70,
        pasos={
            TODOS: (
                "Si desconectaste la computadora, vuelve a conectarla cuando el análisis no "
                "encuentre nada o cuando un técnico la revise.",
            ),
            "windows": (
                "Abre Inicio y entra a Configuración y Windows Update.",
                "Haz clic en Buscar actualizaciones e instala las que aparezcan.",
            ),
            "mac": (
                _MAC_CONFIG,
                "Entra a General y luego a Actualización de software.",
                "Instala la actualización que aparezca.",
            ),
        },
        enlaces=(_MS_ACTUALIZAR, _A_ACTUALIZAR),
    ),
    Accion(
        id="copia-de-seguridad",
        titulo="Guarda una copia de tus archivos fuera de la computadora",
        por_que=(
            "Con una copia aparte, un ataque que bloquee tus archivos no te deja sin nada."
        ),
        cuando=PREVENIR,
        prioridad=71,
        pasos={
            TODOS: (
                "Si tus archivos se bloquearon o la computadora pudo tener un programa dañino, "
                "haz la copia solo después de que un técnico la revise.",
                "Si usas un disco externo, desconéctalo cuando termine la copia. Así un "
                "ataque no lo alcanza.",
            ),
            "windows": (
                "Abre Inicio, escribe Copias de seguridad de Windows y ábrela.",
                "Activa las carpetas que quieras guardar, como Documentos e Imágenes, y haz "
                "clic en Copia de seguridad.",
                "La copia se guarda en OneDrive. La cuenta gratuita tiene 5 GB.",
            ),
            "mac": (
                "Conecta un disco externo.",
                _MAC_CONFIG,
                "Entra a General y luego a Time Machine.",
                "Haz clic en Agregar disco de respaldo, elige el disco y haz clic en "
                "Configurar disco.",
            ),
        },
        enlaces=(_MS_COPIA, _A_TIME_MACHINE),
    ),
    Accion(
        id="mostrar-tipo-archivo",
        titulo="Haz que la computadora muestre el tipo de cada archivo",
        por_que=(
            "Así ves si un archivo que dice ser una factura es en realidad un programa, como "
            "«factura.pdf.exe»."
        ),
        cuando=PREVENIR,
        prioridad=72,
        pasos={
            "windows": (
                "Abre el Explorador de archivos.",
                "Haz clic en Ver, luego en Mostrar y activa Extensiones de nombre de archivo.",
                "Si esperabas un documento, desconfía de los que terminan en .exe, .msi o .bat.",
            ),
            "mac": (
                "En el Finder, abre el menú Finder y elige Configuración.",
                "Entra a Avanzado y activa Mostrar todas las extensiones de los archivos.",
                "Si esperabas un documento, desconfía de los que terminan en .dmg, .pkg o .app.",
            ),
        },
        enlaces=(_MS_TIPOS, _A_TIPOS),
    ),
    Accion(
        id="no-pegar-comandos",
        titulo="No pegues textos que te pida una página",
        por_que=(
            "Ninguna verificación real te pide abrir Ejecutar, PowerShell o Terminal y pegar "
            "algo. Si una página lo pide, es una trampa."
        ),
        cuando=PREVENIR,
        prioridad=73,
        pasos={
            TODOS: (
                "Si una página te pide pulsar teclas y pegar un texto para seguir, ciérrala.",
            ),
            "mac": (
                "Si Terminal te avisa que lo que pegas puede ser dañino, no lo pegues. Ese "
                "aviso no significa que tu Mac sufrió daño.",
            ),
        },
        enlaces=(_A_TERMINAL,),
    ),
)

# --- Preguntas que se repiten --------------------------------------------------------------

_BANCO = Pregunta(
    "banco",
    "¿Entras a tu banco por internet desde esta computadora?",
    (
        Opcion("si", "Sí", ("llamar-al-banco", "vigilar-movimientos")),
        Opcion("no", "No"),
        Opcion("no-se", "No estoy seguro", ("llamar-al-banco", "vigilar-movimientos")),
    ),
    ayuda=(
        "Un programa dañino puede ver lo que escribes. Avisa a tu banco para que vigile tu "
        "cuenta."
    ),
)


def _permisos(siguiente: str | None) -> Pregunta:
    """La ventana que pide permiso para hacer cambios: con ella el programa llega más hondo."""
    return Pregunta(
        "permisos",
        "¿Apareció una ventana que pedía permiso para hacer cambios en la computadora, y "
        "aceptaste?",
        (
            Opcion(
                "si",
                "Sí, acepté o escribí la contraseña de la computadora",
                ("analisis-sin-conexion", "ayuda-especializada"),
                siguiente=siguiente,
            ),
            Opcion("no", "No apareció o no acepté", siguiente=siguiente),
            Opcion(
                "no-se",
                "No estoy seguro",
                ("analisis-sin-conexion", "ayuda-especializada"),
                siguiente=siguiente,
            ),
        ),
        ayuda=(
            "En Windows dice «¿Quieres permitir que esta aplicación haga cambios en el "
            "dispositivo?». En Mac te pide la contraseña con la que entras a la computadora."
        ),
    )


def _que_hiciste(texto: str) -> Pregunta:
    """Qué pasó después de hacer clic en un enlace o un aviso."""
    return Pregunta(
        "enlace",
        texto,
        (
            Opcion("no", "No"),
            Opcion("nada", "Sí, pero cerré la página sin escribir nada"),
            Opcion(
                "clave",
                "Sí, y escribí una clave",
                ("cambiar-claves", "cerrar-sesiones", "activar-dos-pasos"),
                EXPOSICION,
            ),
            Opcion(
                "banco",
                "Sí, y escribí datos de mi tarjeta o de mi banco",
                ("llamar-al-banco", "cambiar-claves", "vigilar-movimientos"),
                EXPOSICION,
            ),
            Opcion(
                "descarga",
                "Sí, y se descargó otro archivo",
                ("borrar-descarga", "analizar-computadora"),
            ),
        ),
    )


# Lo que hace falta cuando un programa dañino pudo correr en la computadora.
_PROGRAMA_DANINO = (
    "desconectar-computadora",
    "cambiar-claves",
    "cerrar-sesiones",
    "revisar-extensiones",
    "analizar-computadora",
    "revisar-programas",
    "revisar-inicio",
    "revisar-perfiles",
    "activar-dos-pasos",
    "actualizar-computadora",
)

# --- Situaciones ---------------------------------------------------------------------------

SITUACIONES: tuple[Situacion, ...] = (
    Situacion(
        id="descargue-un-archivo",
        titulo="Descargué un archivo, pero no lo abrí",
        grupos=_GRUPO,
        orden=20,
        gravedad=SOSPECHA,
        acciones=("borrar-descarga", "mostrar-tipo-archivo"),
        resumen=(
            "Un archivo descargado no hace nada mientras no lo abras. Si ya lo abriste, vuelve "
            "atrás y elige la opción del documento o la del programa."
        ),
    ),
    Situacion(
        id="abri-un-documento",
        titulo="Abrí un documento PDF, Word o Excel sospechoso",
        grupos=_GRUPO,
        orden=21,
        gravedad=SOSPECHA,
        acciones=("borrar-descarga", "mostrar-tipo-archivo"),
        resumen=(
            "Abrir un documento casi nunca basta para dañar la computadora. El riesgo está en "
            "los botones que te pide pulsar y en los enlaces que trae."
        ),
        primera="macros",
        preguntas=(
            Pregunta(
                "macros",
                "¿El documento te pidió pulsar un botón para ver su contenido, y lo pulsaste?",
                (
                    Opcion("pdf", "Era un PDF", siguiente="enlace"),
                    Opcion("no", "No pulsé ningún botón", siguiente="enlace"),
                    Opcion(
                        "edicion",
                        "Solo pulsé «Habilitar edición»",
                        ("analizar-computadora",),
                        siguiente="enlace",
                    ),
                    Opcion(
                        "contenido",
                        "Pulsé «Habilitar contenido» o «Habilitar macros»",
                        _PROGRAMA_DANINO + ("analisis-sin-conexion",),
                        COMPROMISO,
                        siguiente="banco",
                    ),
                    Opcion(
                        "no-se",
                        "No estoy seguro",
                        ("analizar-computadora", "revisar-programas"),
                        siguiente="enlace",
                    ),
                ),
                ayuda=(
                    "En Word y Excel aparece en una barra amarilla arriba del documento. Los "
                    "documentos dañinos inventan excusas, como «el contenido está protegido», "
                    "para que la pulses."
                ),
            ),
            _que_hiciste("¿Hiciste clic en un enlace o un botón dentro del documento?"),
            _BANCO,
        ),
    ),
    Situacion(
        id="abri-un-programa",
        titulo="Abrí o instalé un programa desconocido",
        grupos=_GRUPO,
        orden=22,
        gravedad=COMPROMISO,
        acciones=_PROGRAMA_DANINO + ("mostrar-tipo-archivo",),
        resumen=(
            "En Windows suelen terminar en .exe, .msi o .bat, y en Mac en .dmg, .pkg o .app. "
            "Un programa así pudo leer las claves guardadas en tu navegador, aunque no notes "
            "nada raro."
        ),
        primera="permisos",
        preguntas=(_permisos("banco"), _BANCO),
    ),
    Situacion(
        id="instale-una-extension",
        titulo="Instalé una extensión sospechosa en el navegador",
        grupos=_GRUPO,
        orden=23,
        gravedad=EXPOSICION,
        acciones=("revisar-extensiones", "cambiar-claves", "cerrar-sesiones", "activar-dos-pasos"),
        resumen=(
            "Una extensión puede ver las páginas que abres y lo que escribes en ellas. Al "
            "quitarla, le cortas ese acceso."
        ),
        primera="origen",
        preguntas=(
            Pregunta(
                "origen",
                "¿Cómo llegó la extensión a tu navegador?",
                (
                    Opcion(
                        "yo",
                        "La instalé yo, desde la tienda o porque una página me lo pidió",
                        siguiente="cuenta",
                    ),
                    Opcion(
                        "sola",
                        "Apareció sola o después de instalar un programa",
                        (
                            "restablecer-navegador",
                            "analizar-computadora",
                            "revisar-programas",
                            "revisar-inicio",
                            "revisar-perfiles",
                        ),
                        COMPROMISO,
                        siguiente="cuenta",
                    ),
                    Opcion(
                        "no-se",
                        "No estoy seguro",
                        ("analizar-computadora", "revisar-programas"),
                        siguiente="cuenta",
                    ),
                ),
            ),
            Pregunta(
                "cuenta",
                "¿Tu navegador tiene iniciada tu cuenta de Google, Microsoft o Apple?",
                (
                    Opcion("si", "Sí", ("revisar-otros-equipos",)),
                    Opcion("no", "No"),
                    Opcion("no-se", "No estoy seguro", ("revisar-otros-equipos",)),
                ),
                ayuda=(
                    "En Chrome y Edge se ve tu foto o tu inicial arriba a la derecha. Safari "
                    "usa tu cuenta de Apple."
                ),
            ),
        ),
    ),
    Situacion(
        id="permiti-notificaciones",
        titulo="Permití notificaciones de una página desconocida",
        grupos=_GRUPO,
        orden=24,
        gravedad=SOSPECHA,
        acciones=("quitar-notificaciones",),
        resumen=(
            "Esa página puede enviarte avisos falsos de virus, premios o pagos, aunque la "
            "tengas cerrada. Los avisos por sí solos no dañan tu computadora."
        ),
        primera="enlace",
        preguntas=(_que_hiciste("¿Hiciste clic en alguno de esos avisos?"),),
    ),
    Situacion(
        id="pegue-un-comando",
        titulo="Copié y pegué un texto que me pidió una página",
        grupos=_GRUPO,
        orden=25,
        gravedad=SOSPECHA,
        acciones=("no-pegar-comandos",),
        resumen=(
            "Algunas páginas falsas piden pulsar teclas y pegar un texto para «verificar que no "
            "eres un robot». Ese texto es una orden que instala un programa dañino."
        ),
        primera="ejecutaste",
        preguntas=(
            Pregunta(
                "ejecutaste",
                "¿Pegaste el texto en Ejecutar, PowerShell, Símbolo del sistema o Terminal y "
                "pulsaste Enter?",
                (
                    Opcion("no", "No, me detuve antes"),
                    Opcion(
                        "si",
                        "Sí",
                        _PROGRAMA_DANINO + ("analisis-sin-conexion", "ayuda-especializada"),
                        COMPROMISO,
                        siguiente="banco",
                    ),
                    Opcion(
                        "no-se",
                        "No estoy seguro",
                        _PROGRAMA_DANINO + ("analisis-sin-conexion", "ayuda-especializada"),
                        COMPROMISO,
                        siguiente="banco",
                    ),
                ),
                ayuda=(
                    "En Windows suelen pedirte pulsar la tecla de Windows y la R, luego Ctrl y "
                    "V, y al final Enter. En Mac, abrir Terminal y pegar."
                ),
            ),
            _BANCO,
        ),
    ),
    Situacion(
        id="acceso-remoto",
        titulo="Dejé entrar a alguien a mi computadora con AnyDesk, TeamViewer u otro programa",
        grupos=_GRUPO,
        orden=26,
        gravedad=COMPROMISO,
        acciones=(
            "desconectar-computadora",
            "cerrar-acceso-remoto",
            "cambiar-claves",
            "cerrar-sesiones",
            "analizar-computadora",
            "revisar-programas",
            "revisar-inicio",
            "activar-dos-pasos",
            "guardar-pruebas",
            "denunciar",
            "actualizar-computadora",
        ),
        resumen=(
            "Quien entra así ve tu pantalla y puede usar tu computadora como si fueras tú. "
            "Suele decir que llama de tu banco o de soporte técnico."
        ),
        primera="pago",
        preguntas=(
            Pregunta(
                "pago",
                "Mientras estaba conectado, ¿entraste a tu banco, hiciste un pago o le diste "
                "un código?",
                (
                    Opcion(
                        "si",
                        "Sí",
                        ("llamar-al-banco", "vigilar-movimientos"),
                        siguiente="permisos",
                    ),
                    Opcion("no", "No", siguiente="permisos"),
                    Opcion(
                        "no-se",
                        "No estoy seguro",
                        ("llamar-al-banco", "vigilar-movimientos"),
                        siguiente="permisos",
                    ),
                ),
            ),
            _permisos(None),
        ),
    ),
    Situacion(
        id="publicidad-extrana",
        titulo="Mi computadora muestra publicidad o ventanas extrañas",
        grupos=_GRUPO,
        orden=27,
        gravedad=SOSPECHA,
        acciones=("actualizar-computadora",),
        resumen=(
            "Casi siempre viene de un permiso de notificaciones, de una extensión o de un "
            "programa que se instaló junto con otro. Según dónde aparezca, se quita distinto."
        ),
        primera="donde",
        preguntas=(
            Pregunta(
                "donde",
                "¿Qué ves?",
                (
                    Opcion(
                        "avisos",
                        "Avisos en una esquina de la pantalla con el nombre de una página",
                        ("quitar-notificaciones",),
                    ),
                    Opcion(
                        "navegador",
                        "Anuncios, pestañas que se abren solas o un buscador que no elegí",
                        (
                            "revisar-extensiones",
                            "restablecer-navegador",
                            "analizar-computadora",
                            "revisar-programas",
                            "revisar-perfiles",
                        ),
                    ),
                    Opcion(
                        "fuera",
                        "Ventanas o anuncios fuera del navegador, aunque esté cerrado",
                        (
                            "analizar-computadora",
                            "analisis-sin-conexion",
                            "revisar-programas",
                            "revisar-inicio",
                            "revisar-perfiles",
                        ),
                    ),
                    Opcion(
                        "virus",
                        "Un aviso de virus o de la policía que pide llamar a un número o pagar",
                        ("cerrar-aviso-falso",),
                        siguiente="llamaste",
                    ),
                ),
            ),
            Pregunta(
                "llamaste",
                "¿Llamaste al número o seguiste sus instrucciones?",
                (
                    Opcion("no", "No"),
                    Opcion("llame", "Llamé, pero no les di acceso ni pagué"),
                    Opcion(
                        "acceso",
                        "Les dejé entrar a mi computadora",
                        (
                            "desconectar-computadora",
                            "cerrar-acceso-remoto",
                            "cambiar-claves",
                            "cerrar-sesiones",
                            "analizar-computadora",
                            "revisar-programas",
                            "revisar-inicio",
                            "guardar-pruebas",
                            "denunciar",
                        ),
                        COMPROMISO,
                        siguiente="pago",
                    ),
                    Opcion(
                        "pague",
                        "Les pagué o les di datos de mi tarjeta, sin dejarlos entrar",
                        ("llamar-al-banco", "vigilar-movimientos", "guardar-pruebas", "denunciar"),
                        EXPOSICION,
                    ),
                ),
            ),
            Pregunta(
                "pago",
                "¿También les pagaste o les diste datos de tu tarjeta o de tu banco?",
                (
                    Opcion("si", "Sí", ("llamar-al-banco", "vigilar-movimientos")),
                    Opcion("no", "No"),
                    Opcion("no-se", "No estoy seguro", ("llamar-al-banco", "vigilar-movimientos")),
                ),
            ),
        ),
    ),
    Situacion(
        id="alguien-controla",
        titulo="Siento que alguien controla mi computadora",
        grupos=_GRUPO,
        orden=28,
        gravedad=SOSPECHA,
        acciones=("actualizar-computadora",),
        resumen=(
            "Si ves el mouse moverse solo o cambios que no hiciste, actúa como si alguien "
            "hubiera entrado. Si solo va lenta, lo más probable es que sea otra cosa."
        ),
        primera="senal",
        preguntas=(
            Pregunta(
                "senal",
                "¿Qué notaste?",
                (
                    Opcion(
                        "mouse",
                        "El mouse se mueve solo o se abren programas sin que toque nada",
                        (
                            "desconectar-computadora",
                            "cerrar-acceso-remoto",
                            "cambiar-claves",
                            "cerrar-sesiones",
                            "analizar-computadora",
                            "analisis-sin-conexion",
                            "revisar-programas",
                            "revisar-inicio",
                            "ayuda-especializada",
                        ),
                        COMPROMISO,
                        siguiente="banco",
                    ),
                    Opcion(
                        "cuentas",
                        "Mis cuentas muestran mensajes, compras o cambios que no hice",
                        (
                            "cambiar-claves",
                            "cerrar-sesiones",
                            "activar-dos-pasos",
                            "avisar-contactos",
                            "revisar-extensiones",
                            "analizar-computadora",
                            "revisar-programas",
                            "revisar-inicio",
                        ),
                        COMPROMISO,
                        siguiente="banco",
                    ),
                    Opcion(
                        "lenta",
                        "Va lenta o hace cosas raras, pero no veo a nadie usarla",
                        (
                            "analizar-computadora",
                            "revisar-programas",
                            "revisar-inicio",
                            "revisar-extensiones",
                        ),
                        siguiente="remoto",
                    ),
                ),
            ),
            _BANCO,
            Pregunta(
                "remoto",
                "¿Alguien te pidió alguna vez instalar un programa para ver tu pantalla, como "
                "AnyDesk o TeamViewer?",
                (
                    Opcion(
                        "si",
                        "Sí",
                        ("cerrar-acceso-remoto", "cambiar-claves", "cerrar-sesiones"),
                        COMPROMISO,
                    ),
                    Opcion("no", "No"),
                    Opcion("no-se", "No estoy seguro", ("cerrar-acceso-remoto",)),
                ),
            ),
        ),
    ),
    Situacion(
        id="archivos-bloqueados",
        titulo="Mis archivos están bloqueados y me piden un pago",
        grupos=_GRUPO,
        orden=29,
        gravedad=SOSPECHA,
        acciones=("no-pagar-rescate",),
        resumen=(
            "Si tus archivos cambiaron de nombre, no abren y apareció una nota que pide "
            "dinero, alguien los bloqueó. Si el aviso solo sale en el navegador y tus archivos "
            "abren bien, es un aviso falso."
        ),
        primera="abren",
        preguntas=(
            Pregunta(
                "abren",
                "¿Tus archivos abren?",
                (
                    Opcion(
                        "no",
                        "No abren, o tienen otro nombre o terminación",
                        (
                            "desconectar-computadora",
                            "cambiar-claves",
                            "cerrar-sesiones",
                            "ayuda-especializada",
                            "guardar-pruebas",
                            "denunciar",
                            "copia-de-seguridad",
                            "actualizar-computadora",
                        ),
                        COMPROMISO,
                        siguiente="copia",
                    ),
                    Opcion(
                        "si",
                        "Sí abren, y el aviso solo sale en el navegador",
                        ("cerrar-aviso-falso",),
                    ),
                    Opcion(
                        "no-se",
                        "No estoy seguro",
                        (
                            "desconectar-computadora",
                            "ayuda-especializada",
                            "guardar-pruebas",
                            "copia-de-seguridad",
                        ),
                        siguiente="copia",
                    ),
                ),
            ),
            Pregunta(
                "copia",
                "¿Tienes una copia de tus archivos en un disco externo, OneDrive o iCloud?",
                (
                    Opcion("si", "Sí", ("recuperar-desde-copia",)),
                    Opcion("no", "No"),
                    Opcion("no-se", "No estoy seguro", ("recuperar-desde-copia",)),
                ),
            ),
        ),
    ),
)
