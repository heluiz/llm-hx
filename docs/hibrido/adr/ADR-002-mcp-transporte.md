# ADR-002: MCP (Streamable HTTP + token) como transporte entre orquestrador e plataforma

Status: aceito (dez/2026)

**Decisão.** A plataforma expõe as ferramentas `hx_*` por MCP em `http://127.0.0.1:8077/mcp`, com token
Bearer, checagem de Host/Origin e SDK oficial `mcp` 2.x (Python). Padrão assíncrono: criar → `hx_wait`
(até 240 s) → resultado → revisar.

**Por quê.** Claude Code, Codex e OpenCode falam MCP nativamente; o mesmo servidor serve as sessões
iniciadas pela plataforma e as sessões interativas do usuário. HTTP (e não stdio) porque o servidor é um
processo de longa duração com estado, compartilhado entre orquestradores.

**Alternativas.** stdio por orquestrador (um processo por sessão, sem estado compartilhado); API própria
(cada CLI precisaria de um adaptador); ACP (é editor↔agente, não serve para delegar).
