#!/usr/bin/env bash
# Agente HX - instala a copia do NinjaTrader 8 que o Windows mandou (rodado como root pelo instalador).
#   nt8-copia.sh --carimbo <hash>
# Espera em /opt/agente-hx-staging/nt8:
#   custom/  os .cs da sua pasta Documentos\NinjaTrader 8\bin\Custom (mesmas subpastas)
#   ref/     as DLLs de terceiros da pasta Custom e as DLLs do NinjaTrader que o Custom usa
# e troca /opt/agente-hx-extras/nt8 de uma vez (o nt8-compilar le de la; o agente so tem leitura).
set -euo pipefail
CARIMBO=""
while [ $# -gt 0 ]; do
  case "$1" in
    --carimbo) CARIMBO="${2:-}"; shift 2 || shift ;;
    *) echo "opcao desconhecida: $1" >&2; exit 2 ;;
  esac
done
[ "$(id -u)" -eq 0 ] || { echo "rode como root (wsl -u root)" >&2; exit 2; }
[[ "$CARIMBO" =~ ^[0-9a-f]{64}$ ]] || { echo "carimbo invalido: $CARIMBO" >&2; exit 2; }
EXTRAS="${AGENTE_HX_EXTRAS_DIR:-/opt/agente-hx-extras}"
STAGING="${AGENTE_HX_STAGING_DIR:-/opt/agente-hx-staging}"
SRC="$STAGING/nt8"

if [ -L "$SRC" ] || [ ! -d "$SRC/custom" ] || [ ! -d "$SRC/ref" ]; then
  echo "copia do NinjaTrader incompleta em $SRC" >&2
  exit 1
fi
find "$SRC" -type l -delete   # nada de links vindos de fora
ncs="$(find "$SRC/custom" -type f -name '*.cs' | wc -l)"
ndll="$(find "$SRC/ref" -maxdepth 1 -type f -name '*.dll' | wc -l)"
if [ "$ncs" -eq 0 ] || [ ! -f "$SRC/ref/NinjaTrader.Core.dll" ]; then
  echo "copia do NinjaTrader sem arquivos .cs ou sem NinjaTrader.Core.dll" >&2
  exit 1
fi

mkdir -p "$EXTRAS"
rm -rf "$EXTRAS/nt8.novo" "$EXTRAS/nt8.velho"
mv "$SRC" "$EXTRAS/nt8.novo"
{
  echo "copiado em: $(date '+%d/%m/%Y %H:%M')"
  echo "arquivos .cs: $ncs"
  echo "DLLs: $ndll"
} > "$EXTRAS/nt8.novo/INFO.txt"
printf '%s\n' "$CARIMBO" > "$EXTRAS/nt8.novo/.carimbo"
chown -R root:root "$EXTRAS/nt8.novo"
chmod -R u=rwX,go=rX "$EXTRAS/nt8.novo"
[ -e "$EXTRAS/nt8" ] && mv "$EXTRAS/nt8" "$EXTRAS/nt8.velho"
mv "$EXTRAS/nt8.novo" "$EXTRAS/nt8"
rm -rf "$EXTRAS/nt8.velho"
echo "copia do NinjaTrader atualizada: $ncs arquivos .cs e $ndll DLLs"
