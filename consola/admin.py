"""Registra las pantallas de la consola en `admin.site` (core/consola.py).

`agregar_vista` las envuelve con `admin_view`: sin una cuenta interna con el segundo factor
verificado redirigen al ingreso. Cada vista revisa además su permiso (consola/vistas.py).
"""

from django.contrib import admin

from . import exportar, vistas

admin.site.definir_inicio(vistas.resumen)
admin.site.agregar_vista("resumen/informe/", vistas.informe, "consola_informe")
admin.site.agregar_vista("analisis/", vistas.explorador, "consola_explorador")
admin.site.agregar_vista("analisis/<int:pk>/", vistas.detalle, "consola_detalle")
admin.site.agregar_vista("direcciones/", vistas.direcciones, "consola_direcciones")
admin.site.agregar_vista("qr/", vistas.qr, "consola_qr")
admin.site.agregar_vista("capturas/", vistas.capturas, "consola_capturas")
admin.site.agregar_vista("textos/", vistas.textos, "consola_textos")
admin.site.agregar_vista("guia/", vistas.guia, "consola_guia")
admin.site.agregar_vista("amenazas/", vistas.amenazas, "consola_amenazas")
admin.site.agregar_vista("operacion/", vistas.operacion, "consola_operacion")
admin.site.agregar_vista("catalogo/resumen/", vistas.catalogo, "consola_catalogo")
admin.site.agregar_vista("auditoria/", vistas.auditoria, "consola_auditoria")
admin.site.agregar_vista("tecnico/", vistas.tecnico, "consola_tecnico")
admin.site.agregar_vista("exportar/analisis.csv", exportar.csv_view, "consola_csv")
admin.site.agregar_vista("exportar/analisis.xlsx", exportar.xlsx_view, "consola_xlsx")
