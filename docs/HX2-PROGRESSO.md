# Progresso — LLM-HX 2.0

## Atualização de 15/11/2026: destinos públicos por escolha do operador 0.19

Pedido explícito: remover bloqueio de alvos públicos e deixar a escolha do destino
com o operador. Inventário aceita IPv4 públicos/privados/loopback literais. Web e
cofre aceitam domínio DNS ou IPv4, mantendo origem, prefixo e certificado HTTPS.
Nenhuma lista de empresas/programas aprovados foi adicionada.

DNS é resolvido uma vez por auditoria e fixado durante os GETs, preservando Host e
nome HTTPS. O IP efetivamente usado fica no JSON e HTML/PDF. DNS inválido, URL fora
do escopo e destino do próprio painel são recusados antes de enviar credenciais.
Uma porta numericamente igual à do painel em um destino remoto é permitida.
Cancelamento, proteção de tokens, autenticação local, métodos e limites técnicos
das ferramentas permanecem. A mudança não implementa novas técnicas de exploração.

Validação: 137 testes Node aprovados na instalação, sem falhas/pulados. Testes com
DNS controlado e servidores locais verificam seis GETs fixados, Host original,
verificação HTTPS preservada, API/persistência/integridade/exportação e escopo do
Bearer. CUA aceitou domínio no formulário com respostas simuladas, limpou aprovação
após execução e não apresentou erro JS. Corrigida também a adoção do projeto comum
quando a seleção começa diretamente em uma ferramenta.

154 arquivos instalados conferidos por SHA256, painel 0.19 saudável e abertura
privada validada sem segundo servidor. Doze pesos/projetores inalterados. Backup
anterior: C:\LLM\Backups\hx2-v019-20261116T012038Z. Sem push/API paga.
Nenhum site de terceiros recebeu varredura ou credencial durante a validação.
IPv6, parâmetros de URL e expansão automática de alvos continuam fora das funções
implementadas; limites aparecem na interface e no README de Security.

## Atualização de 15/11/2026: revisão independente 0.18

Entrega instalada após autorização para validar e corrigir por prioridade.
Developer do painel agora usa isolamento por execução de projeto/rede/PID com
relays fixos para modelo e MCP. Chaves reais ficam fora da sandbox; hard links e
sockets preexistentes são recusados. Não altera firewall global. Atalhos antigos
continuam no ambiente anterior e kernel WSL permanece compartilhado.

Causas previstas usam erros públicos classificados; detalhes inesperados de SO,
processos, caminhos e chaves não são ecoados. Projeto compartilhado entre nove
ferramentas, troca limpa aprovações, dependência WSL explícita. Resumo privado de
tarefas e controles de GPU do chat no aviso fixo; consulta leve, sem CIM/PowerShell.
Developer só acompanha projeto/log em sua área visível. Limites TLS/IPv4 e chave
por aba/conta Windows publicados. Nenhum bypass de certificado ou redução de RAM.

Verificação concluída:

- 132 testes Node na cópia instalada: zero falhas e zero pulados. Inclui WSL real
  com HTTP sintético para isolamento, relays e Git/plano; não usa GPU nesse teste.
- Qwen3-Coder real: função somar, três pytest, commit local e PLAN concluído. Outra
  execução foi cancelada; loop encerrado e tarefa preservada pendente.
- Atualização do plano agora atômica e falha não declara conclusão. Cópia WSL
  recebeu somente essa correção, preservando diferenças legadas e backup anterior.
- CUA: nove seletores sincronizados, aprovações limpas, seleção conservada ao
  atualizar ferramenta, resposta preservada ao navegar, sessão/encerramento,
  expiração automática bloqueando chat/contexto sem bolha nova e sem erros JS.
- Painel instalado conferido em 390 e 800 px sem overflow horizontal; captura final
  em viewport padrão restaurado, sem erros JS. Modelos reais listados.
- 152 arquivos do painel correspondem por SHA256. Backup de 81 registros restaurado
  e conferido em nova pasta; estado ativo/cofre preservados. Doze pesos/projetores
  com caminho/tamanho/data inalterados. Nenhuma API paga ou push.

Backup de código anterior: C:\LLM\Backups\hx2-v018-20261116T004943Z.
Triagem completa e decisões sobre propostas não aplicadas em
[HX2-REVISAO-INDEPENDENTE-TRIAGEM.md](HX2-REVISAO-INDEPENDENTE-TRIAGEM.md).
Não certifica pentest profissional, código não confiável ou segurança absoluta.

## Atualização de 15/11/2026: conversa e sessão 0.17

Modelo reutilizado na mesma conversa, com reserva única, encerramento global e
liberação após 60 s sem acompanhamento da aba visível no chat. Cancelar, falhar,
pausa e monitor de RAM mantêm descarregamento. Falha de limpeza exige revisão;
não declara GPU livre nem inicia outra carga. Developer/backup liberam só chat
ocioso. Não encerra processos alheios nem modifica firewall do Windows/WSL.

Contexto 16.384/saída 1.536, contado no tokenizador, sem truncar mensagens antigas.
Até 63 mensagens/80 KB; só o corpo do chat sobe a 128 KiB. Histórico agrupado por
conversa/título inicial, mantendo snapshots e registros antigos. Diagnóstico de
recursos informa valores reais; tamanho em arquivo no seletor não é promessa de RAM.

Validação: 128 testes Node sem falhas/pulados, CUA sintético e painel instalado.
Gemma real: primeiro texto 7,893 s inicial e 0,274 s reutilizado; sessão encerrada
liberou reserva. Não mediu os oito modelos nem contexto cheio. 144 arquivos do
painel instalados; 12 pesos/projetores com caminho/tamanho/data preservados.
Backup anterior em C:\LLM\Backups\hx2-v017-20261116T000808Z. Sem API paga/push.

## Atualização de 15/11/2026: correções da revisão independente 0.16

Autorização explícita: validar e corrigir por prioridade. Primeira entrega cobre
abertura idempotente, acesso privado, atualização de recursos por área, histórico
sem corte arbitrário e ajustes de composição do chat. A chave só é entregue pelo
atalho após conferir PID, início e porta com o registro protegido do painel.
Atalho antigo continua compatível. Nenhum registro existente foi removido.

Validação: 121 testes Node aprovados na cópia instalada, sem falhas ou testes
pulados. Inicialização real e duas reaberturas verificadas sem segundo servidor.
Regressões CUA com serviços sintéticos cobrem modo consulta, streaming, navegação,
expiração 403 sem bolha falsa, campos web e layout móvel 390 × 844. Painel real
0.16 conferido com acesso privado e compositor visível. Sem inferência real nesta
etapa; contexto 4.096/resposta 512 e recarga por mensagem ainda são limites explícitos.
Backup anterior: C:\LLM\Backups\hx2-v016-20261115T233113Z.

Triagem, pontos confirmados e prioridades restantes em
[HX2-REVISAO-INDEPENDENTE-TRIAGEM.md](HX2-REVISAO-INDEPENDENTE-TRIAGEM.md).

## Atualização de 15/11/2026: orientação e navegação 0.15

Revisão solicitada após concluir a entrega 0.14. A tela Comece aqui apresenta
seis objetivos, menu agrupado e uma área visível por vez. Vinte áreas recebem
uso, pré-requisito, limite principal, três passos e resultado esperado. Ajuda
explica termos, problemas de acesso, backup parcial e atalhos de imagem/voz.
A página de capacidades diferencia disponível, aplicativos externos e trabalho
futuro; não apresenta ARTEX como instalado. Títulos agora indicam tarefas.

Verificação web começa pela modalidade; cabeçalhos, matriz e laboratório exibem
somente seus campos e ações. Baselines incompatíveis ficam fora da seleção.
Erros de campos obrigatórios são explicados antes de enviar. Alterar modalidade
ou credencial limpa aprovações. O backend mantém todos os limites/autorização.
Históricos mostram data e aviso de resultado salvo. Nomes legíveis substituem
siglas técnicas na apresentação principal; fontes/IDs/hashes seguem nos detalhes
e nas exportações. O modelo preferido é identificado sem alterar a escolha.

Validação:

- 116 testes Node aprovados; 137 arquivos instalados conferidos por SHA256 e
  sintaxe JavaScript validada. Nenhuma dependência ou permissão adicionada.
- Navegação, ajuda e passos conferidos no navegador. Vinte guias presentes e
  nenhum input/select/textarea sem rótulo encontrado. Voltar preservou a tarefa;
  operação sintética concluiu mesmo durante troca de área.
- Modalidades, campos ausentes, baseline incompatível e Bearer verificados na UI.
  Fixture própria: três GETs autenticados; matriz com dois achados, depois duas
  recusas e dois vereditos corrigidos no escopo. Credenciais revogadas e fixture
  encerrada; campos temporários limpos antes de voltar à tela inicial.
- Layout em 390 × 844: menu funcional e sem overflow horizontal na tela inicial
  ou ajuda. Viewport padrão restaurado. Captura final na tela Comece aqui.
- Backup de 77 arquivos restaurado em nova pasta; cofre excluído e estado ativo
  preservado. Doze pesos/projetores com caminho/tamanho/data inalterados.

Esta revisão otimiza organização/apresentação, sem benchmark de velocidade ou
consumo. Não gera imagem/voz, não executa ARTEX e não ativa API paga. O isolamento
do Developer, automação geral e pentest profissional continuam com os limites
publicados. Detalhes e limitações em [HX2-INTERFACE-REVISAO.md](HX2-INTERFACE-REVISAO.md).

## Atualização de 15/11/2026: cobertura, evidências e reteste 0.14

Implementação independente dos conceitos avaliados no ARTEX. Relatórios de AST,
HTTP, matriz de acesso, inventário e laboratório agora registram fontes por ID e
hash, vínculos dos achados e cobertura por verificação. Lacunas são explícitas;
classes e superfícies não listadas permanecem sem teste. Nenhum código do ARTEX
foi incorporado e o programa não foi instalado.

Reteste preserva o relatório anterior e referencia ID/revisão/SHA256. Cada achado
recebe reproduzido, corrigido no escopo ou inconclusivo. A matriz exige controles
dos titulares e recusas cruzadas; configuração HTTP exige controle de conteúdo e
status comparável. Respostas diferentes, bloqueadas ou sem fontes suficientes
não geram correção automática. AST permanece triagem, mesmo após remover indícios.
Relatórios antigos continuam legíveis, sem comprovação retroativa.

SHA256 do JSON normalizado é verificado ao abrir/exportar registros com manifesto.
Não é assinatura digital nem defesa contra quem pode regravar e recalcular hashes.
Adicionar NVD preserva a cópia anterior e cria nova revisão com seu hash. Backup
inclui essas revisões e os JSON de reteste, mantendo cofre/cache auxiliar excluídos.

Validação concluída:

- 114 testes Node aprovados na cópia instalada; 134 arquivos conferidos por hash.
- Testes negativos: conteúdo HTTP diferente, 403, titular inválido, matriz variável,
  cobertura AST parcial, porta sem evidência e relatório alterado. Sem falsa correção.
- Integração própria: oito observações HTTP tratadas com controles; matriz sintética
  com dois acessos indevidos e duas recusas após correção; seis verificações AST em
  três arquivos. Nmap real e revisão de CVEs mantêm origem/hashes; CVEs continuam
  candidatas. Laboratório HTTP/SQLite e regressão WSL da ponte/scanner/MCP aprovados.
- Interface instalada conferida nas três áreas. PDF de reteste com quatro páginas
  contém cobertura, fontes, vínculos, vereditos, baseline e SHA256. Sem tokens/corpos.
- Backup de 74 arquivos restaurado em nova pasta; inclui a revisão anterior NVD
  e os dois relatórios da matriz. Nenhum dado ativo substituído. Doze pesos/projetores
  preservados por caminho, tamanho e data. Nenhuma API paga ativada.

Backup anterior registrado em hx-platform/data/backup-v014-path.txt, fora do Git.
Somente laboratório próprio; sem alvo externo. ARTEX/llama.cpp não foram executados
juntos. O [guia Security](../hx-platform/security/README.md) descreve os limites;
a [avaliação do ARTEX](HX2-ARTEX-AVALIACAO.md) inclui integração local e cobrança de API.

## Atualização de 15/11/2026: auditoria autenticada delimitada 0.13

Entregues cofre Bearer DPAPI CurrentUser e matriz declarada de duas contas/dois
objetos. O token fica restrito a projeto/origem/prefixo, com HTTPS validado fora
do loopback, política adicional e aprovação da ação. Somente metadados são lidos
pela interface/API; não existe rota de recuperação do segredo. Não envia tokens
a LLMs nem os inclui no backup de estado. DPAPI não isola outros processos da
mesma conta Windows. Revogação registra horário, interrompe uso ativo e bloqueia
novos testes no painel; invalidação no emissor continua sendo necessária.

Verificação concluída na cópia instalada:

- 110 testes Node aprovados, sem falhas ou ignorados; 131 arquivos conferidos por
  SHA256. Sem dependências adicionais. Arquivos JavaScript também passaram no
  verificador de sintaxe.
- DPAPI real: cifrar/abrir, recusa de contexto alterado, projeto/prefixo incorretos
  e credencial revogada. A abertura do segredo também recebe o sinal de cancelamento.
- HTTP real próprio: token ecoado em cabeçalho/corpo não aparece no relatório;
  redirecionamento não recebe nova requisição nem encaminha Bearer.
- Matriz A/A, B/B, A/B, B/A: dois achados antes e duas recusas 403 após corrigir a
  aplicação sintética. Controles dos titulares continuam 200. Resultado variável
  ou sem controles válidos é inconclusivo; 403 com corpo completo não é aceito
  como proteção.
- Pela interface instalada: auditoria autenticada, matriz vulnerável e reteste
  concluídos; PDF baixado. Os relatórios preservam contas por ID, contexto, status
  e hashes, sem corpos ou tokens. Credenciais de teste revogadas, fixture parada,
  campos temporários e aprovações limpos. Novos pedidos com o ID revogado foram
  recusados antes de acessar o alvo.
- Revogar política web ou autenticada cancela a matriz ativa. As duas políticas
  são conferidas na mesma admissão serializada. O AgenteHX recebeu 403 nas três
  novas rotas testadas sem chave Windows, mesmo com nonce e Origin forjados.
- Backup de 61 arquivos restaurado e conferido em nova pasta, preservando estado
  ativo e excluindo o cofre. Os doze pesos/projetores mantêm caminho, tamanho e
  data do inventário inicial; nenhum conteúdo de peso foi regravado.

Backup anterior: C:\LLM\Backups\hx2-v013-20261115-155231\painel-v012.zip.
Validação exclusivamente em API loopback própria com contas e objetos sintéticos.
Bearer manual e matriz declarada não equivalem a login por formulário, exploração
genérica ou pentest profissional. Detalhes no [guia Security](../hx-platform/security/README.md).

O [ARTEX foi avaliado](HX2-ARTEX-AVALIACAO.md) por leitura de código em commit
fixado: cobertura, evidências versionadas, reteste e orçamentos são referências
úteis. Nenhum código incorporado ou instalador executado. Licença AGPLv3 requer
revisão de compatibilidade antes de copiar/adaptar código; execução e desempenho
com nosso llama.cpp não foram testados.

## Atualização de 15/11/2026: auditoria web e validação controlada 0.12

Acrescentados serviços/versões Nmap com aprovação específica, correlação opcional
CPE/NVD, auditoria HTTP/CORS/cabeçalhos, reteste web e laboratório SQLi em aplicação
HTTP sintética offline. Sessão, chave Windows e políticas por projeto protegem as
novas rotas. Escopo, evidências e limites acompanham HTML/PDF. Scripts NSE foram
desativados para identificação de versões usando base própria vazia; o Nmap real
confirmou zero scripts carregados.

Validação integrada apenas em fixture própria localhost:

- Banner Apache/2.4.49 deliberadamente simulado foi identificado pelo Nmap como
  produto/versão/CPE. Não instala Apache nem confirma exploração de CVEs.
- NVD retornou 88 candidatas; vinte armazenadas com truncamento, data, fonte e
  hash explícitos. Consulta envia somente CPE e usa cache de 24 h.
- Duas URLs, seis GETs: oito observações antes de endurecer a fixture e zero
  depois. Reteste registrou oito não observadas, sem atestar segurança completa.
- HTTP/SQLite no Bubblewrap offline: login inválido recusado, válido aceito,
  desvio SQL reproduzido e entrada recusada após parametrização. Somente dados
  sintéticos; nenhum projeto ou credencial real montado no laboratório.
- 100 testes Node aprovados sem falhas ou ignorados na cópia instalada; 125 arquivos
  sincronizados por hash. Regressão WSL da ponte, scanner e MCP também aprovada.
- Pelo painel, serviços/versões e NVD funcionaram na fixture própria; auditoria web
  8 → 0 e validação SQLi concluídas. PDF baixado e backup/restauração de 48 arquivos
  conferido sem substituir estado ativo. As URLs temporárias foram limpas da tela
  e o servidor sintético foi encerrado. Novas rotas recusaram chamadas do AgenteHX
  sem chave Windows, mesmo com nonce e Origin forjados.

Backup anterior: C:\LLM\Backups\hx2-v012-20261115-145855\painel-v011.zip.
Não foram testados alvos externos, autenticação real, força bruta, elevação ou
amostras. Não constitui pentest profissional completo. Consulte o
[escopo técnico e uso](../hx-platform/security/README.md).

## Atualização de 15/11/2026: acompanhamento e preferências 0.11

Voicebox revalidado sem trocar configuração: a porta 17493 estava novamente
disponível, o backend respondeu healthy com CUDA e uma segunda reserva de GPU
foi recusada. Nenhum áudio foi gerado. GUI e backend próprios do teste foram
encerrados; modelos, perfis e gerações existentes foram preservados. A falha de
bind registrada na versão anterior foi transitória; sua causa não foi determinada.
O dashboard agora inclui a porta real do Voicebox, distinguindo porta aberta de saúde.

Acrescentados centro de notificações privadas e preferências da interface.
Notificações resumem até 40 estados recentes de chat, Developer, terminal e
inventário, sem copiar prompts, comandos, logs ou autorização da rede. Falha de
uma fonte é indicada sem ocultar as demais. Marcar como lidas persiste somente
neste navegador; os históricos originais continuam intactos. O acompanhamento
depende da aba aberta; não há notificações do sistema nem mensagens externas.

A atualização automática pode ser de 10, 20 ou 60 segundos; movimento pode
seguir o Windows ou ser reduzido. São preferências locais, sem alterar tuning,
permissões ou pausa. A consulta operacional mostra somente modelo preferido e
horários da configuração existente, validando a agenda sem expor o JSON bruto.
As duas APIs exigem sessão e chave Windows; não oferecem escrita no config.

Validação: 89 testes aprovados no repositório e na cópia instalada, sem falhas
ou testes ignorados; 117 arquivos instalados conferidos por SHA256. A interface
mostrou 21 registros de quatro fontes e conservou o estado de leitura após reload.
Preferências 10 s/movimento reduzido persistiram; ao fim foram restauradas para
20 s/preferência do Windows. A agenda e o modelo do config instalado continuaram
iguais ao arquivo preservado. As novas APIs recusaram chamadas do AgenteHX com
nonce comum e Origin forjado, sem a chave privada Windows.

Teste integrado posterior: um comando sintético no terminal offline do projeto
demonstrativo hx-local-mcp-9562db atingiu o limite de cinco segundos. A execução
9c1f858d293eab0b039b944c7bfd5d9a terminou como timeout e apareceu no novo resumo,
sem comando ou saída. Estados de tempo esgotado e limite de saída também estão
cobertos pela suíte. Nenhum modelo ou projeto anterior foi alterado pelo ensaio.

Backup anterior: C:\LLM\Backups\hx2-v011-20261115-135217\painel-v010.zip.
Os detalhes abaixo mantêm o histórico das entregas anteriores.

## Atualização de 15/11/2026: supervisão e laboratório 0.10

Implementados fila FIFO do Developer, políticas por projeto, três ferramentas
MCP, inventário TCP privado limitado, reteste estático e PDF, backup verificável
do estado e avaliação de Python executado em sandbox. A chave privada Windows
agora protege também chat, histórico, projetos e todas as operações privadas.
Os atalhos de imagem e voz participam da reserva de GPU.

Validações reais concluídas:

- 85 testes Node aprovados, sem falhas nem testes ignorados, no repositório e
  na cópia instalada. 113 arquivos do painel sincronizados e conferidos por hash.
- Backup anterior em C:\LLM\Backups\hx2-v010-20261115-104114, com manifesto SHA256
  e inventários Ubuntu antes/depois. Instalados qemu-utils, xorriso e dependências
  oficiais, sem upgrades. Os 12 arquivos de pesos/projetores mantiveram caminho,
  tamanho e mtime do inventário inicial (129.908.428.672 bytes); sem reler os pesos.
- Dois projetos novos processados em sequência pelo Qwen3-Coder, com 6 e 4 testes
  aprovados; um terceiro cancelado na fila sem execução. MCP de documentos e
  auditoria usado pelo agente em outro projeto, com 3 testes aprovados.
- Oito modelos avaliados em duas tarefas de código, três seeds e 50 entradas
  ocultas por resposta válida. Foram 2.200 casos executados em 44 respostas;
  quatro respostas restantes não forneceram código válido. Cancelamento real
  preservou relatório parcial e liberou a reserva, sem substituir a avaliação completa.
- Nmap restrito à fixture HTTP no próprio localhost. Nenhuma rede externa
  inventariada. PDF gerado e aberto; backup de 33 arquivos restaurado e conferido
  em diretório novo, sem substituir estado ativo.
- VM hx-lab-8d63c259: Ubuntu 24.04 oficial verificado por SHA256, 2 GiB de RAM,
  2 vCPUs, zero placas de rede e integrações desativadas. Testes sintéticos internos
  passaram. Uma alteração foi gravada e sincronizada no disco; após restaurar o
  snapshot, sua ausência foi confirmada. Resultado final ready, VM desligada.
- ComfyUI abriu com CUDA e respondeu ao health check; nenhuma imagem gerada.
- Voicebox abriu e sua reserva funcionou, mas o backend CUDA não conseguiu
  ocupar 127.0.0.1:17493 (Windows 10048). Um bind independente confirmou o bloqueio
  local da porta, sem listener visível. Não houve geração de áudio nem mudança
  de porta, perfis, modelos, firewall ou serviços do Windows. A sessão de teste
  foi encerrada e a reserva liberada. A saúde do serviço de voz segue pendente.
- Auditoria da plataforma concluída sobre a árvore anterior às correções.
  Três achados e uma falha de redirecionamento confirmada posteriormente foram
  corrigidos; veja [evidências e limites](HX2-SEGURANCA-010.md).

O incremento mantém modelos, tuning e projetos anteriores. Não instala um
servidor MCP arbitrário, não oferece automação geral do Windows nem isolamento
Unix por projeto do Developer. PostgreSQL, notificações, correlação CVE e
Cyberlab avançado continuam pendentes; a VM preparada aceita apenas dados
sintéticos. Os registros abaixo descrevem as versões anteriores.

## Atualização de 15/11/2026: terminal offline por projeto 0.9

Terminal integrado ao painel, protegido pela chave privada Windows, sessão e
aprovação do comando. Usa Bubblewrap no AgenteHX, sem sudo, com o projeto em
/work somente leitura, namespaces próprios e rede desativada. Python, pytest,
Git e o Node já existente ficam disponíveis. Sem PTY/entrada interativa, execução
de malware, instalação automática de dependências ou terminal geral Windows.

Comando, saída progressiva, aprovação, hash do runner, código e estado ficam no
perfil privado de controles; a ACL real do histórico foi conferida: nenhum outro
usuário recebeu acesso. Até 64 KiB de saída bruta e 120 s por comando, /tmp de
64 MiB e limites por processo. Não existe cota agregada de RAM por cgroup; use
somente código confiável. As travas do projeto impedem uso simultâneo pelo agente.

Parada confere identidade Linux; watchdog efêmero interrompe ao perder o painel.
Descritores do diretório original são fechados antes do Bash. Filhos em segundo
plano são encerrados com o namespace. Checkpoints são preservados no reinício,
sem repetir comandos. O MCP de pesquisa não recebe acesso a este terminal.

Validação concluída:

- 63 testes Node aprovados; 13 testes de terminal/Developer também aprovados na
  cópia instalada. Regressão Python da ponte, scanner, labs, Bash e MCP aprovada.
- Sandbox real em pasta temporária própria: Python/pytest/Node, descritor fechado,
  escrita nos originais/raiz recusada, outros caminhos inacessíveis, localhost
  externo inacessível, temporários, saída limitada, timeout, identidade incorreta
  recusada, interrupção, remoção de descendentes e perda do controlador.
- Pela interface instalada, projeto demonstrativo hx-research-20261115-bd4eac:
  execução 49facc53dac35698e63336a050bc9a02 concluiu pytest com dois testes aprovados;
  76e611e0bde8a8494bd1868856fc9947 foi cancelada pelo botão, código -15. As travas
  foram liberadas e o Git do projeto continuou limpo. Nenhum modelo foi carregado.
- Painel 0.9 instalado: 80 arquivos conferidos por hash; saúde ready. Apenas o
  pacote bubblewrap 0.9.0-1ubuntu0.3 foi acrescentado no Ubuntu, sem upgrades.
  O instalador do kit foi sincronizado para incluir o pré-requisito futuro.
- Backup verificado: C:\LLM\Backups\hx2-v09-20261115-101239, painel 0.8,
  instalador anterior, inventários de pacotes antes/depois e hashes.

A revisão automática recusou a operação combinada e a inicialização destacada.
A atualização foi concluída separando as operações verificáveis e mantendo o
servidor em sessão controlada; o atalho normal continua disponível. Sem push.
Modelos, tuning, projetos anteriores e estratégias NinjaTrader preservados.

Pendentes: formulários e interação geral Windows/navegador, catálogo genérico MCP,
coordenação imagem/voz, Security profissional, VMs/snapshots e avaliação ampliada.
Consulte hx-platform/terminal/README.md para escopo e limites detalhados.

## Atualização de 15/11/2026: pesquisa Playwright e MCP por rodada 0.8

Pesquisa disponível no painel e opcionalmente no HX Developer. Reutiliza Edge
instalado, com navegador/contexto descartável, sem perfil pessoal, scripts da
página, downloads ou formulários. A autorização é de URLs HTTPS públicas exatas;
destinos privados/especiais são recusados. Um proxy CONNECT autenticado fixa os
IPv4 públicos verificados antes da leitura; redirecionamentos fora da lista e
recursos adicionais são bloqueados. TLS permanece validado.

A pesquisa exige a chave privada Windows. O OpenCode recebe apenas uma concessão
efêmera de `hx_read_page`, válida para o projeto e a rodada, com até quatro
tentativas nas páginas aprovadas. O MCP Python stdio anuncia uma ferramenta, sem
instalar pacotes no WSL ou mudar a configuração global. Foi usado o formato V1
compatível com o OpenCode 1.19.5 existente; não houve atualização do agente.

Foi acrescentado apenas `playwright-core` 1.65.1, fixado com lock/integridade,
~14 MB descompactado. Instalado com scripts npm desabilitados no código e na cópia
da Área de Trabalho. Nenhum navegador, modelo ou pacote de sistema foi baixado.
Inferência segue local; a pesquisa opcional consulta os sites explicitamente aprovados.

Validação real:

- Edge 157.0.4341.60 leu a documentação oficial: título `Installation | Playwright`,
  3.688 caracteres, uma conexão de túnel, 18.175 bytes e cinco recursos bloqueados.
  Evidência inicial `9ec0a7e6ae82bbe1392d143ac168f611`.
- Projeto próprio `hx-research-20261115-bd4eac`, execução
  `25790c0cda9c4fe4461703f470092c97`: Qwen3-Coder consultou a página pelo MCP,
  criou pesquisa.md/pesquisa.py/testes e concluiu uma tarefa em aproximadamente
  124 s. Dois testes pytest passaram novamente em verificação independente.
  A consulta real foi associada ao job: `f1924dc1be8fdcc1f379b71e474bf727`.
- Commits locais do projeto: `99b8f4b` (criação), `75d4399` (rodada), `4492083`
  (relatório). A chave de inferência e a concessão foram invalidadas no arquivo
  gerado; .agente não entrou no Git do projeto.
- Leitura pela interface da cópia instalada concluída, com fonte/histórico/hash.
  Cancelamento pela interface preservou o registro
  `186d3676bf5b1aff166e965214bac1f0` com status cancelled.
- Chamadas reais do AgenteHX para pesquisa e ativação de pesquisa no Developer,
  usando somente a sessão comum e sem chave Windows, receberam HTTP 403.

57 testes Node aprovados: validação de URL/DNS, pinagem/proxy autenticado, teto de
tráfego, bloqueios de navegação, cancelamento, recuperação sem reler a rede,
concessões/limites/revogação, origem e proteção de credenciais, além da regressão
dos módulos anteriores. Dezesseis testes específicos passaram da cópia instalada.
Verificação Python aprovou ponte, triagem, labs, Bash, MCP stdio e conexão real do
OpenCode sem carregar modelo. Não houve varredura de rede nem teste intrusivo.

Backup 0.7 em `C:\LLM\Backups\hx2-v08-20261115-092729`, com hashes conferidos.
Painel instalado em 0.8; 73 arquivos e loop do kit sincronizados. Saúde ready,
recuperação de pesquisa sem pendências, log de erro vazio, modelo/reserva liberados.
Modelos, tuning, configurações globais e projetos anteriores preservados; sem push.

Limites: leitura de texto em páginas sem dependência de JavaScript; sem login,
formulários ou interação geral. Não é VM para amostras. O Bash do agente conserva
suas permissões Linux anteriores, inclusive possível rede, fora desta concessão.
Terminal com escopo, catálogo genérico MCP, coordenação imagem/voz, Security
profissional, VMs e qualificação completa continuam pendentes.

## Atualização de 15/11/2026: reserva dos atalhos e ponte Windows 0.7

Atalhos de texto e do agente agora adquirem a mesma reserva verificável do painel.
Uma segunda sessão é recusada antes da inferência, sem encerrar processos alheios.
Argumentos dos modelos, tuning, pausa do pregão e padrões anteriores permanecem
preservados. A janela legada do agente mantém a reserva mesmo enquanto pausada;
imagem/voz e programas externos ainda exigem coordenação manual.

A nova tela Ferramentas Windows permite exportar os quatro documentos fixos do
projeto para uma pasta nova, abrir essa pasta no Explorer e abrir o plano no
Bloco de Notas. Não aceita shell, caminhos arbitrários, programas ou URLs externos.
Cada ação exige aprovação específica e registra resultado em JSONL. Exportações
anteriores e documentos originais do WSL não são sobrescritos.

O atalho ABRIR-CONTROLES-WINDOWS.bat lê uma chave privada do perfil Windows,
protegida por ACL, e habilita os controles naquela aba. A chave não aparece na API
de sessão comum e não é entregue ao OpenCode. Sua preparação ocorre após ocupar
a porta, para uma segunda inicialização recusada não invalidar a instância ativa.
Permissões herdadas de C:\LLM impediram proteger uma chave ali sem elevação;
a implementação usa LocalAppData e não solicita administrador nem altera o ACL
dos modelos. Falha de preparação deixa o controle Windows desabilitado.

Validação:

- 47 testes Node aprovados; oito testes específicos também passaram a partir
  da cópia instalada. Cobrem disputa painel/atalho nos dois sentidos, encerramento
  e recuperação de queda, ACL e rotação da chave, bloqueio sem chave, origem,
  tamanho de pedidos, travessia/links, exportação incompleta e destinos externos.
- Verificação Python/WSL e sintaxe do executor Bash aprovadas; scripts Windows
  conferidos no PowerShell 5.1. Simulação do lançador do agente preserva os argumentos.
- Exportação real de `hx-smoke-20261115-a94271`, ID
  `c0a8ef37a3397bfeea559fba1b45e68e`: quatro documentos, hashes conferidos no disco.
  Explorer listou documentos/metadados e o Bloco de Notas abriu o plano concluído.
  Abertura explícita usa WindowStyle Normal mesmo com o servidor em segundo plano.
- A ferramenta de automação leu o conteúdo das janelas, mas não conseguiu ativá-las
  para cliques/foco neste ambiente. Não se declara automação geral do desktop validada.
  Somente as janelas do teste foram fechadas; exportação e evidências preservadas.
- Uma chamada real do AgenteHX com sessão comum, sem chave Windows, recebeu HTTP 403.
  O perfil Windows permanece fora do disco montado nessa distro.

Instalação da Área de Trabalho em 0.7. Backup anterior e scripts originais em
`C:\LLM\Backups\hx2-v07-20261115-061155`, com manifesto SHA256.
Os 60 arquivos do painel e três scripts nativos conferem por hash com o código
validado. API de saúde retorna 0.7.0, log de erro vazio e nenhuma inferência/reserva
permanece ativa após a validação.
Modelos, tuned, projetos existentes e isolamento WSL preservados. Sem instalação
de dependências, downloads de pesos, exclusões ou push.

Pendentes: fila automática de desenvolvimento, coordenação imagem/voz, navegação
isolada com Playwright, ferramentas MCP concedidas por projeto, terminal com
escopo, Security profissional, VMs e qualificação completa. A fase 5 tem uma ponte
inicial funcional; não está concluída.

## Atualização de 15/11/2026: Developer, Security e Professor 0.6

Esta seção é o estado atual; as seções seguintes preservam o histórico de cada
entrega. O painel agora cria projetos sem sobrescrever pastas, consulta tarefas,
documentos e logs e executa uma rodada local do OpenCode no AgenteHX, com aprovação
por projeto, tempo limitado, reserva de GPU, cancelamento e commits/checkpoints
do loop existente. Os scripts e os projetos anteriores foram preservados.

Security ganhou triagem AST de Python com seis regras, escopo explícito, limites,
hashes e relatório HTML. São indícios heurísticos, sem execução de código,
varredura de rede, confirmação de vulnerabilidade ou correlação CVE.
Professor ganhou quatro aulas com exercícios/progresso e duas simulações em
memória (SQL e integridade). Não executa malware nem provisiona VMs.

Validação real em projetos demonstrativos próprios:

- `hx-smoke-20261115-a94271`: Qwen3-Coder, 16.384 tokens de contexto, implementou
  soma e testes em aproximadamente 88 s; uma tarefa concluída, quatro testes pytest
  aprovados em verificação independente e commits/relatório locais.
- `hx-cancel-20261115-1ddc8a`: rodada interrompida durante execução, processo Linux
  parado e modelo/reserva liberados. Nova rodada retomou a tarefa pendente e
  concluiu em aproximadamente 98 s; quatro testes pytest aprovados independentemente.
- Triagem do projeto de soma: dois arquivos, 747 bytes, zero achados/arquivos
  ignorados/erros de sintaxe. Esse resultado não é uma prova de segurança.
- Laboratório SQL pela interface: entrada legítima retorna uma linha nos dois
  caminhos; entrada de injeção retorna duas no inseguro e zero no parametrizado.
  Nenhum exercício foi respondido em nome do usuário.

39 testes Node aprovados, incluindo cancelamento antes do registro WSL, controles
de origem/sessão, falha do modelo, escopo, HTML escapado e preservação de progresso
danificado. Verificação Python no WSL aprovou criação sem sobrescrita, rejeição de
travessia/links/FIFO, locks, seis regras, omissão de segredo, limites, dois labs e
sintaxe Bash do loop. Interface Developer/Professor conferida no navegador.

Instalação da Área de Trabalho atualizada para 0.6, com 51 arquivos do painel
conferidos por SHA256. Backup anterior `painel-v04.zip` em
`C:\LLM\Backups\hx2-baseline-20261114` (SHA256
`2dd7b2701615349b19f4cf7fb1405f075f87f9305e8adffa57f589604c3df44c`).
Loop anterior também preservado antes da cópia aditiva para o kit Windows.
O painel responde na porta 8077 a partir da instalação, relatório HTML retornou
HTTP 200, logs de erro estão vazios e a reserva/modelo ficaram liberados.
O teste Python também passou executado da cópia instalada.
Security e laboratório SQL conferidos nessa instalação pelo navegador.

Limites: agentes compartilham as permissões do mesmo usuário Linux, sem sandbox
por projeto; mantenha apenas código confiável e sem credenciais nesse usuário.
Lançadores legados ainda podem competir pela GPU. A ponte Windows/navegador,
adaptadores MCP, pentest profissional, VMs, histórico PostgreSQL e testes extensos
de qualificação continuam pendentes. Nenhuma exclusão de modelo, alteração de
tuned, reinstalação ou publicação/push foi realizada.

## Atualização de 15/11/2026: histórico e recuperação 0.4

O painel reabre conversas concluídas e parciais. Checkpoints de texto são salvos
aproximadamente a cada 500 ms; a recuperação preserva o registro anterior antes de
marcar uma execução interrompida. O último pedido volta ao campo de entrada e só
é repetido quando Enviar é acionado. Respostas parciais têm indicação explícita.

Reservas registram identidade de criação do controlador e servidor, com alterações
serializadas por mutex Windows. Somente um servidor com executável, criação e
relação pai/filho comprovados pode ser encerrado na recuperação. Identidade ambígua
ou reserva antiga exige revisão. O coletor encerra quando seu controlador termina.
O guia de recuperação descreve a janela de registro e os limites remanescentes.

28 testes automatizados passaram. Um teste real encerrou apenas seu controlador
sintético e verificou descarga do modelo, reserva liberada, histórico interrupted,
44 caracteres parciais preservados e backup; repetição após ajustar o ciclo de vida
do coletor também passou. A interface reabriu o checkpoint e a conversa concluída
HX_CHAT_OK. Nenhum modelo ou tuned foi excluído/alterado, nem houve reinstalação
ou push. HX Developer e demais módulos continuam pendentes.

## Atualização: chat local 0.3

Chat no painel com escolha do modelo, resposta progressiva, fila limitada,
cancelamento por botão/desconexão, validação do contexto pelo llama.cpp e histórico
local por pedido. Não executa ferramentas. Aplicadas verificação de origem e nonce
para POST, limites de entrada e saída, exibição de texto sem HTML e redirecionamentos
HTTP proibidos no acesso à inferência.

23 testes automatizados passaram. Smoke real via serviço devolveu `HX_LOCAL_OK`;
teste pela interface no navegador devolveu `HX_CHAT_OK`. O modelo foi descarregado
ao fim. Cancelamento de uma conversa real via HTTP também foi exercitado: a conexão
foi interrompida durante a execução, e o servidor próprio e a trava foram liberados.
Pausa do pregão e reserva de RAM permanecem ativas. O modelo padrão original
continua preservado. O guia do chat detalha histórico e limitações de recuperação.
HX Developer, ponte Windows, Security, Cyberlab, retomada após queda e histórico
reaberto na interface continuam pendentes.

## Atualização: observabilidade e avaliação 0.2

Os oito modelos completaram a suíte local de 48 casos na execução
`2026-11-15T02-36-52-184Z`. Resultados e limitações em
[HX2-AVALIACOES.md](HX2-AVALIACOES.md). O painel ganhou comparação de acertos,
decodificação e máximos amostrados de RAM/VRAM; histórico compartilhado em C:\LLM.
Adicionados controlador de sessão, cancelamento, reserva de memória, pausa do
pregão, trava entre avaliações e persistência de eventos/resultados. Foram aprovados
18 testes automatizados; painel conferido no navegador e cancelamento real exercitado.
O supervisor de produção com fila, chat e recuperação após queda continua pendente.
Nenhum modelo, tuned ou lançador de produção foi alterado.

Data local: 14/11/2026, America/Sao_Paulo. Base Git: cb60d69.
Branch de trabalho: modernization/hx2-foundation. Sem push.

## Concluído

- Clone separado do kit em produção, comparação SHA256 dos arquivos versionados.
- Backup do kit Windows, tuned, .wslconfig, bundle Git e projetos/kit WSL.
- Diagnóstico existente do AgenteHX executado: nenhuma falha.
- Inventário dos oito modelos (120,99 GiB lógicos contando projetores).
- Diagnóstico e plano de modernização registrados.
- README corrigido: repositório público, não privado.
- Novos padrões de exclusão Git para dados, dependências, backups e .env.
- Painel dark/verde com dados reais, arquivos locais e nenhum pacote npm adicional.
- Servidor somente em loopback, GET, Host/Origin conferidos, CSP e lista explícita
  de arquivos estáticos; sem shell ou comandos de escrita expostos.
- Seis testes Node aprovados: inventário, tuning inválido, zero real vs ausente,
  recuperação de falha, cache e concorrência, métodos/origens/paths e erros HTTP.
- Coleta real executada em Windows PowerShell 5.1: CPU/RAM/GPU/VRAM e WSL
  responderam; oito modelos encontrados, sem avisos.
- Interface conferida no navegador com dados carregados. Captura visual mostra
  cards de recursos e catálogo; teste visual em viewport móvel ainda pendente.
- Serviço de painel iniciado para acesso em http://127.0.0.1:8077.
- Cópia independente do painel em `Área de Trabalho\LLM_HX\0 - Painel (diagnostico)`;
  `ABRIR-PAINEL.bat` inicia o servidor em uma janela que pode ser fechada com Ctrl+C.
- Sintaxe dos scripts Bash do kit WSL validada com bash -n.
- Tag local `hx2-baseline-20261114` preserva a referência original cb60d69.

## Benchmark novo: Gemma

Medição curta em CUDA, llama-bench b12210, commit b65bf6921.
Modelo local: gemma-4-12b-heretic-IQ4_XS.gguf; oito threads;
128 tokens de prompt, 32 de geração, duas repetições; cache f16 e fit-target 768 MiB.

| Teste | Média | Desvio padrão |
|---|---|---|
| Leitura (pp128) | 788,75 tokens/s | 100,04 tokens/s |
| Geração (tg32) | 24,88 tokens/s | 0,13 tokens/s |

Resultados brutos em `hx-platform/data/gemma-bench.json`, fora do Git.
Comando repetível (executar na pasta hx-platform, com GPU livre):

```powershell
& C:\LLM\llama.cpp\llama-bench.exe -m C:\LLM\models\gemma4-12b-heretic\gemma-4-12b-heretic-IQ4_XS.gguf -p 128 -n 32 -r 2 -t 8 -fitt 768 -fitc 1024 -o json
```

O benchmark terminou e liberou a GPU. Não modifica tuned nem defaults.
Parâmetros diferentes dos ajustes históricos: não usar os números para declarar
regressão ou escolher o melhor modelo. Não mediu pico RAM/VRAM nem qualidade.

## Estado de implementação

Fase 0 concluída como diagnóstico inicial, com limitações descritas; Fase 1
entregue como painel de observabilidade. A auditoria integral de comportamento,
benchmarks comparativos, supervisor, chat, ponte Windows, histórico, Security e
Cyberlab seguem pendentes. Nenhum botão simula funcionalidades ainda inexistentes.
Nenhum modelo, configuração de produção ou ferramenta existente foi removido.
