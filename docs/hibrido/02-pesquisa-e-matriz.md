# 2. Pesquisa e matriz comparativa

Pesquisa feita em dezembro de 2026. Os 7 projetos pequenos indicados foram **clonados e analisados
estaticamente** (licença, tamanho, testes, histórico, padrões de risco no código). Por regra de segurança
do ambiente, o código de terceiros **não foi executado** — só lido. Os projetos grandes foram avaliados
por documentação oficial, repositórios e notícias de segurança (links no fim).

## 2.1 Projetos indicados (análise estática dos clones)

| Projeto | O que faz | Licença | Tamanho / testes | Atividade (clone completo) | Achados relevantes | Decisão |
|---|---|---|---|---|---|---|
| **forge-delegate** (MuhamadBarzani) | Servidor MCP: o agente principal (Claude Code, Codex, opencode) delega trabalho “braçal” a um modelo mais barato via OpenCode e só recebe o resumo | MIT | ~1,7 mil linhas (.mjs), sem suíte de testes | 32 commits, último em 30/10/2026 | Ideia certa (delegação assíncrona, contexto do principal pequeno); depende do OpenCode para tudo; sem estado persistente de tarefas | **Padrão adotado** (delegar → esperar → revisar), código não reutilizado |
| **local-coding-agent** (pvnc228) | “O modelo local propõe; o controlador verifica”: camada de execução e segurança para delegar da nuvem para modelos locais, servidor ACP e MCP | MIT | ~56 mil linhas Python, 69 arquivos de teste, CI | 188 commits, último em 01/12/2026 | O mais maduro dos sete. Roda comandos de teste com `shell=True` (é o comando do usuário, por desenho). Grande e com app desktop próprio | **Ideias adotadas**: escopo de arquivos, verificação obrigatória pelo controlador, rollback. Base grande demais para adaptar ao WSL isolado já existente |
| **local-agent-orchestrator** (2mdipro7) | App Windows (instalador .exe) que liga Claude/Codex/Antigravity a “workers” por assinatura, modelos locais e APIs | MIT | ~11 mil linhas Python, 24 arquivos de teste | 24 commits, último em 04/12/2026 | Instalador binário para Windows; o worker do Antigravity usa shell e testes com `--dangerously-skip-permissions` | Não adotado (fora do modelo WSL isolado; permissões amplas) |
| **local-llm-mcp** (hlgr360) | Ponte MCP (stdio) de qualquer agente para Ollama/llama.cpp/LM Studio | **AGPL-3.0** | ~4 mil linhas JS, 9 testes | 56 commits, último em 11/10/2026 | Simples e útil, mas é só “um prompt → uma resposta”; AGPL obrigaria abrir modificações se distribuídas | Não adotado (licença e escopo) |
| **agent-orchestrator** (aa-blinov) | Ponte MCP entre Codex, Antigravity, Claude Code e OpenCode: qualquer um orquestra, roteia tarefas para os outros, revisa em worktree separada | MIT | ~1,5 mil linhas Python, 1 teste | 17 commits, último em 27/11/2026 | Usa `codex exec --sandbox workspace-write` para implementar; foco nuvem↔nuvem, não em executores locais | **Ideia adotada**: limites de lançamento e troca de orquestrador por ponte comum |
| **orchestrator-mcp** (crAK1644) | “Claude Code pergunta ao Codex e vice-versa” com as assinaturas já logadas; consultas e revisão | MIT | ~53 mil linhas Python, 53 testes | 339 commits, último em 08/10/2026 | Bem testado; escrever via Antigravity exige `--dangerously-skip-permissions` (o próprio código avisa); sem executor local | Não adotado (segunda opinião entre nuvens, não delegação ao local) |
| **multiagents** (zetbrush) | Plataforma de agentes Claude Code/Codex/Antigravity que se descobrem e se comunicam por MCP, com painel | MIT (no package.json; sem arquivo LICENSE) | ~24 mil linhas TS, 25 testes | 65 commits, último em 30/11/2026 | O driver do Claude **sempre** passa `--dangerously-skip-permissions`; arquivo de licença ausente | Não adotado (permissões irrestritas por padrão) |

## 2.2 Frameworks, gateways, motores e protocolos

| Projeto | Situação em dez/2026 | Licença | Avaliação para o LLM-HX | Decisão |
|---|---|---|---|---|
| **OpenCode** (anomalyco, antes sst) | Ativo, linha 1.x/2.x; já instalado no AgenteHX (1.19.5) | MIT | Ótimo executor/orquestrador alternativo; o login por assinatura Claude Pro/Max foi removido (só chave de API) | **Integrado**: executor local alternativo e orquestrador opcional via MCP |
| **OpenHands** | Ativo (v1.4x), “Agent Canvas” | MIT (exceto `enterprise/`) | Plataforma completa com contêineres; pesada para 8 GB de VRAM + WSL já isolado | Não adotado |
| **LangGraph** | 1.x estável | MIT | Bom para grafos com estado, mas o motor aqui é um DAG simples com tentativas; traria dezenas de dependências | Não adotado (ver ADR-001) |
| **CrewAI** | 1.15.x, MCP e A2A nativos | MIT | Abstração de “times” por papéis; menos controle sobre execução isolada e git | Não adotado |
| **AutoGen** | Em modo de manutenção desde out/2025 (só correções); sucessor é o Agent Framework | MIT (código) | Não faz sentido começar projeto novo nele | Descartado |
| **Microsoft Agent Framework** | 1.0 GA em 03/04/2026 (.NET e Python), A2A | MIT | Sólido, mas pesado e orientado a Azure/.NET; nada que o motor próprio precise | Não adotado |
| **MetaGPT** | Sem merge em `main` desde 21/01/2026 | MIT | “Empresa de software simulada”; manutenção praticamente parada | Descartado |
| **LiteLLM** | **Comprometido duas vezes em 2026**: 1.82.7/1.82.8 (24/03, via Trivy) e 1.107.0 (21/10) roubavam credenciais | MIT | Gateway útil, mas risco de cadeia de suprimentos inaceitável num processo que vê tokens | **Excluído** (ADR-004) |
| **OmniRoute** | Muito ativo | MIT | Recursos de “TLS fingerprint stealth” para burlar a detecção dos provedores e compartilhamento de assinatura | **Excluído**: conflita com a regra de não contornar limites dos provedores (ADR-004) |
| **MCP** (Model Context Protocol) | Especificação estável 2026-07-28 (núcleo sem estado); SDK Python oficial 2.x | MIT | Claude Code, Codex e OpenCode falam MCP nativamente | **Transporte principal** (Streamable HTTP com token) — ADR-002 |
| **ACP** (Agent Client Protocol, Zed) | Padrão editor↔agente (Zed, JetBrains); o antigo ACP da IBM foi fundido ao A2A | Apache-2.0 | Liga um agente a um editor; não é agente↔agente | Opcional no futuro (expor o LLM-HX a editores) |
| **A2A** (Agent2Agent) | v1.0 estável (mar/2026), Linux Foundation | Apache-2.0 | Agente↔agente entre sistemas; útil para nós distribuídos | **Reservado** para os nós secundários (desligado por padrão) — ADR-007 |
| **llama.cpp** | Ativo; já é o motor do LLM_HX (porta 8090, supervisor com pausa do pregão) | MIT | API OpenAI + Anthropic, `/health`, `/metrics`, modo roteador com carregar/descarregar | **Motor principal** |
| **Ollama** | Ativo | MIT | Prático, mas o llama.cpp já instalado dá mais controle (offload de MoE, moldes corrigidos) | Suportado como endpoint opcional |
| **LM Studio** | Ativo; app proprietário gratuito (inclusive no trabalho); CLI `lms` MIT | Proprietária (app) | Funciona como endpoint OpenAI-compatível | Suportado como endpoint opcional |

## 2.3 Opções de reaproveitamento (decisão)

| Opção | Prós | Contras | Resultado |
|---|---|---|---|
| A. Usar uma solução pronta (multiagents, local-agent-orchestrator, orchestrator-mcp) | Rápido | Permissões irrestritas por padrão ou instalador Windows; nenhuma mantém estado de tarefas entre orquestradores com executores locais isolados | Rejeitada |
| B. Fazer fork do local-coding-agent | Maduro, testado, MIT | 56 mil linhas, modelo de execução e app desktop próprios; adaptar ao WSL isolado e à separação de usuários custaria mais que escrever o núcleo | Rejeitada (ideias aproveitadas) |
| C. Construir sobre um framework (LangGraph/CrewAI/MAF) | Recursos prontos de grafo | Árvore grande de dependências num processo que guarda tokens; estado “escondido” no framework, difícil de inspecionar e de retomar com outro orquestrador | Rejeitada |
| **D. Integrar + núcleo próprio enxuto** | CLIs oficiais como orquestradores (assinaturas já logadas, mecanismo suportado), MCP padrão, estado em SQLite legível, poucas dependências fixadas por hash, encaixa no AgenteHX existente | Mais código próprio para manter (~7 mil linhas Python) | **Escolhida** |

## 2.4 Fontes

- LiteLLM: https://snyk.io/articles/poisoned-security-scanner-backdooring-litellm · https://www.mend.io/?p=26750 · https://bleepingcomputer.com/news/security/litellm-release-pipeline-hacked-to-distribute-info-stealer-malware
- OmniRoute (TLS stealth, assinatura compartilhada): https://instagit.com/diegosouzapw/OmniRoute/setup-tls-fingerprint-stealth-omni-route/ · https://devtoollab.com/blog/omniroute-free-ai-gateway
- AutoGen / Agent Framework: https://github.com/microsoft/autogen · https://atlan.com/know/ai-agent/what-is-autogen/
- MetaGPT: https://agentsindex.ai/metagpt.md
- LangGraph / CrewAI: https://alicelabs.ai/en/insights/langgraph-vs-crewai-2026 · https://futureagi.com/blog/oss-agent-frameworks-2026/
- MCP 2026-07-28: https://blog.modelcontextprotocol.io/posts/2026-07-28/ · https://microsoft.github.io/mcp-azure-security-guide/whats-new/
- ACP (Zed) e o fim do ACP da IBM: https://rywalker.com/research/zed-agent-client-protocol · https://circleci.com/blog/acp-vs-mcp-whats-the-difference-for-agentic-coding/
- A2A 1.0: https://www.linuxfoundation.org/press/a2a-protocol-surpasses-150-organizations-lands-in-major-cloud-platforms-and-sees-enterprise-production-use-in-first-year · https://opensource.googleblog.com/2026/04/a-year-of-open-collaboration-celebrating-the-anniversary-of-a2a.html
- OpenCode / OpenHands: https://pinggy.io/amp/blog/best_open_source_cli_coding_agents · https://aiwiki.ai/wiki/best_open_source_coding_agents
- LM Studio: https://www.lmstudio.ai/blog/free-for-work
- Os 7 repositórios clonados: links na primeira coluna (github.com/<autor>/<projeto>).
