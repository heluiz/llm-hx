# ADR-001: Motor de tarefas próprio em vez de LangGraph/CrewAI/Agent Framework

Status: aceito (dez/2026)

**Contexto.** O núcleo precisa de: fila com dependências, tentativas com retorno do erro, orçamentos,
limites de delegação, ponto de restauração em git, retomada após reinício e um estado que **qualquer**
orquestrador (Claude, Codex, local) consiga ler e continuar.

**Decisão.** Motor próprio (~600 linhas em `engine.py`) sobre SQLite, com o estado em tabelas legíveis.

**Por quê.** Os frameworks resolvem um problema mais geral, escondem o estado em estruturas próprias e
trazem árvores grandes de dependências para dentro do processo que guarda os tokens (o caso LiteLLM
mostrou o risco). O DAG com tentativas é pequeno, testável (motor coberto por testes com modelo
roteirizado) e fácil de auditar.

**Consequências.** Mais código próprio para manter; recursos como checkpoints de grafo genéricos não
existem (não fazem falta aqui). Se um dia for preciso, o motor pode virar um nó de LangGraph sem mudar a
interface MCP.
