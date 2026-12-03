#!/bin/sh
# Compila static/consola/consola.css con Tailwind CSS desde consola/estilos/entrada.css.
# Usa el binario autónomo de Tailwind (sin Node ni npm), en una versión fija y con su
# SHA-256 verificado. El binario queda en .herramientas/, fuera del repo.
#   sh scripts/construir_consola.sh
set -eu
VERSION="v4.3.5"
cd "$(dirname "$0")/.."
mkdir -p .herramientas
# Sumas de sha256sums.txt de la versión, publicado junto a los binarios.
BINARIO=".herramientas/tailwindcss"
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)  NOMBRE="tailwindcss-linux-x64";   SUMA="e47695cee3f0d90623a91f3939b08bdee610eb5ad99340adff9d4145b284d6cc" ;;
  Linux-aarch64) NOMBRE="tailwindcss-linux-arm64"; SUMA="ffcd0d21dbd7c605dc12743ff0c0b47debc963c86b399674084c1c8f2c96ecad" ;;
  Darwin-arm64)  NOMBRE="tailwindcss-macos-arm64"; SUMA="f3f4f5d1727e2b693b8f1c9a1492b5dd87008c86ea286bee1589cb458e6235fc" ;;
  Darwin-x86_64) NOMBRE="tailwindcss-macos-x64";   SUMA="a63702686a3ed048b3135d84a73be49ea9d47f880c9b20e54b3ef60934ad8cdf" ;;
  MINGW*|MSYS*|CYGWIN*) NOMBRE="tailwindcss-windows-x64.exe"; SUMA="2803583268c53f4713e89943e211081fddb186c0a4a7d07b5c342c6ae853ec95"; BINARIO=".herramientas/tailwindcss.exe" ;;
  *) echo "Plataforma sin binario configurado: agrégala con su SHA-256 de sha256sums.txt." >&2; exit 1 ;;
esac
# macOS trae shasum y no sha256sum.
command -v sha256sum >/dev/null 2>&1 || sha256sum() { shasum -a 256 "$@"; }
if [ ! -x "$BINARIO" ] || ! echo "$SUMA  $BINARIO" | sha256sum -c - >/dev/null 2>&1; then
  curl -fsSLo "$BINARIO" "https://github.com/tailwindlabs/tailwindcss/releases/download/$VERSION/$NOMBRE"
  echo "$SUMA  $BINARIO" | sha256sum -c -
  chmod +x "$BINARIO"
fi
TEMPORAL="$(mktemp)"
"$BINARIO" --input consola/estilos/entrada.css --output "$TEMPORAL" --minify
HUELLA="$(python -m consola.estilos.huella)"
{
  echo "/* Generado con Tailwind CSS $VERSION desde consola/estilos/entrada.css; no editar a mano. fuentes: $HUELLA */"
  cat "$TEMPORAL"
} > static/consola/consola.css
rm -f "$TEMPORAL"
echo "static/consola/consola.css: $(wc -c < static/consola/consola.css) bytes"
