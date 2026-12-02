"""Mide contra un servidor levantado el rendimiento de Alerta Segura (tarea 56).

Mide el primer análisis de 50 enlaces y el de capturas, y guarda en un JSON el p50 y el p95
del tiempo total del cliente y del Server-Timing. Cada enlace lleva un parámetro único para
que ninguno salga de la caché de resultados. Justo después del primer análisis de cada uno
de los primeros 20 enlaces, lo repite `--repeticiones` veces (10 dan las 200 consultas del
plan) y mide esas respuestas desde la caché; una repetición que no salió de la caché (la
página no dice «Analizado hace») se informa aparte y no entra en los percentiles.

Con fuentes reales no se puede contar las llamadas externas desde fuera: el cero lo prueba
tests/test_rendimiento.py, con fuentes simuladas que cuentan sus llamadas.

Uso:
    python scripts/medir_rendimiento.py --salida RUTA [--imagenes CARPETA]
        [--base http://127.0.0.1:8000] [--cabecera-host localhost:8000]
        [--solo enlaces|capturas] [--repeticiones 10]

Respeta el rate limit: al recibir HTTP 429 espera el Retry-After y reintenta. La espera no
cuenta en los tiempos. Como el límite cuenta también los aciertos de caché, la corrida
completa (50 + 200 enlaces y 20 capturas) tarda cerca de 90 minutos desde una sola IP.
Necesita httpx, que ya está en requirements.txt. Los resultados no van dentro del repo:
pasa una carpeta de fuera.
"""

import argparse
import json
import re
import statistics
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx

# Sitios públicos y legítimos más dominios ficticios (.example). Estas URL se envían a
# fuentes externas: no hay enlaces maliciosos reales ni direcciones con datos personales.
URLS = [
    "https://www.gob.pe/",
    "https://www.gob.pe/sunat",
    "https://www.gob.pe/reniec",
    "https://www.gob.pe/minsa",
    "https://www.gob.pe/mtc",
    "https://www.sunat.gob.pe/",
    "https://www.reniec.gob.pe/",
    "https://www.indecopi.gob.pe/",
    "https://www.sbs.gob.pe/",
    "https://www.bcp.com.pe/",
    "https://www.viabcp.com/",
    "https://www.bbva.pe/",
    "https://www.interbank.pe/",
    "https://www.scotiabank.com.pe/",
    "https://www.bn.com.pe/",
    "https://www.mibanco.com.pe/",
    "https://www.yape.com.pe/",
    "https://plin.pe/",
    "https://elcomercio.pe/",
    "https://larepublica.pe/",
    "https://rpp.pe/",
    "https://peru21.pe/",
    "https://andina.pe/",
    "https://www.infobae.com/peru/",
    "https://www.bbc.com/mundo",
    "https://www.upc.edu.pe/",
    "https://www.pucp.edu.pe/",
    "https://www.unmsm.edu.pe/",
    "https://www.uni.edu.pe/",
    "https://www.ulima.edu.pe/",
    "https://www.up.edu.pe/",
    "https://www.upch.edu.pe/",
    "https://www.wikipedia.org/",
    "https://www.python.org/",
    "https://www.mozilla.org/es-ES/",
    "https://www.openstreetmap.org/",
    "https://sunat-pagos.example/deuda",
    "https://bcp-seguro.example/ingresar",
    "https://yape-bono.example/reclamar",
    "https://reniec-citas.example/verificar",
    "https://olva-envio.example/seguimiento",
    "https://afp-retiro.example/solicitud",
    "https://premio-sorteo.example/ganador",
    "https://banco-clave.example/token",
    "https://pagos-servicios.example/recibo",
    "https://tienda-ofertas.example/carrito",
    "https://descuento-viaje.example/reserva",
    "https://soporte-cuenta.example/restablecer",
    "https://notificacion-multa.example/consulta",
    "https://prestamo-rapido.example/aprobado",
]

META_ENLACE_P95_S = 8
META_CAPTURA_P95_S = 15
META_CACHE_P95_S = 1
VECES_MENOR_DE_LA_MEDIANA = 5
ENLACES_DE_LA_CACHE = 20
MINIMO_DE_CAPTURAS = 20
PLAZO_DE_PETICION_S = 120
ESPERA_MAXIMA_S = 900


def percentil(valores: list[float], p: int) -> float | None:
    if not valores:
        return None
    if len(valores) == 1:
        return valores[0]
    return statistics.quantiles(valores, n=100, method="inclusive")[p - 1]


def resumen(muestras: list[dict]) -> dict:
    """p50 y p95 del cliente y del servidor, en segundos, sobre las muestras con éxito."""
    buenas = [m for m in muestras if m["estado"] == "ok"]
    cliente = [m["cliente_s"] for m in buenas]
    servidor = [m["servidor_s"] for m in buenas if m["servidor_s"] is not None]

    def redondear(valor):
        return None if valor is None else round(valor, 3)

    return {
        "muestras": len(muestras),
        "con_exito": len(buenas),
        "con_error": len(muestras) - len(buenas),
        "cliente_p50_s": redondear(percentil(cliente, 50)),
        "cliente_p95_s": redondear(percentil(cliente, 95)),
        "servidor_p50_s": redondear(percentil(servidor, 50)),
        "servidor_p95_s": redondear(percentil(servidor, 95)),
    }


def cumple(valor: float | None, meta: float) -> bool | None:
    return None if valor is None else valor <= meta


class Medidor:
    def __init__(self, base: str, host: str | None = None):
        self.base = base.rstrip("/")
        # Con --cabecera-host se mide por un nombre interno (por ejemplo, desde otro
        # contenedor de la misma red) sin tocar ALLOWED_HOSTS del servidor.
        cabeceras = {"Host": host} if host else {}
        self.origen = f"http://{host}" if host else self.base
        # Sin seguir redirecciones: el tiempo es el del POST, que hace todo el análisis.
        self.http = httpx.Client(
            base_url=self.base, timeout=PLAZO_DE_PETICION_S, headers=cabeceras
        )
        self.pausas_por_429 = 0
        self.segundos_en_pausa = 0.0

    def token(self) -> str:
        pagina = self.http.get("/")
        encontrado = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', pagina.text)
        if encontrado is None:
            raise RuntimeError("La página de inicio no trae el token de CSRF")
        return encontrado.group(1)

    def enviar(self, ruta: str, datos: dict, archivos: dict | None = None) -> dict:
        """Un POST medido. Con HTTP 429 espera el Retry-After y reintenta sin evadir el límite."""
        while True:
            try:
                token = self.token()
                inicio = time.perf_counter()
                respuesta = self.http.post(
                    ruta,
                    data={**datos, "csrfmiddlewaretoken": token},
                    files=archivos,
                    headers={"Referer": self.origen + "/"},
                )
            except (httpx.HTTPError, RuntimeError) as error:
                return {"estado": "error", "motivo": type(error).__name__}
            duracion = time.perf_counter() - inicio
            if respuesta.status_code == 429:
                espera = min(int(respuesta.headers.get("Retry-After", "60")) + 5, ESPERA_MAXIMA_S)
                self.pausas_por_429 += 1
                self.segundos_en_pausa += espera
                print(f"  HTTP 429: pausa de {espera} s", flush=True)
                time.sleep(espera)
                continue
            if respuesta.status_code != 302:
                return {"estado": "error", "motivo": f"HTTP {respuesta.status_code}"}
            cabecera = respuesta.headers.get("Server-Timing", "")
            tiempo = re.search(r"app;dur=([\d.]+)", cabecera)
            return {
                "estado": "ok",
                "cliente_s": round(duracion, 3),
                "servidor_s": round(float(tiempo.group(1)) / 1000, 3) if tiempo else None,
                "resultado": respuesta.headers.get("Location", ""),
            }

    def _anotar(self, medida: dict) -> None:
        """Lee la página de resultado: nivel y si vino de la caché. No entra en los tiempos."""
        if medida["estado"] != "ok":
            return
        try:
            pagina = self.http.get(medida.pop("resultado")).text
        except httpx.HTTPError:
            return
        nivel = re.search(r'id="resultado-nivel">([^<]+)<', pagina)
        medida["nivel"] = nivel.group(1).strip() if nivel else ""
        medida["desde_cache"] = "Analizado hace" in pagina

    def enlaces(self, repeticiones: int) -> tuple[list[dict], list[dict]]:
        corrida = uuid.uuid4().hex[:10]
        primeros, repetidos = [], []
        for numero, url in enumerate(URLS, start=1):
            # Un parámetro único evita que el enlace salga de la caché de resultados.
            separador = "&" if "?" in url else "?"
            enlace = f"{url}{separador}corrida={corrida}{numero:02d}"
            medida = self.enviar("/analizar/", {"enlace": enlace})
            medida["enlace"] = url
            self._anotar(medida)
            print(f"enlace {numero}/{len(URLS)} {url} {medida.get('cliente_s', medida)}",
                  flush=True)
            primeros.append(medida)
            if numero > ENLACES_DE_LA_CACHE or medida["estado"] != "ok":
                continue
            for vez in range(repeticiones):
                repetida = self.enviar("/analizar/", {"enlace": enlace})
                repetida["enlace"] = url
                self._anotar(repetida)
                repetidos.append(repetida)
                print(f"  caché {vez + 1}/{repeticiones} {repetida.get('servidor_s', repetida)}"
                      f" desde_cache={repetida.get('desde_cache')}", flush=True)
        return primeros, repetidos

    def capturas(self, carpeta: Path) -> list[dict]:
        imagenes = sorted(carpeta.glob("*.png"))
        if not imagenes:
            raise SystemExit(f"No hay imágenes PNG en {carpeta}")
        muestras = []
        # Con menos de 20 imágenes se repiten; sus enlaces saldrían entonces de la caché.
        total = max(MINIMO_DE_CAPTURAS, len(imagenes))
        for numero in range(total):
            archivo = imagenes[numero % len(imagenes)]
            medida = self.enviar(
                "/analizar/imagen/",
                {},
                {"imagen": (archivo.name, archivo.read_bytes(), "image/png")},
            )
            medida["imagen"] = archivo.name
            self._anotar(medida)
            print(f"captura {numero + 1}/{total} {archivo.name} "
                  f"{medida.get('cliente_s', medida)}", flush=True)
            muestras.append(medida)
        return muestras


def resumen_de_cache(repetidos: list[dict], primeros: dict) -> dict:
    """Percentiles de las repeticiones que salieron de la caché y su relación con el primero."""
    aciertos = [m for m in repetidos if m["estado"] == "ok" and m.get("desde_cache")]
    datos = resumen(aciertos)
    datos["consultas"] = len(repetidos)
    datos["no_salieron_de_la_cache"] = len(repetidos) - len(aciertos)
    mediana_primero = primeros["servidor_p50_s"]
    mediana_cache = datos["servidor_p50_s"]
    datos["veces_menor_la_mediana"] = (
        round(mediana_primero / mediana_cache, 1) if mediana_primero and mediana_cache else None
    )
    datos["cumple_p95"] = cumple(datos["servidor_p95_s"], META_CACHE_P95_S)
    datos["cumple_mediana"] = (
        None if datos["veces_menor_la_mediana"] is None
        else datos["veces_menor_la_mediana"] >= VECES_MENOR_DE_LA_MEDIANA
    )
    return datos


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--cabecera-host",
                        help="Valor de la cabecera Host si la base usa otro nombre.")
    parser.add_argument("--salida", required=True, type=Path,
                        help="Carpeta donde se guarda el JSON. Debe estar fuera del repo.")
    parser.add_argument("--imagenes", type=Path,
                        help="Carpeta con las capturas de prueba (PNG). Obligatoria con capturas.")
    parser.add_argument("--solo", choices=["enlaces", "capturas"])
    parser.add_argument("--repeticiones", type=int, default=10,
                        help="Consultas desde la caché por cada uno de los primeros 20 enlaces.")
    argumentos = parser.parse_args()

    if argumentos.solo != "enlaces" and argumentos.imagenes is None:
        parser.error("--imagenes es obligatoria para medir capturas")
    repo = Path(__file__).resolve().parent.parent
    salida = argumentos.salida.resolve()
    if salida == repo or repo in salida.parents:
        parser.error("--salida debe estar fuera del repo")
    salida.mkdir(parents=True, exist_ok=True)

    medidor = Medidor(argumentos.base, argumentos.cabecera_host)
    resultado = {"base": argumentos.base, "inicio": datetime.now().astimezone().isoformat()}
    if argumentos.solo != "capturas":
        primeros, repetidos = medidor.enlaces(max(argumentos.repeticiones, 0))
        datos = resumen(primeros)
        resultado["enlaces"] = {
            "meta_p95_s": META_ENLACE_P95_S,
            **datos,
            "cumple": cumple(datos["servidor_p95_s"], META_ENLACE_P95_S),
            "muestras_detalle": primeros,
        }
        if repetidos:
            resultado["cache"] = {
                "meta_p95_s": META_CACHE_P95_S,
                **resumen_de_cache(repetidos, datos),
                "muestras_detalle": repetidos,
            }
    if argumentos.solo != "enlaces":
        muestras = medidor.capturas(argumentos.imagenes)
        datos = resumen(muestras)
        resultado["capturas"] = {
            "meta_p95_s": META_CAPTURA_P95_S,
            **datos,
            "cumple": cumple(datos["servidor_p95_s"], META_CAPTURA_P95_S),
            "muestras_detalle": muestras,
        }
    resultado["pausas_por_429"] = medidor.pausas_por_429
    resultado["segundos_en_pausa"] = round(medidor.segundos_en_pausa)
    resultado["fin"] = datetime.now().astimezone().isoformat()

    destino = salida / f"rendimiento-{datetime.now():%Y%m%d-%H%M%S}.json"
    destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    for nombre in ("enlaces", "cache", "capturas"):
        if nombre in resultado:
            print(nombre, {k: v for k, v in resultado[nombre].items() if k != "muestras_detalle"})
    print("Guardado en", destino)
    return 0


if __name__ == "__main__":
    sys.exit(main())
