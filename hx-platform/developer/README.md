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
O watchdog para o loop se o servidor local desaparecer. Não é uma interrupção
instantânea garantida de todos os descendentes que deliberadamente se desacoplem.

O modelo usa a mesma reserva exclusiva de GPU, limites de RAM e pausa do pregão
do chat. Developer mantém uma fila FIFO de até quatro trabalhos, contando o ativo,
e um trabalho por projeto. Cada aprovação cobre de uma a três rodadas, com no
máximo dez minutos de geração no total. A fila não é retomada automaticamente
após reinício. Os atalhos atualizados de texto, agente, imagem e voz compartilham
a reserva; abertura direta dos executáveis e ferramentas externas ficam fora dela.

## Persistência e limites

`C:\LLM\HX-state\developer\<id>` guarda aprovação, hash do executor, estado,
resumo e logs. O projeto mantém PLAN.md, PROGRESS.md, relatórios e commits no WSL.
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

O agente continua sem disco C:, interop Windows ou sudo. Porém os projetos usam
o mesmo usuário Linux: **não há sandbox de sistema operacional por projeto**.
A aprovação identifica o projeto solicitado, mas não restringe todas as permissões
Unix do OpenCode. Use somente código confiável, sem credenciais no usuário agente.
Não executar amostras desconhecidas neste ambiente. A autorização cobre edição,
verificação e Git local, sem push/publicação automática.

## Verificação

`node --test` usa fixtures e não carrega modelos nem inicia WSL.
`npm run verify-python` inicia AgenteHX, testa ponte, analisador, labs e sintaxe Bash
com arquivos temporários. `npm run verify-developer` e
`npm run verify-developer-cancel` criam projetos demonstrativos preservados no WSL
e carregam Qwen3-Coder local; use GPU livre. Não alteram projetos existentes.
Esses testes reais não fazem parte da suíte rápida.
