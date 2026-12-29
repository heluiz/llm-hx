# ADR-009: Tarefa só conclui com evidência conferida pela plataforma

Status: aceito (26/12/2026). Substitui o patch 07 da auditoria.

**Contexto.** Sem testes no projeto, a verificação devolvia "passou" sem rodar nada. O orquestrador local aprovava
tudo que estivesse em revisão e escrevia "Testes do projeto: passaram". O patch 07 parava essas tarefas para um
humano decidir, o que trocava conclusão falsa por fila parada.

**Decisão.** Depois que o executor termina, a plataforma junta evidência e grava um nível em `result.evidencia`:

| Nível | Quando | Resultado |
|---|---|---|
| `testes` | os testes do projeto passaram, a mudança trouxe testes e o revisor achou cada item do pedido no código | concluída |
| `testes_independentes` | testes escritos só a partir do pedido passaram, pelo menos um falha no código de antes e o revisor não achou item faltando | concluída |
| `revisada` | mudança sem código: sintaxe conferida e critérios atendidos com citação encontrada no arquivo | concluída |
| `nenhuma` | nada disso | em revisão, `sem_evidencia` |

0. Opção (`--assim`) ou função que o pedido cita pelo nome e não existe em nenhum arquivo de código devolve a tarefa
   na hora, por busca literal, sem perguntar a modelo nenhum.
1. Quem escreve o teste independente não vê a solução: recebe o pedido, os nomes públicos e o código de **antes** da
   mudança, para saber os formatos que já existem.
2. Teste que nem chega a testar (nome ou importação inexistente, erro de sintaxe) é descartado e não conta contra
   o código.
3. Teste do projeto alterado, apagado ou marcado para pular não vale como prova sozinho. Trocar o comando que roda os
   testes (`package.json`, `Makefile`, `pyproject.toml`, `setup.cfg`) também não.
4. O texto do agente nunca é evidência. Falha de teste do projeto nunca é revertida por opinião de modelo.
   Só o teste gerado aqui pode ser descartado, por um árbitro com raciocínio que vê o pedido, o teste e o fim da
   saída, e nunca recebe o código. Na dúvida, ou sem resposta, o teste vale. Depois do descarte ainda são
   exigidos dois testes válidos e um que falhe no código de antes, e o motivo mostra o que foi descartado.
5. Tarefa sem evidência não para a fila: só quem depende dela espera. Ela segue para o resgate (ADR-008).
   A pessoa é o último passo, com o motivo escrito.

**Medidas** (26/12/2026, APEX local, 8 pedidos, 24 versões de código, 16 com defeito plantado):

| Conferência | Defeitos que passaram | Certos aceitos | Custo |
|---|---|---|---|
| Modelo lendo o código | 4 de 16 | 7 de 8 | 13 s por versão |
| Testes escritos só pelo pedido | 0 de 16 | 4 de 8 | 16 s por pedido |

Os testes gerados não deixaram passar defeito, mas 10 de 54 estavam errados e reprovavam código certo. Daí o árbitro:

| Árbitro | Testes errados descartados | Testes certos mantidos | Custo |
|---|---|---|---|
| Sem raciocínio | 4 de 10 | 19 de 22 | cerca de 5 s por teste |
| Com raciocínio (adotado) | 8 de 10 | 22 de 22 | 7 a 20 s por teste |

A amostra é pequena e de um modelo só. Teste errado que escapa do árbitro não aprova nada: a tarefa vai ao resgate.

**Teste do próprio agente não basta.** A primeira versão aceitava. No benchmark `t3-tarefas` o agente não fez a opção
`--pendentes`, escreveu um teste que passava mesmo assim, e a tarefa saiu como concluída com 2 dos 4 testes ocultos
falhando. A mesma entrega e uma versão corrigida dela serviram para medir as alternativas:

| Conferência | Entrega defeituosa barrada | Entrega certa aprovada |
|---|---|---|
| Só os testes do agente | 0 de 1 | não medido |
| Testes independentes, sem o código de antes | 4 de 4 | 0 de 4 |
| Testes independentes, com o código de antes | 3 de 4 | 4 de 4 |
| Mais o revisor de item faltando | 11 de 14 | 5 de 5 |
| Mais a busca literal (adotado) | 3 de 3, em 0 s | 2 de 3 |

O revisor local às vezes aceita uma linha parecida no lugar do que falta. Por isso a busca literal vem antes dele.

**Testes que já passavam não provam o pedido.** Se nada mudou, ou se só mudou documento, os testes do projeto passarem
não diz nada sobre o que foi pedido. Sem mudança, a tarefa fica sem prova; documento vai ao revisor. Pedido de escrever
testes conclui quando eles rodam, passam e o revisor acha neles o que foi pedido.

**Patch do orquestrador** é aplicado e conferido com o projeto travado, e recusado se houver tarefa executando nele:
quando ela falhasse, a volta atrás apagaria o patch e a conferência olharia para um projeto sem ele.

**Limite conhecido.** Item esquecido que o pedido descreve sem citar nome de opção ou função depende do revisor e dos
testes gerados, que juntos ainda deixam passar cerca de 1 em cada 5.

**Quando os testes que já existiam falhavam e passaram** com a mudança, sem o agente mexer neles, isso já é a prova:
não se gera outros. Fica só o revisor de item faltando.

**Custo medido** (APEX, 8 pedidos sem testes, um de cada vez): antes, 350 s e 155 mil tokens locais, todos os códigos
certos e nenhum com prova. Agora, os 8 certos e com prova, em 768 s e 207 mil tokens. Detalhes em
[05-modelos-e-benchmarks.md](../05-modelos-e-benchmarks.md#conclusão-com-prova-no-predator-26122026).
