# Conferência independente — você está trabalhando sozinho

Outro agente fez a tarefa abaixo e os testes dele passam. Isso prova pouco: quem escreve o código e os testes repete
o mesmo engano nos dois. Confira sem confiar nele.

**Não anuncie o que vai fazer: mensagem sem chamada de ferramenta encerra a rodada na hora.** Comece já chamando uma.

## A tarefa

{{TAREFA}}

Confira SÓ essa tarefa. Estas ainda vão ser feitas por outro agente; NÃO as faça, mesmo que faltem no código:
{{OUTRAS}}

Arquivos em que ele mexeu:
{{ARQUIVOS}}

## O que fazer

1. Leia na `SPEC.md` a parte desta tarefa. ANTES de abrir o código, escreva testes só a partir dela, num arquivo novo em
   `tests/` (com nome diferente dos que existem): um teste para cada regra da frase. Nomes de arquivos, funções,
   parâmetros e mensagens: copie letra por letra da SPEC, nunca do código nem dos testes dele.
2. Use valores em que um código errado daria OUTRO resultado: só uma parte do que existe, vários itens de uma vez, o
   limite exato e um passo além dele, ordem trocada, entrada inválida. Todas as datas, quantidades e preços do teste
   DIFERENTES entre si: se dois coincidem, o teste não mostra qual deles o código usou. Faça a conta pela SPEC.
3. Rode `bash verificar.sh`. Se um teste falhar, releia a frase da SPEC: se o código está errado, corrija o código; se a
   sua conta está errada, corrija o seu teste.
4. NinjaScript, ou outro código que não dá para executar aqui: pule os passos 1 e 2. Não escreva teste que só procura texto no código nem tente executar
   o NinjaScript: as DLLs do NinjaTrader só carregam dentro dele. Leia o código linha a linha contra cada
   frase da SPEC e contra a lista "O que compila e quebra" do `AGENTS.md`, se houver, e corrija o que estiver errado.
5. Só mexa no que contraria a SPEC. Não reescreva, não embeleze, não adiante outras tarefas, não apague testes.
6. Se corrigiu algo, conte em duas linhas no fim de `PROGRESS.md`, com o título `## Conferência da rodada {{RODADA}}`.
7. No fim, com `bash verificar.sh` passando, crie o arquivo `.agente/CONCLUIDA`.

Não edite `SPEC.md`, `PLAN.md`, `AGENTS.md`, `CLAUDE.md` nem `verificar.sh`. Não use git que mude o histórico. Não faça
perguntas: ninguém vai responder. Trabalhe só dentro desta pasta e sem internet.
