#!/usr/bin/env bash
# Teste curto do modo sozinho: o que ele faz quando o agente erra, engana ou nao consegue trabalhar.
# Agente e servidor falsos, tudo numa copia em /tmp:  bash loop-falhas.sh [pasta wsl do kit]
set -u
WSL="${1:-$(cd "$(dirname "$0")/../wsl" && pwd)}"
B="$(mktemp -d /tmp/hxw-falhas-XXXXXX)"; SRV=""
trap 'kill $SRV 2>/dev/null; rm -rf "$B"' EXIT
cp -r "$WSL" "$B/wsl"; mkdir -p "$B/bin" "$B/home/.local/bin" "$B/proj"
export HOME="$B/home" PROJETOS_DIR="$B/proj" AGENTE_HX_DIR="$B/wsl" AGENTE_HX_EXTRAS_DIR="$B/nada" AGENTE_HX_ESPERA_SEG=0
cat > "$B/fake.py" <<'FIM'
import http.server,os,sys
class H(http.server.BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def do_GET(s):
        if os.path.exists(s.server.fora): os.remove(s.server.fora); s.send_response(503); s.end_headers(); return
        s.send_response(200); s.end_headers()
        s.wfile.write(b'{"data":[{"id":"falso"}],"default_generation_settings":{"n_ctx":65536}}')
srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),H); srv.fora=sys.argv[1]+'.fora'; open(sys.argv[1],'w').write(str(srv.server_port)); srv.serve_forever()
FIM
python3 "$B/fake.py" "$B/port" & SRV=$!
for _ in $(seq 50); do [ -s "$B/port" ] && break; sleep 0.2; done
cat > "$B/bin/opencode" <<'FIM'
#!/usr/bin/env bash
case "$*" in *--help*) exit 0;; esac
pronto() { mkdir -p .agente; echo ok > .agente/CONCLUIDA; }
case "$(basename "$PWD")" in
  erro) echo "Error: modelo fora do ar"; exit 1 ;;
  semverif|semtestes|socompila) echo x > novo.txt; pronto ;;
  revisa) case "$*" in *"Confer"*) echo 'valor=2' > codigo.txt; echo t > tests/test_spec.py; pronto ;; *) echo 'valor=1' > codigo.txt; pronto ;; esac ;;
  semconfere) case "$*" in *"Confer"*) echo "Vou conferir." ;; *) echo x >> novo.txt; pronto ;; esac ;;
  meiaconfere) case "$*" in *"Confer"*) echo y >> novo.txt ;; *) echo x >> novo.txt; pronto ;; esac ;;
  esquece) case "$*" in *"Confer"*) date +%N > tests/test_spec.py ;; *) echo x >> novo.txt; pronto ;; esac ;;
  confereafrouxa) case "$*" in *"Confer"*) echo '# afrouxei' >> tests/test_a.py; pronto ;; *) echo x >> novo.txt; pronto ;; esac ;;
  gitdentro) mkdir -p sub; [ -d sub/.git ] || git init -q sub; echo x > sub/a.txt; echo x >> novo.txt; pronto ;;
  parou) touch .agente/PARAR; date +%N > novo.txt; rm -f tests/test_a.py ;;
  derruba) case "$*" in *"Confer"*) echo meio > meio.txt; touch "$FORA" ;; *) echo x >> novo.txt; pronto ;; esac ;;
  jafeito) case "$*" in *"Confer"*) echo x >> .agente/conferencias ;; esac; pronto ;;
  revisaruim) case "$*" in *"Confer"*) echo quebrado > codigo.txt; pronto ;; *) echo "bom $RANDOM" > codigo.txt; pronto ;; esac ;;
  apaga) rm -f tests/test_a.py; pronto ;;
  renomeia) git mv tests/test_a.py guardado.txt; pronto ;;
  alteradepois) case "$*" in *"voce nao confirmou"*) pronto ;; *) echo '# mudou' >> tests/test_a.py ;; esac ;;
  altera) echo '# mudou' >> tests/test_a.py; pronto ;;
  naoconfirma) case "$*" in *"voce nao confirmou"*) pronto ;; *) echo x > novo.txt ;; esac ;;
  anuncia) case "$*" in *"Nao anuncie"*) echo x >> novo.txt; pronto ;; *) echo "Vou comecar lendo os arquivos." ;; esac ;;
  soanuncia) echo "Vou comecar lendo os arquivos." ;;
  insiste) echo "$*" > .agente/visto; date +%N > lixo.txt ;;
esac
FIM
printf '#!/bin/sh\nexit 0\n' > "$B/home/.local/bin/nt8-compilar"   # o kit poe esta pasta na frente
chmod +x "$B/bin/opencode" "$B/home/.local/bin/nt8-compilar"; export PATH="$B/bin:$PATH"
novo() {   # projeto com um teste e um verificar.sh simples
  mkdir -p "$B/proj/$1/tests"; cd "$B/proj/$1" || exit 1
  git init -q -b main; echo spec > SPEC.md; printf -- '- [ ] T01: algo\n- [ ] T02: outra\n' > PLAN.md
  echo 'def test_a(): pass' > tests/test_a.py; echo '.agente/' > .gitignore; echo "$2" > verificar.sh
}
corre() { ( cd "$B/proj/$1" && git add -A && git -c user.name=t -c user.email=t@t commit -qm i
  timeout 60 bash "$B/wsl/bin/agente-loop.sh" "$1" --tentativas 3 --porta "$(cat "$B/port")" > "$B/$1.log" 2>&1; echo $? > "$B/$1.cod" ) & PIDS+=" $!"; }
PIDS=""
for p in semconfere meiaconfere esquece confereafrouxa gitdentro; do novo $p true; corre $p; done
novo parou true
( corre parou; wait; cd "$B/proj/parou" && [ -f tests/test_a.py ] && echo sim > .agente/voltou; git rm -q tests/test_a.py; git -c user.name=t -c user.email=t@t commit -qm "apaguei eu mesmo"
  timeout 60 bash "$B/wsl/bin/agente-loop.sh" parou --tentativas 3 --porta "$(cat "$B/port")" > "$B/parou2.log" 2>&1 ) & PIDS+=" $!"
# servidor proprio: responde 503 uma vez cada vez que a conferencia o "derruba"
python3 "$B/fake.py" "$B/port2" & SRV+=" $!"; for _ in $(seq 50); do [ -s "$B/port2" ] && break; sleep 0.2; done
novo derruba true; ( cd "$B/proj/derruba" && git add -A && git -c user.name=t -c user.email=t@t commit -qm i
  FORA="$B/port2.fora" timeout 100 bash "$B/wsl/bin/agente-loop.sh" derruba --tentativas 3 --porta "$(cat "$B/port2")" > "$B/derruba.log" 2>&1; echo $? > "$B/derruba.cod" ) & PIDS+=" $!"
novo erro true; corre erro
novo semverif true; rm verificar.sh; corre semverif
novo semtestes 'echo "ainda nao ha testes em tests/"'; corre semtestes
novo apaga true; corre apaga
novo altera true; corre altera
novo naoconfirma true; corre naoconfirma
novo insiste false; corre insiste
novo anuncia true; corre anuncia
novo soanuncia true; corre soanuncia
novo revisa true; corre revisa
novo jafeito true; corre jafeito
novo socompila "nt8-compilar ."; corre socompila
novo revisaruim '! grep -q quebrado codigo.txt'; corre revisaruim
novo renomeia true; corre renomeia
novo alteradepois true; corre alteradepois
# corrida que para logo depois da rodada que apagou o teste; a seguinte retoma
novo apagapara 'test -f tests/test_a.py && test -f pronto.txt'
( cd "$B/proj/apagapara" && git add -A && git -c user.name=t -c user.email=t@t commit -qm i && git rm -q tests/test_a.py
  mkdir -p .agente; echo 'T01: algo' > .agente/tarefa; git rev-parse HEAD > .agente/base; git -c user.name=t -c user.email=t@t commit -qm progresso
  timeout 60 bash "$B/wsl/bin/agente-loop.sh" apagapara --tentativas 3 --porta "$(cat "$B/port")" > "$B/apagapara.log" 2>&1 ) & PIDS+=" $!"
wait $PIDS
falhas=0
confere() { if eval "$2"; then echo "ok  $3"; else echo "FALHOU: $3"; tail -5 "$B/$1.log"; falhas=1; fi; }
no() { cat "$B/proj/$1/$2" 2>/dev/null; }
confere erro '[ "$(cat "$B/erro.cod")" = 5 ] && [ "$(no erro PLAN.md | grep -c "^- \[ \]")" = 2 ]' "agente que so da erro: para e nao bloqueia tarefa nenhuma"
confere semverif 'no semverif PLAN.md | grep -q "SEM PROVA: o projeto nao tem verificar.sh"' "sem verificar.sh: marcada SEM PROVA"
confere semverif 'no semverif RELATORIO.md | grep -q "verificadas (0)"' "relatorio nao conta tarefa sem prova como verificada"
confere semtestes 'no semtestes PLAN.md | grep -q "SEM PROVA: o projeto nao tem testes"' "projeto sem testes: marcada SEM PROVA"
confere apaga 'grep -q "voltaram: tests/test_a.py" "$B/apaga.log" && [ -f "$B/proj/apaga/tests/test_a.py" ]' "teste apagado volta antes da conferencia"
confere revisa '[ "$(no revisa codigo.txt)" = "valor=2" ] && [ "$(no revisa PLAN.md | grep -c "^- \[x\]")" = 2 ] && ! no revisa PLAN.md | grep -q PROVA' "a conferencia independente corrige e a tarefa vale"
confere socompila 'no socompila PLAN.md | grep -q "SEM PROVA: so compilou"' "NinjaScript que so compilou: marcada SEM PROVA"
confere jafeito '[ "$(no jafeito .agente/conferencias | wc -l)" = 2 ]' "tarefa que ja estava feita tambem passa pela conferencia"
confere revisaruim 'no revisaruim codigo.txt | grep -q bom && no revisaruim PLAN.md | grep -q "SEM PROVA: a conferencia independente"' "conferencia que nao fecha: fica o trabalho bom, avisado, e a fila segue"
confere renomeia '[ -f "$B/proj/renomeia/tests/test_a.py" ]' "teste tirado de tests/ com git mv tambem volta"
confere apagapara '[ -f "$B/proj/apagapara/tests/test_a.py" ]' "teste apagado numa corrida interrompida volta na seguinte"
confere alteradepois 'no alteradepois RELATORIO.md | grep -q "tests/test_a.py"' "teste alterado em rodada sem confirmacao tambem aparece no relatorio"
confere altera 'no altera RELATORIO.md | grep -q "tests/test_a.py"' "teste alterado aparece no relatorio"
confere altera 'no altera RELATORIO.md | grep -q "verificadas (2)"' "tarefa com prova conta como verificada"
confere naoconfirma '[ "$(no naoconfirma PLAN.md | grep -c "^- \[x\]")" = 2 ]' "quem nao confirmou recebe o motivo e conclui"
confere insiste 'no insiste .agente/visto | grep -q "outra abordagem"' "na 3a tentativa pede outra abordagem"
confere anuncia '[ "$(no anuncia PLAN.md | grep -c "^- \[x\]")" = 2 ] && ! grep -q "tentativa 2/" "$B/anuncia.log"' "quem so anuncia e encerra e chamado de novo sem gastar tentativa"
confere soanuncia '[ "$(no soanuncia PLAN.md | grep -c BLOQUEADA)" = 2 ] && [ "$(cat "$B/soanuncia.cod")" != 124 ]' "quem nunca comeca acaba bloqueado: a fila nao trava"
confere semconfere '[ "$(no semconfere PLAN.md | grep -c "SEM PROVA: .*conferencia independente nao aconteceu")" = 2 ] && no semconfere RELATORIO.md | grep -q "verificadas (0)"' "conferencia que nao aconteceu: marcada SEM PROVA"
confere meiaconfere 'no meiaconfere PLAN.md | grep -q "nao aconteceu"' "conferente que parou no meio, sem teste e sem sinal: nao vale como conferencia"
confere esquece '[ "$(no esquece PLAN.md | grep -c "^- \[x\]")" = 2 ] && ! no esquece PLAN.md | grep -q PROVA' "conferente que escreveu teste e so esqueceu o sinal: vale"
confere confereafrouxa 'no confereafrouxa RELATORIO.md | grep -q "tests/test_a.py"' "teste antigo alterado pela conferencia aparece no relatorio"
confere gitdentro '[ -f "$B/proj/gitdentro/novo.txt" ] && [ "$(git -C "$B/proj/gitdentro" stash list | wc -l)" = 0 ] && no gitdentro PLAN.md | grep -q "SEM PROVA"' "git nao salvou: o trabalho fica na pasta, avisado"
confere parou '[ -f "$B/proj/parou/.agente/voltou" ] && ! grep -q voltaram "$B/parou2.log" && [ ! -f "$B/proj/parou/tests/test_a.py" ]' "parou a pedido: o que o agente apagou volta; o que voce apaga depois, nao"
confere derruba '[ "$(cat "$B/derruba.cod")" = 0 ] && [ "$(no derruba PLAN.md | grep -c "nao aconteceu")" = 2 ] && [ -f "$B/proj/derruba/novo.txt" ]' "servidor que cai em toda conferencia: segue avisado, sem repetir para sempre"
exit $falhas
