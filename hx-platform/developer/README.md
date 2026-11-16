# HX Developer — rodada local supervisionada

No painel, abra Developer e Conectar ao Agente. Isso inicia a distro configurada
no kit (AgenteHX nesta máquina), como usuário `agente`, e consulta apenas
`/home/agente/projetos`. Projetos sem PLAN.md não aparecem. Escolha um existente
ou crie um novo com descrição e até 20 tarefas. Criar nunca sobrescreve uma pasta.
O molde existente fornece regras, verificação e Git; a criação faz o primeiro commit.

Revise o plano, selecione o modelo e o limite de 1 a 10 minutos e marque a
autorização de edição, testes e commits locais. Executar inicia uma rodada do
loop nativo com OpenCode, até quatro tentativas, contexto de 16.384 tokens e
saída de 2.048 tokens por resposta. Verificação tem até um minuto adicional;
carga/descarga e encerramento também levam tempo. A rodada termina no checkpoint,
conclusão ou erro; não há repetição automática sem limite. Executar novamente
retoma tarefas pendentes do PLAN.md, sem repetir tarefas concluídas.

A tela acompanha tarefas, documentos, log limitado e as 30 execuções mais
recentes. Interromper solicita parada do grupo Linux validado por PID, criação e
argumentos. A solicitação é repetida se chegar antes do registro do processo.
O watchdog para o loop se o servidor local desaparecer. A execução do painel usa namespace de PID: encerrar a sandbox encerra seus
descendentes. O encerramento ainda depende de o Windows/WSL responder.

O modelo usa a mesma reserva exclusiva de GPU, limites de RAM e pausa do pregão
do chat. Developer mantém uma fila FIFO de até quatro trabalhos, contando o ativo,
e um trabalho por projeto. Cada aprovação cobre de uma a três rodadas, com no
máximo dez minutos de geração no total. A fila não é retomada automaticamente
após reinício. Os atalhos atualizados de texto, agente, imagem e voz compartilham
a reserva; abertura direta dos executáveis e ferramentas externas ficam fora dela.

## Persistência e limites

`C:\LLM\HX-state\developer\<id>` guarda aprovação, hash do executor, estado,
resumo e logs. Também registra SHA256 do isolamento. O projeto mantém PLAN.md, PROGRESS.md, relatórios e commits no WSL.
Após reinício, execuções de controladores comprovadamente encerrados são marcadas
interrompidas, com cópia anterior preservada. Reabrir a tela não repete tarefas.

A ponte recebe ações fixas e JSON; a API HTTP não aceita comandos de shell.
Para executar, ela envia a versão do loop deste kit pela entrada padrão, usando
bibliotecas/prompts instalados. Não reinstala a distro. O loop do kit também
aceita chave efêmera local sem alterar os padrões dos atalhos existentes.
A chave expira com o servidor; o campo gerado no opencode.json é invalidado ao fim.

O [MCP opcional](../tools/README.md) permite ler páginas aprovadas, quatro documentos
fixos do projeto e executar análise estática reduzida. As três ferramentas
compartilham quatro chamadas por trabalho e dependem da política do projeto.
A concessão é somente de leitura,
limitada à rodada e não entrega a chave Windows ao agente. A rodada sem pesquisa
continua usando a configuração anterior.

O agente continua sem disco C:, interop Windows ou sudo. Cada execução do painel
usa Bubblewrap com namespaces de rede/PID/usuário, raiz somente leitura, HOME/tmp
novos e somente o projeto com escrita. O diretório do projeto é fixado por descritor,
fechado antes de rodar o código. Hard links e sockets preexistentes são recusados.
O binário OpenCode, Node e bibliotecas do kit são montados somente para leitura;
configurações, histórico e credenciais do usuário Linux ficam fora da montagem.

A rede da execução alcança somente dois relays locais: inferência e MCP aprovado.
Um socket Unix encaminha apenas caminhos/métodos fixos; o broker injeta as chaves
fora da sandbox. Chave real de inferência e token real MCP não entram no projeto.
Sem DNS/internet direta, instalação de pacotes ou acesso às outras APIs do painel.
O MCP continua limitado às URLs/documentos do projeto e quatro chamadas aprovadas.

Isso compartilha kernel WSL; não equivale a uma VM para malware nem protege contra
outro processo privilegiado já executando fora da sandbox. Os atalhos antigos do
agente continuam no ambiente Linux anterior, sem esse isolamento por execução.
Use código confiável e sem segredos no projeto. A aprovação cobre edição,
verificação e Git local, sem push/publicação automática.

## Verificação

`node --test` não carrega modelos. No Windows, o teste de isolamento inicia WSL
com dados temporários e serviços HTTP sintéticos, sem GPU.
`npm run verify-python` inicia AgenteHX, testa ponte, analisador, labs e sintaxe Bash
com arquivos temporários. `npm run verify-developer` e
`npm run verify-developer-cancel` criam projetos demonstrativos preservados no WSL
e carregam Qwen3-Coder local; use GPU livre. Não alteram projetos existentes.
Os testes com modelos reais não fazem parte da suíte rápida.
`npm run verify-developer-isolation` confere arquivos/rede/ambiente, inferência e
MCP por relays, bloqueio das APIs privadas, OpenCode e atualização do plano/Git.
Falha ao atualizar o plano preserva o trabalho e não registra conclusão falsa.
