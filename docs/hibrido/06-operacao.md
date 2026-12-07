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
| Acompanhar | **Kanban** (tarefas), **Agentes** (quem está fazendo o quê), **Mapa**, **Logs**, **Recursos** (CPU/GPU/RAM/VRAM), **Uso** (tokens e custos) |
| Revisar | O orquestrador revisa sozinho; você pode aprovar/devolver no cartão da tarefa (com o diff) |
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

## 6.4 Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| “A plataforma não respondeu na porta 8077” | Erro ao iniciar dentro da distro | Abra a janela minimizada “LLM-HX - plataforma” para ver a mensagem; rode `wsl -d AgenteHX -u hx -- hx doctor` |
| Tarefas paradas em “pronta” e aviso “servidor do modelo fora do ar” | Modelo desligado, PAUSADO ou pausa do pregão | Ligue o modelo (ou espere o fim da pausa); nada é perdido |
| Orquestrador “indisponível” | CLI não instalado/logado no Windows ou a ponte fechada | Deixe a janela do `1-ABRIR-LLM-HX` aberta; rode `claude` / `codex login` uma vez |
| Orquestrador parou com “limite” | Limite da assinatura | A cadeia passa para o próximo (secundário → local) com o estado do projeto |
| Tarefa “bloqueada” | 3 tentativas falharam, revisão rejeitada 3 vezes ou alteração destrutiva | Veja o erro no cartão; *repetir* com uma orientação, ou peça ao orquestrador para replanejar |
| Pedido de aprovação esperando | Autonomia `supervisionado`/`manual` | Aprove/negue no topo do painel (expira em 15 min = negado) |
| Painel pede token | Aba nova sem o token | Use o link aberto pelo `1-ABRIR-LLM-HX` ou `hx token` |
