# Triagem e correções da revisão independente 0.15

Atualização posterior — 0.19: por pedido explícito do operador, retirado o
bloqueio a IPv4 públicos e acrescentado domínio DNS para web/Bearer. DNS fixado por
auditoria, Host/TLS preservados e destino resolvido registrado. A decisão C9 no
quadro histórico abaixo descreve 0.18; nome/SNI foram atendidos em 0.19, mantendo
certificado válido e sem configurar CA própria. Ver PROGRESSO para validação.

Fonte: documento Word fornecido pelo usuário, recebido em 15/11/2026. O documento
é referência de análise; autorização para corrigir veio da resposta do usuário
“Validar e corrigir por prioridade”. Base original: bb6d08e. Sem push.

## Primeira etapa — acesso, abertura e regressões

- C3: ações privadas agrupadas em fieldsets desabilitados até acesso validado.
  Estado compartilhado invalida acesso após 403; nenhuma bolha é criada antes de
  aceitar a resposta HTTP. Falta de acesso não é apresentada como falha dos dados.
- C4: ABRIR-PAINEL inicia ou reabre. Atalho antigo continua como alias. Inicialização
  concorrente é tratada; outro serviço na porta não é substituído. Antes de enviar
  a chave, verifica registro protegido e PID/data/porta do processo nativo.
- C6: coleta periódica somente em Recursos/Modelos/Serviços. Avaliações consultadas
  apenas na área correspondente. Uma coleta inicial ainda popula o catálogo.
- C7 (parte): removido corte arbitrário anterior à ordenação. Teste com 2.502
  registros inclui o mais recente e considera todos na reconciliação. Nenhuma
  retenção destrutiva ou alteração de registros legados.
- C10 (parte): regressões de interface repetíveis por CUA com serviços simulados,
  incluindo modo consulta, resposta, mudança de área, 403 e modalidades web.
  Não são apresentadas como testes de navegador executados por npm test.
- C11 e U2/U3/U4/U5: versão/instruções, compositor antes do histórico recolhido,
  guia do chat recolhido, hierarquia de botões, espaçamento e foco mantido sem borda.
- U8 (parte): trocar modelo preserva o rascunho e anuncia nova conversa; registros
  anteriores permanecem. Os limites atuais do chat e privacidade ficam explícitos.

## Próximas correções, por dependência

1. C1/C2/C7 restante, R2 e U7/U10: ciclo do chat, histórico por conversa, contexto,
   recursos e indicação de tarefa ativa; medir carga/primeiro token, sem prometer
   segunda resposta em menos de dois segundos antes de testar o hardware.
2. R1: validar isolamento por execução e rede com serviços locais permitidos.
   Não aplicar firewall global por UID sem comprovar alcance e integrações WSL.
   Bash tem alguns deny, mas continua amplo; isso não constitui isolamento de SO.
3. C8/C12: mensagens públicas seguras e reduzir repetição preservando autenticação,
   CSP, limites de corpo, cancelamento e escopo por operação.
4. C5/U1/U6: contexto de projeto e fluxo de tarefas, preservando os projetos existentes.
5. C9: IPv4 literal e TLS obrigatório são limites confirmados; “quase nunca” não
   foi medido. Suporte a nome/CA precisa manter resolução fixada e validar certificado.
6. R3/R4/R5: explicação da chave por conta/aba, política de novos projetos e medição
   de ajustes. Mudanças de defaults não devem revogar silenciosamente trabalhos antigos.

Os testes originais no Windows passaram na entrega 0.15. A execução Linux informada
pelo revisor pulou dez testes nativos; não substitui verificação Windows nem mede
latência de inferência. Contexto maior e sessão aquecida devem respeitar RAM, pausa
operacional, reserva de GPU e a recuperação existente.

## Segunda etapa — chat 0.17

C1/C2 e C7: sessão reutilizada por conversa/modelo, acompanhamento somente com
aba visível no chat, expiração de 60 s, encerramento explícito no cabeçalho global.
Cancelamento/falha/pausa continuam descarregando; nenhuma preempção de processo
alheio. Developer/backup liberam somente sessão ociosa antes de iniciar no painel.
Contexto 16.384, saída 1.536, contagem real por template/tokenizador, sem corte
silencioso das trocas. Limites de bytes/mensagens continuam finitos. Snapshots
são agrupados por conversa e título inicial, sem migração destrutiva. Leitura
continua proporcional ao número de registros; índice/retencão ficam para escala.

R2/U7/U10 parcialmente: diagnóstico informa RAM livre/estimada, VRAM usada e
processos; seletor mostra tamanho em arquivo, sem confundir com memória exigida.
Cabeçalho informa a sessão de chat e como liberar GPU. Não resume ainda todos os
trabalhos do kit nem promete que todo modelo cabe com os demais programas abertos.

128 testes Node aprovados. Teste real Gemma: primeiro texto 7,893 s inicial,
0,274 s reutilizado; encerramento liberou modelo/reserva. CUA com fixture confere
resposta preservada na navegação, contagem 100/16.384, estado pronto, encerramento
e viewport móvel. Nenhum benchmark dos oito modelos ou prompt de contexto cheio.

## Terceira etapa — Developer, causas e contexto 0.18

R1 confirmado como capacidade ampla, sem exploração demonstrada. Corrigido no
Developer do painel com Bubblewrap por execução: somente projeto com escrita,
HOME/tmp novos, sem rede direta e com relays de métodos/caminhos fixos para modelo
e MCP autorizado. Chaves reais ficam no broker externo. PID namespace, morte
com o controlador, descritor do projeto fechado e recusa de hard links/sockets.
Não altera firewall global ou UID da distro. Atalhos antigos mantêm comportamento
anterior e isso está explícito; kernel compartilhado exige código confiável.

Teste real Qwen3-Coder: função somar e três pytest, commit local e PLAN concluído.
Segundo teste: cancelamento confirmou loop encerrado e tarefa preservada pendente.
O primeiro teste achou awk sem alvo /etc/alternatives dentro da montagem. Corrigido
o conjunto de bibliotecas públicas e o loop: atualização do plano é atômica e
falha bloqueia conclusão, preservando trabalho. Testes positivo/negativo conferem
Git/plano. A cópia WSL anterior tem diferenças legadas; aplicar só essa correção,
com backup, sem substituir seus outros parâmetros pelo loop do painel.

C8: PublicError identifica mensagens previstas e públicas; exceções de SO/processo
ficam genéricas. Parsers de URL não ecoam entrada, WSL usa lista fixa e erro de
arquivo existente não revela caminho. Erro público separado no resumo Developer.
Guarda HTTP/origem/chaves, JSON, CSP e validação por operação preservados.

C5: seleção compartilhada de projeto em nove ferramentas, com dependência WSL
explicada antes de executar; mudar projeto limpa aprovações. Carregar projetos
não executa ferramentas. Projetos fora do WSL permanecem proposta de arquitetura,
sem migração automática dos dados/autorização existentes.

C6/U10: Developer consulta projeto/log somente na sua área visível. Resumo privado
com links mostra trabalhos do painel a partir da memória, sem PowerShell/CIM.
Chat aquecido e botão para liberar GPU ficam no aviso fixo enquanto necessários.
Aplicativos externos não são apresentados como supervisionados por esse resumo.
U9/C9: chave por aba e conta Windows, IPv4 literal e certificado válido explícitos.

Validação: 132 testes Node no Windows, incluindo isolamento WSL sintético sem GPU;
real com modelo e cancelamento acima; CUA para nove seletores, aprovações, atualização,
streaming/navegação, sessão, expiração automática e largura 390 px sem overflow.
Na expiração, heartbeat bloqueou antes do novo envio: duas bolhas preservadas,
compositor e seletor compartilhado desabilitados; nenhum erro JS registrado.

## Decisões sobre os demais apontamentos

| Itens | Resultado e limite |
|---|---|
| C1–C4 | Corrigidos e testados; sessão aquecida tem expiração e reserva exclusiva. Latência medida só no Gemma curto. |
| C5 | Pré-requisito e repetição corrigidos na interface; separar cadastro de trabalho do WSL exige nova arquitetura/migração. |
| C6 | Coleta por área, Developer por área e acompanhamento global leve; páginas ocultas pausam coleta. |
| C7 | Corte e agrupamento corrigidos, originais preservados. Não foi criado índice/retencão: não há evidência de escala local que justifique apagar dados ou migrar agora. |
| C8 | Causas previstas classificadas e seguras; imprevistos continuam genéricos e registros locais preservados. |
| C9 | Restrição intencional e confirmada; não é falha de TLS. Sem evidência para “quase nunca funciona”. Nome/SNI/CA próprios são extensão futura; não ignorar certificados. |
| C10 | Regressões CUA repetíveis com mocks mais testes reais Windows/WSL. Sem navegador separado em CI nem usuários externos. |
| C11 | Versões, atalho e READMEs atualizados. |
| C12 | Tratamento público de erros compartilhado; nenhuma reescrita ampla de rotas sem defeito demonstrado. |
| R1 | Isolamento por execução no painel validado; kernel/conta fora da sandbox e atalhos antigos mantêm limites publicados. |
| R2 | Reserva mantida, diagnóstico numérico, tamanho em arquivo explícito. Não reduzir proteção para forçar todo modelo a caber. |
| R3 | Ameaça da mesma conta e chave por aba explícitas. Código de uso único não resolveria processo malicioso já na conta Windows. |
| R4 | Falta de política não pula autorização individual; não demonstrado bypass. Default deny e retenção de backups alteram comportamento/dados existentes, não aplicados silenciosamente. |
| R5 | Parâmetros diferentes confirmados, regressão de desempenho não medida. Não substituir tuned pelos resultados de um pedido curto. |
| U1 | Mantidos destinos por tarefa e menu agrupado. Treze hubs são alternativa estética sem teste de usuários que demonstre ganho. |
| U2–U5 | Compositor/histórico/guia, hierarquia de botões, espaços, foco e aviso fixo ajustados. Margem de rolagem acompanha altura do aviso. |
| U6–U7 | Termos/limites nos guias; seletor mostra tamanho e erros mostram memória real/estimada. Tamanho não significa RAM necessária. |
| U8–U10 | Rascunho preservado, chave por aba explicada, trabalhos em curso e GPU do chat visíveis. |

Propostas não aplicadas acima são decisões de escopo com justificativa, não defeitos
marcados como corrigidos. Esta revisão não certifica segurança total, qualidade de
todo código gerado nem prontidão de pentest profissional.
