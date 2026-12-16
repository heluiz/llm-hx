# 3. Arquitetura

> Resumo: **a nuvem pensa, o local trabalha.** Claude Code e Codex (pelos CLIs oficiais, com as
> assinaturas já logadas) planejam, distribuem, supervisionam e revisam. Os agentes locais (modelo no
> llama.cpp) escrevem o código, rodam os testes e corrigem. O estado do projeto fica na plataforma, não
> no orquestrador — por isso dá para trocar de Claude para Codex (ou para o modelo local) no meio do
> projeto sem perder nada.

## 3.1 Visão geral

```mermaid
flowchart LR
  subgraph WIN["Windows 11 (Predator)"]
    U["Você\n(navegador / atalhos)"]
    BR["hx-host.ps1\nponte (saída, token próprio)"]
    CC["Claude Code CLI\n(assinatura logada)"]
    CX["Codex CLI\n(assinatura logada)"]
    LS["llama-server :8090\n(supervisor + pausa do pregão)"]
  end
  subgraph WSL["Distro AgenteHX (WSL2, sem acesso ao C:)"]
    subgraph HX["usuário hx — plataforma (127.0.0.1:8077)"]
      UI["Painel web + API REST/WS"]
      MCP["Servidor MCP /mcp\n(ferramentas hx_*)"]
      ORQ["Gerente de orquestradores\nprimário → secundário → contingência"]
      ENG["Motor de tarefas\nDAG · tentativas · orçamento · git"]
      DB[("SQLite\ntarefas · memória · auditoria")]
    end
    subgraph AG["usuário agente — execução"]
      RUN["hx-run (sudo, regra única)"]
      EX["17 agentes executores\n(nativo / OpenCode / Claude-local)"]
      PJ["~/projetos/*\n(git próprio de cada projeto)"]
    end
  end
  U --> UI
  UI --> ORQ
  ORQ -- "job orchestrator.run" --> BR
  BR --> CC & CX
  CC -- "MCP + token" --> MCP
  CX -- "MCP + token" --> MCP
  MCP --> ENG
  ENG --> DB
  ENG -- "sudo -u agente hx-run" --> RUN --> EX --> PJ
  EX -- "OpenAI API" --> LS
```

## 3.2 Componentes

| Componente | Onde | Papel |
|---|---|---|
| `hx serve` (`hx/server/app.py`) | WSL, usuário `hx`, só em 127.0.0.1 | Painel, API REST/WebSocket, servidor MCP, ponte com o Windows; protege Host/Origin, exige token, CSP |
| Motor (`hx/engine/engine.py`) | idem | Fila com dependências (DAG), agendador, tentativas com retorno do erro, verificação por testes, proteção contra alteração destrutiva, revisão, parada de emergência, retomada após reinício |
| Roteador (`hx/engine/router.py`) | idem | Especialidade, complexidade, raciocínio, privacidade, histórico de desempenho; local primeiro; escala para a nuvem só quando faz sentido e a privacidade permite |
| Agentes (`hx/agents/`) | executam como `agente` | 17 especialistas compartilhando o mesmo modelo (planejador, programador, pesquisador, frontend, backend, banco de dados, devops, testador, revisor, documentador, segurança defensiva, auditor, desempenho, terminal, arquivos, navegador, gerente de projeto) |
| Sandbox (`sandbox.py`, `bin/hx-run`) | sudo → `agente` | Cada comando roda como o usuário do agente, com ambiente limpo, limites (`ulimit`, tempo) e marca para ser derrubado (cancelamento/emergência) |
| Workspace (`workspace.py`, `fsops.py`) | como `agente` | Toda leitura/escrita na pasta do projeto é feita pelo usuário do agente — a plataforma nunca abre arquivos ali (ver segurança) |
| Git (`gitops.py`) | como `agente` | Ponto de restauração antes de cada tentativa, commit quando passa; tentativa que falha vira `.patch` na pasta da plataforma |
| Orquestradores (`hx/orchestrators/`) | Windows (ponte) ou Linux | Claude Code (`claude -p`), Codex (`codex exec`), OpenCode (`opencode run`), modelo local (planejador JSON), API OpenAI-compatível (opcional) |
| Ponte do Windows (`hx-host.ps1`) | Windows | Só conexões de saída para 127.0.0.1; lista fechada de trabalhos (rodar orquestrador, ligar/desligar modelo, inventário, métricas, matar processo); confere os argumentos dos CLIs |
| Registro de modelos (`hx/llm/`) | WSL | Descobre modelos, contexto, carrega/descarrega (modo roteador do llama.cpp, Ollama ou pela ponte), mede desempenho por modelo/especialidade |

## 3.3 CLI × MCP × API — qual usar para quê

| Mecanismo | Quem usa | Para quê | Por quê |
|---|---|---|---|
| **CLI em modo não interativo** (`claude -p --output-format stream-json`, `codex exec --json`) | a plataforma | **Iniciar** uma sessão de orquestração com a assinatura já logada | É o mecanismo oficialmente suportado para automação; devolve uso de tokens medido; as permissões são fechadas por parâmetros (`--allowedTools mcp__hx`, `--disallowedTools Bash Edit Write…`, `--sandbox read-only`) |
| **MCP** (Streamable HTTP + token) | Claude Code, Codex, OpenCode | O orquestrador **conversa com a plataforma**: cria tarefas, espera, lê resultados e diffs, revisa | Padrão aberto e tipado, igual para os três; funciona também numa sessão interativa sua do Claude Code (depois de `2-CONECTAR`) |
| **API REST/WebSocket** | painel, scripts PowerShell, `hx bench` | Interface, ponte, benchmarks | Não é exposta a modelos |
| **API OpenAI-compatível** | agentes locais → llama-server | Inferência local | O llama.cpp já fala OpenAI e Anthropic |
| API de provedor com chave (opcional) | `ToolLoopOrchestrator` | Orquestrar com outro provedor pago | **Desligado por padrão** (serviço pago só com autorização) |

**Por que não deixar o orquestrador editar os arquivos direto?** Porque aí cada linha escrita gastaria
tokens da nuvem. O orquestrador só vê as ferramentas `hx_*`: ele descreve tarefas pequenas e
verificáveis, os agentes locais fazem, e ele revisa o resultado resumido (diff e saída dos testes).

## 3.4 Ferramentas MCP (`hx_*`)

`hx_list_agents`, `hx_list_projects`, `hx_resume_project` (estado completo para quem assume),
`hx_create_project`, `hx_create_tasks` (lote com dependências por chave), `hx_task_status`, `hx_wait`
(até 240 s, `any`/`all` — o padrão assíncrono evita o tempo-limite das ferramentas), `hx_task_result`,
`hx_get_diff`, `hx_review_task` (aprovar ou devolver com retorno), `hx_cancel_task`, `hx_retry_task`,
`hx_run_tests`, `hx_list_files`, `hx_read_file`, `hx_apply_patch` (ajuste pequeno do próprio orquestrador,
com ponto de restauração), `hx_memory_search`, `hx_memory_add`, `hx_resources`, `hx_request_review`,
`hx_list_attachments` e `hx_read_attachment` (anexos do usuário: imagem chega como imagem; binário, com a
ficha de tipo/arquitetura/strings, sem executar).

## 3.5 O ciclo autônomo (os 15 passos pedidos)

| Passo | Onde acontece |
|---|---|
| 1. Receber o pedido | Chat do painel (`/api/chat`) ou sessão do Claude Code/Codex |
| 2. Analisar o objetivo · 3. Planejar · 4. Dividir em tarefas | Orquestrador (nuvem ou local) com `hx_resume_project` |
| 5. Escolher agentes · 6. Escolher modelos | Roteador (especialidade, complexidade, privacidade, histórico) |
| 7. Distribuir | `hx_create_tasks` → fila com dependências |
| 8. Executar em paralelo | Agendador (`max_parallel_tasks`, 1 por padrão por causa da GPU de 8 GB; uma tarefa por vez em cada projeto) |
| 9. Monitorar | Eventos ao vivo (WebSocket), `hx_wait`, painel |
| 10. Validar · 11. Testar | Verificação automática (`verificar.sh` → pytest → npm test → make test → go → cargo → dotnet) |
| 12. Corrigir erros | Nova tentativa com o erro dos testes no prompt (até 3); a tentativa ruim vira patch |
| 13. Revisar | `hx_review_task` pelo orquestrador (ou revisor configurado); 3 rejeições bloqueiam e escalam |
| 14. Consolidar · 15. Entregar | Commit por tarefa, resumo final do orquestrador, histórico no projeto |

**Limites que impedem laços infinitos:** profundidade de delegação 2, até 12 subtarefas por tarefa, 200
tarefas por projeto, 3 tentativas, 1 h por tarefa, 60 turnos por sessão de orquestrador, orçamento de
3 milhões de tokens da nuvem por projeto e 600 mil tokens locais por tarefa, no máximo 20 arquivos
apagados por tarefa (acima disso é desfeito). Tudo em `config.toml` (`[limits]`).

## 3.6 Orquestradores, papéis e contingência

- Papéis: **primário**, **secundário**, **contingência**, **revisor** e **autonomia**
  (`supervisionado` · `autonomo` · `manual`), trocados no painel (Configurações) ou em `config.toml`.
- Se o primário bater no limite de uso ou ficar indisponível, o gerente passa o projeto para o próximo
  da cadeia com um **resumo de passagem** (estado, decisões, tarefas abertas). A sessão de cada
  orquestrador é retomada (`--resume` / `codex exec resume`) quando possível.
- O orquestrador **local** (o próprio modelo do llama.cpp planejando em JSON) é a contingência final:
  o trabalho continua mesmo sem nuvem.
- Com um **Qwen4** ligado, o orquestrador **local com ferramentas** (`local-ferramentas`) roda o mesmo laço
  de ferramentas `hx_*` que o Claude usa, no modelo local (planeja, delega, revisa, pede correção). Ele conta
  como local: não habilita a escalada de tarefas para a nuvem.

## 3.7 Memória e retomada

- Tudo persiste em SQLite (WAL): projetos, tarefas, dependências, execuções, eventos, uso de tokens,
  aprovações, auditoria e a **memória** (resultados, soluções, erros, decisões) com busca FTS5/BM25.
- **Após reiniciar** o PC: tarefas que estavam rodando voltam ao ponto de restauração (o trabalho
  parcial vira patch) e retornam à fila; execuções de orquestrador viram “interrompida”.
- RAG vetorial foi avaliado e **não adotado agora**: a busca BM25 basta para a memória de projeto e um
  modelo de embeddings disputaria os 8 GB de VRAM. Fica como extensão (ex.: sqlite-vec) se a memória
  crescer muito.
- Classificação de dados: `publico < interno < pessoal < sensivel < secreto`. Projeto sensível/secreto
  **nunca** escala para a nuvem; antes de mandar qualquer texto à nuvem a plataforma redige segredos
  (tokens, chaves, CPF/CNPJ com validação, cartões por Luhn…).

## 3.8 Modelos locais e recursos

- Motor principal: llama.cpp (já instalado). Também aceita Ollama, LM Studio, OpenCode e qualquer
  servidor OpenAI-compatível (`[[endpoints]]` em `config.toml`).
- Os 17 agentes compartilham o mesmo modelo carregado (uma GPU de 8 GB não comporta vários).
- Carregar/descarregar: modo roteador do llama.cpp (`/models/load`), `keep_alive` do Ollama, ou a ponte
  do Windows (liga/desliga o `agente-servidor.ps1`, que já respeita a **pausa do pregão**).
- **Sem servidor de modelo, as tarefas esperam na fila sem gastar tentativas** (pausa do pregão,
  PAUSADO ou janela fechada) e seguem sozinhas quando o servidor volta.
- Métricas ao vivo de CPU/RAM/GPU/VRAM (Windows pela ponte; Linux por psutil/nvidia-smi).
- **Perfil por família de modelo** (`llm/profiles.py`): variáveis de raciocínio que cada molde aceita (o do
  Qwen4 valida `reasoning_effort` e a coerência com `enable_thinking`), amostragem recomendada, espaço de
  resposta e devolução do `reasoning_content`. **Visão:** o registro lê `modalities.vision` do `/props`; o
  servidor do agente carrega o `mmproj` na CPU quando o modelo tem um.
- **Anexos do usuário:** cópia mestra na pasta de dados, cópia de trabalho em `anexos/` (só leitura para o
  agente, conferida por SHA-256 antes de cada tarefa, fora do git); imagens e binários só são abertos como o
  agente (`fsops`). Detalhes em `06-operacao.md` (6.5).

## 3.9 Computação distribuída (preparada, desligada)

- Tabela `nodes` e configuração `nodes_enabled = false`.
- Desenho: cada nó secundário (outro PC Linux) roda um executor `hx` sem painel, registra-se no
  principal com token próprio e anuncia capacidades (GPU, VRAM, modelos). O principal despacha tarefas
  por capacidade. Transporte: A2A 1.0 sobre TLS mútuo dentro de uma VPN (WireGuard/Tailscale) — nunca
  exposto à internet. Fica desligado até existir um segundo nó.

## 3.10 Decisões registradas

Ver `adr/` — ADR-001 (motor próprio), ADR-002 (MCP como transporte), ADR-003 (CLIs oficiais como
orquestradores), ADR-004 (sem LiteLLM/OmniRoute), ADR-005 (separação de privilégios), ADR-006 (ponte
do Windows), ADR-007 (A2A só para nós).
