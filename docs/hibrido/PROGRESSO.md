# Registro de progresso — plataforma híbrida LLM-HX

Desenvolvida na branch `hibrido-orquestracao` e juntada na `main` em 06/12/2026, depois da validação no Predator. Última atualização: 30/12/2026 (Orca como central de agentes, `07-orca.md`).

## Fases

| Fase | Situação | Observação |
|---|---|---|
| 1. Diagnóstico | ✅ concluída | `01-diagnostico.md` |
| 2. Prova de conceito e matriz comparativa | ✅ concluída | Delegação real nuvem→local validada via MCP com modelo real; matriz em `02-pesquisa-e-matriz.md` |
| 3. Arquitetura e decisões | ✅ concluída | `03-arquitetura.md`, `adr/` |
| 4. Núcleo (orquestradores, agentes, memória, roteamento, MCP) | ✅ concluída | `wsl/hx/hx/` |
| 5. Interface web | ✅ concluída | Todas as abas ligadas à API real; conferida no navegador (Playwright) sem erros no console |
| 6. Segurança | ✅ concluída | Separação de usuários, ataque simulado, emergência; `04-seguranca.md` |
| 7. Benchmarks | ✅ concluída | Medidos no Predator em 06/12/2026 (`05-modelos-e-benchmarks.md`): A, B, C, D com o Claude e D com o Codex, 15/15 nos testes ocultos |
| 8. Entrega e verificação | 🟡 em uso | Primeira execução real no Predator em 06/12/2026 (ver abaixo); benchmark já feito (fase 7). Falta testar, com as mudanças da autonomia confiável, o Qwen4 em tarefas reais, o Claude e o Codex reais e a corrida longa |

## Autonomia confiável (26 a 29/12/2026, na `main`)

Juntada na `main` em 29/12/2026 pelo PR nº 15 (commit `41beaf1`); a branch `autonomia-confiavel` foi apagada.

Ponto de restauração: branch `aprimoramentos-opencode-rota-local` (commit `b2e9457`). A instalação em uso
foi atualizada em 26/12/2026, às 16h44, pelo `ATUALIZAR-INSTALACAO.ps1` da pasta de relatórios (com cópia de segurança). Relatórios da auditoria e provas: `%LOCALAPPDATA%\LLM-HX\Revisoes\2026-12-26_1154`.

| Etapa | Situação |
|---|---|
| Proteção do trabalho do usuário e retomada (patches 01, 02, 03, 04, 06) | ✅ `9569cd0` |
| Trava da placa, modelo pela RAM, limpeza da rodada, Serena com Python | ✅ `4a0b824`, `ba7d56d`; pausa, retomada, recusa, queda e sobra testadas com o servidor real |
| Conclusão com evidência (ADR-009) | ✅ testada com o modelo real |
| Política de nuvem e resgate de tarefa parada (ADR-008) | ✅ testada com CLIs falsas; falta com a nuvem real |
| Revisão independente (duas), testes com o modelo real, medidas antes/depois | ✅ 7 + 5 defeitos achados e corrigidos; suíte com 200 passando |
| Documentação de uso | ✅ |
| Atualização da instalação em uso | ✅ Windows e distro; tarefa real concluída com prova no modo com usuários separados |
| Aba Manutenção (relatório do HX System Manager) | ✅ `ce32612`; ler, gerar e aviso com a ponte desligada conferidos no Chrome |
| Atalhos `1-ABRIR-LLM-HX.bat` e `7-MANUTENCAO-DO-PC.bat` | ✅ testados no Windows em 29/12/2026 |
| Limite de RAM do Qwen4 variável, de 8 a 14 GB | ✅ PR nº 20, 29/12/2026; medidas em `05-modelos-e-benchmarks.md` |
| Orca como central de agentes (ADR-010) | ✅ PR nº 21, 30/12/2026; trava das automações sem teste em pregão real |
| Qwen4 em tarefas reais, Claude e Codex reais, corrida longa | ⬜ não testados com estas mudanças |

## Critérios de aceitação

| # | Critério | Situação |
|---|---|---|
| 1 | Abrir o LLM-HX | ✅ aberto no Predator (06/12/2026): instalação na distro, painel e ponte do Windows funcionando |
| 2 | Escolher Codex ou Claude Code como orquestrador | ✅ os dois orquestraram de verdade no Predator (benchmark D: 3/3 cada); o Codex gasta bem mais tokens e tempo |
| 3 | Escolher o modelo local executor | ✅ aba Modelos/Agentes; testado com Qwen3.5-2B |
| 4 | Solicitar um projeto | ✅ chat, API e MCP |
| 5 | Observar a delegação real para agentes locais | ✅ teste ao vivo via MCP (cria → espera → resultado → aprova) e orquestrador local |
| 6 | Acompanhar os agentes pela interface | ✅ Kanban, agentes, mapa, logs ao vivo |
| 7 | Ver alterações em arquivos e código | ✅ diff por tarefa, commit por tarefa |
| 8 | Executar testes automatizados | ✅ verificação automática + `hx_run_tests` |
| 9 | Revisão e correções do orquestrador | ✅ com a nuvem real: o Claude devolveu a 1ª entrega com correção, o agente local refez e o Claude aprovou |
| 10 | Interromper e retomar | ✅ pausar/retomar, cancelamento, parada de emergência, retomada após reinício (testados, inclusive no modo isolado) |
| 11 | Comparar tokens com o uso só da nuvem | ✅ medido no Predator: o D gastou 21% menos entrada da nuvem e 44% menos custo que o Claude sozinho, em 2,4× o tempo |
| 12 | Receber um projeto validado | ✅ com a nuvem real no Predator (script + 7 testes passando); também no contêiner com o orquestrador local |

## Verificações automáticas (última rodada)

- 30/12/2026, na branch `orca-ajustes`: `pytest` com 200 passando e 2 pulados, `agente-rota` 21/21, `falas` 8/8 e os demais testes de
  `agente/testes` sem falhas. Rodar o `pytest` com um `HOME` vazio e sem `~/.opencode/bin`: num shell sem login, dois testes acham o
  OpenCode instalado e falham por não encontrá-lo no `PATH`.
- Antes do PR nº 15: `pytest` com 200 passando e 2 pulados (com um substituto temporário do `pytest-asyncio`) e
  `testes/hx-manutencao.ps1` sem falhas. Os demais testes de `agente/testes` passaram em 29/12/2026, já com a `main` atualizada. Os itens
  abaixo são de rodadas anteriores (a do `pytest`, de 16/12/2026).
- `pytest`: 123 testes; 121 passando e os 2 ao vivo pulados no contêiner sem llama-server (segurança, fsops,
  roteador, motor com modelo roteirizado, MCP/API, ponte do Windows e leitura das CLIs orquestradoras,
  benchmark, anexos e Qwen4).
- `pyflakes` limpo; `bandit` sem achados médios/altos; `pip-audit` sem vulnerabilidades conhecidas;
  `node --check` no painel; PowerShell analisado (parser 7.6 + PSScriptAnalyzer, alvo 5.1).
- Simulação do instalador e do modo isolado no contêiner (usuários `hx`/`agente`, sudo real).
- Clone limpo da branch, dependências instaladas com `--require-hashes` em Python 3.12.3 (o do Ubuntu
  24.04 da distro) e 3.13: testes passando nos dois.

## Primeira execução real no Windows (06/12/2026)

- Pré-requisitos conferidos no Predator: `claude -p` respondeu pela assinatura (sem `ANTHROPIC_API_KEY`), Git
  2.53, Python 3.13 da Microsoft Store (faltava o pytest, instalado) e Codex CLI 0.174.0 instalado pelo
  instalador oficial e logado com a conta do ChatGPT.
- Pedido de teste pelo painel, com o Claude Code orquestrando: ele planejou 1 tarefa, o agente local
  executou, o Claude devolveu a entrega (os testes de linha de comando passavam sem testar nada de verdade),
  o agente corrigiu, o Claude aprovou e rodou os testes do projeto: 7 testes passando.
- Defeito encontrado no fim: o Windows PowerShell 5.1 perdeu o código de saída do `claude.exe` (o
  `Start-Process -PassThru` não guarda o handle do processo), a ponte mandou `exit_code = null` e a
  plataforma quebrou ao convertê-lo (`int() argument must be ... not 'NoneType'`). O trabalho ficou pronto,
  mas a execução apareceu como “falhou” e com 0 token. Corrigido: a ponte guarda o handle e manda `-1`
  se ainda assim não souber o código; a plataforma trata o código desconhecido pelo que a própria CLI
  escreveu (evento `result` do Claude, `turn.completed` do Codex). Testes de regressão em
  `tests/test_orquestradores_cli.py` (reproduzem o erro exato sem a correção).
- Melhorias na mesma rodada: o `1-ABRIR-LLM-HX` reinicia a plataforma quando o kit foi atualizado (antes
  ela continuava com o código antigo) e mantém uma ponte só (uma janela antiga é fechada se o kit mudou;
  sem mudança, a nova janela só abre o painel). A parada de emergência, no caminho de reserva, deixou de
  passar aspas dentro de um argumento (o PowerShell 5.1 não as escapa).
- Painel: escolher “— novo projeto —” no topo não funcionava, porque a atualização automática (a cada 6 s)
  voltava para o projeto mais recente → isso agora só acontece na primeira visita. Os arquivos do painel
  vão com `Cache-Control: no-cache`, para o navegador pegar a versão nova depois de uma atualização.
  Conferido num navegador de verdade (Chrome sem janela): escolha mantida após a atualização e o F5.
- Segundo pedido real (calculadora de IMC em HTML) travou em dois pontos: o `verificar.sh` era negado ao
  agente até para ser criado (e o Claude pediu justamente “criar index.html + verificar.sh”), e a política
  confundiu o `>` de `</script>` dentro das aspas de um `sed` com gravação fora do projeto (3 negações).
  Corrigido: o agente cria o `verificar.sh` que falta, mas não troca o existente nem pelo terminal (a
  plataforma desfaz e audita — antes isso passava); as gravações são lidas como o bash lê (aspas, heredoc,
  comentários), com a busca bruta mantida onde um texto pode virar comando. Testes novos cobrem os dois
  lados (o falso positivo do `sed` e 18 tentativas de gravação de verdade, inclusive heredoc e `$'…'`).

- Primeira rodada do benchmark no Predator: 12/12 nos testes ocultos. Ajustes depois dela: o Codex roda
  sem pedir aprovação humana no benchmark e como orquestrador (`-c approval_policy=never`; antes recusava
  todos os comandos no modo automático), o custo informado pelo Claude no D deixou de ser rotulado como
  estimado, e o relatório usa a rodada mais recente de cada tarefa, separa o D por orquestrador e mostra a
  entrada lida do cache.

- Segunda rodada (A refeito e D com o Codex): o A passou a rodar os comandos (3/3, 107 s). O D com o Codex deu
  0/3: o Codex recusou as chamadas às ferramentas do LLM-HX por exigirem aprovação, e a execução ainda saiu
  como “concluída”. Corrigido: as ferramentas do servidor `hx` vêm pré-aprovadas só para o orquestrador
  (`-c mcp_servers.hx.default_tools_approval_mode=approve`, chave documentada do Codex), as ferramentas
  anunciam se leem, escrevem ou podem apagar (anotações MCP), e um Codex que não consegue usar nenhuma
  ferramenta agora termina com erro visível.

- Menos idas e voltas do orquestrador (depois do benchmark): cada chamada de ferramenta relê todo o
  contexto, então o fluxo ficou mais curto. O estado do projeto vai junto do pedido (sem
  `hx_resume_project`); `hx_create_tasks` aceita `wait_s` e já espera; `hx_wait` devolve o resultado das
  tarefas que terminaram (sem `hx_task_result`); aprovar a última tarefa aberta já roda os testes do
  projeto (sem `hx_run_tests`); no Claude, as ferramentas `hx_*` carregam no início (`alwaysLoad`, sem a
  chamada do ToolSearch). A ideia de pausar a sessão do orquestrador enquanto os agentes trabalham ficou de
  fora: com o contexto em cache, cada espera já sai barata, e uma pausa de vários minutos arriscaria perder
  esse cache e pagar a releitura cheia. Medido no Predator: entrada da nuvem −41% com o Claude e −62% com o
  Codex (tempo −15% e −57%), sempre 3/3 nos testes ocultos.

- Benchmark com tarefas grandes (07/12/2026): as 3 tarefas pequenas são curtas demais para o trabalho
  local compensar o custo fixo de orquestrar. Entraram 3 grandes (`g1-estoque`, `g2-calculadora`,
  `g3-biblioteca`: vários arquivos, mais lógica, código com bugs para achar), num grupo próprio que o
  relatório e o painel mostram separado; o padrão continua sendo as pequenas. Rodar com
  `5-BENCHMARK-A-B-C-D.bat -Tarefas grandes -TimeoutMin 60`. Os ocultos de cada tarefa foram conferidos
  contra uma solução de referência e contra 16 erros plausíveis (todos reprovam). De quebra, o roteador
  passou a reconhecer "corrija os erros no pacote X" e "acrescente" como pedido de código (antes mandava o
  `g3` para o agente de testes).

- Rodada das tarefas grandes (madrugada de 07/12/2026): A 3/3, B 3/3, D com o Claude 3/3 e C 0/3. D contra B:
  −33% de entrada da nuvem e −32% de custo, em 7,9× o tempo (nas pequenas tinha sido −54% e −49%). Números e
  leitura em [05-modelos-e-benchmarks.md](05-modelos-e-benchmarks.md#tarefas-grandes-no-predator-07122026-madrugada).
  O C/g3 terminou em 16 s sem nenhum agente executar; isso levou a três correções: (1) tarefas do orquestrador
  local não são mais escaladas para a nuvem (com o Claude conectado, o motor achava que havia nuvem para
  receber); (2) o orquestrador local não aprova tarefa que nenhum agente executou (devolve aos agentes; se
  insistir, a revisão bloqueia); (3) o benchmark marca "sem execução" e guarda o resumo de cada tarefa. O
  script do Windows também ficou mais robusto: salva o relatório mesmo se perder o acompanhamento de C/D,
  impede o PC de suspender durante a rodada, não deixa um clique na janela pausar o script e avisa sobre a
  pausa do pregão (pula C/D se ela já estiver valendo).

## Pausa do pregão e chamadas cortadas (16/12/2026, à tarde)

Primeiro uso real com o Qwen4 Heretic no Predator: a tarefa do projeto rodou (32 tokens/s, leitor de imagens
carregado), mas o log mostrou duas falhas, agora corrigidas.
- **Pausa do pregão:** às 9h o servidor do modelo desliga (`pausaPregao`). Os orquestradores locais caíam
  como “indisponível” e o pedido passava pela cadeia até falhar. Agora o pedido a um orquestrador local
  **espera o servidor voltar** (estado `aguardando_modelo`, com o motivo que a ponte manda — “pausa do pregao
  (volta as 13:30)”, “pausado por voce”) e começa sozinho; se o servidor cai no meio, o orquestrador espera
  e repete o passo, e o tempo parado não conta no limite. O “Modelo local” não confunde mais servidor
  desligado com “sem saída estruturada”.
- **Chamada cortada envenenando a conversa:** o modelo entrou num laço de repetição dentro de um argumento
  até o limite de 16 384 tokens (8 minutos). A chamada cortada ia para o histórico com JSON quebrado e o
  llama-server recusava todos os pedidos seguintes da conversa (erro 500). Agora chamada cortada não roda (o
  modelo é avisado para mandar de novo, mais curta), o histórico só leva JSON válido e erro 500 que se repete
  igual não é tentado de novo.
- O modelo de mentira dos testes passou a recusar JSON quebrado no histórico, como o llama-server. Suíte: 124
  passando, 2 ao vivo pulados.

## Qwen4 e anexos (16/12/2026)

- **Correção:** com o Qwen4, toda tarefa do executor nativo quebrava. O molde do Qwen4 valida as variáveis de
  raciocínio (`reasoning_effort` só `xhigh|high|low|off`, coerente com `enable_thinking`), e a plataforma
  mandava `reasoning_effort=medium` (com raciocínio) ou `enable_thinking=false` com `low` (sem): erro 500 nos
  dois casos. Agora cada família tem um perfil (`llm/profiles.py`).
- **Otimização para o Qwen4 (oficial e Heretic):** esforço `low`/`high`/`off` por tarefa, amostragem da Qwen
  (e a do autor no Heretic), `reasoning_content` devolvido ao modelo, até 16 384 tokens de resposta, aviso
  quando a resposta é cortada, compactação que resume raciocínio antigo e conta imagem como imagem.
  OpenCode/Claude Code locais com raciocínio intercalado. Plano do orquestrador local com 4 096 tokens.
- **Orquestrador local com ferramentas (Qwen4):** o próprio Qwen4 orquestra com as ferramentas `hx_*`.
- **Visão:** o servidor do agente sobe com o `mmproj` na CPU e `--image-max-tokens`; o registro detecta a
  visão; a ponte informa quais modelos têm o leitor.
- **Anexos do usuário:** upload no chat (botão, arrastar, colar print), cópia só leitura em `anexos/`,
  restaurada antes de cada tarefa, imagens para o modelo com visão, `view_image`, ficha de binário (ELF/PE/
  Mach-O/.NET/APK) e `hx_list_attachments`/`hx_read_attachment` (imagem como imagem para o Claude/Codex).
- O registro de modelos relê a lista quando o servidor volta e a cada minuto: trocar de modelo pelo
  `1-LIGAR-SERVIDOR` não deixa mais o motor com o nome (e o perfil) do modelo anterior.
- Testes: 11 novos (perfis, compactação, troca de modelo, fsops dos anexos com links plantados, inspeção de
  binários, imagem com e sem Pillow, motor com um Qwen4 de mentira com visão e raciocínio, orquestrador local
  com ferramentas, API de upload/chat e MCP). Suíte: 121 passando, 2 ao vivo pulados. Painel conferido no
  navegador (anexar, enviar com o pedido, lista de anexos, coluna visão). Os `.ps1` alterados
  (`agente-servidor`, `agente-comum`, `hx-host`) foram conferidos por script (chaves, aspas, só ASCII, CRLF);
  o parser do PowerShell não rodou nesta rodada — o `1-LIGAR-SERVIDOR` com `-Simular` mostra a linha final.

## Correções feitas durante a validação

- A plataforma deixou de abrir arquivos e rodar git na pasta do projeto (escalada por hooks/fsmonitor e
  leitura de segredos por link simbólico) → tudo via `hx-run` como o agente.
- Parada de emergência e cancelamento no modo isolado não alcançavam os filhos do sudo nem processos em
  segundo plano → marca por execução e `hx-run --kill-tag/--kill-all`.
- Fila queimava tentativas com o modelo desligado (pausa do pregão) → espera o servidor.
- Planejador local com modelo pequeno gerava JSON inválido (≈12 min perdidos) → saída presa a esquema
  (plano válido em ≈29 s no mesmo contêiner).
- Cancelamento esperava a resposta do modelo e não sobrevivia a um reinício → chamada interrompível e
  pedido gravado no banco.
- Roteador mandava pedidos de código para o “testador” → regra de intenção de código.
- Modelo pequeno “pensando” 4 096 tokens por passo → raciocínio adaptativo (`auto`/`sempre`/`nunca`).
- Planejador local inflava o plano com tarefas não pedidas e tarefas que só rodam testes → prompt com o
  mínimo de tarefas e descarte automático das tarefas de “só testar”.

## Próximos passos (na sua máquina)

1. Repetir a comparação do Qwen4 oficial com o APEX no cenário C usando o limite de RAM variável: a de 29/12/2026 usou 8 GB
   fixos (`05-modelos-e-benchmarks.md`).
2. Testar o Qwen4 em tarefas reais, o Claude e o Codex reais e a corrida longa com a autonomia confiável.
3. Se algo falhar, o diagnóstico está em Configurações → Diagnóstico (`hx doctor`) e nos logs em
   `/var/lib/hx/logs`.
