#!/usr/bin/env bash
# Agente HX - libera UMA pasta do Windows para UMA conversa (so o root roda; chamado pelo 4-CONVERSAR).
#   agente-pasta.sh abrir <projeto> <ler|alterar> <caminho em base64> [subpasta protegida em base64 ...]
#   agente-pasta.sh fechar <projeto>
# A pasta aparece em /mnt/pc/<projeto>. Um vigia tira o acesso quando a conversa termina, mesmo se a janela
# for fechada no meio. O base64 evita que o caminho (acentos, espacos, barras) mude entre o Windows e aqui.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "rode como root (wsl -u root)" >&2; exit 2; }
USUARIO="${AGENTE_HX_USUARIO:-agente}"
BASE="${AGENTE_HX_PC_DIR:-/mnt/pc}"
ACAO="${1:-}"; PROJETO="${2:-}"
[[ "$PROJETO" =~ ^[a-z0-9][a-z0-9_-]{0,63}$ ]] || { echo "nome de projeto invalido" >&2; exit 2; }
PONTO="$BASE/$PROJETO"
TRAVA="$(getent passwd "$USUARIO" | cut -d: -f6)/projetos/$PROJETO/.agente/conversa.lock"

fechar() {
  local i
  for i in 1 2 3 4 5; do
    mountpoint -q "$PONTO" || break
    umount -R "$PONTO" 2>/dev/null || umount -R -l "$PONTO" 2>/dev/null || sleep 1
  done
  ! mountpoint -q "$PONTO" || { echo "nao consegui tirar o acesso a $PONTO" >&2; return 1; }
  rmdir "$PONTO" 2>/dev/null || true
}
# Olha a trava da conversa sem tentar pega-la (pegar faria a conversa achar que ja existe outra aberta).
conversando() {
  local no
  no="$(stat -c %i "$TRAVA" 2>/dev/null)" || return 1
  awk -v n="$no" '{ split($6, p, ":"); if ($2 == "FLOCK" && p[3] == n) achou = 1 } END { exit !achou }' /proc/locks
}
vigiar() {
  local i
  for i in $(seq "${AGENTE_HX_PC_INICIO:-120}"); do conversando && break; sleep 1; done
  while conversando; do sleep 2; done
  fechar
}

case "$ACAO" in
  fechar) fechar ;;
  vigiar) vigiar ;;
  abrir)
    case "${3:-}" in ler) MODO=ro ;; alterar) MODO=rw ;; *) echo "modo deve ser ler ou alterar" >&2; exit 2 ;; esac
    CAMINHO="$(printf '%s' "${4:-}" | base64 -d)"
    [ -n "$CAMINHO" ] || { echo "caminho vazio" >&2; exit 2; }
    shift 4
    if conversando; then echo "ja existe uma conversa aberta neste projeto" >&2; exit 2; fi
    fechar
    mkdir -p "$PONTO"
    chmod 755 "$BASE"
    mount -t drvfs "$CAMINHO" "$PONTO" -o "$MODO,noatime,uid=$(id -u "$USUARIO"),gid=$(id -g "$USUARIO"),umask=022" \
      || { rmdir "$PONTO"; echo "o WSL nao conseguiu abrir a pasta" >&2; exit 3; }
    # Subpastas protegidas: ficam escondidas atras de uma pasta vazia. Sem isso, nada e liberado.
    for item in "$@"; do
      sub="$(printf '%s' "$item" | base64 -d)"
      case "/$sub/" in *//*|*/../*|*/./*) fechar; echo "subpasta invalida" >&2; exit 2 ;; esac
      if [ -d "$PONTO/$sub" ] && ! mount -t tmpfs -o ro,size=4k,mode=555 tmpfs "$PONTO/$sub"; then
        fechar; echo "nao consegui proteger $sub" >&2; exit 3
      fi
    done
    setsid nohup "$0" vigiar "$PROJETO" >/dev/null 2>&1 < /dev/null &
    ;;
  *) echo "uso: agente-pasta.sh abrir|fechar ..." >&2; exit 2 ;;
esac
