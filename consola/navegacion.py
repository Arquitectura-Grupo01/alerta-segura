"""Menú lateral de la consola, agrupado por tarea.

Cada entrada dice qué permiso la muestra. Ocultar una entrada no protege nada: cada vista
revisa su permiso en el servidor. El menú solo evita mostrar lo que la cuenta no puede abrir.
"""

from dataclasses import dataclass

from django.urls import NoReverseMatch, reverse

from core.roles import es_administrador

VER = "analisis.view_analisis"
ADMINISTRADOR = "__administrador__"


@dataclass(frozen=True)
class Entrada:
    clave: str
    titulo: str
    ruta: str
    permiso: str
    icono: str


GRUPOS = (
    ("Panorama", (
        Entrada("resumen", "Resumen", "admin:index", VER, "resumen"),
    )),
    ("Investigar", (
        Entrada("explorador", "Explorador de análisis", "admin:consola_explorador", VER, "tabla"),
        Entrada("direcciones", "Direcciones", "admin:consola_direcciones", VER, "enlace"),
        Entrada("qr", "Códigos QR", "admin:consola_qr", VER, "qr"),
        Entrada("capturas", "Capturas", "admin:consola_capturas", VER, "imagen"),
        Entrada("textos", "Textos y mensajes", "admin:consola_textos", VER, "mensaje"),
    )),
    ("Amenazas y revisión", (
        Entrada("amenazas", "Amenazas y entidades", "admin:consola_amenazas", VER, "diana"),
        Entrada("revision", "Cola de revisión", "admin:curacion_reportedesacuerdo_changelist",
                "curacion.view_reportedesacuerdo", "bandeja"),
        Entrada("campanas", "Campañas", "admin:curacion_campana_changelist",
                "curacion.view_campana", "capas"),
        Entrada("pedidos", "Pedidos «Mi web»", "admin:curacion_solicitudrevision_changelist",
                "curacion.view_solicitudrevision", "sobre"),
    )),
    ("Uso", (
        Entrada("guia", "Guía personalizada", "admin:consola_guia", VER, "brujula"),
    )),
    ("Operación", (
        Entrada("operacion", "Operación y consumo", "admin:consola_operacion", VER, "pulso"),
        Entrada("invalidar", "Invalidar resultados", "admin:core_invalidaciondominio_changelist",
                "core.view_invalidaciondominio", "recargar"),
    )),
    ("Administración", (
        Entrada("catalogo", "Catálogo", "admin:consola_catalogo", ADMINISTRADOR, "libro"),
        Entrada("reglas", "Reglas del motor", "admin:motor_versionreglas_changelist",
                "motor.view_versionreglas", "ajustes"),
        Entrada("cuentas", "Cuentas internas", "admin:auth_user_changelist", "auth.view_user",
                "personas"),
        Entrada("auditoria", "Auditoría", "admin:consola_auditoria", ADMINISTRADOR, "registro"),
        Entrada("tecnico", "Administración técnica", "admin:consola_tecnico", ADMINISTRADOR,
                "llave"),
    )),
)

# Páginas del admin que pertenecen a una entrada del menú aunque su ruta no empiece igual.
PREFIJOS_EXTRA = {
    "catalogo": ("admin:app_list:catalogo",),
    "reglas": ("admin:app_list:motor",),
    "cuentas": ("admin:app_list:auth", "admin:app_list:otp_totp", "admin:app_list:otp_static"),
    "invalidar": ("admin:curacion_invalidar",),
    "revision": ("admin:curacion_caso_raiz",),
}


def puede(usuario, permiso: str) -> bool:
    if permiso == ADMINISTRADOR:
        return es_administrador(usuario)
    return usuario.has_perm(permiso)


def _ruta(nombre: str) -> str:
    if nombre.startswith("admin:app_list:"):
        return reverse("admin:app_list", args=[nombre.rsplit(":", 1)[1]])
    if nombre == "admin:curacion_caso_raiz":
        return reverse("admin:curacion_reportedesacuerdo_changelist") + "caso/"
    return reverse(nombre)


def menu(request) -> list[dict]:
    """Los grupos con las entradas que la cuenta puede abrir y cuál es la actual."""
    usuario = request.user
    raiz = reverse("admin:index")
    camino = request.path
    grupos, mejor, largo = [], None, 0
    for titulo, entradas in GRUPOS:
        visibles = []
        for entrada in entradas:
            if not puede(usuario, entrada.permiso):
                continue
            try:
                url = reverse(entrada.ruta)
            except NoReverseMatch:
                continue
            fila = {"clave": entrada.clave, "titulo": entrada.titulo, "url": url,
                    "icono": entrada.icono, "actual": False}
            visibles.append(fila)
            prefijos = [url]
            for extra in PREFIJOS_EXTRA.get(entrada.clave, ()):
                try:
                    prefijos.append(_ruta(extra))
                except NoReverseMatch:
                    continue
            for prefijo in prefijos:
                coincide = camino == prefijo if prefijo == raiz else camino.startswith(prefijo)
                if coincide and len(prefijo) > largo:
                    mejor, largo = fila, len(prefijo)
        if visibles:
            grupos.append({"titulo": titulo, "entradas": visibles})
    if mejor is not None:
        mejor["actual"] = True
    return grupos
