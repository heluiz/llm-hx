# 6. Instalação, uso e solução de problemas

## 6.1 Atualizar o LLM_HX com a plataforma

1. Baixe a branch `hibrido-orquestracao` deste repositório (GitHub → *Code* → *Download ZIP*, ou
   `git checkout hibrido-orquestracao`).
2. Copie a pasta `LLM_HX` por cima da sua (`Área de Trabalho\LLM_HX`). Só entram arquivos novos e o
   `instalar.sh` atualizado; nada do que já existe é apagado.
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
