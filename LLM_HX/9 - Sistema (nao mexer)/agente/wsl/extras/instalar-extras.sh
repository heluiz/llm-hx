#!/usr/bin/env bash
# Agente HX - plugins, MCPs e ferramentas extras do agente (rodado como root pelo instalador do Windows).
#   instalar-extras.sh [--usuario agente] [--node 24] [--rea 6.5.0] [--carimbo <texto>]
# Instala so o que falta:
#   - Node.js LTS oficial (conferido por SHA-256)        - REA: comando "rea" + servidor MCP + skill
#   - Java 21, Ghidra e JADX (os dois ultimos vem do C:\tools do Windows, pela pasta de passagem)
#   - Pyright (erros de Python logo depois de editar) e o plugin pyright-lsp do Claude Code
#   - skills do Ponytail (vem com o kit)                 - bibliotecas Python para Word, Excel e PDF
#   - Qwen Code (3o agente)                              - DCP (plugin do OpenCode que poda o contexto)
#   - Serena (MCP: le e edita codigo por simbolo)        - busca na web: SearXNG local + mcp-searxng
#   - SDK do .NET (oficial, conferido por SHA-512) para o nt8-compilar compilar NinjaScript
# Cada parte e independente: se uma falhar, as outras seguem e o resumo do fim mostra o que faltou.
# As versoes ficam fixas aqui embaixo: mudar uma delas muda o carimbo e o Windows reinstala sozinho.
# Codigo de saida: 0 = o essencial (Node + REA) ficou pronto; 1 = faltou o essencial; 2 = uso errado.
set -uo pipefail
USUARIO="agente"
NODE_MAJOR="24"
REA_VERSAO="6.5.0"
CARIMBO=""
QWEN_CODE_VERSAO="0.29.4"
DCP_VERSAO="3.2.2"
SERENA_VERSAO="2.1.0"
SEARXNG_COMMIT="e734a72f5e87de5ab424006fb40b745c93dc9bbe"   # searxng/searxng, 04/12/2026
MCP_SEARXNG_VERSAO="2.12.0"
DOTNET_CANAL="10.0"
while [ $# -gt 0 ]; do
  case "$1" in
    --usuario) USUARIO="${2:-}"; shift 2 || shift ;;
    --node) NODE_MAJOR="${2:-}"; shift 2 || shift ;;
    --rea) REA_VERSAO="${2:-}"; shift 2 || shift ;;
    --carimbo) CARIMBO="${2:-}"; shift 2 || shift ;;
    *) echo "opcao desconhecida: $1" >&2; exit 2 ;;
  esac
done
[ "$(id -u)" -eq 0 ] || { echo "rode como root (wsl -u root)" >&2; exit 2; }
[[ "$USUARIO" =~ ^[a-z][a-z0-9_-]{0,31}$ ]] || { echo "usuario invalido: $USUARIO" >&2; exit 2; }
[[ "$NODE_MAJOR" =~ ^[0-9]{2}$ ]] || { echo "versao do Node invalida: $NODE_MAJOR" >&2; exit 2; }
[[ "$REA_VERSAO" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "versao do REA invalida: $REA_VERSAO" >&2; exit 2; }
HOME_U="$(getent passwd "$USUARIO" | cut -d: -f6)"
[ -n "$HOME_U" ] && [ -d "$HOME_U" ] || { echo "usuario $USUARIO sem pasta pessoal" >&2; exit 2; }

KIT="${AGENTE_HX_DIR:-/opt/agente-hx}"                       # scripts do kit (ja instalados)
EXTRAS="${AGENTE_HX_EXTRAS_DIR:-/opt/agente-hx-extras}"      # o que este script instala
STAGING="${AGENTE_HX_STAGING_DIR:-/opt/agente-hx-staging}"   # o que o Windows mandou (Ghidra, JADX)
NODE_URL="${AGENTE_HX_NODE_URL:-https://nodejs.org/dist}"
NPMDIR="$EXTRAS/npm"                                         # pacotes npm globais (sobrevivem a troca do Node)
BINDIR="${AGENTE_HX_BINDIR:-/usr/local/bin}"
OPTDIR="${AGENTE_HX_OPT_DIR:-/opt}"                          # onde fica o Node.js (/opt/node -> versao atual)
mkdir -p "$EXTRAS" "$BINDIR" "$OPTDIR" "$EXTRAS/logs"
LOGX="$EXTRAS/logs"   # saida completa das instalacoes grandes (pip, npm, .NET)

FALTOU=()
passo() { printf '\n>>> %s\n' "$*"; }
ok() { printf '   ok: %s\n' "$*"; }
nota() { printf '   --  %s\n' "$*"; }
falhou() { printf '   FALHOU: %s\n' "$*"; FALTOU+=("$1"); }
como_usuario() { runuser -l "$USUARIO" -c "export CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1 DISABLE_AUTOUPDATER=1; $1"; }
liga_bin() { [ -x "$1" ] && ln -sf "$1" "$BINDIR/$(basename "$1")"; }
fim_log() { tail -n 4 "$1" 2>/dev/null | sed 's/^/      /'; }   # ultimas linhas de um log que falhou

# versao do Node que o REA aceita: 22.19+, 24.11+ ou 26+
node_serve() {
  local v a b
  command -v node >/dev/null 2>&1 || return 1
  v="$(node -v 2>/dev/null)"; v="${v#v}"
  IFS=. read -r a b _ <<< "$v"
  [[ "$a" =~ ^[0-9]+$ && "$b" =~ ^[0-9]+$ ]] || return 1
  { [ "$a" -eq 22 ] && [ "$b" -ge 19 ]; } || { [ "$a" -eq 24 ] && [ "$b" -ge 11 ]; } || [ "$a" -ge 26 ]
}

# ------------------------------------------------------------------ pacotes do Ubuntu
passo "Java 21 (para o Ghidra e o JADX) e bibliotecas Python para Word, Excel e PDF"
export DEBIAN_FRONTEND=noninteractive
apt_atualizado=0
for pkg in openjdk-21-jdk-headless python3-docx python3-openpyxl python3-pypdf python3-reportlab; do
  if dpkg -s "$pkg" >/dev/null 2>&1; then ok "$pkg (ja estava)"; continue; fi
  if [ $apt_atualizado -eq 0 ]; then apt-get update -y >/dev/null 2>&1 || true; apt_atualizado=1; fi
  if apt-get install -y --no-install-recommends "$pkg" >/dev/null 2>&1; then ok "$pkg"; else falhou "$pkg"; fi
done

# ------------------------------------------------------------------ Node.js
passo "Node.js $NODE_MAJOR (oficial, conferido por SHA-256)"
if node_serve && [ "$(node -v | cut -d. -f1)" = "v$NODE_MAJOR" ]; then
  ok "node $(node -v) (ja estava)"
else
  tmp="$(mktemp -d)"
  base="$NODE_URL/latest-v$NODE_MAJOR.x"
  if curl -fsSL --retry 3 -o "$tmp/SHASUMS256.txt" "$base/SHASUMS256.txt"; then
    linha="$(grep -E '^[0-9a-f]{64}  node-v[0-9]+\.[0-9]+\.[0-9]+-linux-x64\.tar\.xz$' "$tmp/SHASUMS256.txt" | head -n1)"
    soma="${linha%%  *}"
    arq="${linha##*  }"
    if [ -n "$linha" ] && curl -fsSL --retry 3 -o "$tmp/$arq" "$base/$arq" \
       && printf '%s  %s\n' "$soma" "$tmp/$arq" | sha256sum -c --status; then
      dir="$OPTDIR/${arq%.tar.xz}"
      rm -rf "$dir"
      if tar -xJf "$tmp/$arq" -C "$OPTDIR" --no-same-owner; then
        ln -sfn "$dir" "$OPTDIR/node"
        for b in node npm npx corepack; do liga_bin "$OPTDIR/node/bin/$b"; done
        hash -r
        if node_serve; then ok "node $(node -v)"; else falhou "node"; fi
      else
        falhou "node (nao consegui extrair $arq)"
      fi
    else
      falhou "node (download ou SHA-256 nao conferiu)"
    fi
  else
    falhou "node (sem acesso a $base)"
  fi
  rm -rf "$tmp"
fi

npm_global() {   # instala pacotes npm na pasta dos extras (fica de pe mesmo trocando a versao do Node)
  npm install -g --prefix "$NPMDIR" --no-fund --no-audit --loglevel=error "$@"
}
versao_npm() { jq -r '.version // empty' "$NPMDIR/lib/node_modules/$1/package.json" 2>/dev/null; }

# ------------------------------------------------------------------ REA
passo "REA $REA_VERSAO (engenharia reversa: comando rea, servidor MCP e skill)"
rea_ok=0
if ! node_serve || ! command -v npm >/dev/null 2>&1; then
  falhou "rea (precisa do Node.js)"
elif [ "$(versao_npm rea-agents)" = "$REA_VERSAO" ]; then
  liga_bin "$NPMDIR/bin/rea"; ok "rea $REA_VERSAO (ja estava)"; rea_ok=1
elif npm_global "rea-agents@$REA_VERSAO" && [ "$(versao_npm rea-agents)" = "$REA_VERSAO" ]; then
  liga_bin "$NPMDIR/bin/rea"; ok "rea $REA_VERSAO"; rea_ok=1
else
  falhou "rea"
fi

# ------------------------------------------------------------------ Pyright
passo "Pyright (o agente ve os erros de Python logo depois de editar)"
if [ -n "$(versao_npm pyright)" ]; then
  ok "pyright $(versao_npm pyright) (ja estava)"
elif node_serve && npm_global pyright && [ -n "$(versao_npm pyright)" ]; then
  ok "pyright $(versao_npm pyright)"
else
  falhou "pyright"
fi
liga_bin "$NPMDIR/bin/pyright"
liga_bin "$NPMDIR/bin/pyright-langserver"

# ------------------------------------------------------------------ pacotes npm novos (mesmo esquema)
npm_fixo() {   # $1 pacote, $2 versao, $3 nome no log
  if [ "$(versao_npm "$1")" = "$2" ]; then ok "$3 $2 (ja estava)"; return 0; fi
  if ! node_serve; then falhou "$3 (precisa do Node.js)"; return 1; fi
  if npm_global "$1@$2" > "$LOGX/$3.log" 2>&1 && [ "$(versao_npm "$1")" = "$2" ]; then ok "$3 $2"; return 0; fi
  falhou "$3"; fim_log "$LOGX/$3.log"; return 1
}
passo "Qwen Code $QWEN_CODE_VERSAO (3o agente: comando qwen, feito para modelos Qwen)"
npm_fixo @qwen-code/qwen-code "$QWEN_CODE_VERSAO" qwen-code
liga_bin "$NPMDIR/bin/qwen"

passo "DCP $DCP_VERSAO (plugin do OpenCode: tira do contexto o que ja nao serve)"
npm_fixo @tarquinen/opencode-dcp "$DCP_VERSAO" dcp
# Ajuste para o modelo local: os limites do DCP em % do contexto (o padrao dele e 100 mil tokens,
# mais que o contexto inteiro daqui). Arquivo do kit e trocado; um arquivo seu (sem a marca) fica.
DCPCFG="$HOME_U/.config/opencode/dcp.jsonc"
install -d -o "$USUARIO" -g "$USUARIO" "$HOME_U/.config" "$HOME_U/.config/opencode"
if [ ! -e "$DCPCFG" ] || head -n 1 "$DCPCFG" | grep -qF 'agente-hx: dcp'; then
  cat > "$DCPCFG" <<'EOF'
// agente-hx: dcp (o kit atualiza este arquivo; apague esta linha para manter as suas mudancas)
{
  "$schema": "https://raw.githubusercontent.com/Opencode-DCP/opencode-dynamic-context-pruning/master/dcp.schema.json",
  "enabled": true,
  "autoUpdate": false,
  "debug": false,
  "pruneNotification": "minimal",
  "pruneNotificationType": "chat",
  "compress": {
    "mode": "range",
    "permission": "allow",
    "maxContextLimit": "70%",
    "minContextLimit": "45%",
    "nudgeFrequency": 5,
    "iterationNudgeThreshold": 15,
    "nudgeForce": "soft"
  },
  "strategies": {
    "deduplication": { "enabled": true },
    "purgeErrors": { "enabled": true, "turns": 4 }
  }
}
EOF
  chown "$USUARIO:$USUARIO" "$DCPCFG"
  chmod 644 "$DCPCFG"
else
  nota "dcp.jsonc: ja tem um arquivo seu, deixei como esta"
fi

# ------------------------------------------------------------------ Serena
passo "Serena $SERENA_VERSAO (MCP: o agente acha e edita codigo por simbolo)"
SV="$EXTRAS/serena-$SERENA_VERSAO"
serena_ver() { "$1/bin/python" -c 'import importlib.metadata as m; print(m.version("serena-agent"))' 2>/dev/null; }
if [ -x "$SV/bin/serena" ] && [ "$(serena_ver "$SV")" = "$SERENA_VERSAO" ]; then
  ok "serena $SERENA_VERSAO (ja estava)"
else
  rm -rf "$SV"
  # o venv fica direto na pasta definitiva (venv do Python nao pode mudar de lugar depois)
  if python3 -m venv "$SV" > "$LOGX/serena.log" 2>&1 \
     && "$SV/bin/pip" install --disable-pip-version-check --no-input "serena-agent==$SERENA_VERSAO" >> "$LOGX/serena.log" 2>&1 \
     && [ -x "$SV/bin/serena" ]; then
    ok "serena $SERENA_VERSAO"
  else
    falhou "serena"; fim_log "$LOGX/serena.log"; rm -rf "$SV"
  fi
fi
if [ -x "$SV/bin/serena" ]; then
  ln -sfn "$SV" "$EXTRAS/serena"
  for velho in "$EXTRAS"/serena-*; do [ "$velho" = "$SV" ] || rm -rf "$velho"; done
  # configuracao do usuario (so na 1a vez): sem painel web e respostas de ate 20 mil caracteres
  if [ ! -e "$HOME_U/.serena/serena_config.yml" ]; then
    como_usuario "'$EXTRAS/serena/bin/serena' init < /dev/null > /dev/null 2>&1" || true
    if [ -f "$HOME_U/.serena/serena_config.yml" ]; then
      sed -i -E 's/^web_dashboard: .*/web_dashboard: false/; s/^web_dashboard_open_on_launch: .*/web_dashboard_open_on_launch: false/;
                 s/^gui_log_window: .*/gui_log_window: false/; s/^log_level: .*/log_level: 30/;
                 s/^default_max_tool_answer_chars: .*/default_max_tool_answer_chars: 20000/' "$HOME_U/.serena/serena_config.yml"
      ok "configuracao do Serena em ~/.serena (sem painel web, respostas curtas)"
    fi
  fi
  # Python: o Serena usa o Pyright ja instalado (sem isso ele procura o uv, que a distro nao tem).
  # So mexe na linha de fabrica: ajuste seu fica como esta.
  if [ -f "$HOME_U/.serena/serena_config.yml" ] && [ -x /usr/local/bin/pyright-langserver ]; then
    sed -i 's|^ls_specific_settings: {}$|ls_specific_settings: {python: {ls_path: /usr/local/bin/pyright-langserver}}|' "$HOME_U/.serena/serena_config.yml"
  fi
fi

# ------------------------------------------------------------------ busca na web
passo "Busca na web: SearXNG local (${SEARXNG_COMMIT:0:9}, so em 127.0.0.1) + mcp-searxng $MCP_SEARXNG_VERSAO"
SXD="$EXTRAS/searxng"
SXF="$SXD/fonte-${SEARXNG_COMMIT:0:12}"
SXV="$SXD/venv-${SEARXNG_COMMIT:0:12}"
mkdir -p "$SXD"
sx_ok=0
if [ -d "$SXF/searx" ] && "$SXV/bin/python" -c 'import flask, lxml, msgspec' 2>/dev/null; then
  ok "SearXNG ${SEARXNG_COMMIT:0:9} (ja estava)"; sx_ok=1
else
  rm -rf "$SXF" "$SXV"
  # o git confere o conteudo pelo hash do commit; depois a pasta .git sai (so ocupava espaco)
  if git init -q "$SXF" > "$LOGX/searxng.log" 2>&1 \
     && git -C "$SXF" fetch -q --depth 1 https://github.com/searxng/searxng.git "$SEARXNG_COMMIT" >> "$LOGX/searxng.log" 2>&1 \
     && git -C "$SXF" -c advice.detachedHead=false checkout -q FETCH_HEAD >> "$LOGX/searxng.log" 2>&1 \
     && [ "$(git -C "$SXF" rev-parse HEAD 2>/dev/null)" = "$SEARXNG_COMMIT" ] \
     && python3 -m venv "$SXV" >> "$LOGX/searxng.log" 2>&1 \
     && "$SXV/bin/pip" install --disable-pip-version-check --no-input -U pip setuptools wheel >> "$LOGX/searxng.log" 2>&1 \
     && "$SXV/bin/pip" install --disable-pip-version-check --no-input -r "$SXF/requirements.txt" >> "$LOGX/searxng.log" 2>&1; then
    rm -rf "$SXF/.git"
    ok "SearXNG ${SEARXNG_COMMIT:0:9}"; sx_ok=1
  else
    falhou "searxng"; fim_log "$LOGX/searxng.log"; rm -rf "$SXF" "$SXV"
  fi
fi
if [ $sx_ok -eq 1 ]; then
  ln -sfn "$SXF" "$SXD/fonte"
  ln -sfn "$SXV" "$SXD/venv"
  printf '%s\n' "${SEARXNG_COMMIT:0:9}" > "$SXD/VERSAO"
  for velho in "$SXD"/fonte-* "$SXD"/venv-*; do
    case "$velho" in "$SXF"|"$SXV") ;; *) rm -rf "$velho" ;; esac
  done
  # configuracao: so na maquina (127.0.0.1:8977), resposta em JSON para o MCP, sem limitador.
  # A chave secreta continua a mesma entre atualizacoes.
  segredo="$(sed -n 's/^  secret_key: "\([0-9a-f]\{64\}\)"$/\1/p' "$SXD/settings.yml" 2>/dev/null | head -n1)"
  [ -n "$segredo" ] || segredo="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  cat > "$SXD/settings.yml" <<EOF
# Agente HX - SearXNG local do agente (gerado por instalar-extras.sh; o kit refaz este arquivo)
use_default_settings: true
general:
  instance_name: "Agente HX"
  enable_metrics: false
search:
  safe_search: 0
  autocomplete: ""
  formats:
    - html
    - json
server:
  port: 8977
  bind_address: "127.0.0.1"
  secret_key: "$segredo"
  limiter: false
  public_instance: false
  image_proxy: false
outgoing:
  request_timeout: 5.0
  max_request_timeout: 10.0
EOF
  chmod 644 "$SXD/settings.yml"
fi
npm_fixo mcp-searxng "$MCP_SEARXNG_VERSAO" mcp-searxng

# ------------------------------------------------------------------ Ghidra e JADX (vindos do Windows)
passo "Ghidra e JADX (copiados do seu C:\\tools)"
if [ -f "$STAGING/ghidra.tar" ]; then
  nome="$(tar -tf "$STAGING/ghidra.tar" 2>/dev/null | head -n1 | cut -d/ -f1)"
  if [[ "$nome" =~ ^ghidra_[0-9A-Za-z._-]+$ ]]; then
    mkdir -p "$EXTRAS/ghidra"
    rm -rf "${EXTRAS:?}/ghidra/$nome"
    if tar -xf "$STAGING/ghidra.tar" -C "$EXTRAS/ghidra" --no-same-owner; then
      g="$EXTRAS/ghidra/$nome"
      chmod -R u=rwX,go=rX "$g"
      # o tar feito no Windows nao guarda o "pode executar" dos programas do Linux
      find "$g" -type f \( -name ghidraRun -o -name '*.sh' -o -path '*/support/*' -o -path '*/server/*' \
        -o -path '*/os/linux_x86_64/*' \) -exec chmod 755 {} +
      ln -sfn "$g" "$EXTRAS/ghidra/atual"
      ok "$nome"
    else
      falhou "ghidra (nao consegui extrair)"
    fi
  else
    falhou "ghidra (arquivo inesperado)"
  fi
elif [ -e "$EXTRAS/ghidra/atual" ]; then
  ok "$(basename "$(readlink -f "$EXTRAS/ghidra/atual")") (ja estava)"
else
  nota "sem Ghidra no C:\\tools: o REA analisa JavaScript, Electron e .NET mesmo assim"
fi
jadx_novo="$(find "$STAGING" -maxdepth 1 -name 'jadx*.jar' 2>/dev/null | sort | tail -n1)"
if [ -n "$jadx_novo" ]; then
  if install -D -m 644 "$jadx_novo" "$EXTRAS/jadx/$(basename "$jadx_novo")"; then ok "$(basename "$jadx_novo")"; else falhou "jadx"; fi
elif [ -n "$(find "$EXTRAS/jadx" -maxdepth 1 -name 'jadx*.jar' 2>/dev/null | head -n1)" ]; then
  ok "jadx (ja estava)"
else
  nota "sem JADX no C:\\tools (so faz falta para apps Android)"
fi

# ------------------------------------------------------------------ .NET (para o nt8-compilar)
passo "SDK do .NET $DOTNET_CANAL (oficial, conferido por SHA-512): o nt8-compilar compila NinjaScript com ele"
DN="$EXTRAS/dotnet"
if [ -x "$DN/dotnet" ] && "$DN/dotnet" --list-sdks 2>/dev/null | grep -q "^${DOTNET_CANAL%%.*}\."; then
  ok "dotnet $("$DN/dotnet" --version 2>/dev/null | head -n1) (ja estava)"
else
  tmp="$(mktemp -d)"
  meta="https://builds.dotnet.microsoft.com/dotnet/release-metadata/$DOTNET_CANAL/releases.json"
  if curl -fsSL --retry 3 -o "$tmp/releases.json" "$meta"; then
    dver="$(jq -r '."latest-sdk" // empty' "$tmp/releases.json" 2>/dev/null)"
    linha="$(jq -r --arg v "$dver" '[.releases[] | (.sdks // [.sdk])[] | select(.version == $v) | .files[]
              | select(.rid == "linux-x64" and (.name | endswith(".tar.gz")))] | first | "\(.hash) \(.url)"' \
              "$tmp/releases.json" 2>/dev/null)"
    dhash="${linha%% *}"
    durl="${linha#* }"
    if [ -n "$dver" ] && [[ "$dhash" =~ ^[0-9a-fA-F]{128}$ ]] && [[ "$durl" == https://* ]] \
       && curl -fsSL --retry 3 -o "$tmp/sdk.tar.gz" "$durl" \
       && printf '%s  %s\n' "${dhash,,}" "$tmp/sdk.tar.gz" | sha512sum -c --status; then
      rm -rf "$DN.novo"
      mkdir -p "$DN.novo"
      if tar -xzf "$tmp/sdk.tar.gz" -C "$DN.novo" --no-same-owner; then
        rm -rf "$DN.velho"
        [ -e "$DN" ] && mv "$DN" "$DN.velho"
        mv "$DN.novo" "$DN"
        rm -rf "$DN.velho"
        ok "dotnet $dver"
      else
        falhou "dotnet (nao consegui extrair)"; rm -rf "$DN.novo"
      fi
    else
      falhou "dotnet (download ou SHA-512 nao conferiu)"
    fi
  else
    falhou "dotnet (sem acesso a $meta)"
  fi
  rm -rf "$tmp"
fi
liga_bin "$DN/dotnet"
if [ -x "$DN/dotnet" ] && [ -f "$KIT/bin/nt8-compilar.py" ]; then
  # baixa (como o usuario do agente) o pacote de referencia do .NET Framework 4.8 que o NinjaScript usa
  if como_usuario "AGENTE_HX_EXTRAS_DIR='$EXTRAS' python3 '$KIT/bin/nt8-compilar.py' --preparar" > "$LOGX/nt8-preparo.log" 2>&1; then
    ok "nt8-compilar pronto (referencias do .NET Framework 4.8 no cache)"
  else
    falhou "nt8-compilar (preparo)"; fim_log "$LOGX/nt8-preparo.log"
  fi
fi

# ------------------------------------------------------------------ ambiente das ferramentas extras
passo "Configuracao do REA e do .NET"
{
  echo "# Agente HX - ambiente das ferramentas extras (gerado por instalar-extras.sh; o kit carrega este arquivo)"
  echo "REA_MCP_INPUT_SCHEMA_PROFILE=compact"
  echo "REA_MCP_OUTPUT_SCHEMA_PROFILE=off"
  jh="$(find /usr/lib/jvm -maxdepth 1 -name 'java-21-openjdk-*' 2>/dev/null | sort | head -n1)"
  [ -n "$jh" ] && echo "JAVA_HOME=$jh"
  [ -e "$EXTRAS/ghidra/atual" ] && echo "GHIDRA_INSTALL_DIR=$(readlink -f "$EXTRAS/ghidra/atual")"
  jj="$(find "$EXTRAS/jadx" -maxdepth 1 -name 'jadx*.jar' 2>/dev/null | sort | tail -n1)"
  [ -n "$jj" ] && echo "REA_JADX_MCP_JAR=$jj"
  if [ -x "$EXTRAS/dotnet/dotnet" ]; then
    echo "DOTNET_ROOT=$EXTRAS/dotnet"
    echo "DOTNET_CLI_TELEMETRY_OPTOUT=1"
    echo "DOTNET_NOLOGO=1"
    echo "DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1"
  fi
} > "$EXTRAS/rea.env"
sed -n '2,$p' "$EXTRAS/rea.env" | sed 's/^/   /'

# ------------------------------------------------------------------ skills
passo "Skills (REA, Ponytail e seguranca) para o OpenCode e o Claude Code"
SK="$HOME_U/.claude/skills"
install -d -o "$USUARIO" -g "$USUARIO" "$HOME_U/.claude" "$SK"
liga_skill() {   # $1 pasta da skill, $2 nome
  local alvo="$SK/$2"
  if [ ! -f "$1/SKILL.md" ]; then falhou "skill $2"; return; fi
  if [ -e "$alvo" ] && [ ! -L "$alvo" ]; then nota "skill $2: ja existe uma sua com esse nome, deixei a sua"; return; fi
  ln -sfn "$1" "$alvo" && chown -h "$USUARIO:$USUARIO" "$alvo" && ok "skill $2"
}
if [ $rea_ok -eq 1 ]; then
  liga_skill "$NPMDIR/lib/node_modules/rea-agents/skills/reverse-engineer-anything" reverse-engineer-anything
fi
for s in "$KIT"/extras/skills/*/; do
  [ -d "$s" ] && liga_skill "${s%/}" "$(basename "$s")"
done
# O OpenCode tambem le ~/.claude/skills; os atalhos abaixo cobrem as versoes que so olham a pasta dele.
install -d -o "$USUARIO" -g "$USUARIO" "$HOME_U/.config" "$HOME_U/.config/opencode"
for d in skills skill; do
  if [ ! -e "$HOME_U/.config/opencode/$d" ]; then
    ln -s "$SK" "$HOME_U/.config/opencode/$d" && chown -h "$USUARIO:$USUARIO" "$HOME_U/.config/opencode/$d"
  fi
done

# ------------------------------------------------------------------ plugin do Claude Code
passo "Plugin pyright-lsp do Claude Code (marketplace oficial da Anthropic)"
if ! como_usuario 'command -v claude' >/dev/null 2>&1; then
  falhou "plugin pyright-lsp (Claude Code nao encontrado)"
elif como_usuario 'claude plugin list < /dev/null 2>/dev/null' | grep -q 'pyright-lsp@claude-plugins-official'; then
  ok "pyright-lsp (ja estava)"
else
  if ! como_usuario 'claude plugin marketplace list < /dev/null 2>/dev/null' | grep -q 'claude-plugins-official'; then
    como_usuario 'claude plugin marketplace add anthropics/claude-plugins-official < /dev/null' >/dev/null 2>&1 || true
  fi
  if como_usuario 'claude plugin install pyright-lsp@claude-plugins-official < /dev/null' >/dev/null 2>&1; then
    ok "pyright-lsp"
  else
    falhou "plugin pyright-lsp"
  fi
fi

# ------------------------------------------------------------------ fim
chmod -R go=rX "$EXTRAS" 2>/dev/null || true
echo
if [ ${#FALTOU[@]} -eq 0 ]; then
  rm -f "$EXTRAS/AVISOS.txt"
  echo "Pronto: plugins, MCPs e ferramentas instalados."
else
  printf '%s\n' "${FALTOU[@]}" > "$EXTRAS/AVISOS.txt"
  echo "Faltou: ${FALTOU[*]}"
fi
if node_serve && [ $rea_ok -eq 1 ]; then
  [ -n "$CARIMBO" ] && printf '%s\n' "$CARIMBO" > "$EXTRAS/.versao"
  exit 0
fi
rm -f "$EXTRAS/.versao"
exit 1
