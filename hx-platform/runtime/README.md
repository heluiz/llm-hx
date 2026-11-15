# Recuperação de sessões — incremento 0.4

Ao iniciar, o painel confere a reserva de recursos da execução anterior. Reservas
novas registram identidade do controlador e servidor: PID e horário de criação,
executável esperado e relação pai/filho. PID isolado não autoriza encerrar processos.
Um mutex Windows serializa criação, atualização, liberação e recuperação dos registros.

Se o controlador terminou, a recuperação pode descarregar exclusivamente o
llama-server comprovadamente associado a ele. Se o PID foi reutilizado, o processo
novo não é encerrado. Identidade ambígua, arquivo danificado ou reserva antiga sem
metadados completos exige revisão; o arquivo permanece preservado. Outros servidores
e benchmarks impedem a recuperação da reserva. Nome de processo não prova propriedade.

Metadados anteriores são arquivados em `C:\LLM\HX-state\recovery`. O coletor de
recursos verifica o controlador e encerra a si próprio quando ele termina.

## Conversas interrompidas

Checkpoints de texto são salvos aproximadamente a cada 500 ms. No início do painel,
registros queued/loading/running são marcados como interrupted somente quando o
controlador terminou ou a data de criação não corresponde. O checkpoint original
é copiado antes da alteração. A verificação do histórico usa a data de início com
tolerância conservadora de dois segundos; isso não é usado para encerrar processos.
Identidade desconhecida exige revisão, sem modificar o registro.

Conversas concluídas e parciais podem ser abertas na interface. Na conversa
interrompida, o último pedido volta ao campo de entrada; o texto parcial é
identificado e não entra no contexto como resposta concluída. Somente Enviar repete
o pedido. A recuperação não reexecuta comandos ou tarefas automaticamente.

## Testes

`node --test` cobre histórico, arquivos danificados, PID reutilizado, controlador
vivo, concorrência e recusa de alvo cuja identidade não corresponde.

`node scripts/verify-recovery.mjs` é uma integração opcional, com GPU livre. Cria
uma conversa sintética com Gemma, espera um checkpoint, encerra apenas o controlador
do teste e verifica descarga do modelo, reserva liberada, estado interrupted,
texto parcial e backup. Custa uma carga real do modelo e não integra a suíte comum.

## Limites

A recuperação acontece no reinício do painel ou na próxima aquisição de recursos,
não imediatamente após um encerramento forçado. Uma queda entre iniciar o servidor
e registrar sua identidade exige revisão do processo não identificado: não há
tentativa de adivinhar sua propriedade.

Este incremento recupera recursos e checkpoints de chat. Não reexecuta avaliações,
não restaura automaticamente a fila em execução. Developer preserva o plano e
retoma as tarefas pendentes mediante nova rodada autorizada.

## Coordenação com os atalhos — 0.7

`run-model.ps1` e `agente-servidor.ps1` usam o mesmo runtime do painel através de
`gpu-lease.ps1` no kit. Aquisição/liberação passam pelo mutex e pela identidade do
controlador. Uma segunda sessão é recusada antes de iniciar inferência. Processos
de inferência já existentes também impedem abrir a nova janela; não são encerrados.
Nenhum argumento de modelo, tuning ou padrão de agente foi trocado.

A janela antiga do agente mantém a reserva durante toda a supervisão, inclusive
na pausa do pregão; feche essa janela para usar o painel. Seu servidor é registrado
por identidade a cada início. O atalho de texto mantém a chamada nativa existente;
um órfão sem registro de filho exige revisão manual, em vez de encerramento presumido.

Um kit avulso sem runtime do painel continua utilizável e mostra aviso de falta
de coordenação. Se houver arquivo de reserva presente, ele recusa a inicialização.
Na instalação atual o runtime está disponível e a coordenação é obrigatória.
Na versão 0.10, os atalhos atualizados de ComfyUI e Voicebox também mantêm a
reserva durante a aplicação. Abertura direta dos executáveis e ferramentas
externas continua fora dela; a checagem prévia não elimina corridas com eles.
