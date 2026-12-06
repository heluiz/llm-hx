# ADR-007: A2A reservado para nós distribuídos; ACP opcional

Status: aceito (dez/2026)

**Decisão.** Nós secundários (outros PCs) usarão A2A 1.0 sobre TLS mútuo dentro de uma VPN, desligados
por padrão (`nodes_enabled = false`). ACP (Agent Client Protocol, editor↔agente) fica como opção futura
para abrir o LLM-HX dentro de um editor.

**Por quê.** A2A é o padrão agente↔agente da Linux Foundation, com versão estável; não faz sentido para a
conversa orquestrador↔plataforma na mesma máquina (o MCP já cobre). O ACP da IBM, que se confundia com o
nome, foi fundido ao A2A.
