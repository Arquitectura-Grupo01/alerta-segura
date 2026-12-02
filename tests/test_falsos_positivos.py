"""Mensajes cotidianos que no deben recibir nivel, y estafas que se siguen detectando.

Corpus sintético en español peruano: familia, trabajo, compras, citas, ventas legítimas,
avisos del colegio y mensajes con montos o números normales. Todos los nombres, números y
dominios son ficticios. Cada corrección de las reglas tiene aquí su caso cotidiano y el
caso de estafa que la misma regla sigue detectando.
"""

import pytest

from analisis.contenido import analizar_mensaje, hallazgos_de_reglas
from analisis.texto import analizar_texto, extraer_enlaces, normalizar_texto
from catalogo.models import DominioOficial, Marca
from motor.estado import Estado
from motor.riesgo import Nivel

MARCAS = {
    "BCP": ("viabcp.com",),
    "Yape": ("yape.com.pe",),
    "Plin": ("plin.pe",),
    "Interbank": ("interbank.pe",),
    "SUNAT": ("sunat.gob.pe",),
    "BBVA": ("bbva.pe",),
    "Movistar": ("movistar.com.pe",),
}

COTIDIANOS = [
    # Familia
    "Hola ma, ya llegué al trabajo. A la salida paso por el pan.",
    "Hijito, no te olvides de llevar tu casaca que va a hacer frío.",
    "Abuelita, feliz cumpleaños. Te queremos mucho, el domingo vamos a visitarte.",
    "¡Apúrate que se enfría la comida!",
    "Papá, ¿me recoges a las 7 del colegio? Tengo ensayo de danza.",
    "Tía, ¿a qué hora es el almuerzo del domingo? Llevo la gaseosa.",
    "Ya está listo el ceviche, bajen a comer.",
    "Mañana es el santo de mi papá, ¿hacemos una vaquita para el regalo?",
    "Avísame cuando llegues a tu casa, ten cuidado en el camino.",
    "Mi hijo ganó un premio en el concurso de dibujo, estamos felices.",
    "Gracias por el regalo, me encantó.",
    # Trabajo
    "Buenos días equipo, la reunión de hoy se pasa a las 3 pm. Traigan el avance del informe.",
    "Jefa, ya envié el reporte de ventas al correo. Cualquier cosa me avisa.",
    "Recuerden que el viernes es el cierre de mes, hay que entregar las boletas firmadas.",
    "Te paso el archivo de la presentación por el drive, revísalo cuando puedas.",
    "Hoy trabajo desde casa, me conecto a la reunión por Zoom.",
    "El pago de la quincena sale el 15, ya coordiné con contabilidad.",
    "Felicidades por tu ascenso, te lo mereces. ¡Hay que celebrarlo!",
    "Por favor avísame cuanto antes si puedes venir al ensayo.",
    "Necesito que me pases los apuntes de mate cuanto antes para estudiar.",
    # Compras y pedidos
    "Tu pedido llegó. Lo dejamos con el portero del edificio.",
    "Hola, ¿todavía tienes la bicicleta? Te ofrezco 250 soles.",
    "Ya hice la transferencia por la refrigeradora, te mando la captura.",
    "Señora, su pedido de 2 pollos a la brasa ya está en camino, llega en 20 minutos.",
    "Ya llegó tu encomienda de Arequipa, recógela en la agencia de Shalom.",
    "El delivery dice que llega en 10 minutos, ten listo el sencillo.",
    "¿Puedes comprar 1 kilo de papa y medio de cebolla de regreso?",
    "Ya te envié el dinero de la movilidad, revisa.",
    # Citas
    "Le recordamos su cita con el dentista el lunes a las 4 pm. Llegue 10 minutos antes.",
    "Nos vemos mañana en el parque Kennedy a las 5.",
    "¿Vamos al cine el sábado? Hay función a las 8.",
    "Doctor, confirmo la cita del jueves para mi hijo.",
    "Confirmé la reserva del hotel para el sábado, todo listo.",
    "Profe, mañana no voy a poder ir, tengo cita en EsSalud.",
    # Ventas legítimas
    "Vendo laptop usada en buen estado, S/ 1,200. Interesados escribir al interno.",
    "Hay keke de naranja y alfajores, a 2 soles cada uno. Pedidos hasta el viernes.",
    "Oferta de la semana: arroz a 3.80 el kilo en la bodega de la esquina.",
    "Paga 2 y lleva 3 en todas las poleras, solo este fin de semana en la tienda.",
    "Se vende departamento en Surco, 3 dormitorios. Informes al 01 456 7890.",
    "Zapatillas nuevas talla 40, entrega inmediata en Lince.",
    # Avisos del colegio
    "Estimados padres de familia: el lunes no habrá clases por el día del maestro.",
    "Recordamos a los padres que la cuota de APAFA vence el 30 de este mes.",
    "Mañana los alumnos deben venir con buzo por la actuación del Día de la Madre.",
    "La reunión de padres es el viernes a las 6 pm en el auditorio. Asistencia obligatoria.",
    "Se informa que las libretas de notas se entregan el sábado de 9 a 12.",
    "Último día de clases antes de vacaciones, ¡a celebrar!",
    "Felicitaciones a Sofía por el premio de matemáticas del colegio.",
    "El sorteo de la rifa del colegio es el domingo, todavía tengo boletos.",
    # Montos y números normales
    "Me debes 20 soles del menú de ayer, no te olvides.",
    "El recibo de luz salió 85 soles este mes, está más caro.",
    "Llegué a las 10:45, el bus demoró como 40 minutos.",
    "Mi número nuevo es 987 654 321, guárdalo.",
    "Te yapeo los 15 soles de la pizza en un rato.",
    "Ya te deposité lo del alquiler, son 800 soles, avísame si llegó.",
    "Ya pagué la pensión del colegio, guarda el voucher.",
    "Ya realicé el pago del colegio, mañana te paso el voucher.",
    "Me pagaron el bono de escolaridad, el sábado te invito un lomo saltado.",
    "Me pusieron una multa por estacionar mal, qué cólera.",
    "Ya ingresé mis datos en la web de la universidad para la matrícula.",
    # Marcas nombradas de pasada
    "Ya fui al BCP a cobrar mi sueldo, ahorita te yapeo lo del menú.",
    "Pásame tu número de cuenta del BCP para depositarte lo de la polla.",
    "Mamá, ya pagué el recibo del agua por Yape, son 45 soles.",
    "Hay mucho tráfico en la Javier Prado, voy a llegar tarde.",
    "Recuerda pagar la luz antes del viernes, si no nos cortan.",
    "Confirma si vienes al almuerzo, para separar tu plato.",
    "Hoy juega Perú, ¿lo vemos en tu casa?",
]

# Estafas escritas con las mismas palabras que se corrigieron: siguen detectadas.
ESTAFAS = [
    ("¡Apúrate! Reclama tu premio antes de que se acabe.", {"urgencia", "premio"}),
    ("Regularice su deuda a la brevedad para evitar el embargo.", {"urgencia", "amenaza"}),
    ("Comuníquese cuanto antes con el área de seguridad.", {"urgencia", "suplantacion"}),
    ("Bono Yanapay: ya puedes cobrar tu bono aquí.", {"premio"}),
    ("Participa en el sorteo de un iPhone, ingresa tus datos.", {"premio", "credenciales"}),
    ("Trabajo desde casa, gana S/ 100 diarios sin experiencia.", {"premio"}),
    ("Ofrecemos trabajo remoto con sueldo fijo, escríbenos.", {"premio"}),
    ("Usted tiene una multa pendiente, regularice hoy.", {"amenaza"}),
    ("Evite sanciones, pague hoy su deuda.", {"amenaza", "pago"}),
    ("Último día para cobrar tu bono del Estado.", {"urgencia", "premio"}),
    ("Usted ganó un premio de S/ 5000.", {"premio"}),
    ("Felicidades, ganó un premio. Llame al 987 654 321.", {"premio"}),
    ("Deposite S/ 200 a la cuenta 191-1234567-0-12.", {"pago"}),
    ("INGRESE SU CLAVE AHORA MISMO.", {"credenciales", "urgencia"}),
    ("Ingrésé su clávé URGENTE", {"credenciales", "urgencia"}),
    ("Atención inmediata: valide sus datos.", {"urgencia", "credenciales"}),
    ("Préstamos con entrega inmediata y sin aval.", {"premio"}),
    ("Paga S/ 50 de comisión para liberar tu préstamo.", {"pago"}),
]


def test_el_corpus_cotidiano_tiene_al_menos_40_mensajes():
    assert len(COTIDIANOS) >= 40
    assert len(set(COTIDIANOS)) == len(COTIDIANOS)


@pytest.mark.parametrize("texto", COTIDIANOS)
def test_un_mensaje_cotidiano_no_activa_las_reglas(texto):
    resultado = analizar_texto(texto, MARCAS)
    assert not hallazgos_de_reglas(resultado), resultado
    assert extraer_enlaces(texto) == ()


@pytest.fixture
def catalogo(db):
    for nombre, dominios in MARCAS.items():
        marca = Marca.objects.create(nombre=nombre, tipo=Marca.Tipo.choices[0][0])
        for dominio in dominios:
            DominioOficial.objects.create(
                marca=marca, dominio=dominio, estado=DominioOficial.Estado.APROBADO
            )


@pytest.mark.django_db
def test_ningun_mensaje_cotidiano_recibe_nivel_ni_guarda_su_huella(catalogo, settings):
    settings.ALERTA_MODELO_URL = ""
    for texto in COTIDIANOS:
        analisis = analizar_mensaje(texto)
        assert analisis.nivel is None, texto
        assert analisis.estado == Estado.IRRELEVANTE, texto
        assert analisis.huella is None, texto


@pytest.mark.parametrize(("texto", "esperadas"), ESTAFAS)
def test_las_estafas_con_las_palabras_corregidas_se_siguen_detectando(texto, esperadas):
    categorias = set(analizar_texto(texto, MARCAS).categorias)
    assert esperadas <= categorias, categorias


@pytest.mark.django_db
@pytest.mark.parametrize(("texto", "_"), ESTAFAS)
def test_cada_estafa_recibe_nivel(catalogo, settings, texto, _):
    settings.ALERTA_MODELO_URL = ""
    assert analizar_mensaje(texto).nivel >= Nivel.TEN_CUIDADO


def test_un_pedido_de_dinero_entre_conocidos_sigue_contando_como_pedido_de_pago():
    """No es una estafa, pero pide dinero: la plataforma lo marca y sugiere confirmar."""
    texto = "Ya transfiere lo de la cuota del cumpleaños de la profe, son 10 soles por cabeza."
    assert "pago" in analizar_texto(texto, MARCAS).categorias


# --- Primera persona del pretérito frente a la orden -------------------------------------


@pytest.mark.parametrize(("texto", "esperado"), [
    ("ya te pagué", "ya te paguee"),
    ("YA PAGUÉ", "ya paguee"),
    ("te yapeé", "te yapeee"),
    ("ingresé mi clave", "ingresee mi clave"),
    # Tildes de más para esquivar las reglas: sigue siendo la orden.
    ("Ingrésé su clávé", "ingrese su clave"),
    # Palabras que no son esos verbos quedan como siempre.
    ("café, bebé y José", "cafe, bebe y jose"),
    ("¿qué?", "¿que?"),
])
def test_el_preterito_no_se_confunde_con_la_orden(texto, esperado):
    assert normalizar_texto(texto) == esperado


@pytest.mark.parametrize(("cuenta", "ordena", "categoria"), [
    ("Ya te deposité 800 soles.", "Deposite 800 soles.", "pago"),
    ("Ya pagué la deuda del banco.", "Pague la deuda del banco hoy.", "pago"),
    ("Ya ingresé mi clave en la app.", "Ingrese su clave en la app.", "credenciales"),
    ("Ya envié mis datos a la universidad.", "Envíe sus datos al área de validación.",
     "credenciales"),
    ("Confirmé mis datos en el colegio.", "Confirme sus datos en el formulario.",
     "credenciales"),
])
def test_contar_lo_que_uno_hizo_no_es_pedirlo(cuenta, ordena, categoria):
    assert categoria not in analizar_texto(cuenta, {}).categorias
    assert categoria in analizar_texto(ordena, {}).categorias


def test_el_yapeo_por_error_con_preterito_se_sigue_detectando():
    texto = "Hola, te yapeé S/ 150 por error, ¿me los devuelves al 987 654 321?"
    assert "yapeo_por_error" in analizar_texto(texto, {}).patrones


# --- Marcas nombradas de pasada ------------------------------------------------------------


@pytest.mark.parametrize("texto", [
    "Ya fui al BCP a cobrar mi sueldo.",
    "Te pagué por Yape hace un rato.",
    "Tengo mi cuenta en el BCP y en Interbank, con BBVA no.",
    "Ya llamé por Movistar para la avería.",
])
def test_una_marca_nombrada_de_pasada_no_es_posible_suplantacion(texto):
    resultado = analizar_texto(texto, MARCAS)
    assert resultado.marcas
    assert resultado.marca is None


@pytest.mark.parametrize("texto", [
    # Al inicio, como remitente.
    "BCP: tu tarjeta tiene un cargo pendiente de revisión.",
    "Interbank te informa que tu tarjeta fue observada.",
    # Seguida de dos puntos.
    "Mensaje del BCP: llame al 01 311 9898.",
    # Con un enlace, aunque se nombre de pasada.
    "Fui al BCP y me dijeron que entre a bcp-seguro.xyz",
    # Nombrada sin preposición: «de» no basta para decir que es de pasada.
    "Hola, soy Ana de Interbank, llámame.",
])
def test_una_marca_que_habla_en_su_nombre_o_trae_un_enlace_sigue_contando(texto):
    assert analizar_texto(texto, MARCAS).marca == 60


@pytest.mark.django_db
def test_una_marca_de_pasada_no_da_nivel_al_mensaje(catalogo, settings):
    settings.ALERTA_MODELO_URL = ""
    analisis = analizar_mensaje("Ya fui al BCP a cobrar mi sueldo, ahorita te aviso.")
    assert analisis.nivel is None
    assert analisis.marca_suplantada == ""
    assert analisis.contenido["marcas"] == ["BCP"]
