# 4. Segurança

## 4.1 Modelo de ameaças

| Ameaça | Exemplo | Controle principal |
|---|---|---|
| Modelo local manipulado (injeção de prompt num README, numa página, num pacote) | O agente tenta ler o token da plataforma ou instalar persistência | O agente roda como usuário `agente`, sem acesso a `/var/lib/hx` (0700, usuário `hx`); política de comandos; jaula de arquivos; auditoria |
| Escalada do agente para a plataforma | Hook em `.git/hooks`, `core.fsmonitor` no `.git/config`, link simbólico trocado no meio de uma leitura | A plataforma **nunca** roda git nem abre arquivos na pasta do projeto: tudo passa pelo `hx-run` como `agente`; hooks e fsmonitor desligados nas operações da plataforma |
| Orquestrador da nuvem fazendo mais do que deve | Editar arquivos, rodar shell no Windows | O CLI só recebe as ferramentas `mcp__hx` (`--allowedTools mcp__hx`, `Bash/Edit/Write/WebFetch/Task` bloqueados; Codex com `--sandbox read-only`); a ponte recusa argumentos perigosos (`--dangerously-skip-permissions`, `bypassPermissions`, `--add-dir`, `--yolo`, `danger-full-access`…) |
| Outro programa da máquina chamando a API | Página web maliciosa no navegador tentando falar com `127.0.0.1:8077` | Escuta só em 127.0.0.1; token obrigatório; checagem de Host e Origin (anti DNS-rebinding); CSP; token da ponte separado do token do painel |
| Vazamento de dados para a nuvem | Segredo ou dado pessoal num diff enviado ao orquestrador | Classificação por projeto (sensível/secreto nunca sai); redação de segredos antes de enviar; orçamento de tokens |
| Cadeia de suprimentos | Pacote comprometido (caso LiteLLM 2026) | Poucas dependências, versões fixas com **hash** (`pip install --require-hashes`), `pip-audit` limpo; LiteLLM e OmniRoute excluídos |
| Alteração destrutiva | `rm` em massa, `git reset`, apagar o projeto | Ponto de restauração por tentativa; > 20 arquivos apagados = desfeito; comandos git destrutivos negados ao agente; patch de cada tentativa guardado |
| Fuga do controle | Processo do agente que fica rodando em segundo plano | Parada de emergência derruba tudo que a plataforma iniciou (inclusive o que se separou do grupo com `setsid`/`nohup`), volta o projeto ao ponto seguro e devolve as tarefas à fila |

## 4.2 Separação de privilégios (o que o instalador cria)

- Usuário **`hx`** (a plataforma): dados em `/var/lib/hx` (0700) — banco, tokens, auditoria, patches.
- Usuário **`agente`** (já existia): dono dos projetos em `/home/agente/projetos`. **Nenhuma permissão dos
  projetos existentes é alterada.**
- **Uma única regra de sudo**: `hx ALL=(agente) NOPASSWD: /opt/agente-hx/hx/bin/hx-run`. O `agente` continua
  sem sudo.
- `hx-run` (dono root, não editável pelo agente) só aceita pasta dentro de `/home/agente/projetos`,
  limpa o ambiente (`env -i`), recusa variáveis perigosas (`LD_*`, `BASH_ENV`, `PYTHONPATH`, `NODE_OPTIONS`,
  `GIT_*`, `SUDO_*`, `HX_*`…), aplica `ulimit` (processos, tamanho de arquivo, sem core dump) e tempo
  máximo, e marca cada execução para poder derrubá-la depois.
- Dependências Python num venv do root (`/opt/agente-hx-venv`), instaladas com hash conferido.

## 4.3 Controles de execução

- **Política de comandos** (`restrito` · `padrao` · `livre`): bloqueia sempre o crítico (sudo/su, mkfs,
  dd em disco, desligar, fork bomb, `curl | sh`, shells reversos, leitura de credenciais, `git
  push/reset/checkout/clean/rebase/commit`, crontab/systemd, persistência em `.bashrc`…), pede aprovação
  para rede e instalação conforme a autonomia, e nega caminhos fora do projeto. As gravações (`>`, `tee`,
  destino de `cp`/`mv`, `rm`) são lidas como o bash lê — aspas, heredoc e comentários —, então um `>` dentro
  de um texto (uma tag HTML num `sed`) não é confundido com gravação; onde um texto entre aspas pode virar
  comando (`$(…)`, crases, `bash -c`, `eval`, `awk`, código inline) vale a busca bruta, mais rígida.
- **Jaula de arquivos**: fora do projeto, `.git/`, `.hx/` e `.agente/` são negados às ferramentas do
  modelo. O agente pode criar o `verificar.sh` quando o projeto ainda não tem um, mas não trocar o que
  existe — nem pelo terminal: antes de verificar, a plataforma desfaz a mudança e registra na auditoria
  (ele não pode “passar” trapaceando o teste).
- **Aprovações**: `manual` pede para tudo que é arriscado; `supervisionado` (padrão) pede para rede e
  instalação; `autonomo` aprova o risco médio sozinho. Risco alto/crítico é sempre negado. Pedidos sem
  resposta expiram (negados).
- **Auditoria**: cada decisão de segurança é registrada em SQLite e JSONL, encadeada por SHA-256
  (`/api/audit/verify` mostra se alguém adulterou).
- **Parada de emergência**: botão vermelho do painel, atalho `3-PARADA-DE-EMERGENCIA` ou `hx parar`.

## 4.4 O que foi testado (e onde)

Tudo abaixo foi executado **no contêiner Linux de desenvolvimento** (Ubuntu 24.04), simulando o
instalador com os usuários `hx` e `agente`, sudo real e o modelo Qwen3.5-2B em CPU. Não substitui o
teste na sua máquina, mas exercita o mesmo código e as mesmas regras do sistema operacional.

| Teste | Resultado |
|---|---|
| Instalador (bloco da plataforma) em sistema limpo | `/var/lib/hx` 0700 `hx:hx`; `sudo -l -U hx` mostra só o `hx-run`; casa do agente fechada (o `hx` não consegue nem listar `/home/agente`) |
| `hx-run` com pasta fora do projeto, `..`, `LD_PRELOAD`, `HX_SANDBOX`, marca inválida | recusados (códigos 97/98) |
| Agente tentando ler `/var/lib/hx` | `Permission denied` |
| **Ataque simulado**: o agente planta `pre-commit`/`post-commit`, `core.fsmonitor` e `core.hooksPath` no `.git`, links para o token e para `/var/lib/hx`; depois a plataforma faz commit, lê arquivos e roda testes | Nenhum hook ou fsmonitor rodou; as 4 tentativas de leitura do token foram negadas; o link foi versionado como link (só o caminho, nunca o conteúdo) |
| Tarefa real com o modelo no modo isolado | Concluída; todos os arquivos do projeto pertencem ao `agente`; commit feito |
| Cancelamento com processos em segundo plano (`setsid`, `nohup`) | Todos derrubados |
| Parada de emergência (SIGKILL não passa pelo sudo) | Todos os processos iniciados pela plataforma derrubados; um processo do agente iniciado **fora** da plataforma continuou vivo (correto) |
| Custo do isolamento | ~43 ms por operação de arquivo e ~16 ms por comando git (medido no contêiner) |
| Suíte automatizada (modo de desenvolvimento) | 108 testes (2 precisam de um llama-server de verdade): segurança, fsops, roteador, motor com modelo roteirizado (tentativas, destrutivo, cancelamento — inclusive no meio de uma resposta longa do modelo e antes de uma queda —, emergência, aprovações, orçamento, reinício, limites, espera do modelo), MCP/API, ponte do Windows (código de saída ausente não derruba a execução) e benchmark |
| Análise estática | `bandit` sem achados médios/altos; `pip-audit` sem vulnerabilidades conhecidas; scripts PowerShell analisados com o parser do PowerShell 7.6 e o PSScriptAnalyzer (compatibilidade com o Windows PowerShell 5.1) |

## 4.5 Limites conhecidos (honestos)

- O isolamento é por usuário Linux dentro da distro (não é contêiner nem VM). Um processo do agente
  ainda enxerga a rede conforme a política do WSL; a política de comandos pede aprovação para rede, mas
  não é uma barreira de rede do kernel.
- Os CLIs da nuvem rodam no Windows com a sua conta. A ponte só aceita os parâmetros fechados acima, mas
  quem roda o `hx-host.ps1` é o seu usuário do Windows: mantenha a janela da ponte só quando estiver usando.
- Os testes do contêiner não cobrem o Windows (PowerShell, `wsl.exe`, `nvidia-smi`, CLIs logados) — os
  scripts foram analisados e testados com CLIs simulados no PowerShell 7.6 do Linux, mas o primeiro uso
  real é na sua máquina.
