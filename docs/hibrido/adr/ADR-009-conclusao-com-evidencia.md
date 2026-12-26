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
4. O texto do agente nunca é evidência. Falha de teste nunca é revertida por opinião de modelo.
5. Tarefa sem evidência não para a fila: só quem depende dela espera. Ela segue para o resgate (ADR-008).
   A pessoa é o último passo, com o motivo escrito.
