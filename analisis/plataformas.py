"""Plataformas donde cualquiera publica: qué recurso de terceros abre un enlace.

La buena reputación de Telegram, Google Drive o GitHub no dice nada del grupo, el archivo
o el repositorio que publicó una persona en ellas. Con este registro el analizador sabe
cuándo un enlace lleva a contenido de terceros, para no heredarle la edad ni la
reputación de la plataforma y para explicar qué no se pudo revisar.

El registro es declarativo. Para sumar una plataforma basta con agregar una entrada a
`PLATAFORMAS` con sus dominios y las formas de ruta que llevan a un recurso. La portada y
las páginas propias de la plataforma, como `github.com/login`, no son de terceros.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, unquote

# Tipos de recurso. Son códigos: el texto para la persona está en `motor.explicacion`.
GRUPO_O_CANAL = "grupo_o_canal"
INVITACION_PRIVADA = "invitacion_privada"
CHAT = "chat"
FORMULARIO = "formulario"
ARCHIVO = "archivo"
DOCUMENTO = "documento"
REPOSITORIO = "repositorio"
PERFIL_O_PUBLICACION = "perfil_o_publicacion"
PAGINA_ALOJADA = "pagina_alojada"
PAGINA_DE_ENLACES = "pagina_de_enlaces"
APLICACION = "aplicacion"
# Portada o página de la propia plataforma, como `github.com/login`. No es de terceros.
PAGINA_PROPIA = "pagina_propia"

TIPOS_DE_TERCEROS = frozenset({
    GRUPO_O_CANAL, INVITACION_PRIVADA, CHAT, FORMULARIO, ARCHIVO, DOCUMENTO, REPOSITORIO,
    PERFIL_O_PUBLICACION, PAGINA_ALOJADA, PAGINA_DE_ENLACES, APLICACION,
})

# Tramos de la ruta que se miran. Ninguna forma registrada usa más.
MAX_TRAMOS = 6
MAX_IDENTIFICADOR = 100
# En un patrón de ruta: cualquier tramo que sea solo un número.
NUMERO = "<numero>"
# En un patrón de ruta: un número de teléfono con «+», como en `t.me/+51999999999`.
TELEFONO = "<telefono>"


@dataclass(frozen=True)
class Recurso:
    """Lo que abre un enlace dentro de una plataforma conocida."""

    # Código de la plataforma, como «telegram». Es lo que se guarda.
    clave: str
    # Nombre que ve la persona, como «Telegram».
    plataforma: str
    # Uno de los tipos de arriba.
    tipo: str
    # True si lo publicó alguien en la plataforma y no la plataforma misma.
    de_terceros: bool
    # Nombre del grupo, perfil o usuario que sale en la ruta, en minúsculas. Solo sirve en
    # memoria para buscar marcas: es de una persona y nunca se guarda ni se muestra.
    identificador: str = field(default="", repr=False, compare=False)


@dataclass(frozen=True)
class Ruta:
    """Una forma de ruta de la plataforma y el recurso al que lleva.

    `patron` compara los primeros tramos de la ruta, en minúsculas. Un tramo terminado en
    «*» compara solo su comienzo: «*» vale cualquier tramo y «+*», uno que empieza por
    «+». NUMERO vale un tramo de solo cifras. `dueno` es la posición del tramo que nombra
    a quien lo publicó.
    """

    tipo: str
    patron: tuple[str, ...]
    dueno: int | None = None

    def coincide(self, tramos: list[str]) -> bool:
        if len(tramos) < len(self.patron):
            return False
        return all(
            _tramo_coincide(patron, tramo)
            for patron, tramo in zip(self.patron, tramos[: len(self.patron)], strict=True)
        )


@dataclass(frozen=True)
class Plataforma:
    clave: str
    nombre: str
    # Dominios de la plataforma; cada uno vale también para sus subdominios.
    dominios: tuple[str, ...]
    rutas: tuple[Ruta, ...] = ()
    # Primeros tramos que son páginas de la plataforma, no de una persona.
    propias: frozenset[str] = frozenset()
    # Tipo de cualquier otra ruta que no sea la portada ni una propia. None: es de la
    # plataforma.
    otras: str | None = None
    # Tramo que nombra al dueño en esas otras rutas.
    dueno_otras: int | None = None
    # Tipo de la portada cuando trae parámetros, como `onedrive.live.com/?id=...`.
    portada_con_consulta: str | None = None
    # Cada subdominio es de alguien distinto, como `estafa.netlify.app`.
    subdominios_ajenos: bool = False


def _ruta(tipo: str, *patron: str, dueno: int | None = None) -> Ruta:
    return Ruta(tipo, tuple(patron), dueno)


def _alojamiento(clave: str, nombre: str, *dominios: str) -> Plataforma:
    return Plataforma(clave, nombre, dominios, otras=PAGINA_ALOJADA, subdominios_ajenos=True)


# Webs que dan subdominios a cualquiera. La edad de netlify.app no dice nada de
# estafa.netlify.app, que pudo crearse ayer.
_ALOJAMIENTOS = (
    _alojamiento("000webhost", "000webhost", "000webhostapp.com"),
    _alojamiento("app_engine", "Google App Engine", "appspot.com"),
    _alojamiento("azure", "Microsoft Azure", "azurewebsites.net"),
    _alojamiento("blogger", "Blogger", "blogspot.com"),
    _alojamiento("firebase", "Firebase", "firebaseapp.com", "web.app"),
    _alojamiento("github_pages", "GitHub Pages", "github.io"),
    _alojamiento("gitlab_pages", "GitLab Pages", "gitlab.io"),
    _alojamiento("glitch", "Glitch", "glitch.me"),
    _alojamiento("godaddy", "GoDaddy", "godaddysites.com"),
    _alojamiento("heroku", "Heroku", "herokuapp.com"),
    _alojamiento("netlify", "Netlify", "netlify.app"),
    _alojamiento("render", "Render", "onrender.com"),
    _alojamiento("cloudflare_pages", "Cloudflare Pages", "pages.dev"),
    _alojamiento("vercel", "Vercel", "vercel.app"),
    _alojamiento("webflow", "Webflow", "webflow.io"),
    _alojamiento("weebly", "Weebly", "weebly.com"),
    _alojamiento("wix", "Wix", "wixsite.com", "wixstudio.io"),
    _alojamiento("cloudflare_workers", "Cloudflare Workers", "workers.dev"),
    _alojamiento("wordpress", "WordPress.com", "wordpress.com"),
    _alojamiento("notion", "Notion", "notion.site"),
    _alojamiento("replit", "Replit", "replit.app", "repl.co"),
    _alojamiento("ngrok", "ngrok", "ngrok-free.app", "ngrok.app", "ngrok.io"),
    _alojamiento("surge", "Surge", "surge.sh"),
    _alojamiento("carrd", "Carrd", "carrd.co"),
    _alojamiento("canva", "Canva", "canva.site"),
    _alojamiento("square", "Square", "square.site"),
    _alojamiento("framer", "Framer", "framer.website"),
)

ALOJAMIENTOS_COMPARTIDOS = frozenset(
    dominio for plataforma in _ALOJAMIENTOS for dominio in plataforma.dominios
)

_REDES_PROPIAS = frozenset({
    "about", "help", "legal", "login", "logout", "privacy", "settings", "signup", "terms",
})

PLATAFORMAS: tuple[Plataforma, ...] = (
    # Mensajería
    Plataforma(
        "telegram", "Telegram", ("t.me", "telegram.me", "telegram.dog"),
        rutas=(
            # «+» seguido de un teléfono abre un chat; seguido de un código, una invitación.
            _ruta(CHAT, TELEFONO),
            _ruta(INVITACION_PRIVADA, "+*"),
            _ruta(INVITACION_PRIVADA, "joinchat"),
            _ruta(GRUPO_O_CANAL, "s", "*", dueno=1),
            _ruta(GRUPO_O_CANAL, "c", "*"),
        ),
        propias=frozenset({"proxy", "socks", "setlanguage", "login", "share", "iv"}),
        otras=GRUPO_O_CANAL, dueno_otras=0,
    ),
    Plataforma("whatsapp", "WhatsApp", ("chat.whatsapp.com",), otras=INVITACION_PRIVADA),
    # El número de teléfono de wa.me es un dato personal: no es dueño de nada aquí.
    Plataforma("whatsapp", "WhatsApp", ("wa.me", "api.whatsapp.com"), otras=CHAT),
    Plataforma(
        "whatsapp", "WhatsApp", ("whatsapp.com",),
        rutas=(_ruta(GRUPO_O_CANAL, "channel", "*"),),
    ),
    Plataforma("discord", "Discord", ("discord.gg",), otras=GRUPO_O_CANAL, dueno_otras=0),
    Plataforma(
        "discord", "Discord", ("discord.com", "discordapp.com"),
        rutas=(
            _ruta(GRUPO_O_CANAL, "invite", "*", dueno=1),
            _ruta(GRUPO_O_CANAL, "channels", "*"),
        ),
    ),
    Plataforma(
        "discord", "Discord", ("cdn.discordapp.com", "media.discordapp.net"), otras=ARCHIVO
    ),
    Plataforma("messenger", "Messenger", ("m.me",), otras=CHAT, dueno_otras=0),
    # Google
    Plataforma("google_forms", "Google Forms", ("forms.gle",), otras=FORMULARIO),
    Plataforma(
        "google_forms", "Google Forms", ("docs.google.com",),
        rutas=(_ruta(FORMULARIO, "forms"),),
    ),
    Plataforma(
        "google_docs", "Google Docs", ("docs.google.com",), rutas=(_ruta(DOCUMENTO, "document"),)
    ),
    Plataforma(
        "google_sheets", "Google Sheets", ("docs.google.com",),
        rutas=(_ruta(DOCUMENTO, "spreadsheets"),),
    ),
    Plataforma(
        "google_slides", "Google Slides", ("docs.google.com",),
        rutas=(_ruta(DOCUMENTO, "presentation"), _ruta(DOCUMENTO, "drawings")),
    ),
    Plataforma(
        "google_drive", "Google Drive", ("docs.google.com",), rutas=(_ruta(ARCHIVO, "file"),)
    ),
    Plataforma(
        "google_drive", "Google Drive", ("drive.google.com", "drive.usercontent.google.com"),
        otras=ARCHIVO, portada_con_consulta=ARCHIVO,
    ),
    Plataforma(
        "google_sites", "Google Sites", ("sites.google.com",),
        rutas=(
            _ruta(PAGINA_ALOJADA, "view", "*", dueno=1),
            _ruta(PAGINA_ALOJADA, "site", "*", dueno=1),
        ),
        otras=PAGINA_ALOJADA,
    ),
    Plataforma(
        "google_apps_script", "Google Apps Script",
        ("script.google.com", "script.googleusercontent.com"), otras=APLICACION,
    ),
    Plataforma(
        "google_cloud_storage", "Google Cloud Storage",
        ("storage.googleapis.com", "storage.cloud.google.com"), otras=ARCHIVO, dueno_otras=0,
    ),
    Plataforma(
        "google_play", "Google Play", ("play.google.com",),
        rutas=(
            _ruta(APLICACION, "store", "apps", "details"),
            _ruta(PERFIL_O_PUBLICACION, "store", "apps", "dev*"),
        ),
    ),
    # Archivos compartidos
    Plataforma(
        "dropbox", "Dropbox", ("dropbox.com",),
        rutas=tuple(_ruta(ARCHIVO, tramo) for tramo in ("s", "sh", "scl", "l", "t", "transfer"))
        + (_ruta(ARCHIVO, "request"), _ruta(DOCUMENTO, "paper")),
    ),
    Plataforma("dropbox", "Dropbox", ("dropboxusercontent.com",), otras=ARCHIVO),
    Plataforma("onedrive", "OneDrive", ("1drv.ms",), otras=ARCHIVO),
    Plataforma(
        "onedrive", "OneDrive", ("onedrive.live.com",),
        propias=frozenset({"about", "login"}), otras=ARCHIVO, portada_con_consulta=ARCHIVO,
    ),
    Plataforma("sharepoint", "SharePoint", ("sharepoint.com",), otras=ARCHIVO),
    Plataforma(
        "mega", "MEGA", ("mega.nz", "mega.co.nz"),
        rutas=(_ruta(ARCHIVO, "file"), _ruta(ARCHIVO, "folder"), _ruta(ARCHIVO, "embed")),
    ),
    Plataforma(
        "mediafire", "MediaFire", ("mediafire.com",),
        propias=frozenset({
            "about", "dmca", "help", "login", "myfiles", "policies", "press", "register",
            "software", "upgrade", "upload",
        }),
        otras=ARCHIVO, portada_con_consulta=ARCHIVO,
    ),
    Plataforma(
        "wetransfer", "WeTransfer", ("wetransfer.com",), rutas=(_ruta(ARCHIVO, "downloads"),)
    ),
    Plataforma("wetransfer", "WeTransfer", ("we.tl",), otras=ARCHIVO),
    # Código
    Plataforma(
        "github", "GitHub", ("github.com",),
        rutas=(
            _ruta(PERFIL_O_PUBLICACION, "orgs", "*", dueno=1),
            _ruta(ARCHIVO, "*", "*", "releases", "download", dueno=0),
            _ruta(ARCHIVO, "*", "*", "raw", dueno=0),
            _ruta(REPOSITORIO, "*", "*", dueno=0),
        ),
        propias=frozenset({
            "about", "account", "apps", "codespaces", "collections", "contact", "copilot",
            "customer-stories", "dashboard", "education", "enterprise", "events", "explore",
            "features", "github-copilot", "home", "issues", "join", "login", "logout",
            "marketplace", "mobile", "new", "nonprofit", "notifications", "organizations",
            "partners", "password_reset", "premium-support", "pricing", "pulls", "readme",
            "resources", "search", "security", "sessions", "settings", "signup", "site",
            "solutions", "sponsors", "stars", "team", "topics", "trending", "watching",
        }),
        otras=PERFIL_O_PUBLICACION, dueno_otras=0,
    ),
    Plataforma(
        "github", "GitHub",
        ("raw.githubusercontent.com", "objects.githubusercontent.com", "codeload.github.com",
         "gist.githubusercontent.com"),
        otras=ARCHIVO, dueno_otras=0,
    ),
    Plataforma(
        "github", "GitHub", ("gist.github.com",),
        propias=frozenset({"discover", "login", "search", "starred"}),
        otras=ARCHIVO, dueno_otras=0,
    ),
    Plataforma(
        "gitlab", "GitLab", ("gitlab.com",),
        rutas=(_ruta(REPOSITORIO, "*", "*", dueno=0),),
        propias=frozenset({
            "-", "admin", "api", "dashboard", "explore", "help", "oauth", "pricing", "search",
            "users",
        }),
        otras=PERFIL_O_PUBLICACION, dueno_otras=0,
    ),
    # Redes sociales
    Plataforma(
        "facebook", "Facebook", ("facebook.com", "fb.com", "fb.me", "fb.watch"),
        rutas=(
            _ruta(GRUPO_O_CANAL, "groups", "*", dueno=1),
            _ruta(PERFIL_O_PUBLICACION, "profile.php"),
        ),
        propias=_REDES_PROPIAS | {
            "business", "careers", "dialog", "home.php", "l.php", "login.php", "pages",
            "plugins", "policies", "policy.php", "r.php", "recover", "reg", "sharer",
            "sharer.php",
        },
        otras=PERFIL_O_PUBLICACION, dueno_otras=0,
    ),
    Plataforma(
        "instagram", "Instagram", ("instagram.com", "instagr.am"),
        rutas=tuple(
            _ruta(PERFIL_O_PUBLICACION, tramo, "*")
            for tramo in ("p", "reel", "reels", "tv", "stories")
        ),
        propias=_REDES_PROPIAS | {
            "accounts", "challenge", "developer", "direct", "emails", "explore", "web",
        },
        otras=PERFIL_O_PUBLICACION, dueno_otras=0,
    ),
    Plataforma(
        "tiktok", "TikTok", ("tiktok.com",),
        rutas=(_ruta(PERFIL_O_PUBLICACION, "@*", dueno=0),),
        propias=_REDES_PROPIAS | {
            "business", "creators", "discover", "explore", "following", "foryou", "live",
            "music", "safety", "support", "tag",
        },
        otras=PERFIL_O_PUBLICACION,
    ),
    Plataforma(
        "x", "X", ("x.com", "twitter.com"),
        rutas=(_ruta(PERFIL_O_PUBLICACION, "*", "status", "*", dueno=0),),
        propias=_REDES_PROPIAS | {
            "account", "compose", "explore", "hashtag", "home", "i", "intent", "messages",
            "notifications", "search", "share", "tos",
        },
        otras=PERFIL_O_PUBLICACION, dueno_otras=0,
    ),
    Plataforma(
        "youtube", "YouTube", ("youtube.com",),
        rutas=(
            _ruta(PERFIL_O_PUBLICACION, "@*", dueno=0),
            _ruta(PERFIL_O_PUBLICACION, "channel", "*"),
            _ruta(PERFIL_O_PUBLICACION, "c", "*", dueno=1),
            _ruta(PERFIL_O_PUBLICACION, "user", "*", dueno=1),
            *(
                _ruta(PERFIL_O_PUBLICACION, tramo)
                for tramo in ("watch", "shorts", "live", "playlist")
            ),
        ),
        propias=_REDES_PROPIAS | {
            "account", "ads", "creators", "feed", "howyoutubeworks", "kids", "premium",
            "results", "signin", "t",
        },
        otras=PERFIL_O_PUBLICACION, dueno_otras=0,
    ),
    Plataforma("youtube", "YouTube", ("youtu.be",), otras=PERFIL_O_PUBLICACION),
    Plataforma(
        "linkedin", "LinkedIn", ("linkedin.com",),
        rutas=(
            _ruta(PERFIL_O_PUBLICACION, "in", "*", dueno=1),
            _ruta(PERFIL_O_PUBLICACION, "company", "*", dueno=1),
            _ruta(PERFIL_O_PUBLICACION, "school", "*", dueno=1),
            _ruta(PERFIL_O_PUBLICACION, "showcase", "*", dueno=1),
            _ruta(GRUPO_O_CANAL, "groups", "*"),
            *(_ruta(PERFIL_O_PUBLICACION, tramo) for tramo in ("posts", "pulse", "events")),
        ),
    ),
    Plataforma(
        "threads", "Threads", ("threads.net", "threads.com"),
        rutas=(_ruta(PERFIL_O_PUBLICACION, "@*", dueno=0),),
    ),
    Plataforma(
        "linktree", "Linktree", ("linktr.ee",),
        propias=_REDES_PROPIAS | {
            "admin", "blog", "discover", "features", "marketplace", "pricing", "register", "s",
        },
        otras=PAGINA_DE_ENLACES, dueno_otras=0,
    ),
    # Formularios
    Plataforma(
        "microsoft_forms", "Microsoft Forms",
        ("forms.office.com", "forms.microsoft.com", "forms.cloud.microsoft"), otras=FORMULARIO,
    ),
    Plataforma("typeform", "Typeform", ("typeform.com",), rutas=(_ruta(FORMULARIO, "to", "*"),)),
    Plataforma("jotform", "Jotform", ("form.jotform.com",), otras=FORMULARIO),
    Plataforma(
        "jotform", "Jotform", ("jotform.com", "jotform.co"),
        rutas=(
            _ruta(FORMULARIO, "form", "*"),
            _ruta(FORMULARIO, "app", "*"),
            _ruta(FORMULARIO, NUMERO),
        ),
    ),
    *_ALOJAMIENTOS,
)

_NOMBRES = {plataforma.clave: plataforma.nombre for plataforma in PLATAFORMAS}


def identificar(dominio: str, ruta: str = "/", consulta: str = "") -> Recurso | None:
    """El recurso que abre el enlace si está en una plataforma conocida; None si no.

    `dominio` es el host en minúsculas; `ruta`, la ruta tal como viene en la dirección.
    La portada y las páginas propias de la plataforma devuelven un recurso de tipo
    PAGINA_PROPIA, que no es de terceros.
    """
    dominio = dominio.strip().lower().rstrip(".")
    candidatas = _candidatas(dominio)
    if not candidatas:
        return None
    principal, base = candidatas[0]
    # Solo cuentan las entradas de la base más específica. Las de docs.google.com se reparten
    # en varias plataformas (Forms, Docs, Drive); las de github.com no valen en
    # gist.github.com, que tiene sus propias rutas.
    candidatas = [(plataforma, otra) for plataforma, otra in candidatas if otra == base]

    if principal.subdominios_ajenos:
        subdominio = dominio[: -len(base)].rstrip(".")
        if subdominio and subdominio != "www":
            return _recurso(principal, principal.otras or PAGINA_ALOJADA, subdominio)
        return _recurso(principal, PAGINA_PROPIA)

    tramos = _tramos(ruta)
    if not tramos:
        if principal.portada_con_consulta and _tiene_parametros(consulta):
            return _recurso(principal, principal.portada_con_consulta)
        return _recurso(principal, PAGINA_PROPIA)
    if tramos[0] in principal.propias:
        return _recurso(principal, PAGINA_PROPIA)
    for plataforma, _ in candidatas:
        for forma in plataforma.rutas:
            if forma.coincide(tramos):
                return _recurso(plataforma, forma.tipo, _tramo(tramos, forma.dueno))
    for plataforma, _ in candidatas:
        if plataforma.otras:
            return _recurso(plataforma, plataforma.otras, _tramo(tramos, plataforma.dueno_otras))
    return _recurso(principal, PAGINA_PROPIA)


def nombre_de(clave: str) -> str:
    """El nombre visible de una plataforma por su código. Vacío si no se conoce."""
    return _NOMBRES.get(clave, "")


def es_alojamiento_compartido(dominio: str) -> bool:
    return _pertenece(dominio, ALOJAMIENTOS_COMPARTIDOS)


def _candidatas(dominio: str) -> list[tuple[Plataforma, str]]:
    """Plataformas del dominio, con la base que coincidió, de la más específica a la menos."""
    encontradas = [
        (plataforma, base)
        for plataforma in PLATAFORMAS
        for base in plataforma.dominios
        if dominio == base or dominio.endswith("." + base)
    ]
    # sorted es estable: entre bases del mismo largo se respeta el orden del registro.
    return sorted(encontradas, key=lambda par: -len(par[1]))


def _tramos(ruta: str) -> list[str]:
    tramos = [tramo for tramo in unquote(ruta or "/").lower().split("/") if tramo]
    return tramos[:MAX_TRAMOS]


def _tramo(tramos: list[str], posicion: int | None) -> str:
    if posicion is None or posicion >= len(tramos):
        return ""
    return tramos[posicion].lstrip("@+~")[:MAX_IDENTIFICADOR]


def _tramo_coincide(patron: str, tramo: str) -> bool:
    if patron == NUMERO:
        return tramo.isdigit()
    if patron == TELEFONO:
        return tramo.startswith("+") and tramo[1:].isdigit()
    if patron.endswith("*"):
        return tramo.startswith(patron[:-1])
    return tramo == patron


def _tiene_parametros(consulta: str) -> bool:
    return bool(parse_qsl(consulta.lstrip("?"), keep_blank_values=False))


def _recurso(plataforma: Plataforma, tipo: str, identificador: str = "") -> Recurso:
    return Recurso(
        clave=plataforma.clave,
        plataforma=plataforma.nombre,
        tipo=tipo,
        de_terceros=tipo in TIPOS_DE_TERCEROS,
        identificador=identificador if tipo in TIPOS_DE_TERCEROS else "",
    )


def _pertenece(dominio: str, bases: Iterable[str]) -> bool:
    return any(dominio == base or dominio.endswith("." + base) for base in bases)
