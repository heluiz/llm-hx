# 7. Orca: central de agentes

Decisão e motivos: [ADR-010](adr/ADR-010-orca.md).

| Camada | Papel |
|---|---|
| Orca | Abre e acompanha agentes, worktrees, orquestração e automações |
| LLM-HX | Modelo local, pausa do pregão, política de segurança e agentes isolados na distro |
| Nuvem | Claude Code, Codex e Antigravity, pelos CLIs oficiais e assinaturas já logadas |
| Local | OpenCode no Windows, falando só com o llama-server do kit (`127.0.0.1:8090`) |

## Qual agente usar

| Tarefa | Agente e modelo |
|---|---|
| Arquitetura, coordenação, decisão difícil | `claude`, `claude-opus-5-6` |
| Execução, revisão, documentação | `claude`, `claude-sonnet-5-6` |
| Implementação e segunda opinião | `codex` |
| Planejamento no Google | `antigravity`, `gemini-4-neon-high` ou `gemini-4-carbon-high` |
| Testes e automação no Google | `antigravity`, `gemini-helium-medium` ou `gemini-4-hydrogen-medium` |
| Dado que não pode ir para a nuvem | direto no painel da plataforma híbrida, com o projeto em “Só no computador” (ou classificado como sensível) e o modelo local no Chat; nos outros modos ela usa a nuvem, e pedir pelo Claude ou Codex também. O `opencode` local só tem o provedor local e a web negada, mas roda fora de sandbox |

Se um agente falhar ou ficar sem cota, repita a tarefa com o seguinte da mesma linha de trabalho. Não insista no mesmo.

## Uso

```powershell
orca status --json
orca agent launch --agent claude --model claude-opus-5-6 --worktree name:<projeto> --prompt "..."
orca worktree create --repo name:<projeto> --name <tarefa> --no-parent --setup skip
orca agent list --json
```

Para dividir uma tarefa, peça ao Claude no próprio Orca: "coordene com `orca orchestration`: codex implementa,
antigravity testa, sonnet revisa".

Modelo local: abra `4 - Agente\1-LIGAR-SERVIDOR` e depois
`orca agent launch --agent opencode --model llamacpp/<modelo> --worktree <seletor>`. Com `--model`, a worktree precisa já existir.

## Trava de recursos

`agente/orca-precheck.ps1 -Agentes N` sai com 0 se dá para rodar N agentes agora. Qualquer erro também pula a rodada.
Com `-Nome "<nome da automação>"`, pula também se a rodada anterior ainda estiver ativa. Use sempre: o Orca 1.4.327 sobrepõe
rodadas (testado). Uma rodada deixa de contar após 6 horas, mesmo que ainda rode; para liberar antes, `orca automations cancel-run`.

| Perfil | Quando | Agentes |
|---|---|---|
| TRADING | pausa do pregão ou `PAUSADO.flag` | 0 |
| EQUILIBRADO | NinjaTrader aberto | até 2, com 8 GB de folga |
| INTENSIVO | demais horários, inclusive à noite | até 4, com 3 GB de folga |

A conta é 1 GB por agente (medido: até 0,8 GB nos de nuvem). O OpenCode chega a 1,9 GB: use `-Agentes 2` para ele. Ela vale para automações agendadas; o que você abre à mão, e o botão "Run now",
não passam por ela. Duas automações no mesmo minuto medem a mesma RAM: use horários diferentes. Um agente que já estava rodando às 9h também não é interrompido.

```powershell
orca automations create --name "relatorio" --trigger weekdays --time 19:00 --provider claude --workspace name:<projeto> `
  --precheck 'powershell -NoProfile -ExecutionPolicy Bypass -File "<kit>\agente\orca-precheck.ps1" -Agentes 1 -Nome relatorio' --prompt "..."
```

## Cuidados

- **Antes do pregão, use `5 - Plataforma Hibrida\8-ENCERRAR-ORCA`.** Fechar a janela, e até o "Sair Completamente", deixa os chats
  vivos em segundo plano (medido: 2,6 GB). O atalho recusa se houver agente trabalhando e avisa se algo não
  fechou. As conversas voltam ao reabrir; terminal comum aberto no Orca se perde.
- O Orca confia sozinho nas pastas que abre e carrega os hooks do projeto. Não abra nele repositório de terceiros sem ler antes.
- O Python da Microsoft Store não executa no sandbox do Codex e do Antigravity. Eles precisam de um Python
  fora do perfil do usuário; o do Antigravity exige também leitura para `ALL APPLICATION PACKAGES` (AppContainer) na pasta.
- Bots e plugins de terceiros ficam sem uso: cada um amplia quem pode mandar no computador.
- Celular: parear faz o Orca escutar na rede (porta 6768), não só em `127.0.0.1`. O aparelho precisa do código, que não deve ir
  para captura de tela nem mensagem. Em Wi-Fi público, bloqueie o Orca no firewall. Para revogar: Configurações → Celular → lixeira.
- Para um agente aberto pelo Orca usar as ferramentas `hx_*`, ligue a plataforma e rode `2-CONECTAR-CLAUDE-CODE-E-CODEX` uma vez (testado: o Claude
  delegou ao APEX e recebeu a prova dos testes). O modelo, a distro e o Orca juntos deixam de 2 a 5 GB livres: um agente por vez.
