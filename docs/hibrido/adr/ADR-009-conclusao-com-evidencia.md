# ADR-009: Tarefa só conclui com evidência conferida pela plataforma

Status: aceito (26/12/2026). Substitui o patch 07 da auditoria.

**Contexto.** Sem testes no projeto, a verificação devolvia "passou" sem rodar nada. O orquestrador local aprovava
tudo que estivesse em revisão e escrevia "Testes do projeto: passaram". O patch 07 parava essas tarefas para um
humano decidir, o que trocava conclusão falsa por fila parada.

**Decisão.** Depois que o executor termina, a plataforma junta evidência e grava um nível em `result.evidencia`:

| Nível | Quando | Resultado |
|---|---|---|
| `testes` | os testes do projeto passaram e a mudança trouxe ou alterou testes | concluída |
| `testes_independentes` | testes escritos só a partir do pedido passaram, e pelo menos um falha no código de antes | concluída |
| `revisada` | mudança sem código: sintaxe conferida e critérios atendidos com citação encontrada no arquivo | concluída |
| `nenhuma` | nada disso | em revisão, `sem_evidencia` |

1. Quem escreve o teste independente não vê o código, só o pedido e os nomes públicos.
2. Teste que nem chega a testar (nome ou importação inexistente, erro de sintaxe) é descartado e não conta contra
   o código.
3. Teste do projeto alterado, apagado ou marcado para pular não vale como prova sozinho.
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

**Limite conhecido.** Testes escritos pelo próprio agente junto com a mudança valem o nível `testes`. A plataforma
não confere se eles falhariam no código de antes.
