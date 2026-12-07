# ADR-006: Ponte do Windows por conexão de saída e lista fechada de trabalhos

Status: aceito (dez/2026)

**Decisão.** `hx-host.ps1` roda no Windows e faz *long-poll* para `127.0.0.1:8077` com um token próprio
(diferente do token do painel). Só executa trabalhos de uma lista fechada: rodar orquestrador (com
argumentos conferidos), ligar/desligar/consultar o modelo pelo `agente-servidor.ps1`, inventário,
métricas e matar processo de orquestrador.

**Por quê.** Os CLIs logados e a GPU estão no Windows; a plataforma está na distro isolada (sem acesso ao
C:). A ponte não abre porta nenhuma e não executa comandos arbitrários.
