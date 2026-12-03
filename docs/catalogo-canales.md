# Canales oficiales del catálogo

Qué entidades y canales trae `catalogo/datos/peru.json`, de dónde salió cada dato y qué falta. La guía del caso (`analisis/caso.py`) solo muestra un canal **aprobado y vigente**; el modelo de lenguaje nunca escribe teléfonos ni enlaces.

Versión del archivo: 2026-12-03. Todo lo de esta página se leyó ese día. Nadie del equipo llamó a los números ni escribió a las entidades.

## Cómo entra un canal

1. `python manage.py cargar_catalogo --solicitante <administrador>` lee el archivo, lo valida entero antes de guardar y crea solicitudes **pendientes**. Se puede correr varias veces: lo que ya existe no se duplica. Con `--revisar` muestra lo que haría sin guardar.
2. Otro administrador las aprueba en la consola (Canales oficiales, «Aprobar en lote» o una por una) con su código TOTP. Nadie aprueba lo que pidió.
3. Para aprobar un canal, la página de donde salió tiene que estar en un dominio oficial ya aprobado de la misma entidad, o en un registro público (`gob.pe`, `sbs.gob.pe`, `fsd.org.pe`). En un lote, los dominios se aprueban primero.
4. Cada solicitud, aprobación, rechazo, retiro y nueva verificación queda en el historial del canal y en la auditoría.

## Vigencia

Un canal vale 180 días desde la fecha en que se leyó en la fuente (`revisar_antes`). Pasado ese plazo deja de mostrarse y la guía dice: «El número que teníamos de {entidad} pasó su fecha de revisión y ya no lo mostramos», con la indicación de usar el número del reverso de la tarjeta o la app oficial. Para una billetera o una empresa sin tarjeta, solo la app o la web escrita a mano.

La ficha de un canal vencido lo advierte en la consola, y la tarjeta de Canales oficiales cuenta los pendientes y vencidos. Para renovarlos, un administrador abre la fuente, comprueba el dato y usa «Verificar de nuevo» con su TOTP.

El campo `metodo` dice cómo se comprobó: `lectura` si la página se leyó desde esta sesión, `manual` si una persona del equipo la revisó en su navegador porque la web rechaza la lectura automática.

## Qué entidades son reguladas

El universo de bancos, financieras y cajas sale del directorio de entidades miembro del Fondo de Seguro de Depósitos, <https://fsd.org.pe/miembros/>: 20 bancos, 5 financieras, 11 cajas municipales y 5 cajas rurales autorizadas por la SBS a captar depósitos. Esas marcas llevan `supervision = supervisada` con esa fuente.

El directorio de la SBS no se pudo leer: su sitio exige un navegador y rechaza la lectura automática. Por eso el Banco de la Nación, que no es miembro del FSD, y las billeteras y fintechs quedan con `supervision = no_verificada`. Que una fintech funcione en el Perú no la vuelve supervisada.

Tres dominios son palabras comunes (`confianza.pe`, `surgir.com.pe`, `compartamos.com.pe`). Antes de aprobarlos hay que comprobar que la señal de marca en la ruta no marque textos cotidianos.

## Entidades prioritarias

| Entidad | Dominio | Canal | Para qué | Fuente | Método |
|---|---|---|---|---|---|
| BCP | viabcp.com | Teléfono (01) 311-9898 | Bloqueo y fraude | https://www.viabcp.com/ | manual |
| Interbank | interbank.pe | Teléfono (01) 311-9000 y 0801-00802 | Atención | https://interbank.pe/canales-oficiales | manual |
| Interbank | interbank.pe | Teléfono (01) 311-9037 | Prevención de fraudes | https://interbank.pe/canales-oficiales | manual |
| Interbank | interbank.pe | WhatsApp 993 119 000 (asistente AVI) | Bloqueo de tarjetas | https://interbank.pe/canales-oficiales | manual |
| BBVA | bbva.pe | Teléfono (01) 595-0000, opción 1, 24 horas | Bloqueo de tarjetas y canales digitales | https://www.bbva.pe/ | manual |
| Scotiabank | scotiabank.com.pe | Teléfono 01 311 6000, 0 801 1 6000 y WhatsApp +51 953 116 000 | Atención | https://www.scotiabank.com.pe/Personas/Default | lectura |
| Scotiabank | scotiabank.com.pe | Línea 1820 de ASBANC | Bloqueo | https://www.scotiabank.com.pe/Personas/Default | lectura |
| Banco de la Nación | bn.com.pe | Teléfono 0800-10700 y App BN | Bloqueo | https://www.bn.com.pe/altoalfraude/seguridad-actua-inmediato.asp | lectura |
| Banco de la Nación | bn.com.pe | Teléfono (01) 440 5305 y (01) 442 4470 | Bloqueo de tarjetas | https://www.gob.pe/bn | lectura |
| Yape | yape.com.pe | WhatsApp +51 939 339 299, solo mensajes, a toda hora | Estafas y operaciones no reconocidas | https://www.yape.com.pe/preguntas-frecuentes/temas-urgentes/cual-es-el-numero-de-contacto-de-yape | lectura |
| Plin | plin.pe | Sin canal propio | El reclamo va al banco o caja desde el que se envió | | |

Notas de las prioritarias:

- BCP, Interbank y BBVA bloquean la lectura automática (403). El equipo comprobó sus datos a mano el 2026-12-03. En BCP y BBVA la página exacta no quedó registrada y la fuente apunta a la portada: al renovarlos conviene guardar la página exacta.
- No se cargan los canales desde los que el banco escribe (el WhatsApp 993 119 896 y el SMS 19896 de alertas del BCP): no sirven para llamar y se pueden suplantar. Tampoco los correos para reportar páginas falsas; el de BBVA que llegó parece tener una errata.
- Interbank y BBVA aclaran que esos números solo reciben llamadas. El catálogo lo guarda como restricción y la guía lo muestra.
- El dominio de Yape se comprobó en su propia web; falta confirmarlo desde viabcp.com.

## Otras entidades con canales

| Entidad | Canal | Para qué | Fuente |
|---|---|---|---|
| Línea 1820 de ASBANC | 1820 | Bloqueo en la entidad que corresponda | https://www.asbanc.com.pe/ |
| BanBif | (01) 6319000 y 0-801-0-0456, 24 horas; 1820 | Bloqueo y cargos no reconocidos | https://www.banbif.com.pe/Personas |
| Mibanco | 1820; (01) 319-9999 opción 1 | Bloqueo; consultas | https://www.mibanco.com.pe/blog/sos-tarjeta |
| Banco Ripley | (01) 611-5757 y WhatsApp +51 1611 5757 | Atención | https://www.bancoripley.com.pe/ |
| Banco Pichincha | 01 612-2222 | Atención | https://www.pichincha.pe/ |
| Alfin Banco | (1)613-0004 | Cancelación de tarjeta, opción 1, 24 horas; atención | https://www.alfinbanco.pe/ |
| Compartamos Banco | (01) 313 5000 | Atención | https://www.compartamos.com.pe/inicio |
| Banco Efectiva | (01) 641 2412 | Atención | https://www.efectibank.pe/ |
| Bancom | WhatsApp 920 005 007 | Atención | https://www.bancom.pe/ |
| Bank of China (Perú) | +51 7037700 | Atención | https://www.bankofchina.com/pe/es/aboutus/ |
| Financiera Confianza | (01) 512-2030, 0-800-4-2121, 1820; (01) 208-9030 opción 1 | Bloqueo de tarjeta; bloqueo de canales digitales | https://confianza.pe/confianza/bloquear-tarjeta-perdida-robo y https://confianza.pe/confianza/bloquear-canales-digitales |
| Financiera QAPAQ | +51 1 7123223 | Atención | https://www.qapaq.pe/ |
| Financiera ProEmpresa | 01 6258080 | Atención | https://www.proempresa.com.pe/ |
| Caja Huancayo | (64) 481000 y 0800 - 10064 | Atención | https://www.cajahuancayo.com.pe/ |
| Caja Ica | Bloqueo en https://zonasegura.cajaica.pe/personas/cardblock | Bloqueo | https://cajaica.pe/ |
| Caja Maynas | (065) 581800 y 0801-10700 | Atención | https://www.cajamaynas.pe/ |
| Caja del Santa | (+51) 043 483 140 | Atención | https://www.cajadelsanta.pe/ |
| Caja Tacna | 052 583658, opción 0 y 1 | Anular o bloquear la tarjeta | https://cmactacna.com.pe/fraudes-informaticos/ |
| Caja Prymera | 243 4800 | Atención | https://prymera.pe/ |
| Caja del Centro | 949 899 441 | Atención | https://www.cajacentro.com.pe/ |
| Caja Cencosud Scotia | 01 6107900 y 080100420 | Atención | https://www.tarjetacencosud.pe/ |

Los horarios solo figuran cuando la fuente los dice; están en el archivo y la guía los muestra junto al número.

## Pendientes

Con dominio y sin canales, porque la fuente no se pudo leer o no muestra un número:

- Banco GNB, InFinance XP (tarjeta Oh!) y Caja Metropolitana: su web responde 403 a la lectura automática.
- Banco Santander Perú, Santander Consumer, ICBC Peru Bank, Citibank del Perú, Caja Cusco, Caja Paita, Caja Piura, Caja Los Andes, Caja Incasur y Financiera Surgir: falta encontrar la página oficial con el canal.
- Caja Arequipa: el bloqueo está en un PDF de su web que no se revisó.
- Caja Trujillo: su página de bloqueo respondió con error.
- Banco Falabella: el FSD enlaza a bancofalabella.com y su web usa bancofalabella.pe; falta confirmar la relación. Su botón de bloqueo abre un WhatsApp sin número visible.
- Banco BCI Perú: el FSD enlaza a la web chilena del grupo. Sin dominio oficial hasta confirmar la peruana.
- Mercado Pago (403, supervisión sin verificar), Mercado Libre, Claro, Movistar, Entel y SUNAT: dominio cargado, canales pendientes.

Sin canal, la guía no inventa uno: indica el número del reverso de la tarjeta o la app oficial, y nunca el número que vino en el mensaje.

## Estado en los ambientes

- En la base local de desarrollo, la carga del 2026-12-03 dejó 37 marcas nuevas, 37 dominios y 50 canales **pendientes**, firmados por la cuenta local de revisión. Falta que otro administrador los apruebe con su TOTP.
- En Dev y Prod no se cargó nada. La carga necesita una cuenta administradora para firmar y otra persona para aprobar.
