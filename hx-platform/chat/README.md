# Chat local — incremento 0.17

Abra o painel, escolha o modelo, escreva e clique Enviar. O servidor carrega um
modelo por vez em loopback e gera a resposta em streaming. Na mesma conversa,
reutiliza a sessão. Encerrar modelo libera a GPU; Interromper cancela a geração.
A aba acompanha o chat visível a cada 15 segundos. Sem acompanhamento por
60 segundos (aba fechada, oculta ou outra área), descarrega automaticamente.
Interromper cancela o pedido e encerra o processo de inferência criado para ele.
Fechar a aba ou perder a conexão também cancela o pedido. Para outra conversa,
use Nova conversa. Trocar o modelo inicia outra conversa e preserva o rascunho não enviado.
O padrão inicial acompanha modeloPadrao do config existente, sem alterá-lo.

Mantém pausa do pregão, verificação prévia de recursos e monitoramento de RAM.
Usa a mesma trava das avaliações; se uma avaliação estiver ativa, a conversa
não inicia outro servidor. A fila de chat limita quatro pedidos, incluindo o
ativo, e executa somente um por vez. Os lançadores do kit compartilham essa trava. Encerre o modelo no painel antes
de abrir imagem, voz ou avaliações. Uma nova tarefa Developer ou backup no
painel libera a sessão ociosa do chat; não cancela uma geração em andamento.

## Contexto e dados

Contexto de 16.384 tokens e até 1.536 de resposta, no máximo 63 mensagens
(31 respostas mais o pedido atual), 16.000 caracteres por mensagem e 80 KB de
texto. Mede o prompt completo com apply-template/tokenize e reserva a resposta
mais 128 tokens. Excesso é recusado, sem remover mensagens nem resumir em segredo.
A interface mostra a contagem medida. Se a resposta atingir o limite, peça para
continuar; isso é um novo pedido. Histórico pode ser retomado após descarregar.
A configuração de contexto acrescenta 1 GiB à estimativa mínima de RAM livre;
preflight, monitor de RAM, pausa e identidade dos processos continuam ativos.

Cada pedido guarda um snapshot do contexto, texto final/parcial, modelo, estado,
datas e eventos em `C:\LLM\HX-state\chat\<id>`. Nenhum dado é enviado para uma API
paga ou para o GitHub. Esses arquivos são locais e não criptografados; não cole
segredos desnecessários. O painel agrupa até 50 conversas recentes pelo pedido mais novo. Snapshots de
cada turno continuam em arquivos próprios; registros antigos permanecem legíveis. Escolha em
Conversas salvas e use Abrir conversa para continuar. Registros danificados não
são excluídos; conversas anteriores permanecem nos arquivos locais.

Estados: queued, loading, running, completed, cancelled, error e interrupted.
O processo de inferência tem registro separado. Reservas com identidade comprovada
podem ser recuperadas; checkpoints de controladores encerrados são marcados como
interrompidos. Abrir uma conversa parcial recupera o último pedido no campo de
entrada, sem repeti-lo automaticamente. Veja o [guia de recuperação](../runtime/README.md).
Encerrar o painel normalmente solicita cancelamento e descarrega seu modelo.

## Interface e acesso

Chat é somente texto: respostas são exibidas com textContent, sem executar HTML,
JavaScript, comandos ou chamadas de ferramentas. O servidor não aceita mensagens
de sistema/ferramentas vindas da interface e não conecta o modelo ao Windows ou à
rede por ferramentas. É uma conversa local, ainda não o agente HX Developer.

Histórico e operações privadas exigem a chave Windows fornecida pelo atalho.
POST exige ainda Host/Origin locais, JSON do chat limitado a 128 KiB (demais operações: 32 KiB) e nonce efêmero. O nonce muda
ao reiniciar o painel; não é uma credencial de usuário. O servidor fica restrito ao
loopback, sem CORS, com CSP. Isso protege contra chamadas de outras páginas, mas
não equivale a autenticação contra programas já executando na mesma conta Windows.
Uma publicação na rede exigirá autenticação e uma revisão separada.


## Medição de 15/11/2026

Gemma 12B IQ4_XS, dois pedidos curtos, contexto 16.384: primeiro texto em
7,893 s na carga inicial; 0,274 s ao reutilizar. Carga medida pelo servidor:
3,704 s; o primeiro valor inclui reserva, preflight e preparação. Encerramento
verificou liberação da sessão. Não é benchmark dos oito modelos nem garantia
de latência para prompts longos. Nenhum peso ou tuned foi alterado.
