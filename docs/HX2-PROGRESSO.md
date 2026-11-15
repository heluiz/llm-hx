# Progresso — primeiro incremento do LLM-HX 2.0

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
