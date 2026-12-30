# ADR-010: Orca como central de agentes, por cima do LLM-HX

Status: aceito (dez/2026)

**Decisão.** Usar o [Orca](https://github.com/stablyai/orca) (StablyAI, licença MIT) para abrir, acompanhar e coordenar
agentes de nuvem e locais. O LLM-HX continua dono do servidor do modelo, da pausa do pregão, da política de segurança
e dos agentes isolados na distro.

**Por quê.** O Orca já traz sessões, worktrees, painel, orquestração e agendamento para Claude Code, Codex, Antigravity e
OpenCode. Refazer isso no LLM-HX seria trabalho repetido. Já o motor do LLM-HX roda os agentes locais numa distro sem
acesso ao `C:`, o que o Orca não faz: worktree separa código, não é sandbox.

**Consequências.**

- Permissões: "Aprovar por mim". O padrão do Orca é acesso total (`--dangerously-skip-permissions` e equivalentes), que a
  ponte do LLM-HX já recusa.
- Automações usam `orca-precheck.ps1` como `--precheck`; a regra do pregão continua num lugar só, o `config.json`.
- A orquestração do Orca é marcada como experimental. Se ela falhar, a plataforma híbrida e os CLIs seguem funcionando sozinhos.
- O ADR-004 continua valendo: sem OmniRoute e sem LiteLLM.
