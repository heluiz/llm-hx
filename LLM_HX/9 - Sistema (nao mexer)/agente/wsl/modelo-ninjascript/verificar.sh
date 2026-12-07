#!/usr/bin/env bash
# Verificacao do projeto NinjaScript: o loop roda este arquivo depois de cada rodada.
# O nt8-compilar junta os .cs deste projeto com a copia do Custom do NinjaTrader e compila tudo
# como o NinjaTrader 8 faz. Codigo 0 = compilou sem erro.
set -euo pipefail
cd "$(dirname "$0")"
nt8-compilar .
