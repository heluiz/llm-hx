# Triagem e correções da revisão independente 0.15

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
