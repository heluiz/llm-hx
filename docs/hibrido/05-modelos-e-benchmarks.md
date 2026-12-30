# 5. Modelos locais e benchmarks

## 5.1 Modelos para o Predator (RTX 4070 Laptop 8 GB + 32 GB de RAM)

Com 8 GB de VRAM, o caminho são modelos **MoE** (poucos parâmetros ativos por token), com o que não
cabe na VRAM indo para a RAM — o `--fit on` do llama.cpp, que o `1-LIGAR-SERVIDOR` já usa com a margem
afinada pelo `tune.ps1`. Recomendação inicial — **a confirmar com `hx bench` na sua máquina** (nada aqui foi medido
no Predator):

| Papel | Modelo | Por quê | Observação |
|---|---|---|---|
| Executor padrão | **Qwen4-35B-A3B** (oficial) | O mais forte em tarefas de agente entre os baixados; lê imagens | Pede cerca de 18 GB de RAM livres |
| Reserva automática | **Qwen3.8-35B-A3B APEX**, depois o Qwen3.6-35B-A3B | Entra sozinha quando falta RAM para o padrão (`modelosReserva` no `config.json`) | O APEX pede cerca de 9 GB; medido em 26/12/2026 (5.3) |
| Executor “código pesado” | Qwen3-Coder-30B-A3B | Especialista em código, já baixado pelo `INSTALAR-ATUALIZAR` | Bom para refatorações grandes |
| Executor rápido | GPT-OSS-20B | MoE menor, responde rápido em tarefas simples | Para tarefas de baixa complexidade |
| Candidato novo | **Qwen4-35B-A3B** (lançado em 03/12/2026, Apache-2.0, contexto nativo de 1M) | Feito para código agêntico | Os GGUF começam em ~21 GB (quantização mais baixa) mais as tabelas “engram”; a Unsloth recomenda 24 GB de GPU para 4 bits. Em 8 GB de VRAM + 32 GB de RAM só com as quantizações menores e offload — teste com `hx bench --cenarios C` antes de trocar |

Os 17 agentes usam o **mesmo** modelo carregado (trocar de modelo custa minutos e a GPU só comporta um).
O registro mede tempo, sucesso e tokens/s por modelo e especialidade (aba **Relatórios**) e o roteador
usa esse histórico.

**Raciocínio adaptativo** (Configurações → Raciocínio do modelo local): no modo `automático` (padrão) a
tarefa simples vai direto, sem “pensar em voz alta”; o modelo pensa quando a tarefa é complexa, pede
raciocínio (depurar, investigar, projetar) ou já falhou uma vez. No contêiner de desenvolvimento, com o
raciocínio sempre ligado, um único passo do Qwen3.5-2B em CPU chegou a 4 096 tokens (~10 min) e cortou a
chamada de ferramenta no meio; desligado, os passos passaram a levar de 10 s a 1 min.

**Comparar motores** (llama.cpp × Ollama × LM Studio): só o llama.cpp está instalado hoje. Para comparar,
cadastre o outro servidor em `[[endpoints]]` no `config.toml`, carregue o mesmo modelo nele e rode
`hx bench --cenarios C`; o relatório e a aba Relatórios separam por modelo/servidor. OmniRoute ficou de
fora (ver ADR-004).

## 5.2 Benchmarks — metodologia

**Cenários**

| | Quem planeja | Quem executa | Onde roda |
|---|---|---|---|
| A | Codex | Codex | Windows (`5-BENCHMARK-A-B-C-D.bat` → `hx-bench.ps1`), pasta temporária em `%LOCALAPPDATA%\LLM-HX\bench` |
| B | Claude Code | Claude Code | idem |
| C | modelo local (planejador JSON) | agentes locais | plataforma (WSL) |
| D | Claude Code ou Codex via MCP | agentes locais | plataforma (WSL) + CLI no Windows pela ponte |

**Tarefas** (iguais para todos, em `hx/bench/suite.py`), em dois grupos que o relatório mostra separados:

*Pequenas* (o padrão, as mesmas da primeira rodada):

1. `t1-texto` — função nova com testes (slugify + contagem de palavras).
2. `t2-carrinho` — corrigir bugs sem alterar os testes (regras de negócio descritas no pedido).
3. `t3-tarefas` — recurso novo numa CLI com persistência em JSON + README + testes.

*Grandes* (`hx/bench/suite_grandes.py`; vários arquivos e mais lógica, para o trabalho delegado aos agentes
locais pesar mais do que o custo fixo de orquestrar):

4. `g1-estoque` — pacote `estoque/` com 4 módulos a partir de uma especificação: validações, saída sem
   saldo, pedido "tudo ou nada" (o estoque volta ao estado anterior se um item falhar), desconto acima de
   500 e CSV com erro apontando a linha. 10 testes ocultos.
5. `g2-calculadora` — avaliador de expressões **sem eval** (analisador próprio): precedência e
   associatividade do Python (`-2**2`, `2**-1`), variáveis, funções, erros com a posição do caractere e
   linha de comando com código de saída. 20 testes ocultos.
6. `g3-biblioteca` — código existente com 4 bugs e 5 testes falhando: achar e corrigir sem mudar as regras
   escritas nos comentários, depois acrescentar renovação e relatório de atrasos. 5 testes ocultos.

**Nota de qualidade:** testes **ocultos**, colocados na pasta `_hx_bench/` só depois que o cenário termina,
rodados na mesma distro e com o mesmo Python para todos. A suíte automatizada confere, para as 6 tarefas,
que o estado inicial falha e que uma solução de referência (`tests/gabaritos_bench.py`) passa nos ocultos e
nos visíveis (`tests/test_bench_tarefas.py`). Nas grandes, os ocultos também foram conferidos contra 16
erros plausíveis (sem desfazer o pedido, desconto em 500, lista fora de ordem, `**` à esquerda, `eval`
escondido, renovação contada de hoje...): todos reprovam. Foi assim que apareceu (e foi corrigido) um oculto
fraco, que deixava passar `abaixo_do_minimo` sem ordenar porque os dados já vinham em ordem.

**Métricas registradas por execução:** tempo de parede; tokens da nuvem (entrada/saída/cache) **medidos**
— Claude pelo `usage` do resultado do CLI, Codex pela soma dos `turn.completed`; tokens locais **medidos**
pelo `usage` do llama-server; custo (o informado pelo Claude Code, ou estimado pela tabela de preços da
configuração — sempre rotulado); testes ocultos e testes do próprio projeto; tarefas, tentativas, falhas;
intervenções humanas (aprovações pedidas); hardware (CPU, RAM, GPU, modelos carregados).

**Como rodar**

- Tudo: `5 - Plataforma Hibrida\5-BENCHMARK-A-B-C-D.bat` (com o LLM-HX aberto e o modelo ligado).
- Tarefas grandes: `5-BENCHMARK-A-B-C-D.bat -Tarefas grandes -TimeoutMin 60` (`-Tarefas` aceita `pequenas`,
  o padrão, `grandes`, `todas` ou ids). O Claude Code sozinho (B) tem até 100 turnos (`-MaxTurnos`).
- Só alguns: `5-BENCHMARK-A-B-C-D.bat -Cenarios B,D -Tarefas t1-texto`.
- Só C/D pela distro: `hx bench --cenarios C,D --orquestrador claude --tarefas grandes` (ou os botões da aba
  **Relatórios**, com a escolha do grupo ao lado).
- Relatório: aba Relatórios, `hx bench --relatorio`, e um `.md` salvo em `%LOCALAPPDATA%\LLM-HX\bench`.

**Cuidados para comparar de forma justa**

- A e B rodam no Windows; se o Windows não tiver Python, os CLIs não conseguem rodar os testes durante o
  trabalho (o relatório registra isso). C e D rodam os testes na distro.
- Um cenário que não roda (CLI ausente, limite da assinatura, modelo desligado) aparece como
  **não executado** — nunca com número inventado.
- A primeira execução de cada modelo inclui o carregamento; rode duas vezes se quiser separar isso.

## 5.3 Resultados

### No Predator (06/12/2026, primeira rodada)

i9-14900HX, RTX 4070 Laptop 8 GB, 32 GB de RAM; Claude Code e Codex CLI 0.174.0 com as assinaturas do
usuário; modelo local do agente (o modelo de cada execução fica registrado na aba Relatórios). Valores
copiados do relatório gerado pela ferramenta (`relatorio-20261206-220953.md`):

| Cenário | Execuções | Testes ocultos | Tempo médio | Nuvem (entrada / saída) | Tokens locais | Custo da nuvem |
|---|---|---|---|---|---|---|
| A — Codex sozinho | 3 | 3/3 | 110,8 s | 1.768.239 / 6.488 | 0 | US$ 0,4076 (estimado pela tabela) |
| B — Claude Code sozinho | 3 | 3/3 | 27,7 s | 710.388 / 5.236 | 0 | US$ 1,1793 (informado pelo CLI) |
| C — Somente modelos locais | 3 | 3/3 | 62,9 s | 0 / 0 | 93.427 | US$ 0 |
| D — Claude orquestra, local executa | 3 | 3/3 | 65,4 s | 562.362 / 5.783 | 46.546 | US$ 0,6579 (informado pelo CLI¹) |

¹ O relatório desta rodada rotulou o custo do D como “estimado”: o valor era o informado pelo Claude Code,
mas o rótulo saía fixo. Corrigido depois da rodada.

Leitura (sem generalizar além destas 3 tarefas pequenas):
- Qualidade empatada: todos passaram nos testes ocultos; as tarefas não separam os cenários.
- D contra B: 21% menos tokens de entrada da nuvem e 44% menos custo (os dois custos informados pelo CLI),
  saída 10% maior, e 2,4× o tempo (65,4 s contra 27,7 s).
- C passou em tudo sem nuvem: para tarefas pequenas e bem definidas, o modelo local sozinho bastou.
- **A não é válido nesta rodada**: o Codex do usuário está configurado para pedir aprovação humana e, no
  `codex exec`, recusou todos os comandos (não rodou os testes). A ferramenta passou a usar
  `-c approval_policy=never` (a caixa de areia continua `workspace-write`); refazer o A.
- Segunda rodada (22h30): A refeito com os comandos liberados — 3/3, 107,2 s, 1.454.945 / 6.259 tokens
  (94% da entrada em cache), US$ 0,35 estimado. D com o Codex — 0/3: o Codex recusou as chamadas às
  ferramentas do LLM-HX por exigirem aprovação (nada foi delegado: 0 token local). Corrigido com a
  pré-aprovação das ferramentas do servidor `hx`; refazer o D com o Codex.
- Terceira rodada (23h05), D com o Codex depois da pré-aprovação das ferramentas: 3/3, 356,1 s,
  3.257.013 / 5.516 tokens (97% da entrada em cache), 280.772 tokens locais, US$ 0,59 estimado. Funciona,
  mas é o cenário mais caro: contra o D com o Claude, 5,4× o tempo, 5,8× a entrada da nuvem e 6× os tokens
  locais; contra o Codex sozinho (A), 2,2× a entrada e 3,3× o tempo. Hipótese principal (a confirmar): o
  orquestrador fica perguntando “já acabou?” (`hx_wait`) e cada pergunta relê o contexto inteiro — daí a
  proposta de o orquestrador parar enquanto os agentes trabalham e ser retomado quando as tarefas terminam.
- Quarta rodada (23h50), depois do PR #8 (menos idas e voltas do orquestrador), só o D:

  | D | Testes ocultos | Tempo médio | Nuvem (entrada / saída) | Tokens locais | Custo |
  |---|---|---|---|---|---|
  | Claude orquestra — antes | 3/3 | 65,4 s | 562.362 / 5.783 | 46.546 | US$ 0,6579 (informado) |
  | Claude orquestra — depois | 3/3 | 55,4 s | 329.697 / 4.026 | 47.806 | US$ 0,6015 (informado) |
  | Codex orquestra — antes | 3/3 | 356,1 s | 3.257.013 / 5.516 | 280.772 | US$ 0,5885 (estimado) |
  | Codex orquestra — depois | 3/3 | 153,9 s | 1.223.488 / 3.246 | 311.367 | US$ 0,2886 (estimado) |

  Claude: −41% de entrada, −30% de saída, −15% de tempo e −9% de custo (o que caiu foi sobretudo a releitura
  em cache, que já era barata). Contra o Claude sozinho (B): −54% de entrada e −49% de custo, em 2× o tempo.
  Codex: −62% de entrada, −57% de tempo e −51% de custo estimado; agora sai mais barato que o Codex sozinho
  (A: −16% de entrada, −18% de custo) e leva 1,4× o tempo. O Codex continua pedindo bem mais trabalho local
  que o Claude (6,5×). Uma rodada só, com tarefas pequenas: a variação entre rodadas pode ser grande.
- A entrada da nuvem inclui a releitura do contexto em cache; o relatório passou a mostrar essa parte numa
  coluna própria e a usar a rodada mais recente de cada tarefa (refazer um cenário substitui o anterior).

### Tarefas grandes no Predator (07/12/2026, madrugada)

Mesma máquina, com o Qwen3.6-35B-A3B como modelo local e o D orquestrado pelo Claude Code. A janela do
script não chegou a salvar o `.md` desta rodada; os valores vêm da aba Relatórios do painel:

| Cenário | Testes ocultos | Tempo médio | Nuvem (entrada / saída) | Tokens locais | Custo da nuvem |
|---|---|---|---|---|---|
| A — Codex sozinho | 3/3 | 161,9 s | 1.817.716 / 14.672 | 0 | US$ 0,4563 (estimado pela tabela) |
| B — Claude Code sozinho | 3/3 | 66 s | 1.266.325 / 19.286 | 0 | US$ 1,6890 (informado pelo CLI) |
| C — Somente modelos locais | 0/3 | 959,8 s | 0 / 0 | 981.210 | US$ 0 |
| D — Claude orquestra, local executa | 3/3 | 519,7 s | 852.793 / 15.850 | 564.124 | US$ 1,1506 (informado pelo CLI) |

Leitura (uma rodada só):
- D contra B: mesma nota, −33% de entrada da nuvem, −18% de saída e −32% de custo, mas 7,9× o tempo.
  Por tarefa, em tokens da nuvem: g1 −34%, g2 −28%, g3 −38%.
- A hipótese de que o D ganharia mais nas tarefas grandes não se confirmou: nas pequenas a economia foi
  maior em proporção (−54% de entrada, −49% de custo, 2× o tempo). Em números absolutos, a entrada
  economizada foi parecida (413 mil tokens nas grandes, 381 mil nas pequenas): o que cresceu com o tamanho foi
  a revisão do Claude, que lê e confere mais código.
- O modelo local sozinho tirou 0/3; o mesmo modelo, com o Claude planejando e revisando, passou 3/3.
- **O C/g3 não vale**: terminou em 16 s, com 1.331 tokens locais (só o planejamento) e nenhum agente
  executou. O caminho que explica esse sinal: uma tarefa do orquestrador local podia ser escalada para a
  nuvem (o Claude conectado faz a nuvem parecer disponível) e o orquestrador local aprovava a tarefa escalada
  sem ninguém ter trabalhado. Corrigido: as tarefas do orquestrador local não são mais escaladas, o
  orquestrador local não aprova tarefa que nenhum agente executou, e o benchmark marca "sem execução" e guarda
  o que aconteceu com cada tarefa (aparece ao passar o mouse no estado, na aba Relatórios). C/g1 (385 s) e
  C/g2 (41 min, três tentativas) foram falhas de verdade do modelo local.
- O custo do A é estimado pela tabela de preços (o Codex não informa custo): não compare direto com B e D.

### Conclusão com prova, no Predator (26/12/2026)

Modelo local `qwen38-35b-a3b-apex`, sem nuvem. "Antes" é o commit `b2e9457`; "agora", o `ba7d56d`.

| Medida | Antes | Agora |
|---|---|---|
| Cenário C, testes ocultos | 9/9 em 3 rodadas | 6/6 em 2 rodadas |
| Tempo do `t1-texto` | 32 a 48 s | 52 e 76 s |
| Tempo do `t2-carrinho` | 20 a 24 s | 34 e 34 s |
| Tempo do `t3-tarefas` | 42 a 64 s | 88 e 90 s |
| 8 pedidos sem testes: código certo | 8/8 | 8/8 |
| 8 pedidos sem testes: com prova conferida | 0/8 | 8/8 |
| 8 pedidos sem testes: tempo | 350 s | 768 s |
| 8 pedidos sem testes: tokens locais | 155 mil | 207 mil |

A conferência custa cerca do dobro do tempo. Os 768 s incluem alguns minutos de testes automáticos rodando ao mesmo
tempo, então o valor real tende a ser um pouco menor. São poucas rodadas e um modelo só.

Consumo durante estas medidas (214 amostras): processo do modelo com 10,7 a 13,0 GB de RAM, 6,9 GB de VRAM, GPU em
38% na mediana e RAM livre do Windows entre 2,5 e 6,8 GB.

O Qwen4 oficial não entrou nesta rodada: ele pede 18 GB de RAM livres e havia 13,3. Com menos que isso, o servidor usa a reserva.

### Qwen4 no cenário C, no Predator (22/12/2026)

Medidas tiradas do banco da plataforma em 29/12/2026. Uma rodada, com a versão anterior à "conclusão com prova". O modelo
registrado em cada execução foi o da coluna; sem nuvem e sem intervenção.

| Tarefa | Qwen4 oficial | Qwen4-Heretic |
|---|---|---|
| `t1-texto` | passou, 153,0 s | não medido |
| `t2-carrinho` | passou, 38,0 s | não medido |
| `t3-tarefas` | passou, 78,2 s | não medido |
| `g1-estoque` | passou, 224,1 s | passou, 267,2 s |
| `g2-calculadora` | passou, 476,0 s | passou, 269,6 s |
| `g3-biblioteca` | passou, 244,1 s | passou, 93,2 s |

Nas tarefas pequenas, o APEX também passou em tudo, na versão anterior, em 32 a 48 s, 20 a 24 s e 42 a 64 s. As grandes só
foram medidas com o APEX em 29/12/2026 (próxima seção). Em uso real (28/12/2026), a mediana foi de 50,8 tokens/s no APEX, 26 a 27 no Heretic
e 14 a 17 no oficial. RAM e VRAM do oficial também
estão na próxima seção; falta o tempo até o primeiro token durante o cenário C.

### Qwen4 oficial × APEX no cenário C, no Predator (29/12/2026)

Mesma sessão, sem nuvem: duas rodadas das tarefas pequenas e uma das grandes. Qwen4 ainda com o limite fixo de 8 GB de RAM.

| Medida | Qwen4 oficial | APEX |
|---|---|---|
| Testes ocultos | 9/9 | 8/9 (falhou `g2-calculadora`, por tempo) |
| Tempo total | 72,6 min | 43,2 min |
| 6 tarefas pequenas | 41,3 min | 7,1 min |
| 3 tarefas grandes | 31,3 min | 36,1 min |
| Escrita, média da rodada | 18,3 tokens/s | 44,4 tokens/s |
| RAM máxima do modelo | 8,0 GB | 14,0 GB |
| VRAM máxima | 6.959 MiB | 6.971 MiB |
| Menor RAM livre no PC | 4,5 GB | 1,4 GB |

O limite de RAM do Qwen4 passou a variar de 8 a 14 GB: sobe conforme a RAM livre, com 3 GB de folga, e volta a 8 GB
quando o NinjaTrader abre. Medido no mesmo dia:

| Situação | Limite | Escrita | Menor RAM livre vista |
|---|---|---|---|
| Só o modelo, limite antigo | 8 GB | 21 a 22 tokens/s | 12,3 GB |
| Só o modelo, limite novo | 14 GB | 37 a 39 tokens/s | 6,3 GB |
| Com o agente em `t1` e `t2` | 11 a 12 GB | 26,8 tokens/s | 3,3 GB |

Com o agente, `t2` levou 120 s (antes, 150 e 158 s) e `t1`, 154 s (antes, 258 e 778 s). É uma rodada só de cada.

### Conversa longa e modo sozinho: OpenCode × Qwen Code, no Predator (26/12/2026)

Modelo `qwen38-35b-a3b-apex`, contexto de 65.536, sem nuvem, **uma corrida por linha** (diferenças pequenas podem ser só
variação). "Antes" é o commit `e679d89`.

*Conversa de 21 turnos* com regras, mudança de ideia, 14 lotes de registros, dois códigos e prova de memória (28 itens),
reabrindo o programa a cada turno:

| Agente | Versão | Nota | Tempo | O que aconteceu |
|---|---|---|---|---|
| OpenCode | antes | não terminou | — | laço: 10 resumos seguidos sem avançar |
| OpenCode | nova, sem DCP (padrão) | 27/28 | 454 s | 3 resumos; memória 9/9 |
| OpenCode | nova, com DCP | 26/28 | 518 s | texto interno do DCP em 2 respostas |
| Qwen Code | antes | não terminou | — | um resumo saiu errado e apagou a memória toda |
| Qwen Code | nova, 1ª versão | 28/28 | 850 s | memória 9/9, mas relia tudo a cada turno |
| Qwen Code | nova, com o cache corrigido (padrão) | 26/28 | 610 s | memória 9/9; errou só o prefixo pedido nos dois códigos |

*Modo sozinho* (testes ocultos). "Sem conferência" é a primeira versão nova; "Final" tem a conferência independente ligada
(`web` no commit `1c7a217`; `g1`, `g3` e NinjaScript com dicas no `9ade655`):

| Tarefa | Agente | Antes | Sem conferência | Final |
|---|---|---|---|---|
| g1 | OpenCode | 671 s, 10/10 | 472 s, 9/10 | 1.539 s, 10/10 |
| g1 | Qwen Code | 433 s, 10/10 | 589 s, 10/10 | 1.268 s, 10/10 |
| g3 | OpenCode | 442 s, 5/5 | não medido | 1.279 s, 5/5 (1 alarme falso) |
| g3 | Qwen Code | 315 s, 5/5 | 350 s, 2 funções erradas | 710 s, 5/5 |
| web | OpenCode | não medido | não medido | 568 s, 8/10 (SPEC ambígua) |
| web | Qwen Code | não medido | não medido | 577 s, 10/10 |

Nas duas corridas com erro, o loop marcou tudo como verificado: o agente repetiu o engano no código e nos testes dele. Por
isso existe a conferência independente (`wsl/prompts/revisao.md`). Aplicada aos 3 erros reais, achou e corrigiu 2. Ela custa
tempo: em geral de 1 a 5 minutos por tarefa. No alarme falso custou 12: o APEX errou a grafia do nome da função no teste
dele e não conseguiu corrigir; o código certo ficou, marcado SEM PROVA.

*NinjaScript* (indicador de faixas e estratégia; 12 pontos conferidos no texto do código e lidos um a um, **sem abrir no
gráfico**):

| Agente | Sem as dicas do modelo de projeto | Com as dicas |
|---|---|---|
| OpenCode | 1.293 s (com uma queda do modelo), 6/12 | 1.427 s, 11/12 |
| Qwen Code | 1.006 s, 6/12 | 981 s, 11/12 |

Sem as dicas os dois compilavam e não funcionariam no gráfico, e saíam como "verificada". Agora o que só compilou sai SEM
PROVA. Sobrou um desvio em cada um (saída por cruzamento; `CrossAbove` com `[0]`), visto só na leitura.

*Contexto e velocidade do APEX* (senhas escondidas no texto; geração em tokens/s):

| Tokens lidos | `-c 65536` | `-c 131072` |
|---|---|---|
| 8,6 mil | 4/4, 45,2 | 4/4, 43,8 |
| 43,7 mil | 3/4, 41,8 | 3/4, 39,8 |
| 68 mil | não cabe | 4/4, 36,5 |
| 100 mil | não cabe | 4/4, 31,6 |
| 128 mil | não cabe | 4/4, 28,4 |

O contexto de 131.072 usa a mesma VRAM (6,9 GB) e cerca de 2 GB a mais de RAM. Com o agente aberto, a RAM livre caiu a
458 MB e o modelo teve de ser desligado: fica em 65.536 neste PC.

*Pontos de retorno* (`--ctx-checkpoints`): o llama.cpp guarda até 32 por conversa, com 63 MB de RAM cada no APEX. A conversa
de 21 turnos foi repetida com 8:

| Agente | 32 pontos | 8 pontos |
|---|---|---|
| OpenCode | 27/28, 454 s, 372 mil tokens lidos | 27/28, 455 s, 373 mil |
| Qwen Code | 26/28, 610 s, 401 mil | 26/28, 561 s, 376 mil |

A RAM máxima do modelo caiu de 12,3 para 10,4 GB; cerca de 1,5 GB vem dos pontos (24 a menos, conta) e o resto do leitor de
imagens, desligado só no teste. O `agente-servidor.ps1` usa 8, menos no Qwen4, que não foi medido.

*Qwen4 neste PC (27/12/2026).* Sem limite de RAM, o oficial (sem o leitor de imagens) chegou a 19,4 GB e deixou 0,1 GB livre.
Com um limite rígido no processo, o que passa dele volta ao cache do Windows e é relido do SSD. Medida com 8,6 mil tokens:

| Modelo | Limite | Geração |
|---|---|---|
| Oficial | 14 GB | 30,0 tokens/s |
| Oficial | 13 GB | 30,9 tokens/s |
| Oficial | 11 GB | 23,0 tokens/s |
| Oficial | 10 GB | 24,4 a 29,1 tokens/s (3 medidas) |
| Oficial | 8 GB | 25,6 a 25,9 tokens/s (2 medidas) |
| Heretic | 10 GB | 32,5 tokens/s |
| Heretic | 8 GB | 31,4 tokens/s |

O `agente-servidor.ps1` passou a usar 8 GB nos dois. Bateria, uma corrida por tarefa, laboratório da distro parado (menos na
primeira) e leitor de imagens desligado. Nos tempos do oficial o limite variou de 9 a 13 GB; no Heretic, 10 GB na web e 8 GB no resto:

| Tarefa | Agente | APEX | Qwen4 oficial | Qwen4 Heretic |
|---|---|---|---|---|
| web | OpenCode | 8/10, 568 s | 10/10, 3.077 s | 8/10, 2.162 s |
| web | Qwen Code | 10/10, 577 s | 10/10, 2.174 s | 10/10, 1.163 s |
| NinjaScript | OpenCode | 11/12, 1.427 s | 12/12, 1.829 s | 11/12, 3.263 s (stop sem efeito) |
| NinjaScript | Qwen Code | 11/12, 981 s | 12/12, 2.195 s | 11/12, 3.167 s (calcula antes de haver barras) |
| g3 | OpenCode | 5/5, 1.279 s | 5/5, 2.664 s | 5/5, 1.274 s |
| g3 | Qwen Code | 5/5, 710 s | 5/5, 2.707 s | 5/5, 1.485 s |
| g1 | OpenCode | 10/10, 1.539 s | 10/10, 4.550 s | 10/10, 2.210 s |
| g1 | Qwen Code | 10/10, 1.268 s | 10/10, 4.111 s | 10/10, 2.412 s |
| conversa de 21 turnos | OpenCode | 27/28, 455 s | 28/28, 2.397 s | 28/28, 1.673 s |
| conversa de 21 turnos | Qwen Code | 26/28, 561 s | 28/28, 3.294 s | 28/28, 2.311 s |

Os dois 8/10 são o mesmo erro (risco planejado em vez do risco dos contratos), que a SPEC permitia. Mas a prova roda no Node: aberta no
navegador, a página do Heretic com o OpenCode não funciona (`calcularRisco` declarado duas vezes; o `tela.js` não carrega). As outras cinco funcionam. O pior turno de conversa do
oficial levou de 5 min 30 s a 7 min 8 s; o do Heretic, de 3 min 52 s a 5 min 28 s; o do APEX, cerca de 1 min 30 s.

No APEX, os dois 11/12 são a saída que só dispara no cruzamento da média (OpenCode) e a entrada comparada com a faixa de hoje (Qwen Code).
Nos dois do Heretic o NinjaScript compilou e a conferência do agente aprovou: uma estratégia ficaria sem stop (nome de sinal errado no
`SetStopLoss`) e um indicador calculava antes de haver `Periodo` barras. Só a leitura do código mostrou.

NinjaScript repetido com o APEX em 28/12, com as dicas novas e a instalação em uso, uma corrida por agente:

| Agente | Antes | Com as dicas | O que a leitura do código mostrou |
|---|---|---|---|
| OpenCode | 11/12, 1.427 s | 12/12, 937 s | código certo; deixou cópias de `@Bollinger.cs` e `@SMA.cs` na raiz do projeto |
| Qwen Code | 11/12, 981 s | 11/12, 599 s | posição guardada num `bool` que o stop não atualiza; parâmetros da região gerada fora da ordem de declaração |

O NinjaTrader gera a região na ordem da declaração (129 de 129 scripts comparáveis deste PC). O `nt8-compilar` aprovava os dois
projetos; agora recusa a ordem trocada (HX0001) e a cópia solta (HX0002). O `bool` ganhou só uma dica, ainda sem repetição com modelo.

**Achar erros em código (28/12/2026, Qwen Code):** 27 funções pequenas em Python com a regra escrita, 12 com erro plantado. Uma corrida por modelo, nenhum
alarme falso. Qwen4 oficial 12/12 (7.576 s); Heretic 12/12 (cerca de 57 min em dois trechos, interrompido por falta de memória, tempo não comparável); APEX 9/12 (1.176 s).

### Prova de conceito no contêiner de desenvolvimento (não representa o Predator)

Cenário C, modo isolado (usuários `hx`/`agente`, sudo real), máquina de desenvolvimento com **Xeon
2,1 GHz de 2 vCPUs, 7,8 GB de RAM e nenhuma GPU**, modelo **Qwen3.5-2B Q4_K_M em CPU** (~7 tokens/s),
limite de **10 minutos por tarefa**, raciocínio automático. Serve para provar que o ciclo inteiro funciona
(planejar → delegar → executar → testar → conferir com testes ocultos) e que as métricas são medidas —
**não** para comparar com a nuvem nem para prever o Predator.

| Tarefa | Resultado | Testes ocultos | Testes do projeto | Tokens locais (entrada / saída) | Tarefas planejadas · tentativas |
|---|---|---|---|---|---|
| t1-texto | tempo esgotado (600 s) | falhou — nada entregue (o trabalho em andamento voltou ao ponto de restauração) | — | 74 543 / 3 428 | 2 · 2 |
| t2-carrinho | tempo esgotado (600 s), mas a correção principal foi entregue antes | **passou (5/5)** | passou (3/3) | 86 909 / 2 895 | 5 · 4 |
| t3-tarefas | tempo esgotado (600 s) | falhou (0/4) | passou (1/1, o teste original) | 16 898 / 1 370 | 5 · 1 |
| **Total** | 1 de 3 aprovada | | | **178 350 / 7 693** — 0 token da nuvem | |

Leitura honesta: um modelo de 2 B em 2 núcleos de CPU não termina essas tarefas em 10 minutos; o
resultado no Predator (GPU, modelo de 35 B) será outro e precisa ser medido lá. O que esta rodada
confirma: o benchmark mede tudo sozinho, só conta o que foi commitado, libera a fila quando o tempo acaba
e registra zero token da nuvem no cenário C.

Melhorias feitas a partir das rodadas de teste neste contêiner (todas com teste automatizado):

- planejador local com saída presa a esquema JSON: de duas tentativas inválidas (~12 min) para um plano
  válido em ~29 s;
- raciocínio adaptativo: um passo com raciocínio ligado chegou a 4 096 tokens (~10 min) e cortou a chamada
  de ferramenta; desligado em tarefa simples, os passos passaram a levar de 10 s a 1 min;
- o planejador agora descarta tarefas que só rodam testes e pede o mínimo de tarefas;
- cancelamento interrompe a resposta do modelo em andamento e sobrevive a reinício;
- o benchmark cancela o que sobrou quando o tempo acaba (antes, a sobra atrasava a tarefa seguinte).
