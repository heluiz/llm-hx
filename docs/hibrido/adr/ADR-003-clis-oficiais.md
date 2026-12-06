# ADR-003: CLIs oficiais em modo não interativo como orquestradores

Status: aceito (dez/2026)

**Decisão.** Orquestrar com `claude -p --output-format stream-json` e `codex exec --json`, usando as
assinaturas já logadas pelo próprio usuário. As permissões são fechadas por parâmetros: o Claude só
recebe `mcp__hx` (Bash/Edit/Write/WebFetch/Task bloqueados, `--permission-mode dontAsk`), o Codex roda
com `--sandbox read-only`. A ponte do Windows recusa parâmetros perigosos.

**Por quê.** É o mecanismo suportado oficialmente para automação, aproveita a assinatura sem extrair
credenciais nem burlar limites (regra do projeto), devolve uso de tokens medido e permite retomar a
sessão (`--resume` / `codex exec resume`).

**Consequências.** Depende de os CLIs estarem instalados e logados no Windows. Limites de uso da
assinatura continuam valendo — por isso a cadeia primário → secundário → local.
