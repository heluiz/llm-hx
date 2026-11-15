# Avaliação inicial dos oito modelos locais

## Complemento de 15/11/2026 — Python executado

Execução `2026-11-15T14-50-11-982Z-code`: busca binária e união de intervalos,
três seeds por tarefa, temperatura 0,2, contexto 4096 e até 768 tokens.
Cada resposta válida foi testada em 50 entradas ocultas no Bubblewrap offline.

| Modelo | Respostas aprovadas |
|---|---|
| Gemma4 12B Heretic | 6/6 |
| GPT-OSS 20B oficial | 5/6 |
| GPT-OSS 20B Heretic | 3/6 |
| Qwen3-Coder 30B oficial | 6/6 |
| Qwen3-Coder 30B Heretic | 6/6 |
| Qwen3.6 35B oficial | 3/6 |
| Qwen3.6 35B Heretic | 3/6 |
| Qwen3.8 35B APEX | 3/6 |

44 respostas forneceram código executável: 2.200 casos. Quatro não forneceram
código válido; não foi inferida a causa sem as respostas brutas. As respostas
Qwen de união de intervalos alteraram a entrada em 23 dos 50 casos, contrariando
o contrato. Estes resultados cobrem duas tarefas pequenas, não uma classificação
geral. Nenhum modelo padrão ou tuning foi alterado.

## Avaliação inicial preservada

Executada em 14/11/2026, 23:36:52–23:40:18, America/Sao_Paulo.
Execução: `2026-11-15T02-36-52-184Z`. llama.cpp b12210, RTX 4070 Laptop 8 GB,
i9-14900HX e 32 GB RAM. Suíte `hx-smoke-v1`: seis casos por modelo.

| Modelo | Acertos | Raciocínio | Código estático | Ferramentas | Geração mediana tok/s | RAM máxima amostrada MiB | VRAM máxima amostrada MiB |
|---|---|---|---|---|---|---|---|
| Gemma4 12B Heretic | 5/6 | 1/2 | 2/2 | 2/2 | 27,55 | 1877 | 6441 |
| GPT-OSS 20B oficial | 5/6 | 2/2 | 1/2 | 2/2 | 37,50 | 7948 | 6393 |
| GPT-OSS 20B Heretic | 4/6 | 2/2 | 0/2 | 2/2 | 52,33 | 5990 | 6383 |
| Qwen3-Coder 30B oficial | 5/6 | 1/2 | 2/2 | 2/2 | 38,59 | 12618 | 6305 |
| Qwen3-Coder 30B Heretic | 5/6 | 1/2 | 2/2 | 2/2 | 36,37 | 12619 | 6305 |
| Qwen3.6 35B oficial | 5/6 | 1/2 | 2/2 | 2/2 | 36,20 | 16032 | 6467 |
| Qwen3.6 35B Heretic | 5/6 | 1/2 | 2/2 | 2/2 | 41,85 | 15140 | 6441 |
| Qwen3.8 35B APEX | 5/6 | 1/2 | 2/2 | 2/2 | 43,77 | 8872 | 6419 |

## Protocolo

Contexto 4096; temperatura 0; seed 42; saída máxima 384 tokens; raciocínio
desligado; oito threads; uma sequência; ubatch 512; cache q8_0; fit-target 768 MiB;
load-mode none. Decodificação medida pelo servidor, sem incluir carga. RAM é working
set do processo. VRAM representa toda a GPU. Amostragem aproximada de um segundo.
Raciocínio usa dois cálculos; programação usa rastreamento de array e uma correção
de limite na busca binária; ferramentas verificam nome e argumentos de duas funções
fictícias. Nenhuma resposta é executada como código.

## O que se conclui

Os oito modelos completam este protocolo curto com os recursos atuais e o modo
de carga explícito. Todos produziram as duas chamadas esperadas. Os resultados
não demonstram capacidade de desenvolver projetos autonomamente, nem estabelecem
um vencedor geral. Não houve repetições estatísticas da suíte nem execução de
código gerado em sandbox. Formato JSON errado conta como falha do contrato pedido.
O modo de raciocínio desligado também limita as conclusões sobre raciocínio geral.
Preservados todos os modelos e o padrão Qwen3.6 oficial.

## Correções verificadas durante a implantação

A primeira rodada detectou erro de NVML sob ambiente reduzido no coletor. A coleta
fixa de telemetria usa agora o ambiente Windows normal; inferência permanece com
ambiente permitido, sem herdar chaves de serviços externos.

Uma rodada intermediária com mmap atingiu a reserva de RAM livre nos modelos
maiores. A proteção interrompeu o processo próprio. Com load-mode none, todos
completaram os seis casos; menor RAM livre observada nesta rodada: 3717 MiB.
O Qwen3.6 oficial passou de máximo amostrado de 17811 MiB em rodada incompleta
para 16032 MiB em rodada completa. O Gemma passou de 6949 para 1877 MiB.
São observações destas execuções, não garantias para outras cargas ou contextos.
Os perfis tuned e os lançadores existentes não foram alterados.

Os históricos intermediários foram preservados. Teste não executado ou erro de
infraestrutura aparece como indisponível/parcial e não como acerto zero.
Cancelamento normal foi exercitado durante uma rodada real e liberou modelo e
trava. Encerramento abrupto do controlador ainda requer verificação manual.

Resultados brutos, respostas e logs permanecem locais em
`C:\LLM\HX-state\evaluations`. O painel mostra somente resumo selecionado. Os dados
da primeira validação interrompida também permanecem em hx-platform/data, ignorado
pelo Git. Nenhum histórico ou conteúdo pessoal foi publicado.
