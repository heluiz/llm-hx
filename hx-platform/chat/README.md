# Chat local — incremento 0.4

Abra o painel, escolha o modelo, escreva e clique Enviar. O servidor carrega um
modelo por vez em loopback, gera a resposta em streaming e descarrega ao concluir.
Interromper cancela o pedido e encerra o processo de inferência criado para ele.
Fechar a aba ou perder a conexão também cancela o pedido. Para outra conversa,
use Nova conversa. Trocar o modelo limpa o contexto da conversa na interface.
O padrão inicial acompanha modeloPadrao do config existente, sem alterá-lo.

Mantém pausa do pregão, verificação prévia de recursos e monitoramento de RAM.
Usa a mesma trava das avaliações; se uma avaliação estiver ativa, a conversa
não inicia outro servidor. A fila de chat limita quatro pedidos, incluindo o
ativo, e executa somente um por vez. Lançadores antigos ainda não respeitam essa
trava: não iniciar ComfyUI, Voicebox ou outro modelo durante a conversa.

## Contexto e dados

Contexto de 4096 tokens, até 512 tokens de resposta, nove mensagens por pedido,
4000 caracteres por mensagem e 20000 bytes de texto no total. Mede o prompt com
apply-template/tokenize do servidor e reserva espaço antes da inferência. Conversa
grande é recusada: não há resumo automático silencioso. A interface envia os
últimos quatro pares de turnos mais o pedido atual.

Cada pedido guarda um snapshot do contexto, texto final/parcial, modelo, estado,
datas e eventos em `C:\LLM\HX-state\chat\<id>`. Nenhum dado é enviado para uma API
paga ou para o GitHub. Esses arquivos são locais e não criptografados; não cole
segredos desnecessários. O painel lista até 50 registros recentes. Escolha em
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
POST exige ainda Host/Origin locais, JSON limitado a 32 KiB e nonce efêmero. O nonce muda
ao reiniciar o painel; não é uma credencial de usuário. O servidor fica restrito ao
loopback, sem CORS, com CSP. Isso protege contra chamadas de outras páginas, mas
não equivale a autenticação contra programas já executando na mesma conta Windows.
Uma publicação na rede exigirá autenticação e uma revisão separada.
