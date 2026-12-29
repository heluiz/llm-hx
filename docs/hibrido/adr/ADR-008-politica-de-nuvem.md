# ADR-008: Uso da nuvem por política, decidido num ponto só

Status: aceito (26/12/2026). Substitui o patch 05 da auditoria.

**Contexto.** A cadeia de orquestradores sempre terminava na nuvem. Um pedido feito ao modelo local ia ao
Claude quando o modelo dava erro, e um projeto "secreto" mandava a mensagem em claro. O patch 05 resolvia
proibindo a nuvem sempre que o primeiro da cadeia fosse local. Isso misturava dois casos: "escolhi o local
para este pedido" (privacidade) e "local é o meu padrão" (economia, com socorro autorizado).

**Decisão.** Uma política por projeto, com um padrão geral, aplicada em `orchestrators/politica.py`:

| Modo | Quem começa | Nuvem | Orçamento |
|---|---|---|---|
| `so_local` | local | nunca | 0 |
| `economico` | local | só para destravar tarefa parada, depois de uma segunda chance no computador | 10% |
| `local_contingencia` | local | também se o orquestrador local falhar | 100% |
| `hibrido` | pela complexidade do pedido | sim | 100% |
| `nuvem_primeiro` | nuvem | sim | 100% |

Regras que valem acima do modo:
1. Projeto `sensivel` ou `secreto` é sempre `so_local`.
2. Pedido feito escolhendo um orquestrador local fica local, e as tarefas que ele cria também.
3. Projeto `so_local` não é exposto pelo MCP, porque quem usa o MCP costuma ser um cliente de nuvem.
4. Todo texto que vai à nuvem passa pela redação de segredos.
5. Há teto de tokens por projeto e por dia. Estourou, segue local.

**Escalada.** Quem decide é um sinal externo: teste que falha, tentativas esgotadas, falta de prova. A opinião
do modelo sobre o próprio trabalho não conta. A nuvem recebe o histórico compacto da tarefa (pedido, erros,
último diff) e age pelas ferramentas `hx_*`: reescreve a instrução ou manda um patch. Uma vez por tarefa.

**Por que não um roteador aprendido.** O banco tem poucas dezenas de tarefas. Com 16 acertos em 20, a taxa real
fica entre cerca de 58% e 92%. A literatura mostra regras simples empatando com roteadores treinados (fontes em
`02-pesquisa-e-matriz.md`). O histórico serve só de veto: o modelo é evitado numa especialidade quando até a
estimativa otimista (limite superior de Wilson) fica abaixo de 50%. Queda do servidor não conta contra o modelo.

**Consequências.** Quem não escolheu nada fica no `automatico`, que segue o orquestrador principal: principal de
nuvem vira `nuvem_primeiro`; principal local vira `local_contingencia`, mas sem mandar tarefa parada à nuvem,
porque isso ninguém autorizou. Tarefa criada pelo Claude ou pelo Codex pode voltar para eles.

- Projeto novo criado a partir de um pedido local nasce `so_local`.
- Projeto aberto que recebe um anexo num pedido local passa a `so_local`, com aviso. Esconder só o arquivo não
  funciona: um comando de teste ou outra tarefa ainda o leria. Para liberar, mude o modo na aba Projetos.
- O OpenCode fala pelo MCP, então fica fora de pedido privado mesmo com modelo local.
- Tarefa parada antes de o resgate existir fica como está. Tarefa criada pelo MCP espera 10 minutos, porque quem
  pediu ainda pode estar revisando. Projeto de benchmark não é resgatado.

**Limite conhecido.** Num projeto já aberto à nuvem, um pedido local esconde as tarefas e as decisões que criou,
mas os arquivos que ele gravou continuam no projeto e um pedido de nuvem posterior pode lê-los. Para isolar tudo,
use `so_local` no projeto.
