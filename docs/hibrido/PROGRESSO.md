# Registro de progresso — plataforma híbrida LLM-HX

Branch: `hibrido-orquestracao` (a `main` não foi alterada). Última atualização: 06/12/2026.

## Fases

| Fase | Situação | Observação |
|---|---|---|
| 1. Diagnóstico | ✅ concluída | `01-diagnostico.md` |
| 2. Prova de conceito e matriz comparativa | ✅ concluída | Delegação real nuvem→local validada via MCP com modelo real; matriz em `02-pesquisa-e-matriz.md` |
| 3. Arquitetura e decisões | ✅ concluída | `03-arquitetura.md`, `adr/` |
| 4. Núcleo (orquestradores, agentes, memória, roteamento, MCP) | ✅ concluída | `wsl/hx/hx/` |
| 5. Interface web | ✅ concluída | Todas as abas ligadas à API real; conferida no navegador (Playwright) sem erros no console |
| 6. Segurança | ✅ concluída | Separação de usuários, ataque simulado, emergência; `04-seguranca.md` |
| 7. Benchmarks | 🟡 parcial | Ferramenta pronta e testada (A–D); cenário C medido no contêiner como prova de conceito (CPU, modelo 2 B: 1/3 aprovada em 10 min por tarefa, 0 token da nuvem); **A, B e D dependem do Predator** |
| 8. Entrega e verificação | 🟡 nesta entrega | Falta o primeiro uso real no Windows |

## Critérios de aceitação

| # | Critério | Situação |
|---|---|---|
| 1 | Abrir o LLM-HX | ✅ servidor sobe no modo isolado (contêiner); atalho do Windows analisado (parser do PowerShell 7.6 + PSScriptAnalyzer para 5.1) — **primeira execução real pendente no Windows** |
| 2 | Escolher Codex ou Claude Code como orquestrador | ✅ papéis no painel/API (testado); execução real dos CLIs **pendente no Windows** |
| 3 | Escolher o modelo local executor | ✅ aba Modelos/Agentes; testado com Qwen3.5-2B |
| 4 | Solicitar um projeto | ✅ chat, API e MCP |
| 5 | Observar a delegação real para agentes locais | ✅ teste ao vivo via MCP (cria → espera → resultado → aprova) e orquestrador local |
| 6 | Acompanhar os agentes pela interface | ✅ Kanban, agentes, mapa, logs ao vivo |
| 7 | Ver alterações em arquivos e código | ✅ diff por tarefa, commit por tarefa |
| 8 | Executar testes automatizados | ✅ verificação automática + `hx_run_tests` |
| 9 | Revisão e correções do orquestrador | ✅ aprovar/devolver com retorno → nova tentativa (testado com modelo roteirizado e via MCP); com a nuvem real **pendente** |
| 10 | Interromper e retomar | ✅ pausar/retomar, cancelamento, parada de emergência, retomada após reinício (testados, inclusive no modo isolado) |
| 11 | Comparar tokens com o uso só da nuvem | ✅ benchmarks A–D + aba Uso; medição no Predator **pendente** |
| 12 | Receber um projeto validado | ✅ no contêiner com o orquestrador local; com a nuvem **pendente** |

## Verificações automáticas (última rodada)

- `pytest`: 74 testes, todos passando (segurança, fsops, roteador, motor com modelo roteirizado, MCP/API, benchmark e
  os testes ao vivo com o llama-server).
- `pyflakes` limpo; `bandit` sem achados médios/altos; `pip-audit` sem vulnerabilidades conhecidas;
  `node --check` no painel; PowerShell analisado (parser 7.6 + PSScriptAnalyzer, alvo 5.1).
- Simulação do instalador e do modo isolado no contêiner (usuários `hx`/`agente`, sudo real).
- Clone limpo da branch, dependências instaladas com `--require-hashes` em Python 3.12.3 (o do Ubuntu
  24.04 da distro) e 3.13: testes passando nos dois.

## Correções feitas durante a validação

- A plataforma deixou de abrir arquivos e rodar git na pasta do projeto (escalada por hooks/fsmonitor e
  leitura de segredos por link simbólico) → tudo via `hx-run` como o agente.
- Parada de emergência e cancelamento no modo isolado não alcançavam os filhos do sudo nem processos em
  segundo plano → marca por execução e `hx-run --kill-tag/--kill-all`.
- Fila queimava tentativas com o modelo desligado (pausa do pregão) → espera o servidor.
- Planejador local com modelo pequeno gerava JSON inválido (≈12 min perdidos) → saída presa a esquema
  (plano válido em ≈29 s no mesmo contêiner).
- Cancelamento esperava a resposta do modelo e não sobrevivia a um reinício → chamada interrompível e
  pedido gravado no banco.
- Roteador mandava pedidos de código para o “testador” → regra de intenção de código.
- Modelo pequeno “pensando” 4 096 tokens por passo → raciocínio adaptativo (`auto`/`sempre`/`nunca`).
- Planejador local inflava o plano com tarefas não pedidas e tarefas que só rodam testes → prompt com o
  mínimo de tarefas e descarte automático das tarefas de “só testar”.

## Próximos passos (na sua máquina)

1. Copiar a pasta `LLM_HX` da branch por cima da sua e abrir `5 - Plataforma Hibrida\1-ABRIR-LLM-HX`.
2. Rodar `5-BENCHMARK-A-B-C-D` (com o Qwen3.6-35B-A3B ligado) e guardar o relatório.
3. Opcional: testar o Qwen4-35B-A3B no cenário C (`hx bench --cenarios C`) antes de trocar o padrão.
4. Se algo falhar, o diagnóstico está em Configurações → Diagnóstico (`hx doctor`) e nos logs em
   `/var/lib/hx/logs`.
