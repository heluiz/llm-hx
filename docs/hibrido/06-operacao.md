# 6. Instalação, uso e solução de problemas

## 6.1 Atualizar o LLM_HX com a plataforma

1. Abra o PowerShell (não precisa ser como administrador), cole o bloco abaixo e aperte Enter. Ele baixa a
   `main` do GitHub, copia só a plataforma (pasta `5 - Plataforma Hibrida`, `wsl\hx`, os `hx-*.ps1`) e os dois
   arquivos compartilhados (`instalar.sh` e `LEIA-ME.txt`), guardando antes uma cópia desses dois em
   `%LOCALAPPDATA%\LLM-HX\backup-<data>`. O resto da pasta não muda. Rodar de novo atualiza.

   ```powershell
   & {
     $ErrorActionPreference = 'Stop'
     $ProgressPreference = 'SilentlyContinue'
     $dest = Join-Path ([Environment]::GetFolderPath('Desktop')) 'LLM_HX'
     if (-not (Test-Path -LiteralPath "$dest\9 - Sistema (nao mexer)")) { throw "Nao achei a pasta LLM_HX em $dest" }
     [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
     $tmp = Join-Path $env:TEMP ('llmhx-' + (Get-Date -Format 'yyyyMMddHHmmss'))
     New-Item -ItemType Directory -Path $tmp | Out-Null
     Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/heluiz/llm-hx/archive/refs/heads/main.zip' -OutFile "$tmp\main.zip"
     Expand-Archive -LiteralPath "$tmp\main.zip" -DestinationPath $tmp
     $src = "$tmp\llm-hx-main\LLM_HX"
     $ag = '9 - Sistema (nao mexer)\agente'
     $bak = Join-Path $env:LOCALAPPDATA ('LLM-HX\backup-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
     New-Item -ItemType Directory -Path $bak -Force | Out-Null
     Copy-Item -LiteralPath "$dest\LEIA-ME.txt", "$dest\$ag\wsl\instalar.sh" -Destination $bak
     $itens = '5 - Plataforma Hibrida', 'LEIA-ME.txt', "$ag\wsl\instalar.sh", "$ag\wsl\hx",
              "$ag\hx-abrir.ps1", "$ag\hx-bench.ps1", "$ag\hx-conectar.ps1", "$ag\hx-host.ps1", "$ag\hx-parar.ps1"
     foreach ($i in $itens) {
       Copy-Item -LiteralPath "$src\$i" -Destination (Split-Path -Path "$dest\$i" -Parent) -Recurse -Force
     }
     Remove-Item -LiteralPath $tmp -Recurse -Force
     Write-Host "Pronto: plataforma copiada para $dest" -ForegroundColor Green
     Write-Host "Copia dos 2 arquivos substituidos: $bak" -ForegroundColor Green
   }
   ```

2. Abra `5 - Plataforma Hibrida\1-ABRIR-LLM-HX`. Ele percebe a versão nova, atualiza a distro, reinicia a
   plataforma se ela estava no ar e fecha uma janela antiga da ponte. No painel, aperte Ctrl+F5 uma vez.

3. Pré-requisitos que você já tem: o agente instalado (`4 - Agente\0-INSTALAR-AGENTE`), o llama.cpp e um
   modelo (`1 - Texto\INSTALAR-ATUALIZAR`). Para orquestrar pela nuvem: Claude Code e/ou Codex instalados
   **no Windows** e logados uma vez (`claude` e depois `/login`; `codex login`).

## 6.2 Uso do dia a dia

| O que fazer | Como |
|---|---|
| Abrir a plataforma | `5 - Plataforma Hibrida\1-ABRIR-LLM-HX.bat` — na primeira vez instala a plataforma dentro da distro (alguns minutos), liga o servidor, abre o painel no navegador e deixa a **ponte** rodando nessa janela |
| Ligar o modelo local | `4 - Agente\1-LIGAR-SERVIDOR` ou aba **Modelos** → *carregar* |
| Pedir um projeto | Aba **Chat**: escolha o orquestrador (Claude Code, Codex ou local), escreva o pedido |
| Mandar foto, print ou arquivo de referência | Chat → **📎 Anexar arquivos**, arrastar para o chat ou colar um print (Ctrl+V). Vão junto da mensagem (sem mensagem, só entram no projeto). Detalhes em [6.5](#65-anexos-do-usuário) |
| Usar o Qwen4 (oficial ou Heretic) | Ligue `qwen4-35b-a3b` ou `qwen4-35b-a3b-heretic` (aba **Modelos** → *usar este*). Orquestrado pelo Claude/Codex, ou sozinho com **Modelo local com ferramentas (Qwen4)**. Ver [6.6](#66-qwen4) |
| Acompanhar | **Kanban** (tarefas), **Agentes** (quem está fazendo o quê), **Mapa**, **Logs**, **Recursos** (CPU/GPU/RAM/VRAM), **Uso** (tokens e custos) |
| Revisar | O orquestrador revisa sozinho; você pode aprovar/devolver no cartão da tarefa (com o diff) |
| Escolher o que pode ir para a nuvem | Configurações → **Uso da nuvem** (o geral) ou aba **Projetos**, coluna *uso da nuvem* (um só). Ver [6.7](#67-uso-da-nuvem-e-prova-de-conclusão) |
| Trocar de orquestrador | Configurações → papéis (primário, secundário, contingência, revisor). O projeto continua de onde parou |
| Pausar / retomar | Botões no topo do painel (ou `hx parar` / `hx retomar` dentro da distro) |
| **Parar tudo agora** | Botão vermelho, ou `3-PARADA-DE-EMERGENCIA.bat`. O trabalho em andamento vira patch e cada projeto volta ao último ponto seguro |
| Usar as ferramentas do LLM-HX numa sessão sua do Claude Code / Codex | `2-CONECTAR-CLAUDE-CODE-E-CODEX.bat` (uma vez). Depois, no Claude Code, peça por exemplo: “use o hx para criar um projeto e delegar aos agentes locais” |
| Medir (benchmarks) | `5-BENCHMARK-A-B-C-D.bat` |
| Desligar tudo | `4-PARAR-TUDO-E-DESLIGAR-MODELO.bat` |

**Autonomia** (Configurações): `supervisionado` (padrão) pede sua aprovação só para rede e instalação;
`manual` pede para tudo que é arriscado; `autonomo` aprova o risco médio sozinho. O crítico é sempre
bloqueado. Os pedidos aparecem no topo do painel.

**Pausa do pregão:** o supervisor do modelo desliga o llama-server no horário do `config.json`
(seg–sex, 09:00–13:30). A plataforma percebe, **segura as tarefas na fila sem gastar tentativas** e
continua sozinha quando o modelo volta. Os orquestradores da nuvem continuam podendo planejar e revisar.

## 6.3 Onde ficam as coisas

| O quê | Onde |
|---|---|
| Código da plataforma (no Windows) | `LLM_HX\9 - Sistema (nao mexer)\agente\wsl\hx` |
| Código instalado (na distro) | `/opt/agente-hx/hx` (root) e `/opt/agente-hx-venv` |
| Dados da plataforma | `/var/lib/hx` (usuário `hx`): `hx.db`, `config.toml`, `api-token`, `bridge-token`, `tentativas/` (patches), `logs/` (inclui `auditoria.jsonl`) |
| Projetos | `\\wsl.localhost\AgenteHX\home\agente\projetos\<projeto>` (cada um com git próprio) |
| Configuração | `/var/lib/hx/config.toml` (porta, servidores de modelo, limites, papéis, autonomia, preços) |
| Linha de comando | dentro da distro: `wsl -d AgenteHX -u hx -- hx status` · `hx doctor` · `hx token` · `hx mcp-config` · `hx bench` |
| Anexos | cópia mestra em `/var/lib/hx/anexos/<projeto>/` (só a plataforma); cópia de trabalho em `<projeto>/anexos/` (só leitura para os agentes, fora do git) |

## 6.4 Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| “A plataforma não respondeu na porta 8077” | Erro ao iniciar dentro da distro | Abra a janela minimizada “LLM-HX - plataforma” para ver a mensagem; rode `wsl -d AgenteHX -u hx -- hx doctor` |
| Tarefas paradas em “pronta” e aviso “servidor do modelo fora do ar” | Modelo desligado, PAUSADO ou pausa do pregão | Ligue o modelo (ou espere o fim da pausa); nada é perdido |
| Orquestrador “indisponível” | CLI não instalado/logado no Windows ou a ponte fechada | Deixe a janela do `1-ABRIR-LLM-HX` aberta; rode `claude` / `codex login` uma vez |
| Orquestrador parou com “limite” | Limite da assinatura | A cadeia passa para o próximo (secundário → local) com o estado do projeto |
| Cartão “precisa de você” | A plataforma já tentou de novo sozinha e não conseguiu provar que ficou pronto | Leia o motivo no cartão; *repetir* com uma orientação ou aprovar, se você conferiu |
| Cartão “sem prova ainda” | Nenhum teste nem critério comprovou a entrega | Espere: ela ganha outra chance sozinha. As tarefas que não dependem dela continuam |
| Tarefa “bloqueada” | 3 tentativas falharam, revisão rejeitada 3 vezes ou alteração destrutiva | Se foi por tentativas, ela ganha outra chance sozinha. Veja o erro no cartão; *repetir* com uma orientação, ou peça ao orquestrador para replanejar |
| Pedido de aprovação esperando | Autonomia `supervisionado`/`manual` | Aprove/negue no topo do painel (expira em 15 min = negado) |
| Painel pede token | Aba nova sem o token | Use o link aberto pelo `1-ABRIR-LLM-HX` ou `hx token` |
| Entre 9h e 13h30 o orquestrador local “parou (indisponível)” | A **pausa do pregão** (`pausaPregao` no `config.json`, seg–sex) desliga o servidor do modelo | Agora o pedido fica *esperando o modelo local* (com o motivo, que a ponte informa) e começa sozinho quando o servidor volta; dá para cancelar no chat. Para usar durante a pausa: `"ativa": false` e reabrir o `1-LIGAR-SERVIDOR` |
| Tarefa ou orquestrador cai com “Failed to parse tool call arguments as JSON” | Uma chamada de ferramenta veio cortada no limite de tokens (o modelo entrou em repetição) e o histórico ficou com JSON quebrado | Corrigido: chamada cortada não roda, o modelo é avisado para mandar de novo mais curta, e o histórico só leva JSON válido |
| O agente diz que não enxerga a imagem anexada | Servidor do modelo sem o leitor de imagens (`mmproj`) ou `"visao": "desligada"` no `config.json` | Aba **Modelos**, coluna *visão*. Religue o `1-LIGAR-SERVIDOR` (ele carrega o `mmproj` da pasta do modelo) |
| “arquivo grande demais” ao anexar | Limite de 100 MB por arquivo | `max_attachment_bytes` em `[limits]` do `config.toml` |

## 6.5 Anexos do usuário

Arquivos para o projeto **se basear ou comparar**: o print de uma tela para refazer, uma foto, um documento,
um arquivo de saída esperado, um binário para engenharia reversa.

- **Como mandar:** no Chat, botão *Anexar arquivos*, arrastar para o chat ou colar um print com Ctrl+V. Com
  mensagem, os anexos entram no projeto **antes** do pedido (o orquestrador já os vê); sem mensagem, só entram
  no projeto escolhido. A lista do projeto aparece acima do campo da mensagem (com ✕ para remover).
- **Onde ficam:** cópia mestra na pasta de dados da plataforma e cópia de trabalho em `anexos/` no projeto,
  gravada como o usuário do agente. As ferramentas do agente tratam `anexos/` como **só leitura**; antes de
  cada tarefa a plataforma confere o SHA-256 e restaura o que sumiu ou mudou. `anexos/` entra no `.gitignore`
  (binário fora do histórico; o rollback de uma tentativa não apaga os anexos).
- **Nos agentes locais:** cada tarefa do projeto recebe a lista dos anexos e como usá-los. Com um modelo que
  enxerga (servidor com `mmproj`), as imagens **citadas na tarefa** vão junto do pedido (ou todas, se o
  projeto tiver até duas), e a ferramenta `view_image` mostra qualquer imagem do projeto — inclusive um print
  que o agente gerou, para comparar com a referência. As imagens são reduzidas (lado maior 1280 px), giradas
  pelo EXIF e sem metadados (o GPS da foto não sai do arquivo).
- **Nos orquestradores (Claude Code, Codex):** `hx_list_attachments` e `hx_read_attachment`. Imagem chega
  como imagem; texto, com a prévia; binário, com a ficha (tipo, arquitetura de ELF/PE/Mach-O, .NET, APK/JAR,
  SHA-256, começo em hexadecimal e strings) — **nada é executado**.
- **Segurança:** arquivo possivelmente hostil (amostra de malware, imagem malformada) só é aberto como o
  usuário do agente (redução de imagem e inspeção rodam no `fsops`, via `hx-run`). Projeto *sensível* ou
  *secreto*: o conteúdo dos anexos não vai para a nuvem, só nome, tamanho e hash. Limites: 100 MB por arquivo
  e 40 por projeto (`[limits]` do `config.toml`).

## 6.6 Qwen4

- **Modelos:** `qwen4-35b-a3b` (oficial, o melhor nas ferramentas) e `qwen4-35b-a3b-heretic` (sem censura, com
  o adaptador V2). Os dois leem imagens: o servidor do agente carrega o leitor (`mmproj`) na CPU, sem gastar a
  VRAM, com no máximo `visaoMaxTokens` (1536) tokens por imagem. `"visao": "desligada"` no `config.json`
  desliga (economiza ~1 GB de RAM).
- **Raciocínio:** o molde do Qwen4 só aceita `reasoning_effort` = `xhigh|high|low|off`, coerente com
  `enable_thinking` — qualquer outro valor virava erro 500 no llama-server. A plataforma usa `low` nas
  tarefas simples, `high` nas complexas ou repetidas e `off` com Ajustes → raciocínio *nunca*.
- **Amostragem:** a recomendada pela Qwen (com raciocínio: top-p 0.95, top-k 20, temperatura 0.6 para código;
  sem raciocínio: 0.7 / 0.8 / 20); o Heretic usa a do autor (0.7 / 0.85 / 20 / min-p 0.05).
- **Raciocínio devolvido:** o Qwen4 mantém o raciocínio de cada passo na conversa (`preserve_thinking`). O
  executor devolve o `reasoning_content` junto das chamadas de ferramenta (o modelo não “esquece” por que
  chamou cada uma e o servidor reaproveita o que já leu) e resume o raciocínio antigo quando o contexto aperta.
  Resposta com até 16 384 tokens (cortada no limite: o agente é avisado para pensar menos).
- **Orquestrado pela nuvem:** o Claude Code e o Codex recebem no início qual modelo está ligado, se ele
  enxerga imagens e o tamanho de tarefa indicado.
- **Sozinho:** o orquestrador **Modelo local com ferramentas (Qwen4)** usa as mesmas ferramentas `hx_*` que o
  Claude (planeja, delega, revisa, pede correção), com raciocínio alto. Fica disponível só com um Qwen4
  ligado; o **Modelo local** (plano fixo em JSON) continua para os outros modelos. Ele também serve de revisor.
- **OpenCode e Claude Code locais como executores:** com o Qwen4, raciocínio ligado e devolvido ao modelo
  (`interleaved: reasoning_content`) e 16 384 tokens de saída.


## 6.7 Uso da nuvem e prova de conclusão

**Uso da nuvem.** Vale o modo do projeto; sem ele, o geral.

| Modo | O que acontece |
|---|---|
| Automático (no projeto: *Igual ao geral*) | Segue o orquestrador principal. Com o principal local, tarefa parada não vai à nuvem |
| Só no computador | Nada vai para a nuvem e o projeto não aparece para o Claude nem o Codex |
| Econômico | Trabalha no computador; a nuvem só destrava tarefa que falhou duas vezes aqui (10% do orçamento) |
| Computador, nuvem de reserva | Começa no computador; a nuvem ajuda se ele falhar |
| Híbrido | Pedido difícil começa na nuvem; o resto, no computador |
| Nuvem primeiro | A nuvem planeja e revisa; o computador executa |

Projeto *sensível* ou *secreto* é sempre “Só no computador”. Escolher o modelo local no chat também prende aquele
pedido ao computador; se ele levar anexo, o projeto todo passa a “Só no computador” (com aviso). Há um teto diário de 3 milhões de tokens de nuvem, além do orçamento de cada projeto.

**Prova de conclusão.** Uma tarefa só vira *concluída* com prova conferida pela plataforma, mostrada no cartão:
*testes passaram*, *testes criados pelo pedido passaram* ou *revisada, sem testes* (documentos). Teste escrito pelo
próprio agente não basta: a plataforma ainda procura item do pedido que ficou faltando. Sem prova, ela
ganha até duas novas chances (uma na nuvem, se o modo permitir, e uma no computador) e só então pede você.
