# Consola interna

Cómo está hecha la consola, cómo se mantiene y cómo se recorre. Qué significa cada cifra está en [consola-metricas.md](consola-metricas.md).

La consola es una interfaz propia en Django, con templates del servidor y Tailwind CSS compilado. No es un tema del admin de Django: el admin sigue debajo para los formularios de edición (catálogo, reglas, cuentas, campañas), con el mismo marco visual.

## Cómo recorrerla

Se entra por la ruta de `DJANGO_ADMIN_PATH` con usuario, contraseña y código TOTP. El menú lateral agrupa las pantallas por tarea:

| Grupo | Pantalla | Pregunta que responde |
|---|---|---|
| Panorama | Resumen | Cuánto se usa, qué resultados da, qué requiere atención. Compara con el período anterior |
| Investigar | Explorador de análisis | Cada consulta con su resultado. Filtros combinables, orden, columnas a elegir, paginación y detalle |
| Investigar | Direcciones | Las webs analizadas por dirección exacta, por patrón de ruta y por dominio |
| Investigar | Códigos QR | Qué se lee en los QR, sin contar dos veces el enlace que traen |
| Investigar | Capturas | Qué muestran las imágenes y cómo respondió el modelo local. Sin guardar la imagen |
| Investigar | Textos y mensajes | Categorías y patrones de ingeniería social. Sin guardar el texto |
| Amenazas y revisión | Amenazas y entidades | Entidades suplantadas, modalidades, campañas, reportes ciudadanos y conclusiones revisadas |
| Amenazas y revisión | Cola de revisión, Campañas, Pedidos «Mi web» | El trabajo de curación |
| Uso | Guía personalizada | Aperturas, planes y redacción de la guía, con contadores agregados |
| Operación | Operación y consumo | Fuentes externas, caché, modelo local, tiempos y límite por IP |
| Operación | Invalidar resultados | Volver a analizar una dirección o una web |
| Administración | Catálogo, Reglas, Cuentas, Auditoría, Administración técnica | Solo administradores |

Cada gráfico tiene al lado su tabla («Ver datos») y cada barra, punto o tramo lleva al explorador con los mismos filtros, para ver las filas que cuenta. Cada cifra tiene «Cómo se calcula» con su definición del diccionario. El pie de cada pantalla dice cuánto tardó y cuántas consultas hizo a la base.

Un recorrido para presentar: Resumen con 30 días, pulsar el día con más consultas en el gráfico, abrir un análisis Peligroso en el explorador, ver sus direcciones en el detalle, pasar a Direcciones y abrir un patrón recurrente, terminar en Amenazas para comparar reportes con conclusiones revisadas.

## Arquitectura

La app `consola` reúne las vistas propias. Puede importar de todas las apps; ninguna importa de `consola`, igual que con `curacion`. `core/consola.py` define el sitio (`ConsolaAdminSite`) con dos ganchos: `agregar_vista(ruta, vista, nombre)` y `definir_inicio(vista)`. `consola/admin.py` registra las rutas.

| Archivo | Qué hace |
|---|---|
| `consola/vistas.py` | Una vista por pantalla. Exige el rol, mide tiempo y consultas, guarda agregados un minuto en la caché |
| `consola/filtros.py` | `Filtros` (dataclass), su formulario y `aplicar()`, que traduce los filtros a una consulta del ORM |
| `consola/periodo.py` | Períodos en hora de Lima, período anterior, comparación hasta la misma hora y `Cambio` |
| `consola/metricas.py` | Los cálculos. Solo ORM y agregados en la base |
| `consola/diccionario.py` | Las definiciones de cada métrica. Las usan las pantallas, el Excel y la documentación |
| `consola/graficos.py` | Geometría de los gráficos SVG que dibuja el servidor |
| `consola/exportar.py` | CSV y XLSX |
| `consola/detalle.py` | La ficha de un análisis en lenguaje claro |
| `consola/navegacion.py` | El menú, con el permiso de cada entrada |
| `consola/etiquetas.py` | Los textos de cada código (niveles, estados, reglas, señales) |
| `consola/estilos/` | Fuente de Tailwind y la huella del CSS compilado |
| `templates/consola/` | Las pantallas y sus parciales. `marco.html` es el esqueleto |
| `templates/admin/base.html` | Pone las páginas del admin de Django dentro del marco de la consola |
| `static/consola/js/` | `marco.js` (menú en el celular, estados de carga, copiar, imprimir) y `graficos.js` (globo al pasar el puntero) |

### Agregar una pantalla

1. Escribe el cálculo en `consola/metricas.py`, solo con el ORM y agregados. Si es una cifra nueva, agrégala a `consola/diccionario.py` y a [consola-metricas.md](consola-metricas.md).
2. Escribe la vista en `consola/vistas.py` con `exigir(request)` (o `exigir_administrador`) al inicio, `medir()` y `responder()`. Para una sección con filtros sirve `_seccion()`.
3. Regístrala en `consola/admin.py` con `admin.site.agregar_vista(...)` y agrégala al menú en `consola/navegacion.py` con su permiso.
4. Escribe el template en `templates/consola/`, extendiendo `consola/marco.html`.
5. Si usaste clases de Tailwind nuevas, recompila el CSS (ver Estilos).
6. Agrega su test. `tests/test_roles.py` ya recorre toda ruta nueva sin sesión.

### Permisos

| Quién | Ve |
|---|---|
| Sin sesión, o sin TOTP verificado | Solo el ingreso |
| Cuenta interna sin rol | Nada: 403 |
| Analista | Resumen, secciones de investigación, amenazas, guía, operación, cola de revisión, exportaciones con la forma mínima |
| Administrador | Todo lo anterior, más catálogo, reglas, cuentas, auditoría, administración técnica y las direcciones completas (`analisis.ver_direccion_completa`) |

Hoy el equipo solo usa cuentas de administrador. El rol de analista sigue en el código y en los tests.

## Direcciones completas

Desde el 3 de diciembre de 2026, cada enlace analizado guarda su dirección completa, de cualquier nivel (ver [decisiones.md](decisiones.md)).

- `analisis.Direccion` tiene una fila por dirección exacta (huella SHA-256 del texto), con su dominio, su patrón de ruta y la huella de la forma normalizada. Una dirección de más de 8 192 caracteres se guarda cortada y lo dice.
- Cada `Analisis` de un enlace apunta a la dirección recibida (`direccion_recibida`, tal como llegó) y a la final (`direccion_final`, donde terminó tras las redirecciones o la última que se intentó).
- La dirección final no pasa por la caché de resultados: allí va solo el número de la fila. Un acierto de caché enlaza la misma fila.
- `Analisis.url` y `Analisis.huella_url` no cambian: forma mínima y huella, solo con Peligroso o más. Las tablas, los gráficos y las exportaciones normales usan esa forma mínima.
- La dirección completa solo se muestra a quien tiene `analisis.ver_direccion_completa`: en el detalle de un análisis, como texto que no se puede pulsar y con un botón para copiar, y en la exportación «con direcciones completas», que deja un evento de auditoría. No hace falta pedir permiso cada vez: lo decide el rol.
- El buscador del explorador busca dentro de la dirección completa solo para quien tiene el permiso.
- La purga mensual (`purgar_datos`) borra las direcciones que ya no usa ningún análisis.

Las cinco formas de una dirección, que el detalle muestra por separado:

| Forma | Qué es | Para qué sirve |
|---|---|---|
| Recibida | Lo que pegó la persona o salió de la imagen o el texto | Investigar el caso exacto. Puede traer un token o un DNI |
| Pedida por el servidor | Sin usuario ni fragmento, con todos sus parámetros | Es la que se pidió y la que siguió las redirecciones |
| Normalizada | Además sin parámetros de rastreo (utm_, fbclid) | Clave de la caché de resultados y de la reputación |
| Forma mínima | Valores, números largos y códigos cambiados por `[DATO]` | Tablas, gráficos y exportaciones normales |
| Patrón de ruta | Tramos variables cambiados por `{n}` o `{x}` | Agrupar las páginas de una campaña que cambia el token de cada víctima |

## Contadores diarios

`core.ContadorDiario` guarda totales por día, evento y valor. `core/contadores.py` tiene la lista cerrada de eventos y valores: un valor que no está en la lista lanza `ValueError`, así que nunca entra una respuesta de la persona. Un fallo de la base al contar se registra en el log y no rompe la solicitud.

| Evento | Dónde se cuenta | Valores |
|---|---|---|
| `guia_apertura` | `analisis/vistas_caso.py` | Botón: clic, datos, pago |
| `guia_contexto_vencido`, `guia_respuestas_invalidas`, `guia_detalle` | `analisis/vistas_caso.py` | Sin valor |
| `guia_plan`, `guia_plan_canal` | `analisis/vistas_caso.py` | Gravedad del plan; si traía canal oficial |
| `guia_redaccion`, `guia_redaccion_motivo`, `guia_redaccion_tiempo` | `analisis/vistas_caso.py` | Modelo, modelo desde caché o reglas; motivo; tramo de tiempo |
| `tiempo_enlace`, `tiempo_enlace_cache`, `tiempo_imagen`, `tiempo_texto` | `analisis/views.py` | Tramo de tiempo del servidor |
| `analisis_ocupado` | `analisis/views.py` | Sin valor |
| `limite_429` | `core/entrada.py` | Política. Una vez por conexión y ventana |

Para medir algo nuevo: agrega el evento y sus valores a `EVENTOS`, llama a `contadores.sumar(evento, valor)` donde ocurre, agrega la métrica al diccionario y un test. Los contadores empiezan el día en que se instala la versión: la consola dice «Todavía no se medía» para los días anteriores.

## Exportaciones

| Exportación | Contenido | Tope |
|---|---|---|
| CSV | Las filas del explorador con sus filtros, en forma mínima. Cabecera con período, zona horaria, filtros, cuenta y fecha de generación | 250 000 filas |
| XLSX | Hojas Resumen, Análisis, Por día y Definiciones | 50 000 filas |
| Con direcciones completas | Lo mismo más las columnas de dirección recibida y final | Solo con el permiso |
| Informe imprimible | El resumen y las amenazas del período en una página, para imprimir o guardar como PDF desde el navegador | Sin tope |

- Una celda que empieza con `=`, `+`, `-`, `@`, tabulación o retorno de carro lleva un apóstrofo delante, para que la hoja de cálculo no la ejecute como fórmula. XlsxWriter además escribe todo como texto (`strings_to_formulas` apagado).
- Más filas que el tope devuelven al explorador con un mensaje para acotar el período.
- Cada exportación deja un evento `exportacion` en la auditoría con la cuenta, el formato, el período, la cantidad de filas y si llevaba direcciones completas. No guarda el contenido ni el texto buscado, que podría ser parte de una dirección.
- Se envían con `Cache-Control: no-store`. El XLSX se arma en un archivo temporal anónimo que el sistema borra al cerrarlo.

## Estilos

La consola usa Tailwind CSS 4 compilado con su binario autónomo, sin Node ni npm y sin CDN. La web pública no carga este CSS.

- La fuente es `consola/estilos/entrada.css`: los colores del sitio público como tokens (`@theme`) y los componentes de la consola (`@layer components`).
- `sh scripts/construir_consola.sh` descarga el binario de la versión fija, comprueba su SHA-256 y escribe `static/consola/consola.css` minificado (unos 50 KB). Funciona en Linux, macOS y Git Bash de Windows. El binario queda en `.herramientas/`, que git ignora.
- El CSS compilado se sube al repo, así que el Dockerfile y el pipeline no cambian. Su primera línea guarda la huella de las fuentes (CSS, templates y JS); `tests/test_consola_exportar.py::test_el_css_compilado_esta_al_dia` falla si alguien cambia una clase y no recompila.
- La CSP no cambia: no hay estilos ni scripts en línea. Los gráficos son SVG del servidor con coordenadas en atributos y punto decimal (`consola.graficos.num`), porque la página está en español y Django escribiría comas.

Accesibilidad: foco visible en todo control, navegación por teclado (el menú del celular se cierra con Escape), tablas con `caption` y encabezados, un enlace para saltar al contenido, cada gráfico con su tabla, y nivel con ícono, color y palabra a la vez.

## Rendimiento

- Todo se calcula con agregados en la base: `Count`, `TruncDate` en la zona de Lima y filtros por JSON. Nunca se traen filas a Python para contarlas.
- Los agregados de las secciones que leen `Analisis` se guardan un minuto en la caché. La clave incluye la sección, los filtros, el último id de `Analisis` y el día, así que un análisis nuevo invalida la entrada.
- El explorador pagina en el servidor (25, 50 o 100 filas) y cuenta enlaces derivados y reportes con subconsultas, que PostgreSQL calcula solo para las filas de la página.
- Abrir la consola no llama a fuentes externas, al modelo ni a nada pago: `tests/test_consola_metricas.py::test_abrir_la_consola_no_llama_a_fuentes_ni_al_modelo` lo comprueba.

Índices nuevos (migración `analisis/0006`), con el plan que los usa en una base de 100 000 análisis:

| Índice | Para qué | Plan observado |
|---|---|---|
| `analisis_consulta_fecha`: `fecha`, parcial con `origen IS NULL` | Cifras y explorador por período, que cuentan solo consultas | Bitmap Index Scan en el resumen de 30 días (9 ms); Index Scan Backward en la primera página del explorador |
| `analisis_tipo_fecha`: `tipo_entrada`, `fecha` | Filtro por tipo dentro de un período, con enlaces derivados | Index Scan para texto en 7 días (0,2 ms) y enlaces en 30 días (6 ms) |
| `analisis_marca_fecha`: `marca_suplantada`, `fecha`, parcial con marca no vacía | Entidades suplantadas por período | Bitmap Index Scan en un año (17 ms) |

Con 460 000 filas y un período de un año, que abarca casi toda la tabla, PostgreSQL prefiere leerla completa en paralelo (unos 50 ms). Los índices sirven para los períodos cortos, que son los de uso diario.

Mediciones con datos sintéticos, PostgreSQL 16 en Docker sobre una laptop, caché de Redis vacía y llena. Tiempo de servidor, sin la red:

Con 12 600 filas todas las pantallas respondieron en menos de 400 ms sin caché. Con más volumen, en milisegundos («No se midió» donde esa combinación no se corrió):

| Pantalla | Período | 100 000 filas, sin caché | 460 000 filas, sin caché | 460 000 filas, con caché |
|---|---|---:|---:|---:|
| Resumen | 30 días | 472 | 847 | 50 |
| Resumen | 1 año | 454 | 1 447 | 201 |
| Explorador, primera página | 30 días | 55 | 113 | 101 |
| Explorador con nivel, entidad y orden | 1 año | 77 | 296 | 284 |
| Explorador, búsqueda libre | 1 año | 207 | 396 | 388 |
| Explorador, página 50 | 1 año | 75 | 169 | 167 |
| Detalle de un análisis | | 32 | 33 | 27 |
| Direcciones | 30 días | No se midió | 978 | 46 |
| Direcciones | 1 año | 966 | 3 849 | 190 |
| QR | 30 días | No se midió | 303 | 29 |
| Capturas | 30 días | No se midió | 303 | 42 |
| Textos | 30 días | No se midió | 338 | 46 |
| QR, Capturas y Textos | 1 año | 319 a 378 | 1 372 a 1 732 | 128 a 189 |
| Guía personalizada | 30 días | 48 | 81 | 52 |
| Amenazas | 30 días | No se midió | 180 | 169 |
| Operación y consumo | 30 días | 161 | 632 | 536 |
| Informe imprimible | 30 días | No se midió | 806 | 174 |
| CSV | 30 días | 637 | 3 073 | |
| XLSX | 30 días | 1 566 | 7 289 | |

El resumen hace 34 consultas a la base y el explorador 17, sin importar el volumen. Amenazas y Operación no se guardan en la caché porque leen tablas que cambian sin un análisis nuevo (reportes, contadores, auditoría). Una exportación de un mes con medio millón de filas en la base tarda segundos: el botón muestra que está trabajando.

El buscador libre (`q`) usa `icontains` y recorre la tabla; con medio millón de filas es la consulta más lenta. Un índice de trigramas lo resolvería, pero necesita la extensión `pg_trgm`, que el rol sin superusuario no puede crear.

### Datos sintéticos

`python manage.py datos_sinteticos --base <nombre> --cantidad N --dias 365` llena una base local con análisis inventados (dominios `.example`, marcas del catálogo, direcciones con token falso, contadores). Solo corre con `DEBUG` (configuración `dev`) y cuando `--base` coincide con la base conectada, así que no puede lanzarse contra Dev ni Prod. Las filas llevan `senales.sintetico = true` y `--borrar` las quita. Úsalo en una base aparte, nunca en la de trabajo:

```bash
docker compose exec db createdb -U alerta alerta_escala
DATABASE_URL=postgres://alerta:alerta@localhost:5432/alerta_escala python manage.py migrate
DATABASE_URL=postgres://alerta:alerta@localhost:5432/alerta_escala \
  python manage.py datos_sinteticos --base alerta_escala --cantidad 100000
```

## Administración técnica

Las pantallas del admin de Django que siguen en uso (listas y formularios de catálogo, reglas, cuentas, campañas, reportes, pedidos, invalidaciones) se ven dentro del marco de la consola con una capa de estilos (`body.tecnico`). La lista completa de modelos está en Administración técnica, solo para administradores. Las acciones de curación (cola, caso, fusionar, separar, invalidar) tienen templates propios en `templates/admin/curacion/`.

## Limitaciones conocidas

- Las direcciones completas se guardan sin cifrar. Las protege el permiso de rol, la sesión con TOTP y la auditoría de las exportaciones, no el cifrado: quien lea la base o un respaldo las ve.
- Los contadores diarios empiezan el 3 de diciembre de 2026. Los tiempos, la guía y el límite por IP no tienen historia anterior.
- No hay costo en dinero de Modal ni de las fuentes: solo consumo.
- La cuota del día de cada fuente y su circuit breaker se ven en vivo; no tienen historia.
- Las páginas del admin de Django (listas con filtros laterales) muestran en la consola del navegador un aviso «Permissions policy violation: unload», que viene del JavaScript del admin y la política de permisos del sitio. No afecta el funcionamiento.
- El buscador libre no usa índice (ver Rendimiento).
