#!/usr/bin/env bash
# Agente HX - instalacao dentro da distro WSL do agente (rodado como root pelo 0-INSTALAR-AGENTE).
#   instalar.sh [--usuario agente] [--opencode 1.19.5] [--claude 2.1.319] [--so-scripts]
# --so-scripts: so atualiza os scripts do kit (nao mexe em pacotes nem nas ferramentas).
set -euo pipefail
ORIGEM="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USUARIO="agente"
OC_VERSAO="1.19.5"
CC_VERSAO="2.1.319"
SO_SCRIPTS=0
while [ $# -gt 0 ]; do
  case "$1" in
    --usuario) USUARIO="$2"; shift 2 ;;
    --opencode) OC_VERSAO="$2"; shift 2 ;;
    --claude) CC_VERSAO="$2"; shift 2 ;;
    --so-scripts) SO_SCRIPTS=1; shift ;;
    *) echo "opcao desconhecida: $1" >&2; exit 2 ;;
  esac
done
[ "$(id -u)" -eq 0 ] || { echo "rode como root (wsl -u root)" >&2; exit 2; }
[[ "$USUARIO" =~ ^[a-z][a-z0-9_-]{0,31}$ ]] || { echo "usuario invalido: $USUARIO" >&2; exit 2; }
passo() { printf '\n>>> %s\n' "$*"; }

if [ $SO_SCRIPTS -eq 0 ]; then
  passo "Pacotes do Ubuntu (git, python, pytest, jq, ripgrep...)"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -y
  apt-get -y -o Dpkg::Options::=--force-confold upgrade
  apt-get install -y --no-install-recommends \
    ca-certificates curl git jq python3 python3-pip python3-venv python3-pytest \
    ripgrep unzip xz-utils procps less nano util-linux tzdata build-essential sudo bubblewrap
  ln -sf /usr/share/zoneinfo/America/Sao_Paulo /etc/localtime
  echo "America/Sao_Paulo" > /etc/timezone
fi

passo "Usuario do agente: $USUARIO (sem sudo)"
if ! id -u "$USUARIO" >/dev/null 2>&1; then
  useradd -m -s /bin/bash "$USUARIO"
fi
install -d -o "$USUARIO" -g "$USUARIO" "/home/$USUARIO/projetos"

passo "Scripts do kit em /opt/agente-hx (somente leitura para o agente)"
if [ -d /opt/agente-hx ]; then
  rm -rf /opt/agente-hx.anterior
  mv /opt/agente-hx /opt/agente-hx.anterior
fi
mkdir -p /opt/agente-hx
cp -r "$ORIGEM"/. /opt/agente-hx/
chown -R root:root /opt/agente-hx
chmod -R u=rwX,go=rX /opt/agente-hx
chmod 755 /opt/agente-hx/bin/* /opt/agente-hx/instalar.sh
for s in /opt/agente-hx/bin/agente-*.sh; do
  ln -sf "$s" "/usr/local/bin/$(basename "$s" .sh)"
done
# nt8-compilar: confere se o NinjaScript compila como no NinjaTrader 8 (usa o .NET e a copia do Custom dos extras)
ln -sf /opt/agente-hx/bin/nt8-compilar.py /usr/local/bin/nt8-compilar

cat > /etc/profile.d/agente-hx.sh <<'EOF'
# Agente HX: ferramentas no PATH e sem atualizacao automatica
export PATH="$HOME/.opencode/bin:$HOME/.local/bin:$PATH"
export OPENCODE_DISABLE_AUTOUPDATE=1
export DISABLE_AUTOUPDATER=1
EOF

# Regras que valem em todo projeto, nos tres agentes: economizar contexto do modelo local, usar o REA
# pelo comando, nt8-compilar e busca na web. Um arquivo seu (sem a marca do kit na 1a linha) nao e trocado.
passo "Regras globais do agente (OpenCode, Claude Code e Qwen Code)"
REGRAS=/opt/agente-hx/prompts/regras-globais.md
MARCA='<!-- agente-hx: regras globais'
install -d -o "$USUARIO" -g "$USUARIO" "/home/$USUARIO/.config" "/home/$USUARIO/.config/opencode" "/home/$USUARIO/.claude" "/home/$USUARIO/.qwen"
for alvo in "/home/$USUARIO/.config/opencode/AGENTS.md" "/home/$USUARIO/.claude/CLAUDE.md" "/home/$USUARIO/.qwen/AGENTS.md"; do
  if [ -e "$alvo" ] && ! head -n 1 "$alvo" | grep -qF "$MARCA"; then
    echo "  $alvo: ja tem um arquivo seu, deixei como esta"
    continue
  fi
  install -m 644 -o "$USUARIO" -g "$USUARIO" "$REGRAS" "$alvo"
  echo "  ok: $alvo"
done

# ---------- Plataforma hibrida LLM-HX (orquestracao nuvem + agentes locais)
# Usuario "hx" (a plataforma) separado do usuario do agente: o agente nao le o banco, os tokens nem a
# auditoria. A plataforma so age nos projetos como o agente, pelo hx-run (unica regra do sudo).
if [ -d /opt/agente-hx/hx ]; then
  passo "Plataforma LLM-HX: usuario hx, ambiente Python fixo e sudo restrito"
  command -v sudo >/dev/null 2>&1 || { export DEBIAN_FRONTEND=noninteractive; apt-get update -y; apt-get install -y --no-install-recommends sudo python3-venv; }
  id -u hx >/dev/null 2>&1 || useradd --system --create-home --home-dir /var/lib/hx --shell /bin/bash hx
  chmod 700 /var/lib/hx
  # os projetos continuam sendo do agente: a plataforma nao le nem escreve neles diretamente
  # (tudo passa pelo hx-run, como o agente), entao nenhuma permissao dos projetos existentes muda
  install -d -o "$USUARIO" -g "$USUARIO" "/home/$USUARIO/projetos"
  chmod 755 /opt/agente-hx/hx/bin/*
  ln -sf /opt/agente-hx/hx/bin/hx /usr/local/bin/hx

  REQ=/opt/agente-hx/hx/requirements.lock
  VENV=/opt/agente-hx-venv
  NEWSUM="$(sha256sum "$REQ" | cut -d' ' -f1)"
  if [ ! -x "$VENV/bin/python" ] || [ "$(cat "$VENV/.req.sha256" 2>/dev/null)" != "$NEWSUM" ]; then
    echo "  instalando dependencias (versoes fixas, conferidas por hash)..."
    rm -rf "$VENV"
    python3 -m venv "$VENV"
    "$VENV/bin/pip" install --no-cache-dir --disable-pip-version-check --require-hashes -r "$REQ"
    echo "$NEWSUM" > "$VENV/.req.sha256"
  fi
  chown -R root:root "$VENV"
  chmod -R go-w "$VENV"

  SUDOERS=/etc/sudoers.d/llm-hx
  echo "hx ALL=($USUARIO) NOPASSWD: /opt/agente-hx/hx/bin/hx-run" > "$SUDOERS.tmp"
  chmod 440 "$SUDOERS.tmp"
  if visudo -cf "$SUDOERS.tmp" >/dev/null; then mv "$SUDOERS.tmp" "$SUDOERS"; else rm -f "$SUDOERS.tmp"; echo "  ERRO: regra do sudo invalida" >&2; exit 3; fi

  if [ ! -f /var/lib/hx/config.toml ]; then
    {
      echo '# LLM-HX - configuracao da plataforma (gerada pelo instalador; pode editar)'
      echo '[server]'
      echo 'port = 8077'
      echo ''
      echo '[paths]'
      echo "projects_dir = \"/home/$USUARIO/projetos\""
      echo ''
      echo '[[endpoints]]'
      echo 'name = "llamacpp"'
      echo 'kind = "llamacpp"'
      echo 'base_url = "http://127.0.0.1:8090/v1"'
      echo 'max_concurrency = 1'
      echo ''
      echo '[sandbox]'
      echo 'mode = "sudo-user"'
      echo "run_as = \"$USUARIO\""
      echo 'exec_wrapper = "/opt/agente-hx/hx/bin/hx-run"'
      echo 'command_policy = "padrao"'
      echo ''
      echo '[orchestration]'
      echo 'primary = "claude"'
      echo 'secondary = "codex"'
      echo 'fallback = "local"'
      echo 'reviewer = "codex"'
      echo 'autonomy = "supervisionado"'
    } > /var/lib/hx/config.toml
    chown hx:hx /var/lib/hx/config.toml
    chmod 600 /var/lib/hx/config.toml
  fi
  echo "  ok: plataforma em /opt/agente-hx/hx, dados em /var/lib/hx"
fi

if [ $SO_SCRIPTS -eq 0 ]; then
  passo "git do agente"
  runuser -l "$USUARIO" -c 'git config --global user.name "Agente HX"; git config --global user.email "agente@local"; git config --global init.defaultBranch main'

  passo "OpenCode $OC_VERSAO (versao fixa)"
  runuser -l "$USUARIO" -c "curl -fsSL https://opencode.ai/install | bash -s -- --version $OC_VERSAO"

  passo "Claude Code $CC_VERSAO (versao fixa; vai falar so com o seu llama-server)"
  runuser -l "$USUARIO" -c "curl -fsSL https://claude.ai/install.sh | bash -s $CC_VERSAO"
  install -d -o "$USUARIO" -g "$USUARIO" "/home/$USUARIO/.claude"
  if [ ! -f "/home/$USUARIO/.claude/settings.json" ]; then
    cat > "/home/$USUARIO/.claude/settings.json" <<'EOF'
{
  "env": {
    "DISABLE_AUTOUPDATER": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"
  }
}
EOF
    chown "$USUARIO:$USUARIO" "/home/$USUARIO/.claude/settings.json"
  fi
fi

passo "Isolamento: sem acesso ao disco C: e sem abrir programas do Windows"
BOOT_ATUAL="$(awk '/^\[/{b=($0 ~ /^\[boot\]/)} b' /etc/wsl.conf 2>/dev/null || true)"   # servicos que voce ligou no boot da distro
cat > /etc/wsl.conf <<EOF
# Agente HX - distro isolada do agente (gerado por instalar.sh)
[automount]
enabled = false
mountFsTab = false

[interop]
enabled = false
appendWindowsPath = false

[user]
default = $USUARIO
${BOOT_ATUAL:+
$BOOT_ATUAL}
EOF

if [ $SO_SCRIPTS -eq 1 ]; then
  passo "Pronto: scripts atualizados (nao precisa reiniciar a distro)."
else
  passo "Pronto. O Windows precisa reiniciar esta distro para o isolamento valer (o instalador faz isso)."
fi
