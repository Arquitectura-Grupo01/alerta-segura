# Métricas de la consola

Qué significa cada cifra de la consola, de dónde sale y qué no dice. Es la misma definición que aparece en «Cómo se calcula» junto a cada cifra y en la hoja «Definiciones» del Excel. Las tres salen de `consola/diccionario.py`: si cambias una fórmula, cambia esa entrada, este archivo y su test. `tests/test_consola_exportar.py` comprueba que cada métrica del diccionario figure aquí.

## Reglas comunes

### Unidad de conteo

Una **consulta** es una fila de `Analisis` sin `origen`: lo que una persona pegó o subió. Los enlaces que salen de una captura, un QR o un texto se guardan como filas con `origen` y se llaman **enlaces derivados**. Nunca se suman a las consultas.

- El resumen, el explorador, el CSV y el XLSX cuentan por defecto solo consultas. El explorador cambia a «Enlaces derivados» o «Todas» con el filtro «Filas».
- Las secciones Direcciones y QR tratan con enlaces: allí entran pegados y derivados, y la pantalla lo dice.
- Una entidad suplantada cuenta una vez por consulta, aunque la marca aparezca en el contenido y en sus enlaces (`Coalesce(origen_id, id)` con `distinct`).
- No hay usuarios: ninguna cifra cuenta personas. Una persona que revisa tres cosas son tres consultas.

### Fechas y períodos

- Los días son de Lima (`America/Lima`, UTC-5, sin horario de verano). Un período va de la medianoche de Lima del primer día a la del día siguiente al último.
- El período por defecto son los últimos 30 días con hoy incluido. El máximo es 366 días.
- El período anterior tiene la misma cantidad de días y termina justo antes. Si el período elegido incluye hoy, está incompleto: el anterior se compara solo hasta la misma hora del día, para no enfrentar un día a medias con uno entero. La pantalla avisa «El período todavía no termina».

### Cambios y muestras pequeñas

- Con menos de 20 en alguno de los dos períodos, el cambio se da en unidades («+3, de 2 a 5») y no en porcentaje.
- Sin datos en el período anterior no hay comparación: la pantalla dice «Sin datos en el período anterior: no hay con qué comparar» y no muestra flecha.
- Un porcentaje con denominador 0 no existe: se muestra «Sin datos», nunca «0 %».

### Sin datos, no medido y cero

| Se muestra | Significa |
|---|---|
| 0 | Se midió y no pasó ninguna vez en el período |
| Sin datos | No hubo filas en el período, así que no hay porcentaje ni comparación |
| Todavía no se medía | El contador de ese evento empezó después del inicio del período. Se indica desde qué día |
| Medido desde una fecha | El contador empezó dentro del período: los días anteriores no tienen datos y la cifra cubre solo una parte |

### Resultados sin nivel

Un análisis sin nivel (sin relación con estafas, información insuficiente, dominio inexistente, página no disponible, sin acceso) no es Seguro ni un error. Se muestra aparte, por estado, y no entra al denominador de los porcentajes de riesgo: «Peligroso o más» se divide entre las consultas con nivel.

### Lo que la consola no afirma

- No dice «personas protegidas» ni «fraudes evitados». Un resultado Peligroso es lo que dijo el motor, no una estafa comprobada.
- Un reporte ciudadano es una opinión. La conclusión revisada es la decisión de un administrador en la cola de revisión. Se muestran en tablas distintas.
- No calcula precisión, falsos positivos ni tasas de acierto del motor hasta tener 30 decisiones revisadas en el período. Aun así, las decisiones salen de casos que alguien reportó, no de una muestra al azar.
- La guía personalizada no tiene embudo: los contadores de aperturas, planes y redacción no se unen entre sí ni con el análisis. Un plan mostrado no es un caso resuelto.
- No hay costo en dinero: la consola muestra consumo (pedidos al modelo, consultas a fuentes, respuestas 429), no soles ni dólares.
- Sin historial que no existe: las fuentes externas guardan su estado en cada análisis, así que hay historia por día; la cuota del día y el circuit breaker solo existen en vivo.

### Privacidad de las cifras

- Por departamento no se muestran grupos de menos de 5 consultas; se suman en una fila «ocultos».
- Las tablas y exportaciones normales usan la forma mínima de la dirección (valores, números largos y códigos cambiados por `[DATO]`). La dirección completa solo la ve una cuenta con el permiso `analisis.ver_direccion_completa` (ver [consola.md](consola.md)).
- La consola nunca guarda ni muestra imágenes, textos completos ni respuestas crudas de los proveedores.

## Diccionario

### Consultas recibidas

¿Cuántas veces alguien usó la plataforma para revisar algo?

- Clave: `consultas`
- Fuente: Analisis sin origen (origen IS NULL)
- Unidad: consulta
- Fórmula: Filas de Analisis sin origen con fecha en el período
- Denominador: No aplica
- Filtros que respeta: Período, tipo, resultado, estado, entidad, dominio, modalidad, departamento, caché, señal
- Limitaciones: Una persona que revisa 3 cosas cuenta 3 consultas. No hay usuarios: no se cuentan personas. Una consulta respondida desde la caché también cuenta.
- Desde: Primer análisis guardado

### Enlaces sacados de un contenido

¿Cuántos enlaces aparecieron dentro de capturas, QR y textos?

- Clave: `derivados`
- Fuente: Analisis con origen
- Unidad: enlace analizado
- Fórmula: Filas de Analisis con origen en el período
- Denominador: No aplica
- Filtros que respeta: Período y filtros de enlace
- Limitaciones: No son consultas: un texto con 3 enlaces es 1 consulta y 3 enlaces derivados. Hasta 3 por contenido.
- Desde: Desde que existen capturas, QR y textos (versión de reglas 3)

### Consultas con resultado

¿Cuántas consultas recibieron un nivel de riesgo?

- Clave: `con_nivel`
- Fuente: Analisis.nivel no nulo
- Unidad: consulta
- Fórmula: Consultas con nivel
- Denominador: Consultas del período
- Filtros que respeta: Período, tipo, resultado, estado, entidad, dominio, modalidad, departamento, caché, señal
- Limitaciones: Un saludo, una foto sin relación o un dominio que no existe no reciben nivel.
- Desde: Desde el estado del análisis; antes todo tenía nivel

### Resultados peligrosos

¿Cuántas consultas salieron Peligroso o Peligro alto?

- Clave: `riesgo`
- Fuente: Analisis.nivel >= 2
- Unidad: consulta
- Fórmula: Consultas con nivel Peligroso o Peligro alto
- Denominador: Consultas con nivel
- Filtros que respeta: Período, tipo, resultado, estado, entidad, dominio, modalidad, departamento, caché, señal
- Limitaciones: No son «fraudes evitados» ni personas protegidas: es lo que dijo el motor. Un mismo enlace consultado 10 veces cuenta 10.
- Desde: Primer análisis guardado

### Consultas que no pudieron evaluarse

¿Cuántas consultas terminaron sin nivel y por qué?

- Clave: `sin_nivel`
- Fuente: Analisis.nivel nulo, agrupado por estado
- Unidad: consulta
- Fórmula: Consultas sin nivel
- Denominador: Consultas del período
- Filtros que respeta: Período, tipo, resultado, estado, entidad, dominio, modalidad, departamento, caché, señal
- Limitaciones: Sin nivel no es Seguro ni error: es «no se pudo decir». Se separa por estado (sin relación, información insuficiente, dominio inexistente, sin acceso).
- Desde: Desde el estado del análisis

### Respuestas desde la caché

¿Qué parte de los enlaces se respondió sin volver a consultar las fuentes?

- Clave: `cache`
- Fuente: Analisis.desde_cache de los enlaces (pegados y derivados)
- Unidad: enlace analizado
- Fórmula: Enlaces con desde_cache verdadero
- Denominador: Enlaces analizados del período
- Filtros que respeta: Período
- Limitaciones: Capturas, QR y textos nunca usan la caché de resultados: no entran al denominador.
- Desde: Primer análisis guardado

### Entidades suplantadas

¿Qué marcas o entidades se imitan más?

- Clave: `entidades`
- Fuente: Analisis.marca_suplantada
- Unidad: consulta o enlace con marca
- Fórmula: Filas con marca, por marca
- Denominador: Filas con marca del período
- Filtros que respeta: Período, tipo, resultado, estado, entidad, dominio, modalidad, departamento, caché, señal
- Limitaciones: Solo marcas del catálogo. Una marca que no está en el catálogo no se puede detectar. En un contenido cuenta la marca nombrada sin su web oficial.
- Desde: Primer análisis guardado

### Direcciones distintas

¿Son muchas personas con la misma dirección o muchas direcciones?

- Clave: `direcciones_distintas`
- Fuente: Direccion enlazada en Analisis.direccion_recibida
- Unidad: dirección exacta
- Fórmula: Direcciones recibidas distintas en el período
- Denominador: Enlaces con dirección guardada
- Filtros que respeta: Período, resultado, entidad, dominio
- Limitaciones: Solo enlaces analizados desde que se guarda la dirección completa. Dos direcciones que difieren solo en el fragmento o en utm_ son distintas aquí y la misma en la forma normalizada.
- Desde: 3 de diciembre de 2026

### Códigos QR leídos

¿Cuántos QR se leyeron y de qué tipo?

- Clave: `qr_leidos`
- Fuente: Analisis.contenido.qr de capturas y QR
- Unidad: código QR
- Fórmula: Suma de los QR de cada imagen
- Denominador: No aplica
- Filtros que respeta: Período, resultado, estado
- Limitaciones: Una imagen con 2 QR cuenta 2 códigos y 1 consulta. El enlace de un QR también cuenta como enlace derivado.
- Desde: Desde que existen capturas y QR

### Lecturas del modelo

¿El modelo local leyó las imágenes o falló?

- Clave: `modelo`
- Fuente: Analisis.contenido.modelo.estado de capturas, QR y textos
- Unidad: pedido al modelo
- Fórmula: Pedidos por estado (ok, apagado, ocupado, tiempo agotado, fallo, respuesta inválida)
- Denominador: Pedidos del período
- Filtros que respeta: Período
- Limitaciones: Un texto solo pide al modelo si las reglas no vieron nada. El tiempo es el de la respuesta del modelo, no el del análisis completo.
- Desde: Desde el modelo local (versión de reglas 3)

### Aperturas de la guía del caso

¿Cuánta gente pide ayuda después de un resultado?

- Clave: `guia_aperturas`
- Fuente: ContadorDiario guia_apertura
- Unidad: pulsación de un botón
- Fórmula: Suma diaria por botón (ya hice clic, entregué datos, pagué)
- Denominador: No aplica
- Filtros que respeta: Período
- Limitaciones: No es una persona ni un caso: quien vuelve a pulsar suma otra vez. No se une con el análisis ni con el plan.
- Desde: Primer día con contadores de la guía

### Planes mostrados

¿Qué gravedad tienen los casos que llegan al plan?

- Clave: `guia_planes`
- Fuente: ContadorDiario guia_plan y guia_plan_canal
- Unidad: plan mostrado
- Fórmula: Suma diaria por gravedad y por disponibilidad de canal
- Denominador: Planes mostrados
- Filtros que respeta: Período
- Limitaciones: Mostrar un plan no significa que la persona siguió los pasos ni que resolvió el incidente. No hay embudo: los contadores no se correlacionan.
- Desde: Primer día con contadores de la guía

### Redacción de la guía

¿Cuántas veces la redacción salió del modelo y cuántas de las reglas?

- Clave: `guia_redaccion`
- Fuente: ContadorDiario guia_redaccion y guia_redaccion_motivo
- Unidad: pedido de redacción
- Fórmula: Suma diaria por fuente y motivo
- Denominador: Pedidos de redacción
- Filtros que respeta: Período
- Limitaciones: Solo con JavaScript: sin él, la página queda con la redacción de reglas y no se cuenta.
- Desde: Primer día con contadores de la guía

### Reportes ciudadanos

¿Qué dicen las personas de los resultados?

- Clave: `reportes`
- Fuente: ReporteDesacuerdo
- Unidad: reporte
- Fórmula: Reportes del período por tipo
- Denominador: No aplica
- Filtros que respeta: Período
- Limitaciones: Un reporte es una opinión: no cambia ningún veredicto hasta que un administrador lo revisa.
- Desde: Primer reporte

### Conclusiones revisadas

¿Qué concluyó el equipo al revisar?

- Clave: `decisiones`
- Fuente: ReporteDesacuerdo y SolicitudRevision resueltos
- Unidad: reporte o pedido resuelto
- Fórmula: Resueltos en el período por decisión
- Denominador: No aplica
- Filtros que respeta: Período
- Limitaciones: Con menos de 30 decisiones revisadas no se calcula ninguna tasa de acierto del motor.
- Desde: Primera decisión

### Respuestas de las fuentes externas

¿Qué fuentes responden y cuáles fallan?

- Clave: `fuentes`
- Fuente: Analisis.fuentes de los enlaces calculados (sin caché)
- Unidad: consulta a una fuente
- Fórmula: Estados por fuente
- Denominador: Consultas a esa fuente del período
- Filtros que respeta: Período
- Limitaciones: Es el estado que guardó cada análisis, no la respuesta del proveedor. Una fuente sin clave no aparece.
- Desde: Primer análisis guardado

### Tiempo de servidor de cada análisis

¿Cuánto espera una persona su resultado?

- Clave: `tiempos`
- Fuente: ContadorDiario tiempo_enlace, tiempo_enlace_cache, tiempo_imagen y tiempo_texto
- Unidad: análisis
- Fórmula: Suma diaria por tramo de tiempo
- Denominador: Análisis medidos
- Filtros que respeta: Período
- Limitaciones: Tiempo dentro del servidor, sin la red de la persona. Por tramos, no exacto.
- Desde: 3 de diciembre de 2026

### Conexiones frenadas por el límite

¿Cuántas veces el límite por IP frenó a alguien?

- Clave: `limite_429`
- Fuente: ContadorDiario limite_429
- Unidad: conexión frenada en una ventana
- Fórmula: Suma diaria por política. Cuenta la primera respuesta 429 de cada conexión en cada ventana; las siguientes de la misma ventana no suman
- Denominador: No aplica
- Filtros que respeta: Período
- Limitaciones: Con CGNAT varias personas comparten una IP: una conexión frenada puede ser muchas personas. No es el total de respuestas 429.
- Desde: 3 de diciembre de 2026
