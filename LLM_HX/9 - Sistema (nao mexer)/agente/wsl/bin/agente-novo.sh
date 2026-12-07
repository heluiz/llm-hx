#!/usr/bin/env bash
# Agente HX - cria um projeto novo a partir do modelo.
#   agente-novo.sh <nome> [--exemplo | --ninjatrader]
# --exemplo: ja vem com SPEC/PLAN de uma calculadora de risco/retorno (bom para testar o loop).
# --ninjatrader: projeto de NinjaScript (NinjaTrader 8); o verificar.sh compila com o nt8-compilar.
set -euo pipefail
AQUI="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"   # resolve o atalho de /usr/local/bin
# shellcheck source=../lib/comum.sh
. "$AQUI/../lib/comum.sh"

NOME="${1:-}"
EXEMPLO=0
NT8=0
case "${2:-}" in
  --exemplo) EXEMPLO=1 ;;
  --ninjatrader) NT8=1 ;;
  "") ;;
  *) erro "opcao desconhecida: $2 (use --exemplo ou --ninjatrader)"; exit 2 ;;
esac
if ! nome_valido "$NOME"; then
  erro "nome invalido: '$NOME' (use minusculas, numeros e hifen; ex.: meu-app)"
  exit 2
fi
DEST="$PROJETOS_DIR/$NOME"
if [ -e "$DEST" ]; then erro "ja existe um projeto com esse nome: $DEST"; exit 2; fi

MODELO="$AGENTE_HX_DIR/modelo-projeto"
[ $EXEMPLO -eq 1 ] && MODELO="$AGENTE_HX_DIR/exemplo-projeto"
[ $NT8 -eq 1 ] && MODELO="$AGENTE_HX_DIR/modelo-ninjascript"
[ -d "$MODELO" ] || { erro "modelo nao encontrado: $MODELO"; exit 2; }

mkdir -p "$PROJETOS_DIR"
cp -r "$MODELO" "$DEST"
[ -f "$DEST/gitignore" ] && mv "$DEST/gitignore" "$DEST/.gitignore"
# o modelo de base (AGENTS.md, CLAUDE.md, verificar.sh) vale para o exemplo tambem
for f in AGENTS.md CLAUDE.md verificar.sh .gitignore; do
  if [ ! -e "$DEST/$f" ] && [ -e "$AGENTE_HX_DIR/modelo-projeto/${f#.}" ]; then cp "$AGENTE_HX_DIR/modelo-projeto/${f#.}" "$DEST/$f"; fi
done
chmod +x "$DEST/verificar.sh" 2>/dev/null || true

cd "$DEST"
git init -q -b main
git add -A
git -c user.name="Agente HX" -c user.email="agente@local" -c commit.gpgsign=false commit -qm "projeto criado a partir do modelo"

info "projeto criado: $DEST"
if [ $EXEMPLO -eq 1 ]; then
  echo "Exemplo pronto: pode rodar o agente direto (3-RODAR-AGENTE)."
elif [ $NT8 -eq 1 ]; then
  echo "Projeto NinjaScript: edite SPEC.md (o que o script faz) e PLAN.md (tarefas) antes de rodar o agente."
  echo "O verificar.sh compila com o nt8-compilar, junto com a copia do seu Custom do NinjaTrader."
  echo "Quando ficar pronto, copie os .cs para Documentos\\NinjaTrader 8\\bin\\Custom (mesmas pastas) e compile no NinjaTrader (F5)."
else
  echo "Agora edite SPEC.md (o que construir) e PLAN.md (lista de tarefas) antes de rodar o agente."
fi
