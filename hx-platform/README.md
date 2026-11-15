# Painel local — versão 0.9

Pré-requisitos: Windows, PowerShell 5.1 e Node 22+ (já encontrados nesta máquina).
Para pesquisa, requer Microsoft Edge e a biblioteca Playwright Core fixada no
package-lock.json. Instale com `npm ci --ignore-scripts --no-audit --no-fund`.
É um pacote (~14 MB descompactado), sem download de navegador. Não há APIs pagas
ou fontes externas na interface. Chat e telemetria continuam sem depender dele.

Na pasta `hx-platform`, execute `node server.mjs` e acesse
http://127.0.0.1:8077. Ctrl+C encerra somente o painel.
`node --test` executa os testes sem carregar modelos ou iniciar WSL.
`AVALIAR-MODELOS.bat` inicia as avaliações locais supervisionadas.
`PARAR-AVALIACAO.bat` solicita o cancelamento. Confira as condições e os limites
no [guia da avaliação](evaluation/README.md) antes de repetir a rodada.

`LLMHX_ROOT` permite apontar para outro diretório (padrão C:\LLM).
`LLMHX_PORT` permite mudar a porta (padrão 8077). Não configurar na rede pública.
O servidor fixa 127.0.0.1, confere Host/Origin e não habilita CORS. Monitoramento
usa GET. Enviar chat exige POST JSON com origem local e nonce efêmero da sessão.
Os arquivos estáticos são explicitamente permitidos; o terminal autorizado é limitado à sandbox offline do projeto.
Dados vêm do disco e de uma coleta PowerShell fixa com timeout e cache de 15 s.
O painel atualiza a cada 20 s enquanto a aba estiver visível.

Mede CPU/RAM e NVIDIA GPU/VRAM e lista GGUFs e tuning histórico. Portas abertas
não são testes de saúde. O inventário lista distros sem iniciá-las. Conectar ao
Agente inicia o AgenteHX e lista somente projetos na pasta fixa do agente.
Histórico, documentos e logs são consultados pelas respectivas telas com sessão.
Falha de coleta é apresentada como indisponível, nunca como consumo zero.

O chat carrega o modelo escolhido, responde progressivamente, aceita interrupção
e descarrega o modelo ao concluir. Até quatro pedidos podem aguardar na fila,
incluindo o ativo. O contexto é medido pelo próprio modelo antes da geração.
Conversas ficam em `C:\LLM\HX-state\chat`, sem publicação ou serviços externos.
O histórico pode ser reaberto, inclusive respostas parciais recuperadas. O início
do painel confere reservas anteriores e checkpoints; identidades ambíguas permanecem
preservadas para revisão. Veja o [guia de recuperação](runtime/README.md).
Veja o [guia do chat](chat/README.md) para os limites desta versão.

O [HX Developer](developer/README.md) cria projetos e executa uma rodada do
OpenCode no AgenteHX, com tarefas, testes, Git, aprovação por projeto e interrupção.
O [HX Security](security/README.md) faz triagem estática de Python e exporta HTML.
O [Cyberlab e Professor](cyberlab/README.md) oferece aulas, exercícios e duas
simulações sintéticas. A [ponte Windows](windows/README.md) exporta os documentos
do projeto e abre a pasta/plano com chave privada e autorização da operação.
O atalho `ABRIR-CONTROLES-WINDOWS.bat` habilita esses controles na aba.
O módulo [Pesquisa](browser/README.md) lê documentos públicos em Edge descartável;
o [MCP por rodada](tools/README.md) permite ao Developer consultar páginas aprovadas.
O [terminal do projeto](terminal/README.md) executa comandos offline em projeto somente
leitura, com limites, interrupção e histórico privado; requer Bubblewrap no WSL.
São implementações iniciais: controle geral do Windows,
interação com formulários, catálogo genérico MCP, pentest de rede e gestão de VMs
continuam pendentes. Nenhum botão executa essas funções ainda não implementadas.
O conteúdo dos modelos não é lido; nomes e tamanhos não provam duplicação.
