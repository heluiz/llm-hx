#!/usr/bin/env bash
# Teste curto: o fim da rodada derruba o que o agente deixou (nohup/setsid) e poupa processo alheio.
# Roda numa copia, com agente e servidor falsos:  bash limpeza-rodada.sh [pasta wsl do kit]
set -u
WSL="${1:-$(cd "$(dirname "$0")/../wsl" && pwd)}"
B="$(mktemp -d /tmp/hxw-limpeza-XXXXXX)"
SRV=""; ALHEIO=""; OUTRA=""
trap 'kill $SRV $ALHEIO $OUTRA $(cat "$B"/pid.* 2>/dev/null) 2>/dev/null; rm -rf "$B"' EXIT
cp -r "$WSL" "$B/wsl"; mkdir -p "$B/bin" "$B/home" "$B/proj/p"
export HOME="$B/home" PROJETOS_DIR="$B/proj" AGENTE_HX_DIR="$B/wsl" AGENTE_HX_EXTRAS_DIR="$B/nada" AGENTE_HX_ESPERA_SEG=1
cat > "$B/fake.py" <<'FIM'
import http.server,sys
class H(http.server.BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def do_GET(s):
        s.send_response(200); s.end_headers()
        s.wfile.write(b'{"data":[{"id":"falso"}],"default_generation_settings":{"n_ctx":65536}}')
srv=http.server.HTTPServer(('127.0.0.1',0),H); open(sys.argv[1],'w').write(str(srv.server_port)); srv.serve_forever()
FIM
python3 "$B/fake.py" "$B/port" & SRV=$!
for _ in $(seq 50); do [ -s "$B/port" ] && break; sleep 0.2; done
cat > "$B/bin/opencode" <<FIM
#!/usr/bin/env bash
case "\$*" in *--help*) exit 0;; esac
nohup sleep 300 >/dev/null 2>&1 & echo \$! > "$B/pid.nohup"
setsid -f bash -c 'echo \$\$ > "$B/pid.setsid"; exec sleep 300' >/dev/null 2>&1
echo TAREFA_CONCLUIDA >> PROGRESS.md
FIM
chmod +x "$B/bin/opencode"; export PATH="$B/bin:$PATH"
cd "$B/proj/p" || exit 1
git init -q -b main; echo spec > SPEC.md; echo '- [ ] T01: algo' > PLAN.md
echo 'nohup sleep 300 >/dev/null 2>&1 & echo $! > '"$B/pid.verif" > verificar.sh
echo '.agente/' > .gitignore; git add -A; git -c user.name=t -c user.email=t@t commit -qm i
sleep 300 & ALHEIO=$!
AGENTE_HX_RODADA=outra sleep 300 & OUTRA=$!
timeout 60 bash "$B/wsl/bin/agente-loop.sh" p --rodadas 1 --porta "$(cat "$B/port")"
cod=$?
falhas=0
vivo() { [ -d "/proc/$1" ] && ! grep -q '^State:.*Z' "/proc/$1/status" 2>/dev/null; }
confere() { if eval "$1"; then echo "ok  $2"; else echo "FALHOU: $2"; falhas=1; fi; }
sleep 1
confere '[ $cod -eq 0 ]' "loop terminou com codigo 0 (saiu $cod)"
for q in nohup setsid verif; do
  confere '[ -s "$B/pid.$q" ] && ! vivo "$(cat "$B/pid.$q")"' "processo deixado ($q) foi encerrado"
done
confere 'vivo $ALHEIO' "processo alheio sobreviveu"
confere 'vivo $OUTRA' "processo com outra marca sobreviveu"
exit $falhas
