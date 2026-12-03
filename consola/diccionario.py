"""Diccionario de métricas de la consola.

Cada cifra de la consola sale de una entrada de aquí. La misma definición se muestra junto a
la cifra («Cómo se calcula»), va en la hoja «Definiciones» del Excel y en
docs/consola-metricas.md. Si cambias una fórmula, cambia la entrada y el test que la cubre.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Metrica:
    clave: str
    nombre: str
    pregunta: str
    fuente: str
    unidad: str
    formula: str
    denominador: str
    filtros: str
    limitaciones: str
    desde: str


TODOS_LOS_FILTROS = (
    "Período, tipo, resultado, estado, entidad, dominio, modalidad, departamento, caché, señal"
)

METRICAS = (
    Metrica(
        "consultas", "Consultas recibidas",
        "¿Cuántas veces alguien usó la plataforma para revisar algo?",
        "Analisis sin origen (origen IS NULL)", "consulta",
        "Filas de Analisis sin origen con fecha en el período", "No aplica",
        TODOS_LOS_FILTROS,
        "Una persona que revisa 3 cosas cuenta 3 consultas. No hay usuarios: no se cuentan "
        "personas. Una consulta respondida desde la caché también cuenta.",
        "Primer análisis guardado",
    ),
    Metrica(
        "derivados", "Enlaces sacados de un contenido",
        "¿Cuántos enlaces aparecieron dentro de capturas, QR y textos?",
        "Analisis con origen", "enlace analizado",
        "Filas de Analisis con origen en el período", "No aplica",
        "Período y filtros de enlace",
        "No son consultas: un texto con 3 enlaces es 1 consulta y 3 enlaces derivados. Hasta "
        "3 por contenido.",
        "Desde que existen capturas, QR y textos (versión de reglas 3)",
    ),
    Metrica(
        "con_nivel", "Consultas con resultado",
        "¿Cuántas consultas recibieron un nivel de riesgo?",
        "Analisis.nivel no nulo", "consulta",
        "Consultas con nivel", "Consultas del período",
        TODOS_LOS_FILTROS,
        "Un saludo, una foto sin relación o un dominio que no existe no reciben nivel.",
        "Desde el estado del análisis; antes todo tenía nivel",
    ),
    Metrica(
        "riesgo", "Resultados peligrosos",
        "¿Cuántas consultas salieron Peligroso o Peligro alto?",
        "Analisis.nivel >= 2", "consulta",
        "Consultas con nivel Peligroso o Peligro alto", "Consultas con nivel",
        TODOS_LOS_FILTROS,
        "No son «fraudes evitados» ni personas protegidas: es lo que dijo el motor. Un mismo "
        "enlace consultado 10 veces cuenta 10.",
        "Primer análisis guardado",
    ),
    Metrica(
        "sin_nivel", "Consultas que no pudieron evaluarse",
        "¿Cuántas consultas terminaron sin nivel y por qué?",
        "Analisis.nivel nulo, agrupado por estado", "consulta",
        "Consultas sin nivel", "Consultas del período",
        TODOS_LOS_FILTROS,
        "Sin nivel no es Seguro ni error: es «no se pudo decir». Se separa por estado "
        "(sin relación, información insuficiente, dominio inexistente, sin acceso).",
        "Desde el estado del análisis",
    ),
    Metrica(
        "cache", "Respuestas desde la caché",
        "¿Qué parte de los enlaces se respondió sin volver a consultar las fuentes?",
        "Analisis.desde_cache de los enlaces (pegados y derivados)", "enlace analizado",
        "Enlaces con desde_cache verdadero", "Enlaces analizados del período",
        "Período",
        "Capturas, QR y textos nunca usan la caché de resultados: no entran al denominador.",
        "Primer análisis guardado",
    ),
    Metrica(
        "entidades", "Entidades suplantadas",
        "¿Qué marcas o entidades se imitan más?",
        "Analisis.marca_suplantada", "consulta o enlace con marca",
        "Filas con marca, por marca", "Filas con marca del período",
        TODOS_LOS_FILTROS,
        "Solo marcas del catálogo. Una marca que no está en el catálogo no se puede detectar. "
        "En un contenido cuenta la marca nombrada sin su web oficial.",
        "Primer análisis guardado",
    ),
    Metrica(
        "direcciones_distintas", "Direcciones distintas",
        "¿Son muchas personas con la misma dirección o muchas direcciones?",
        "Direccion enlazada en Analisis.direccion_recibida", "dirección exacta",
        "Direcciones recibidas distintas en el período", "Enlaces con dirección guardada",
        "Período, resultado, entidad, dominio",
        "Solo enlaces analizados desde que se guarda la dirección completa. Dos direcciones "
        "que difieren solo en el fragmento o en utm_ son distintas aquí y la misma en la "
        "forma normalizada.",
        "3 de diciembre de 2026",
    ),
    Metrica(
        "qr_leidos", "Códigos QR leídos",
        "¿Cuántos QR se leyeron y de qué tipo?",
        "Analisis.contenido.qr de capturas y QR", "código QR",
        "Suma de los QR de cada imagen", "No aplica",
        "Período, resultado, estado",
        "Una imagen con 2 QR cuenta 2 códigos y 1 consulta. El enlace de un QR también "
        "cuenta como enlace derivado.",
        "Desde que existen capturas y QR",
    ),
    Metrica(
        "modelo", "Lecturas del modelo",
        "¿El modelo local leyó las imágenes o falló?",
        "Analisis.contenido.modelo.estado de capturas, QR y textos", "pedido al modelo",
        "Pedidos por estado (ok, apagado, ocupado, tiempo agotado, fallo, respuesta inválida)",
        "Pedidos del período", "Período",
        "Un texto solo pide al modelo si las reglas no vieron nada. El tiempo es el de la "
        "respuesta del modelo, no el del análisis completo.",
        "Desde el modelo local (versión de reglas 3)",
    ),
    Metrica(
        "guia_aperturas", "Aperturas de la guía del caso",
        "¿Cuánta gente pide ayuda después de un resultado?",
        "ContadorDiario guia_apertura", "pulsación de un botón",
        "Suma diaria por botón (ya hice clic, entregué datos, pagué)", "No aplica", "Período",
        "No es una persona ni un caso: quien vuelve a pulsar suma otra vez. No se une con el "
        "análisis ni con el plan.",
        "Primer día con contadores de la guía",
    ),
    Metrica(
        "guia_planes", "Planes mostrados",
        "¿Qué gravedad tienen los casos que llegan al plan?",
        "ContadorDiario guia_plan y guia_plan_canal", "plan mostrado",
        "Suma diaria por gravedad y por disponibilidad de canal", "Planes mostrados", "Período",
        "Mostrar un plan no significa que la persona siguió los pasos ni que resolvió el "
        "incidente. No hay embudo: los contadores no se correlacionan.",
        "Primer día con contadores de la guía",
    ),
    Metrica(
        "guia_redaccion", "Redacción de la guía",
        "¿Cuántas veces la redacción salió del modelo y cuántas de las reglas?",
        "ContadorDiario guia_redaccion y guia_redaccion_motivo", "pedido de redacción",
        "Suma diaria por fuente y motivo", "Pedidos de redacción", "Período",
        "Solo con JavaScript: sin él, la página queda con la redacción de reglas y no se cuenta.",
        "Primer día con contadores de la guía",
    ),
    Metrica(
        "reportes", "Reportes ciudadanos",
        "¿Qué dicen las personas de los resultados?",
        "ReporteDesacuerdo", "reporte",
        "Reportes del período por tipo", "No aplica", "Período",
        "Un reporte es una opinión: no cambia ningún veredicto hasta que un administrador lo "
        "revisa.",
        "Primer reporte",
    ),
    Metrica(
        "decisiones", "Conclusiones revisadas",
        "¿Qué concluyó el equipo al revisar?",
        "ReporteDesacuerdo y SolicitudRevision resueltos", "reporte o pedido resuelto",
        "Resueltos en el período por decisión", "No aplica", "Período",
        "Con menos de 30 decisiones revisadas no se calcula ninguna tasa de acierto del motor.",
        "Primera decisión",
    ),
    Metrica(
        "fuentes", "Respuestas de las fuentes externas",
        "¿Qué fuentes responden y cuáles fallan?",
        "Analisis.fuentes de los enlaces calculados (sin caché)", "consulta a una fuente",
        "Estados por fuente", "Consultas a esa fuente del período", "Período",
        "Es el estado que guardó cada análisis, no la respuesta del proveedor. Una fuente sin "
        "clave no aparece.",
        "Primer análisis guardado",
    ),
    Metrica(
        "tiempos", "Tiempo de servidor de cada análisis",
        "¿Cuánto espera una persona su resultado?",
        "ContadorDiario tiempo_enlace, tiempo_enlace_cache, tiempo_imagen y tiempo_texto",
        "análisis", "Suma diaria por tramo de tiempo", "Análisis medidos", "Período",
        "Tiempo dentro del servidor, sin la red de la persona. Por tramos, no exacto.",
        "3 de diciembre de 2026",
    ),
    Metrica(
        "limite_429", "Conexiones frenadas por el límite",
        "¿Cuántas veces el límite por IP frenó a alguien?",
        "ContadorDiario limite_429", "conexión frenada en una ventana",
        "Suma diaria por política. Cuenta la primera respuesta 429 de cada conexión en cada "
        "ventana; las siguientes de la misma ventana no suman", "No aplica",
        "Período",
        "Con CGNAT varias personas comparten una IP: una conexión frenada puede ser muchas "
        "personas. No es el total de respuestas 429.",
        "3 de diciembre de 2026",
    ),
)

POR_CLAVE = {metrica.clave: metrica for metrica in METRICAS}
