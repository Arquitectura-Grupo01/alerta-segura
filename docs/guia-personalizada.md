# Guía personalizada después de un análisis

Desde un resultado de Ten cuidado o más, la persona pulsa «Ya hice clic», «Entregué datos» o «Pagué» y recibe pasos para su caso: qué hacer ahora y en qué orden, a quién avisar con un canal del catálogo aprobado, qué decir al soporte y qué vigilar después. Este documento explica cómo funciona, qué hace el modelo de lenguaje, cuánto cuesta y qué datos toca.

La guía general de `/guia/` sigue igual: funciona en el navegador y no envía nada.

## Recorrido

1. La página del resultado lleva un **contexto firmado** (`analisis/caso.py`, `firmar`) con lo mínimo del análisis: el tipo de entrada, el nivel, la entidad del catálogo que se detectó y qué tan segura es, hasta tres entidades candidatas, si la web era la oficial y unos códigos de señales. No lleva la dirección, el texto, la imagen ni el identificador del análisis. Vence a las 12 horas.
2. Cada botón es un formulario POST con CSRF hacia `/guia/caso/`. La primera página muestra arriba lo urgente para lo que dijo el botón (por ejemplo, «Avisa ya a tu banco» si pagó) y pregunta qué hizo, en qué equipo pasó y, si la entidad no es segura, a cuál imitaban.
3. Si hace falta, una segunda página pregunta solo lo necesario: cómo y cuándo pagó, de qué entidad era la clave o la tarjeta, de dónde era el código y si todavía puede entrar a su cuenta. Sin preguntas pendientes se pasa directo al plan.
4. El plan lo arman las reglas, completo y sin el modelo. Con JavaScript y el modelo encendido, `static/js/caso.js` pide aparte la redacción a `/guia/caso/redaccion/`; si llega, cambia el orden de las explicaciones y de los pasos opcionales. Si no llega, la página queda como estaba.

Todas las preguntas son de opción cerrada. No se pide contraseña, DNI, número de tarjeta o de cuenta, código ni captura. Una respuesta fuera de la lista se rechaza con un mensaje fijo que no repite lo enviado.

Hechos que se distinguen y se pueden combinar: solo abrí, escribí una clave, entregué la tarjeta, compartí un código, pagué o transferí, descargué un archivo, instalé una app o di acceso remoto. Equipos: Android, iPhone, Windows, Mac o no sé. El equipo donde pasó puede ser distinto del que se usa para leer la guía; se pregunta y no se deduce del navegador.

### Cómo probarlo en local

```bash
python manage.py migrate
python manage.py cargar_catalogo --solicitante <administrador> --revisar   # muestra lo que cargaría
python manage.py cargar_catalogo --solicitante <administrador>             # solicitudes pendientes
# Otro administrador aprueba en la consola: Canales oficiales, «Aprobar en lote», con su TOTP.
```

Después, analizar un enlace que dé Ten cuidado o más y pulsar uno de los tres botones. Para ver la redacción con el modelo local: `ALERTA_MODELO_URL` apuntando al Ollama, `ALERTA_GUIA_IA=True` y, con un Ollama siempre encendido, `ALERTA_GUIA_IA_SOLO_DESPIERTO=False`.

## Antes y después

Antes, el resultado enlazaba a las secciones de la guía general (`/guia/#di-mis-datos`, `/guia/#pague`). Los pasos eran los mismos para cualquier análisis: «Llama a tu banco con el número de tu tarjeta», sin la entidad que se detectó, sin un canal verificado y sin texto para el soporte.

Después, con los mismos casos (salidas reales de `armar_plan`; la entidad sin canal aprobado porque en la base local los canales siguen pendientes):

**Enlace Peligroso que imita a BCP; escribió su clave y entregó su tarjeta en un Android.**

- Haz esto ahora: 1) «Llama a BCP y pide el bloqueo de tu tarjeta y de tu acceso», con el canal aprobado del catálogo o, sin él, «Llama al número del reverso de tu tarjeta o abre la app oficial de BCP. Nunca uses el número que vino en el mensaje»; 2) deja de responder; 3) cambia tus claves desde un equipo en el que confíes; 4) guarda las pruebas. Opcional: cierra la sesión en los equipos que no reconoces.
- Qué sabemos: salió Peligroso, imitaba a BCP, la dirección se hace pasar por la web de BCP, lo que contó, el equipo. Qué no sabemos: si alguien ya usó sus datos.
- Texto para el soporte: «Hola. Quiero reportar un posible fraude. Abrí un enlace que se hacía pasar por BCP. Escribí mi clave de BCP en esa página. Entregué los datos de mi tarjeta de BCP. Quiero solicitar el bloqueo de mi tarjeta y de mi acceso. ¿Me pueden dar un número de reclamo o de atención?»

**Mensaje que nombra a BCP; hizo un yapeo hoy desde un iPhone y no sabe qué entidad imitaban.**

- Lo primero es «Avisa a Yape por su WhatsApp oficial», con el canal de Yape del catálogo. Sin canal aprobado: «abre su app oficial o escribe tú mismo su dirección y busca la opción de ayuda», sin hablar de una tarjeta.
- Qué no sabemos: si el pago se puede detener, y «No está confirmado que imitaran a BCP. Que el mensaje la nombre no basta».
- El texto para el soporte dice «Recibí un mensaje sospechoso» y «Hice un yapeo hoy por indicación de esa persona»; pide revisar si la operación se puede detener, sin decir que le robaron.

**Captura Peligro alto; instaló una app y escribió su clave en un Android; ya no puede entrar.**

- El orden cambia: modo avión y cortar la pantalla compartida van antes de llamar, y la llamada es «desde otro teléfono». Después, quitar los permisos de administrador y de accesibilidad y desinstalar la app.
- El texto para el soporte dice «Ahora no puedo entrar a mi cuenta» y «Quiero solicitar el bloqueo de mi acceso a la banca por internet»; nunca «me bloquearon la cuenta».

**Solo abrió un enlace de Ten cuidado en Windows.** Un paso obligatorio, «Cierra la página sin escribir nada», y dos opcionales. No se pide llamar al banco.

## Arquitectura

| Pieza | Dónde | Qué hace |
|---|---|---|
| Contexto y plan | `analisis/caso.py` | Lee del análisis la entidad y su certeza, firma el contexto, define las preguntas y arma el plan con reglas |
| Redacción | `analisis/redaccion.py` | Filtra los textos revisados que corresponden a los hechos y, si se puede, pide al modelo que elija y ordene |
| Vistas | `analisis/vistas_caso.py` | `guia_del_caso` y `redaccion_del_caso`, con POST, CSRF, rate limit y `Cache-Control: no-store` |
| Canales | `catalogo/models.py`, `catalogo/canales.py` | Canales con estado, finalidad, fuente, fecha de verificación y vencimiento; aprobación por otro administrador con TOTP |
| Carga | `catalogo/management/commands/cargar_catalogo.py`, `catalogo/datos/peru.json` | Carga reproducible e idempotente, siempre como pendiente |
| Página | `templates/guia_caso.html`, `static/js/caso.js` | Formularios sin JavaScript; el script solo reordena |

Las apps siguen sus límites: `catalogo` no conoce la guía, `analisis` lee el catálogo y la acción de cada paso sale de `core/guia`, la misma de la guía general.

### Entidad

- **Identificada**: el análisis encontró que la dirección imita a una marca del catálogo (señal fuerte), o un enlace dentro del mensaje la imita.
- **Posible**: la marca aparece solo en la ruta, solo nombrada en el texto, o hay más de una candidata. Un logo o una palabra suelta no la confirman, y una dirección no se vuelve oficial por contener «BCP».
- **Desconocida**: no hay marca.

Con certeza posible, la persona confirma la entidad o elige «Otra entidad» o «No sé». La entidad imitada y la entidad desde la que pagó o cuya tarjeta entregó se preguntan por separado: si difieren, el aviso va a la segunda y el plan lo explica. No se vuelve a analizar la imagen ni se consulta al modelo para esto.

### Qué hace el modelo

Se compararon tres caminos:

| Camino | A favor | En contra |
|---|---|---|
| Reglas y plantillas | Deterministas, se prueban caso por caso, costo cero | Explicaciones fijas |
| Recuperación y generación estructurada | El modelo adapta qué explicar sin escribir datos | Hay que validar su salida |
| Ajuste fino | Redacción propia del dominio | Necesita datos etiquetados, entrenar y volver a validar cada cambio; no hay datos para hacerlo bien |

Se eligió una mezcla de los dos primeros, sin base vectorial, sin framework de agentes y sin entrenar:

- Las reglas fijan las acciones obligatorias, su orden y su prioridad. El modelo no las ve como elegibles.
- El catálogo pone los hechos: entidades, teléfonos, apps y enlaces. El modelo nunca escribe uno.
- La «recuperación» es un filtro determinista: de un banco de unos 30 textos revisados por el equipo, solo se ofrecen los que corresponden a lo que la persona confirmó (por ejemplo, la explicación de un pago de hoy solo si dijo que pagó hoy).
- El modelo recibe esos textos con su id, los pasos opcionales y un caso hecho de códigos, y devuelve solo ids: hasta 3 explicaciones, hasta 3 pasos para destacar y hasta 3 cosas que vigilar. El esquema JSON restringe cada lista a los ids permitidos.
- El backend vuelve a validar: campos exactos, ids conocidos, sin repetidos, al menos una explicación. Si algo falla, se descarta todo y queda la redacción de las reglas.
- No se genera texto libre: no hay forma segura de validar que una frase escrita por el modelo no invente un teléfono o una consecuencia. Tampoco puede cambiar el nivel del análisis ni tiene herramientas.

Al modelo no llegan la imagen, el mensaje, la dirección ni el identificador del análisis. El contenido analizado se trata como no confiable y no entra en el pedido; una prueba manda un mensaje con «ignora tus instrucciones» y un teléfono, y comprueba que nada de eso viaja ni aparece en la página.

Se usa el mismo modelo desplegado (`qwen3-vl:4b-instruct` en Ollama), con temperatura 0, hasta 200 tokens de salida y el mismo cliente `core.net.pedir_modelo`.

### Límites

| Límite | Valor | Dónde |
|---|---|---|
| Encendido | Apagado por defecto (`ALERTA_GUIA_IA=False`) | `config/settings/base.py` |
| Solo con el modelo despierto | Por defecto, la guía usa el modelo solo si respondió a un análisis en los últimos 45 s; nunca lo despierta | `ALERTA_GUIA_IA_SOLO_DESPIERTO`, `analisis/modelo.py` |
| Consultas por día | 100 por defecto | `ALERTA_GUIA_IA_DIARIO` |
| Plazo de cada consulta | 12 s por defecto, 20 como máximo; el navegador corta a los 15 s | `ALERTA_GUIA_IA_SEGUNDOS`, `caso.js` |
| Concurrencia | Comparte el turno del modelo de las imágenes y nunca lo espera: si una imagen lo usa, la guía sigue con las reglas | `analisis/redaccion.py` |
| Repetidos | Una consulta por combinación de categorías, guardada 24 h; un doble clic no hace dos consultas | caché técnica |
| Rate limit | Guía: 40 pedidos cada 10 min por origen. Redacción: 10 cada 10 min | `core/entrada.py` |

La caché guarda solo ids elegidos, con una clave que es el SHA-256 de las categorías del caso, los ids ofrecidos, la versión de los textos y el nombre del modelo. Lo que se reutiliza entre personas es qué textos revisados se eligieron para la misma combinación de categorías, nunca algo que una persona escribió.

## Medición del modelo

Medido el 2026-12-03 con el Ollama local (`qwen3-vl:4b-instruct`, GPU NVIDIA GeForce RTX 5050 Laptop de 8 GB), 12 casos ficticios distintos repetidos 3 veces con la caché desactivada:

| Medida | Resultado |
|---|---|
| Respuestas válidas | 36 de 36 |
| Tiempo por consulta, con el modelo cargado | mínimo 0,56 s, mediana 0,80 s, máximo 1,07 s |
| Tokens de entrada | mediana 654, máximo 888 |
| Tokens de salida | mediana 48, máximo 62 |
| Mismo caso desde la caché | 0,001 s |
| Primera consulta con el modelo descargado | 12,8 s, de los cuales 11,5 s fueron cargar el modelo |

No se midió en Modal. El tiempo en una L4 y el arranque en frío de un contenedor de Modal (arrancar, leer 3,3 GB del volumen y cargar el modelo) no están medidos: abajo figuran como supuestos.

## Costo

Precios leídos en <https://modal.com/pricing> el 2026-12-03: GPU L4, 0,000206 dólares por segundo (0,74 por hora); CPU, 0,0000131 por núcleo y segundo; memoria, 0,00000222 por GiB y segundo. El plan Starter incluye 30 dólares de crédito al mes. Modal cobra los recursos del contenedor mientras está encendido, también los segundos ociosos de la ventana de apagado (60 s en `modal_app.py`). La página no dice de forma literal cómo cobra el arranque; aquí se asume que se cobra.

Supuestos, no mediciones:

- El contenedor usa 1 núcleo y 4 GiB mientras está encendido: con la L4, unos 0,000228 dólares por segundo.
- Una consulta de la guía tarda 1 s en la L4.
- Un arranque en frío en Modal tarda 30 s.
- La mitad de los análisis sale Ten cuidado o más. De esos, el 20 % abre la guía del caso y llega al plan (escenario base) o el 50 % (escenario alto). Cada plan es una consulta; no se descuenta lo que resuelva la caché.

Costo de una consulta:

- **Con el modelo despierto** (modo por defecto): la consulta llega a lo sumo 45 s después de otra respuesta, así que alarga el encendido como máximo 46 s: hasta 0,0105 dólares, unos 0,0054 en promedio.
- **Si la guía lo despertara**: arranque, consulta y 60 s ociosos, unos 91 s: 0,0207 dólares.

| Análisis al día | Consultas al día (base, alto) | Al mes, modo por defecto, peor caso | Al mes, modo por defecto, promedio | Al mes si la guía despertara al modelo |
|---|---|---|---|---|
| 100 | 10, 25 | 3,15 a 7,88 dólares | 1,62 a 4,05 | 6,21 a 15,53 |
| 200 | 20, 50 | 6,30 a 15,75 | 3,24 a 8,10 | 12,42 a 31,05 |
| 300 | 30, 75 | 9,45 a 23,63 | 4,86 a 12,15 | 18,63 a 46,58 |

El volumen del modelo (3,3 GB) entra en el espacio gratis de Modal y las respuestas pesan unos cientos de bytes. En el modo por defecto, además, solo consultan quienes llegan al plan mientras el modelo está encendido por un análisis de imagen o de texto; para los análisis de enlaces, casi siempre se queda con las reglas. El tope de 100 consultas al día deja el peor caso teórico en 31,50 dólares al mes.

El crédito de 30 dólares es el mismo que paga la lectura de imágenes, que ya despierta el contenedor y lo deja encendido 60 s cada vez. Por eso el modo «solo despierto» viene activo: la guía no suma arranques y cede el turno a las imágenes.

Recomendación: mantener la guía con el modelo apagada en Dev y Prod hasta ver el consumo real de las imágenes en el panel de Modal. Si se enciende, con `ALERTA_GUIA_IA_SOLO_DESPIERTO=True`, `ALERTA_GUIA_IA_DIARIO=100` y `ALERTA_GUIA_IA_SEGUNDOS=12`.

## Privacidad

Revisión de cada lugar donde podría quedar algo de la persona.

| Lugar | Hallazgo | Qué se hizo | Prueba |
|---|---|---|---|
| Base de datos, análisis | Con Peligroso o más se guardaba la dirección completa, que puede traer un token, un DNI o un correo | Se guarda la forma mínima (`core.enmascarado.url_para_guardar`: valores tapados, números largos y códigos de la ruta como `[DATO]`, sin usuario ni fragmento) y aparte la huella SHA-256 de la completa. La curación confirma la dirección exacta con la huella | `tests/test_privacidad_guia.py` |
| Base de datos, filas antiguas | Las direcciones completas ya guardadas siguen ahí | `python manage.py minimizar_urls` cuenta sin cambiar nada; con `--aplicar` las reemplaza en lotes y deja un evento de auditoría. **No se corrió en Dev ni en Prod**: borra datos de producción y necesita autorización | idem |
| Base de datos, guía | Las respuestas no se guardan | Ninguna vista de la guía escribe en la base | Una prueba cuenta las filas de todos los modelos antes y después del recorrido |
| Contexto firmado | Viaja en un campo oculto del formulario y vuelve por POST, nunca en la dirección | Firmado, no cifrado: se puede leer, y solo trae códigos y el nombre de la entidad | La prueba busca el DNI, el token, la dirección y el identificador del análisis dentro del contexto |
| Cachés | La redacción guarda ids; el tope diario y la marca de «modelo despierto» son contadores | Sin respuestas ni contexto en ninguna caché | La prueba revisa las tres cachés después del recorrido |
| Logs | Los avisos dicen solo el motivo (tiempo agotado, respuesta descartada) | Sin el caso ni el contexto | La prueba revisa todo lo registrado |
| Celery | La guía no usa tareas | | |
| Archivos temporales | Una imagen se lee en memoria; el tope de subida coincide con el de memoria | Sin cambio | La prueba falla si Django intenta escribir la imagen en disco, con análisis correcto, con imagen inválida y con un error a mitad |
| Servidor del modelo | Recibe códigos y el nombre de la entidad, nunca la imagen o el texto en este flujo | Ollama corre sin `OLLAMA_DEBUG`; Caddy registra los pedidos sin cuerpos | No se revisaron los registros de Modal ni cuánto los guarda |
| Respuestas públicas | Todas con `Cache-Control: no-store` | Sin cambio en la CSP | Pruebas de cada vista |
| Navegador | `caso.js` no usa cookies ni almacenamiento local; arma el DOM con `textContent` | | Prueba del archivo y recorrido en Edge: `localStorage` y `sessionStorage` vacíos, solo la cookie de CSRF |
| Textos | La guía decía que las respuestas no salían del equipo | La guía general sigue sin enviar nada y lo sigue diciendo. La del caso explica qué viaja y que no se guarda; también la página de privacidad y el pie | `tests/test_legales.py` |

No hay perfiles ni seguimiento: el contexto no identifica a nadie y no se une a las respuestas.

Lo que no se pudo comprobar: el registro de accesos de Render (la guía va por POST, así que la dirección no lleva datos), los registros de Modal y la caché del navegador para la página anterior. Con `no-store`, el navegador no debería guardarla, pero no se probó en todos.

## Pruebas

| Archivo | Qué cubre |
|---|---|
| `tests/test_guia_caso.py` | Contexto firmado sin datos, alterado o vencido; CSRF, POST, rate limit y `no-store`; preguntas cerradas; entidad identificada, posible, desconocida, otra y distinta de la del pago; cada situación y su prioridad; celular y computadora; canal aprobado, pendiente, retirado y vencido; texto para el soporte sin afirmaciones no confirmadas; página sin scripts en línea; textos sin raya ni teléfonos |
| `tests/test_guia_redaccion.py` | Modelo apagado, dormido, ocupado, lento, caído o con respuesta inválida; esquema con ids permitidos; datos que recibe; inyección desde el mensaje analizado; caché por categorías y versión; doble clic; tope diario |
| `tests/test_catalogo_canales.py` | Solicitud pendiente, fuente oficial, doble aprobación con TOTP, lote, retiro, nueva verificación, vencimiento, carga idempotente, archivo inválido y rutas de la consola sin sesión |
| `tests/test_privacidad_guia.py` | Dirección mínima, huella, limpieza de filas antiguas, imágenes sin disco y recorrido sin rastros en logs ni cachés |

Además se recorrió la guía en Edge contra el servidor local, con el modelo apagado y con una respuesta del modelo simulada: sin errores de página ni de consola, el pedido de redacción lleva el token de CSRF, el paso destacado sube entre los opcionales y los obligatorios no se mueven.

## Para desplegar

Nada de esto está desplegado. Lo que falta, sin valores secretos:

1. Integrar la rama `feature/guia-personalizada` por PR. Trae dos migraciones que solo agregan: `catalogo/0009_canales_y_registro` y `analisis/0005_huella_url`.
2. En Dev y Prod, cargar el catálogo con una cuenta administradora y aprobarlo con otra (ver [catalogo-canales.md](catalogo-canales.md)). Sin aprobación la guía funciona, pero sin canales.
3. Variables, si el equipo decide encender el modelo para la guía: `ALERTA_GUIA_IA=True`, `ALERTA_GUIA_IA_SOLO_DESPIERTO=True`, `ALERTA_GUIA_IA_DIARIO=100`, `ALERTA_GUIA_IA_SEGUNDOS=12`. Usa el mismo `ALERTA_MODELO_URL` y `ALERTA_MODELO_TOKEN` de las imágenes. Modal no cambia.
4. Con autorización del equipo, correr `python manage.py minimizar_urls` para ver cuántas direcciones cambiarían y después `--aplicar`.
5. Antes de 180 días, volver a verificar los canales aprobados.
