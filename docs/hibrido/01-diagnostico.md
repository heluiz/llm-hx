# 1. Diagnóstico do ambiente e do repositório

## 1.1 Ambiente-alvo

| Item | Valor | Fonte |
|---|---|---|
| Máquina | Notebook Predator · Intel i9-14900HX · RTX 4070 Laptop **8 GB** · 32 GB RAM | pedido do projeto |
| Sistema | Windows 11 + WSL2 com CUDA | pedido do projeto |
| Distro do agente | `AgenteHX` (Ubuntu 24.04) em `C:\LLM\Agente\wsl`, sem acesso ao C:, sem programas do Windows, agente sem sudo | `README.md`, `agente\config.json` |
| Servidor de modelo | llama.cpp (`llama-server`) na porta 8090, contexto padrão 65 536, modelo padrão `qwen36-35b-a3b`, `--fit on` | `agente\config.json`, `agente-servidor.ps1` |
| Pausa do pregão | seg–sex, 09:00–13:30 (o supervisor desliga o modelo) | `agente\config.json` |
| Agentes já existentes | OpenCode 1.19.5 e Claude Code 2.1.319 dentro da distro, falando só com o llama.cpp | `agente\config.json` |

**Detecção automática.** A plataforma detecta sozinha o hardware e o software ao abrir: a ponte do
Windows (`hx-host.ps1`) envia o inventário (CPU, RAM, GPUs via `nvidia-smi`, versões de `claude`,
`codex`, `opencode`, `ollama`, `lms`, `node`, `git`, `python`, `wsl`, modelos baixados e versão do
llama.cpp) e métricas a cada 3 s; dentro da distro, `hx doctor` e a aba **Configurações → Diagnóstico**
mostram o lado Linux. Esse inventário só existe quando a plataforma roda na sua máquina — o
desenvolvimento foi feito num contêiner Linux na nuvem, sem acesso ao Predator.

## 1.2 O repositório antes da plataforma

- Estrutura por área: `1 - Texto (LLMs)`, `2 - Imagem (ComfyUI)`, `3 - Voz (Voicebox)`,
  `4 - Agente (tarefas longas)` e `9 - Sistema (nao mexer)` (scripts), mais `C-LLM/` (ferramentas e
  parâmetros afinados).
- O agente local já tinha dois modos — conversa e “sozinho” (laço de rodadas com `PLAN.md`,
  `verificar.sh` e commit por tarefa) —, molde de conversa corrigido para os Qwen 3.5+ (que recusam uma
  segunda mensagem de sistema), regras globais dos agentes, plugins (REA, Ponytail, Pyright) com o MCP
  do REA desligado por consumir contexto demais.
- Histórico: 7 commits na `main` (versão inicial → agente local, plugins, molde corrigido, skills de
  segurança, regras globais). Arquivos `.gitattributes` mantêm CRLF nos scripts do Windows.

**O que foi preservado:** tudo. A plataforma entrou só com arquivos novos (`wsl/hx/`, `hx-*.ps1`, a pasta
`5 - Plataforma Hibrida`, `docs/hibrido/`) e um bloco novo no `instalar.sh`. Nenhuma permissão dos
projetos existentes muda. O desenvolvimento foi feito na branch `hibrido-orquestracao` e juntado na `main` em
06/12/2026, depois da validação no Predator.

## 1.3 Pontos de atenção encontrados

| Ponto | Tratamento |
|---|---|
| `.gitignore` do repositório ignora `models/` e `api/` (pensado para pesos e saídas) | Pacotes da plataforma nomeados `hx/llm` e `hx/server` |
| Scripts sem extensão poderiam virar CRLF num checkout do Windows | `.gitattributes`: `**/hx/bin/* -text`, `*.toml -text`, `*.lock -text` |
| O modelo some durante a pausa do pregão | A fila espera sem gastar tentativas e retoma sozinha |
| Os agentes rodam com permissões amplas dentro da distro | Separação de usuários e `hx-run` (ver `04-seguranca.md`) |
| Projetos de terceiros pesquisados usam `--dangerously-skip-permissions` por padrão | Nenhum foi adotado como base; a ponte recusa esse parâmetro |

## 1.4 Decisão de projeto: pouca fricção

Pelo pedido, autorização só para o que é crítico, irreversível ou fora do escopo. Por isso o padrão é
`supervisionado`: os agentes trabalham sozinhos dentro do projeto e só pedem aprovação para rede e
instalação; o crítico é bloqueado sem perguntar; tudo fica auditado e reversível pelo git.
