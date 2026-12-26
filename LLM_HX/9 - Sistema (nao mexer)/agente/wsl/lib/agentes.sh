# shellcheck shell=bash
# Agente HX - pecas comuns do loop (agente-loop.sh) e da conversa (agente-conversar.sh):
#   - ajustes por modelo (o Qwen4 pensa antes de responder);
#   - servidores MCP opcionais: Serena (le e edita codigo por simbolo) e busca na web (SearXNG local);
#   - plugin DCP do OpenCode (poda o que ja nao serve no contexto) e a configuracao do Qwen Code.
# Carregado depois de lib/comum.sh. Mensagens so com ASCII.

EX_NPM="$AGENTE_HX_EXTRAS_DIR/npm"
SERENA_BIN="$AGENTE_HX_EXTRAS_DIR/serena/bin/serena"
BUSCAWEB_BIN="$AGENTE_HX_DIR/bin/agente-buscaweb.sh"
DCP_DIR="$EX_NPM/lib/node_modules/@tarquinen/opencode-dcp"
# ferramentas do mcp-searxng que so gastam contexto (ficam escondidas)
BUSCAWEB_ESCONDIDAS=(searxng_search_suggestions searxng_instance_info)

tem_serena()   { [ -x "$SERENA_BIN" ]; }
tem_buscaweb() { [ -x "$AGENTE_HX_EXTRAS_DIR/searxng/venv/bin/python" ] && [ -x "$EX_NPM/bin/mcp-searxng" ] && [ -x "$BUSCAWEB_BIN" ]; }
tem_dcp()      { [ -f "$DCP_DIR/package.json" ]; }
tem_qwen()     { command -v qwen >/dev/null 2>&1; }

# "0"/"1" a partir de 0/1/sim/nao/true/false (padrao: $2)
liga_desliga() {
  case "${1:-}" in
    1|sim|s|true|True|yes|on) echo 1 ;;
    0|nao|n|false|False|no|off) echo 0 ;;
    *) echo "${2:-0}" ;;
  esac
}

# Qwen4 e Nemotron Lightning usam raciocinio entre chamadas de ferramenta.
modelo_pensa() { case "${1:-}" in qwen4*|nemotron-3.5-lightning-30b-a3b) return 0 ;; *) return 1 ;; esac; }
saida_padrao() {   # tokens de saida por resposta
  if [ -n "${AGENTE_HX_OUTPUT_TOKENS:-}" ]; then echo "$AGENTE_HX_OUTPUT_TOKENS"; return; fi
  if modelo_pensa "${1:-}"; then echo 16384; else echo 8192; fi
}

# Projeto com Serena: a pasta .serena/ (cache e configuracao dele) nao entra no git.
gitignore_extras() {
  if [ -s .gitignore ] && [ -n "$(tail -c1 .gitignore)" ]; then printf '\n' >> .gitignore; fi
  grep -qxF '.serena/' .gitignore 2>/dev/null || printf '.serena/\n' >> .gitignore
}

# O Serena cria .serena/project.yml na 1a vez. Num projeto ainda sem codigo ele fica sem linguagem
# ("language_servers: []") e nao detecta mais sozinho: enquanto estiver vazio, apaga para ele detectar de novo.
serena_redetectar() {
  if [ -f .serena/project.yml ] && grep -qE '^language_servers: *\[\] *$' .serena/project.yml; then
    rm -f .serena/project.yml
  fi
  return 0
}

# mcp_servidores <serena 0|1> <web 0|1> <agente>  ->  JSON {nome: {command, args, env}}
mcp_servidores() {
  local ctx=ide
  [ "${3:-}" = claude ] && ctx=claude-code
  jq -cn --argjson s "$1" --argjson w "$2" --arg sbin "$SERENA_BIN" --arg wbin "$BUSCAWEB_BIN" --arg ctx "$ctx" '
    (if $s == 1 then {serena: {command: $sbin, env: {},
       args: ["start-mcp-server", "--context", $ctx, "--project-from-cwd",
              "--mode", "interactive", "--mode", "editing", "--mode", "no-onboarding", "--mode", "no-memories",
              "--enable-web-dashboard", "false", "--open-web-dashboard", "false",
              "--enable-gui-log-window", "false", "--log-level", "WARNING"]}} else {} end)
    + (if $w == 1 then {buscaweb: {command: $wbin, args: [], env: {}}} else {} end)'
}

# --- OpenCode: filtros jq aplicados sobre o opencode.json gerado pelo loop/conversa

# O OpenCode conta 4 caracteres por token; registro e tabela cheios de numeros gastam 2,5 vezes isso. Com os padroes
# dele, a parte recente guardada no resumo ja nao cabia no contexto e ele resumia sem parar. Medido em 26/12/2026.
# No modelo local: guarda menos ao pe da letra (1/16 do contexto) e corta antes a saida enorme de ferramenta
# (o resto dela fica num arquivo que o agente pode consultar).
OC_FOLGA='if .provider.llamacpp then ([.provider.llamacpp.models[].limit.context] | min) as $c
  | .compaction.preserve_recent_tokens = ($c / 16 | floor) | .tool_output.max_bytes = ($c * 3 / 10 | floor) else . end'

# hx-falas.js: depois de um resumo, reapresenta ao pe da letra o que o usuario escreveu antes dele.
OC_FALAS='if .provider.llamacpp then .plugin = ((.plugin // []) + [$p] | unique) else . end'

# oc_modelo <modelo>: folga do contexto local, falas preservadas e raciocinio entre chamadas (campo reasoning_content)
oc_modelo() { jq "$OC_FOLGA" | jq --arg p "file://$AGENTE_HX_DIR/lib/hx-falas.js" "$OC_FALAS" | oc_pensa "${1:-}"; }
oc_pensa() {
  if modelo_pensa "${1:-}"; then
    jq --arg m "$1" '.provider.llamacpp.models[$m].reasoning = true
                     | .provider.llamacpp.models[$m].interleaved = {field: "reasoning_content"}'
  else
    cat
  fi
}

# oc_mcp <mcp-json> <loop|conversa>: servidores MCP locais + permissoes das ferramentas deles
oc_mcp() {
  local esc
  esc="$(printf '%s\n' "${BUSCAWEB_ESCONDIDAS[@]}" | jq -R . | jq -sc .)"
  jq --argjson mcp "$1" --arg modo "$2" --argjson esc "$esc" '
    reduce ($mcp | to_entries[]) as $e (.;
      .mcp[$e.key] = {type: "local", command: ([$e.value.command] + $e.value.args), enabled: true,
                      environment: $e.value.env, timeout: 300000}
      | .permission[$e.key + "_*"] = "allow")
    | if $mcp.buscaweb then
        reduce $esc[] as $t (.; .permission["buscaweb_" + $t] = "deny")
        | if $modo == "conversa" then .permission["buscaweb_web_url_read"] = "ask" else . end
      else . end'
}

# oc_dcp: plugin DCP (Dynamic Context Pruning) instalado pelos extras
oc_dcp() { jq --arg p "file://$DCP_DIR" '.plugin = ((.plugin // []) + [$p] | unique)'; }

# --- Claude Code

# claude_mcp <mcp-json> -> JSON para --mcp-config
claude_mcp() {
  jq -c '{mcpServers: (to_entries | map({key, value: {type: "stdio", command: .value.command,
                                                       args: .value.args, env: .value.env}}) | from_entries)}' <<< "$1"
}
# ferramentas do MCP de busca que o Claude Code nao precisa ver
claude_mcp_escondidas() { local t; for t in "${BUSCAWEB_ESCONDIDAS[@]}"; do printf 'mcp__buscaweb__%s\n' "$t"; done; }

# --- Qwen Code: configuracao completa num arquivo proprio (QWEN_CODE_SYSTEM_SETTINGS_PATH, maior prioridade).
# config_qwen <arquivo> <loop|conversa> <mcp-json>   (usa MODELO, URL, CTX e SAIDA do script)
# No chat, o Serena pede confirmacao como os comandos do terminal (o REPL dele roda Python); a busca nao.
# O Qwen Code resume a conversa em "janela - 33000" (reservas fixas, pensadas para janelas de 200 mil): com 65536
# seriam so 32 mil, e ele ainda devolve ate 25 mil em arquivos depois de resumir. janela_qwen devolve a janela a
# declarar para o resumo comecar quando faltar uma resposta e 4 mil de folga para o contexto real acabar.
janela_qwen() {   # $1 contexto real, $2 saida
  local j=$(($1 - $2 - 4000 + 33000))
  if [ $j -gt "$1" ] && [ $((j * 85 / 100)) -gt $(($1 - $2 - 4000)) ]; then echo $j; else echo "$1"; fi
}
config_qwen() {
  local esc linha
  # linha de estado: contexto real (o percentual do proprio programa usa a janela declarada) e se o modelo esta no ar
  linha="s=\$(curl -sf -m 2 $URL/slots) && printf %s \"\$s\" | jq -r '.[0] | (.n_prompt_tokens + (.next_token[0].n_decoded // 0)) as \$u | \"\(\$u) de \(.n_ctx) tokens (\(\$u * 100 / .n_ctx | floor)%)\"' || echo 'modelo local fora do ar'"
  esc="$(printf '%s\n' "${BUSCAWEB_ESCONDIDAS[@]}" | jq -R . | jq -sc .)"
  jq -n --arg m "$MODELO" --arg url "$URL/v1" --argjson ctx "$(janela_qwen "$CTX" "$SAIDA")" --argjson saida "$SAIDA" \
        --arg modo "$2" --arg linha "$linha" --arg falas "node '$AGENTE_HX_DIR/lib/qwen-falas.mjs'" --argjson mcp "$3" --argjson esc "$esc" '{
    "$version": 4,
    modelProviders: {openai: [{id: $m, name: ("llama-server (Predator): " + $m), envKey: "AGENTE_HX_LLAMA_KEY",
                               baseUrl: $url,
                               generationConfig: {timeout: 1800000, streamIdleTimeoutMs: 0, maxRetries: 1,
                                                  contextWindowSize: $ctx, samplingParams: {max_tokens: $saida}}}]},
    security: {auth: {selectedType: "openai"}, folderTrust: {enabled: false}},
    model: {name: $m, baseUrl: $url, catalogRefresh: false},
    privacy: {usageStatisticsEnabled: false},
    general: {enableAutoUpdate: false, terminalBell: false, preventSystemSleep: false,
              gitCoAuthor: {commit: false, pr: false}, outputLanguage: "Portuguese (Brazil)", chatRecording: ($modo == "conversa")},
    ui: {enableUserFeedback: false, enableFollowupSuggestions: false, hideTips: true, enableWelcomeBack: false,
         statusLine: {type: "command", command: $linha, refreshInterval: 3, hideContextIndicator: true}},
    # antes do resumo automatico: so resumir; depois dele e ao retomar: as falas do usuario de volta (lib/qwen-falas.mjs)
    hooks: ({hooks: [{type: "command", command: $falas, name: "hx-falas", timeout: 20}]}
            | {PreCompact: [.], SessionStart: [. + {matcher: "compact|resume"}]}),
    memory: {enableManagedAutoMemory: false, enableManagedAutoDream: false, enableAutoSkill: false},
    skills: {disabledLevels: ["bundled"], directories: ["~/.claude/skills"]},
    context: {fileName: ["AGENTS.md", "QWEN.md", "MEMORIA.md"]},
    tools: {webSearch: {enabled: false}},
    permissions: (if $modo == "loop" then
                    {deny: ["Bash(git commit *)", "Bash(git push *)", "Bash(git reset *)", "Bash(git checkout *)",
                            "Bash(git clean *)", "Bash(git stash *)", "Bash(git rebase *)", "Bash(git restore *)",
                            "Bash(sudo *)"]}
                  else
                    {deny: ["Bash(sudo *)"],
                     ask: ["Bash(rm -r *)", "Bash(rm -rf *)", "Bash(git push *)", "Bash(git reset --hard*)",
                           "Bash(git clean *)"]}
                  end),
    mcpServers: ($mcp | to_entries | map({key, value: (.value + {timeout: 600000, alwaysLoadTools: true,
                     trust: ($modo == "loop" or .key == "buscaweb")}
                   + (if .key == "buscaweb" then {excludeTools: $esc} else {} end))}) | from_entries)
  }' > "$1"
}
