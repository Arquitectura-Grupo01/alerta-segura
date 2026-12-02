"""Regenera core/datos/ip_departamento_pe.csv.gz desde el CSV «IP to City Lite» de DB-IP.

Es un script de mantenimiento: no lo usa la aplicación ni se ejecuta en producción.

Uso, una vez al mes si se quiere refrescar:

    python -I scripts/generar_ip_departamento.py RUTA/dbip-city-lite-AAAA-MM.csv.gz

El archivo descargado es dato no confiable: solo se lee como texto, nunca se ejecuta.
Se queda solo con Perú y guarda: versión de IP, inicio, fin (enteros) y departamento.
Datos de DB-IP.com, licencia CC BY 4.0 (https://db-ip.com).

Criterio de departamento: DB-IP trae la región en inglés y a veces con la palabra
«Department». Se limpia a los 24 departamentos más la Provincia Constitucional del Callao.
Lima se parte en dos, como la trae el dato: «Lima Province» y la ciudad «Lima» pasan a
«Lima Metropolitana»; «Lima region» (el resto del departamento) pasa a «Lima provincias».
"""
import csv
import gzip
import ipaddress
import sys
from pathlib import Path

DESTINO = Path(__file__).resolve().parent.parent / "core" / "datos" / "ip_departamento_pe.csv.gz"

CORRECCIONES = {
    "Lima Province": "Lima Metropolitana",
    "Lima": "Lima Metropolitana",
    "Lima region": "Lima provincias",
    "Cuzco Department": "Cusco",
    "Cajamarca Department": "Cajamarca",
    "Huánuco Department": "Huánuco",
    "San Martín Department": "San Martín",
    "Moquegua Department": "Moquegua",
    "Apurímac Department": "Apurímac",
    "Junin": "Junín",
    "Ancash": "Áncash",
}
VALIDOS = {
    "Amazonas", "Áncash", "Apurímac", "Arequipa", "Ayacucho", "Cajamarca", "Callao", "Cusco",
    "Huancavelica", "Huánuco", "Ica", "Junín", "La Libertad", "Lambayeque", "Lima Metropolitana",
    "Lima provincias", "Loreto", "Madre de Dios", "Moquegua", "Pasco", "Piura", "Puno",
    "San Martín", "Tacna", "Tumbes", "Ucayali",
}


def main(origen: str) -> None:
    filas = []
    with gzip.open(origen, "rt", encoding="utf-8", newline="") as archivo:
        for fila in csv.reader(archivo):
            if len(fila) < 5 or fila[3] != "PE":
                continue
            departamento = CORRECCIONES.get(fila[4], fila[4])
            if departamento not in VALIDOS:
                continue
            inicio, fin = ipaddress.ip_address(fila[0]), ipaddress.ip_address(fila[1])
            filas.append((inicio.version, int(inicio), int(fin), departamento))
    filas.sort()
    unidas = []
    for version, inicio, fin, departamento in filas:
        previa = unidas[-1] if unidas else None
        contigua = previa and previa[:1] + previa[3:] == (version, departamento)
        if contigua and inicio == previa[2] + 1:
            unidas[-1] = (version, previa[1], fin, departamento)
        else:
            unidas.append((version, inicio, fin, departamento))
    DESTINO.parent.mkdir(exist_ok=True)
    with gzip.GzipFile(DESTINO, "wb", compresslevel=9, mtime=0) as crudo:
        salida = (f"{v},{i},{f},{d}\n" for v, i, f, d in unidas)
        crudo.write("".join(salida).encode("utf-8"))
    print(f"{len(unidas)} rangos en {DESTINO} ({DESTINO.stat().st_size} bytes)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
