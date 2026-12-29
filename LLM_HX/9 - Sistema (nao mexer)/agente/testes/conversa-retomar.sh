#!/usr/bin/env bash
# Teste curto da conversa: retoma a conversa certa e entrega a configuracao certa a cada agente.
# Agentes e servidor falsos, tudo numa copia em /tmp:  bash conversa-retomar.sh [pasta wsl do kit]
set -u
WSL="${1:-$(cd "$(dirname "$0")/../wsl" && pwd)}"
B="$(mktemp -d /tmp/hxw-retomar-XXXXXX)"; SRV=""
trap 'kill $SRV 2>/dev/null; rm -rf "$B"' EXIT
cp -r "$WSL" "$B/wsl"; mkdir -p "$B/home/.local/bin" "$B/proj/p"
export HOME="$B/home" PROJETOS_DIR="$B/proj" AGENTE_HX_DIR="$B/wsl" AGENTE_HX_EXTRAS_DIR="$B/nada" AGENTE_HX_PAUSA_SEG=0 AGENTE_HX_ESPERA_SEG=1
export B
cat > "$B/fake.py" <<'FIM'
import http.server,sys
class H(http.server.BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def do_GET(s):
        s.send_response(200); s.end_headers()
        s.wfile.write(b'[{"n_ctx":65536,"n_prompt_tokens":30000,"next_token":[{"n_decoded":100}]}]' if 'slots' in s.path else b'{"data":[{"id":"falso"}],"default_generation_settings":{"n_ctx":65536}}')
srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),H); open(sys.argv[1],'w').write(str(srv.server_port)); srv.serve_forever()
FIM
python3 "$B/fake.py" "$B/port" & SRV=$!
for _ in $(seq 50); do [ -s "$B/port" ] && break; sleep 0.2; done
cat > "$B/home/.local/bin/opencode" <<'FIM'
#!/usr/bin/env bash
if [ "$1 $2" = "session list" ]; then
  echo '[{"id":"ses_loop","title":"HX rodada 3","directory":"'"$PWD"'"},{"id":"ses_outro","title":"x","directory":"/outro"},{"id":"ses_minha","title":"conversa","directory":"'"$PWD"'"}]'; exit 0; fi
printf '%s\n' "$@" > "$B/args"; cp "$OPENCODE_CONFIG" "$B/cfg"; echo "${AGENTE_HX_LOCAL:-}" > "$B/local"
FIM
cat > "$B/home/.local/bin/qwen" <<'FIM'
#!/usr/bin/env bash
printf '%s\n' "$@" > "$B/args"; cp "$QWEN_CODE_SYSTEM_SETTINGS_PATH" "$B/cfg"
[ ! -e "$B/semconversa" ] || case "$*" in *--continue*) echo "No conversation found to continue"; exit 1 ;; esac
FIM
chmod +x "$B"/home/.local/bin/*   # o kit poe esta pasta na frente do PATH
porta="$(cat "$B/port")"; falhas=0
conversa() { rm -f "$B/args" "$B/cfg"; bash "$B/wsl/bin/agente-conversar.sh" p --porta "$porta" "$@" < /dev/null > "$B/log" 2>&1; }
confere() { if [ -s "$B/args" ] && eval "$1"; then echo "ok  $2"; else echo "FALHOU: $2"; tail -5 "$B/log"; falhas=1; fi; }
conversa --agente opencode --continuar 1
confere '! grep -q -- --session "$B/args"' "primeira conversa: nada a retomar"
confere '[ "$(jq -c "[.compaction.preserve_recent_tokens, .tool_output.max_bytes]" "$B/cfg")" = "[4096,19660]" ]' "o OpenCode deixa folga para nao resumir sem parar"
confere 'grep -q "127.0.0.1" "$B/local"' "a barra de estado recebe o endereco do modelo local"
conversa --agente opencode --continuar 1
confere 'grep -qx ses_minha "$B/args"' "retoma a conversa deste projeto, nao a rodada do modo sozinho nem outro projeto"
conversa --agente opencode
confere '! grep -q -- --session "$B/args"' "sem terminal para perguntar: conversa nova"
conversa --agente qwen --continuar 1
confere '! grep -qx -- --continue "$B/args"' "a conversa do OpenCode nao vale para o Qwen Code"
conversa --agente qwen --continuar 1
confere 'grep -qx -- --continue "$B/args"' "o Qwen Code retoma a dele"
confere 'jq -e ".context.fileName | index(\"MEMORIA.md\")" "$B/cfg" >/dev/null' "o Qwen Code le a MEMORIA.md"
confere '[ "$(jq ".modelProviders.openai[0].generationConfig.contextWindowSize" "$B/cfg")" = 78136 ]' "o Qwen Code resume perto do fim do contexto, nao na metade"
touch "$B/semconversa"; conversa --agente qwen --continuar 1; conversa --agente qwen --continuar 1
confere '! grep -qx -- --continue "$B/args"' "se nao ha o que retomar, a vez seguinte abre conversa nova"
linha="$(jq -r .ui.statusLine.command "$B/cfg")"
confere '[ "$(sh -c "$linha")" = "30100 de 65536 tokens (45%)" ]' "linha de estado do Qwen Code mostra o contexto real"
kill $SRV; sleep 0.3
confere '[ "$(sh -c "$linha")" = "modelo local fora do ar" ]' "linha de estado avisa quando o modelo cai"
exit $falhas
