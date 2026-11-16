# Painel local — versão 0.19

Execute `ABRIR-PAINEL.bat`. O atalho inicia o serviço em
http://127.0.0.1:8077 e abre uma aba com o acesso privado do usuário Windows.
Após reiniciar, reabra pelo atalho: a chave muda a cada inicialização bem-sucedida.
Acessar só o endereço permite monitoramento; conteúdo privado e ações exigem a chave.
`ABRIR-PAINEL.bat` reabre esse acesso. Ctrl+C encerra o serviço próprio.

Pré-requisitos existentes: Windows, PowerShell 5.1, Node 22+, AgenteHX e Edge.
Pesquisa/PDF usam `playwright-core` 1.65.1 fixado no lock; instalação:
`npm ci --ignore-scripts --no-audit --no-fund`. Não baixa outro navegador.
Inferência usa llama.cpp/CUDA e modelos locais, sem API paga.

## Como começar

Abra `ABRIR-PAINEL.bat` na pasta do painel. A tela **Comece aqui**
permite escolher a tarefa. O aviso de acesso distingue consulta, controles
privados disponíveis e chave expirada. Cada ação mantém sua aprovação própria.

O menu agrupa uso diário, segurança, aprendizado e manutenção. Uma área é mostrada
por vez; mudar de área preserva os campos e não interrompe uma tarefa. O controle
de interrupção fica na área de origem. Cada ferramenta mostra quando usar,
pré-requisitos, limite principal, passo a passo e resultado esperado. **Ajuda e
termos** explica conceitos, erros comuns e como abrir imagem/voz pelos atalhos.

Em **Verificar uma API ou site**, escolha a modalidade antes de preencher:
cabeçalhos/configuração, duas contas ou laboratório sintético. Os campos e os
relatórios anteriores disponíveis acompanham a modalidade. Resultados salvos têm
data e aviso de histórico; não equivalem a uma nova verificação do alvo.

Disponível:

- [Security](security/README.md): auditoria web/API limitada, serviços/versões com
  aprovação adicional, CVEs candidatas NVD e laboratório HTTP/SQLi offline com
  falha e correção verificadas. Relatórios HTML/PDF e reteste do mesmo escopo.
- Cobertura por verificação, evidências vinculadas e SHA256 dos relatórios;
  reteste com reprodução, correção no escopo e incerteza explícitas. Relatórios
  anteriores continuam legíveis, sem receber comprovação retroativa.
- Cofre Bearer com DPAPI Windows, escopo por projeto/origem/prefixo e revogação de
  uso no painel. Matriz de acesso declarada com duas contas e dois objetos; quatro
  GETs, controles de titularidade, reteste e resultado inconclusivo explícito.
- Notificações privadas de chat, Developer, terminal e inventário; até 40 estados
  recentes, sem prompts, comandos ou logs. Leitura marcada somente neste navegador.
- Preferências de atualização (10/20/60 s) e movimento reduzido, persistidas neste
  navegador. Consulta do modelo preferido e pausa do pregão, sem editar o config.
- CPU/RAM/GPU/VRAM, catálogo e comparação dos oito modelos.
- [Chat](chat/README.md) com streaming, histórico, checkpoints e cancelamento.
- [Developer](developer/README.md): fila de quatro pedidos, até três rodadas,
  geração total autorizada de dez minutos, testes e commits locais por projeto.
  Sandbox por execução: projeto com escrita, rede somente para modelo/MCP, sem
  downloads de pacotes. Atalhos antigos e kernel WSL mantêm limites próprios.
- [Pesquisa](browser/README.md): páginas públicas HTTPS exatas em Edge descartável,
  proxy com IP público fixado e validação de cada salto de redirecionamento por CDP.
- [MCP](tools/README.md): páginas, quatro documentos fixos e triagem Python;
  quatro chamadas compartilhadas por execução e política por projeto.
- [Terminal](terminal/README.md): projeto somente leitura, offline, temporários,
  limites e histórico privado; requer Bubblewrap no WSL.
- [Windows](windows/README.md): exportação dos documentos e abertura da pasta/plano.
- [Security](security/README.md): AST Python, comparação de relatórios e HTML/PDF;
  inventário Nmap com IPs privados/loopback e portas explicitamente aprovados.
- [Professor/Cyberlab](cyberlab/README.md): aulas e simulações sintéticas;
  lista e console da VM própria preparada no Hyper-V, sem rede.
- Backup privado de estado JSON e teste de restauração em nova pasta, por hashes.

Os lançadores atualizados de texto, agente, imagem e voz usam a mesma reserva de
GPU. Programas externos ainda podem disputar recursos. A recuperação só encerra
processos com identidade comprovada; dados ambíguos ficam preservados.

## Dados e limites

`LLMHX_ROOT` muda a raiz de modelos/estado (padrão C:\LLM); `LLMHX_PORT` muda a
porta. `LLMHX_KIT` seleciona a pasta do config do agente; o kit instalado na Área de
Trabalho tem precedência no padrão. VM e lançadores de imagem/voz usam C:\LLM.
Use uma instância do painel por raiz. Não publicar este serviço na rede.

Host/Origin, Fetch Metadata, CSP, nonce e chave privada protegem a ponte. APIs de
estado e pontuações resumidas continuam públicas no loopback. A chave fica no
perfil Windows com ACL do usuário; não é enviada ao agente. Conversas e demais
registros podem conter informações pessoais e não são criptografados.

O Developer compartilha o usuário Linux entre projetos: execute somente código
confiável, sem credenciais. Sua política MCP não restringe todo o Bash. O terminal
tem isolamento próprio, mas não cota agregada por cgroup nem proteção para malware.
A VM atual é exclusiva para dados sintéticos; amostras desconhecidas não habilitadas.
Inventário de portas não comprova CVEs nem autoriza exploração.

Backup inclui JSON selecionado de conversas, Developer, Security, pesquisa,
aprendizado, resumos de avaliações, políticas, terminal e inventário. Exclui pesos,
projetos WSL, exportações, discos de VM e arquivos de credenciais. Essa exclusão é
por caminho: segredos colados em conversas também entram na cópia dessas conversas.
A restauração de teste nunca substitui dados ativos ou repete comandos.

## Verificação

`npm test` roda a suíte rápida. `npm run verify-python` valida ponte, AST, labs,
Bash e protocolo MCP no WSL. Testes reais opcionais estão em `scripts/`: criam
fixtures/projetos próprios; os de modelos exigem RAM/GPU livres. Resultados locais
ficam fora do Git. Consulte [progresso](../docs/HX2-PROGRESSO.md).

Continuam em desenvolvimento: interação geral Windows/formulários, servidores MCP
arbitrários, isolamento de Developer por projeto, histórico PostgreSQL,
configurações avançadas de execução, correlação avançada, autenticação por sessão/formulários,
pentest profissional e Cyberlab avançado. Bearer e matriz declarada já estão disponíveis.

## Correções da revisão independente

0.16–0.18: abertura idempotente e acesso realmente bloqueado sem chave; chat com
sessão reutilizada, contexto 16.384 e resposta 1.536; histórico por conversa sem
corte arbitrário. Projeto compartilhado entre as ferramentas, com dependência
WSL explícita e aprovações limpas na troca. Erros previstos mostram causa segura;
falhas internas continuam sem caminhos, argumentos ou chaves na resposta HTTP.
Resumo privado de tarefas usa estado em memória, sem coleta pesada de processos.
A coleta de recursos e o polling do Developer acompanham a área visível.

Veja a triagem completa em ../docs/HX2-REVISAO-INDEPENDENTE-TRIAGEM.md. Não houve
instalação de ARTEX, API paga, teste em terceiros nem habilitação de malware.

## Alvos públicos — 0.19

Web/API aceita URLs exatas com domínio DNS ou IPv4 público/privado. Inventário
aceita IPv4 públicos, privados e loopback informados pelo operador. A escolha do
destino não é bloqueada por ser público. DNS é fixado uma vez por auditoria e
aparece nos relatórios; nome HTTPS e certificado continuam validados. Autorizações,
credenciais por origem/prefixo, métodos, limites, cancelamento e controles locais
continuam explícitos. Não adiciona exploração automática nem técnicas inexistentes.
