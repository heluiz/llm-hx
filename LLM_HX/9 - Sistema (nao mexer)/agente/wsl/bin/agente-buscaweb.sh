#!/usr/bin/env bash
# Agente HX - busca na web para o agente (servidor MCP pela entrada/saida padrao).
# Liga o SearXNG local (so em 127.0.0.1, porta 8977) se ainda nao estiver no ar e entrega o mcp-searxng:
# ferramentas searxng_web_search (pesquisa) e web_url_read (le uma pagina).
# O SearXNG fica ligado enquanto algum agente estiver usando; uns 30 s depois do ultimo sair, ele desliga.
# A saida padrao e do protocolo MCP: as mensagens deste script vao para ~/.agente-hx/searxng/searxng.log.
set -uo pipefail
AQUI="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"   # resolve o atalho de /usr/local/bin
# shellcheck source=../lib/comum.sh
. "$AQUI/../lib/comum.sh"

SX="$AGENTE_HX_EXTRAS_DIR/searxng"
PY="$SX/venv/bin/python"
MCP="$AGENTE_HX_EXTRAS_DIR/npm/bin/mcp-searxng"
PORTA="${AGENTE_HX_SEARXNG_PORTA:-8977}"
URL_SX="http://127.0.0.1:$PORTA"
RUN="$HOME/.agente-hx/searxng"
LOG="$RUN/searxng.log"
mkdir -p "$RUN"
log() { printf '[%s] %s\n' "$(ts)" "$*" >> "$LOG"; }

if [ ! -x "$PY" ] || [ ! -x "$MCP" ] || [ ! -f "$SX/settings.yml" ] || [ ! -d "$SX/fonte/searx" ]; then
  echo "busca na web nao instalada (rode o ATUALIZAR-SCRIPTS no Windows)" >&2
  exit 1
fi
no_ar() { curl -sf -m 3 "$URL_SX/healthz" >/dev/null 2>&1; }

# "Estou usando": trava compartilhada que fica aberta ate o mcp-searxng sair (o exec la embaixo a herda).
# O vigia do SearXNG desliga o servidor quando ninguem mais segura esta trava.
exec 7>>"$RUN/usuarios.lock"
flock -s 7

if ! no_ar; then
  (
    flock -x 9   # um agente liga de cada vez; os outros esperam e reaproveitam
    if ! no_ar; then
      log "ligando o SearXNG em $URL_SX"
      # sessao propria (setsid): sobrevive ao agente que o ligou e nao segura as travas (7 e 9 fechados)
      setsid -f bash -c '
        RUN=$1; SX=$2; PY=$3
        cd "$SX/fonte" || exit 1
        export TMPDIR="$RUN/tmp"   # cache do SearXNG (sqlite) numa pasta so deste usuario
        mkdir -p "$TMPDIR"
        SEARXNG_SETTINGS_PATH="$SX/settings.yml" PYTHONPATH="$SX/fonte" "$PY" -m searx.webapp &
        sp=$!
        echo "$sp" > "$RUN/searxng.pid"
        while kill -0 "$sp" 2>/dev/null; do
          sleep 30
          if flock -n -x "$RUN/usuarios.lock" true; then kill "$sp" 2>/dev/null; break; fi
        done
        wait "$sp" 2>/dev/null
        rm -f "$RUN/searxng.pid"
      ' agente-searxng "$RUN" "$SX" "$PY" < /dev/null >> "$LOG" 2>&1 7>&- 9>&-
      for _ in $(seq 1 60); do no_ar && break; sleep 1; done
      if no_ar; then log "SearXNG no ar"; else log "SearXNG nao respondeu em 60 s (veja as linhas acima)"; fi
    fi
  ) 9>>"$RUN/ligando.lock"
fi

export SEARXNG_URL="$URL_SX"
export SEARXNG_LITE_TOOLS=true        # descricoes curtas das ferramentas: sobra contexto para o modelo
export SEARXNG_MAX_RESULTS="${AGENTE_HX_BUSCA_RESULTADOS:-8}"
export SEARXNG_MAX_RESULT_CHARS=500
export FETCH_TIMEOUT_MS=20000
exec "$MCP"
