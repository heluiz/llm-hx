# LLM_HX — IA local no Predator

O painel gráfico (hx-platform) foi removido em 16/11/2026; o uso é pelos atalhos e pelo agente (OpenCode / Claude Code). O código antigo continua no histórico do Git.

> **Repositório público.** Guarda só os atalhos, scripts, workflows e guias da IA local. Ficam de fora os modelos, a instalação do ComfyUI, a distro do agente, as fotos de referência e os resultados, as amostras de voz e os logs. Nunca envie credenciais, inventários pessoais ou backups para o GitHub.

Configuração da IA que roda no notebook Predator (RTX 4070 Laptop, 8 GB): modelos de texto pelo llama.cpp, geração de imagem pelo ComfyUI (Z-Image Turbo), voz pelo Voicebox e um agente de programação local (OpenCode ou Claude Code falando só com o llama.cpp). Todos usam a mesma placa de vídeo, por isso só um roda de cada vez.

## Estrutura

| Pasta | Onde fica no PC | O que tem |
|---|---|---|
| `LLM_HX/` | Área de Trabalho\LLM_HX | Atalhos por área (Texto, Imagem, Voz, Agente), workflows do ComfyUI, os guias `COMO-USAR.txt` e os scripts de sistema (`setup.ps1`, `run-model.ps1`, `tune.ps1` e a pasta `agente\`) |
| `C-LLM/Imagem/Ferramentas_HX/` | C:\LLM\Imagem\Ferramentas_HX | Diagnóstico, reinício e testes do ComfyUI e do Voicebox |
| `C-LLM/tuned/` | C:\LLM\tuned | Parâmetros encontrados pelo `tune.ps1` para cada modelo |

## Agente local

Fica em `LLM_HX/4 - Agente (tarefas longas)`. Roda numa distro WSL separada (AgenteHX, Ubuntu 24.04), sem acesso ao disco C:, sem abrir programas do Windows e sem sudo. Três agentes à escolha, todos falando só com o modelo local: OpenCode (padrão), Claude Code e Qwen Code. Tem dois modos:

- **Chat** (`4-CONVERSAR-COM-O-AGENTE`): você digita os pedidos e acompanha cada passo.
- **Sozinho** (`3-RODAR-AGENTE`): um loop de rodadas, sempre com contexto limpo, pega a próxima tarefa do `PLAN.md`, confere com o `verificar.sh`, passa a tarefa por uma conferência independente (outro agente de contexto limpo testa só pela `SPEC.md`: `wsl/prompts/revisao.md`) e faz commit. Aguenta horas ou dias.

Os scripts do Windows e o `config.json` (pausa do pregão, modelo e agente padrão) ficam em `LLM_HX/9 - Sistema (nao mexer)/agente/`. A subpasta `wsl/` vai para `/opt/agente-hx` dentro da distro; os atalhos levam a versão nova sozinhos quando o kit muda. O guia completo é o `COMO-USAR.txt` da pasta do agente.

O modelo padrão do agente é o Qwen4-35B-A3B oficial, e o Qwen3.6-35B-A3B oficial fica de reserva; o `INSTALAR-ATUALIZAR` baixa os dois. As versões abliterated do Qwen3.6 e do Qwen3-Coder erram mais nas chamadas de ferramenta. O `INSTALAR-ATUALIZAR` também baixa, como opção, o Qwen3-Coder-30B-A3B destravado (especialista em código); os atalhos ficam em `1 - Texto (LLMs)` e todos aparecem no menu do `1-LIGAR-SERVIDOR` (os ainda não baixados saem como aviso). O molde de conversa original dos Qwen 3.5 em diante recusa uma segunda mensagem de sistema, e o OpenCode e o Claude Code mandam essa mensagem: cada pedido voltava com erro 500 e os agentes repetiam até desistir. Por isso o `1-LIGAR-SERVIDOR` liga o llama-server com um molde corrigido (`agente/templates/`), que põe essa mensagem no lugar em que ela chegou. Para um modelo novo, ele confere o molde no primeiro uso e, se precisar, corrige e religa uma vez.

O Qwen4-35B-A3B oficial (dez/2026, atalho 9 em `1 - Texto (LLMs)`) é o mais forte nas tarefas de agente e lê texto, imagens e vídeo (vídeo precisa do ffmpeg). O Qwen4-35B-A3B Heretic (atalho 10), da synthetic0x, é o mesmo modelo sem censura: o `INSTALAR-ATUALIZAR` baixa o SMX4_L (~41 GB no SSD, ~19,5 GB de RAM em uso), o leitor de imagens e o adaptador V2 de 1,3 MB, que tira as recusas que sobravam no raciocínio e em outros idiomas e entra sozinho com escala 1,5. Ele vem sem a cabeça MTP e serve de reserva do oficial: em dez/2026, os dois fizeram 3/3 nas tarefas grandes do benchmark, em uma rodada cada.

Melhorias de dez/2026 no agente: no OpenCode e no Qwen Code, o que o usuário escreveu volta ao pé da letra depois de cada resumo automático (`wsl/lib/falas.mjs`), e o OpenCode não entra mais em laço de resumo com registros cheios de números; o plugin DCP vem desligado, porque no modelo local deixava textos internos na resposta; o Serena (MCP) acha e edita código por símbolo; a busca na web usa um SearXNG que roda só no PC (127.0.0.1), liga quando o agente precisa e desliga sozinho. Serena e busca ficam ligados só no chat, a menos que o `config.json` diga `sempre`.

NinjaScript: o `nt8-compilar` (com o .NET 10 SDK) compila os .cs do projeto junto com uma cópia somente leitura do `Documentos\NinjaTrader 8\bin\Custom`, do mesmo jeito que o NinjaTrader (C# 12, .NET Framework 4.8), sem abrir o NinjaTrader. O `2-NOVO-PROJETO` tem um modelo de projeto NinjaScript em que o `verificar.sh` já compila.

Plugins e MCPs (`wsl/extras/`, instalados sozinhos na distro): REA para engenharia reversa (comando `rea` e skill), com o Ghidra e o JADX copiados do `C:\tools` e o Java 21; as skills do Ponytail (licença MIT); skills de segurança defensiva (`analise-binario`, `revisao-seguranca`, `triagem-ameaca`, `estudo-ctf`); o Pyright, com o plugin `pyright-lsp` no Claude Code; e bibliotecas Python para Word, Excel e PDF. O Node.js e os pacotes npm são baixados na instalação e não ficam neste repositório.

O servidor MCP do REA fica desligado: ele anuncia 207 ferramentas, uns 60 mil tokens mesmo com os esquemas compactos, quase todo o contexto de 64 mil do modelo local. Com ele ligado, cada passo do agente vinha seguido de um pedido extra de cerca de um minuto, e o agente quase não avançava. Para ligar mesmo assim, use `AGENTE_HX_REA_MCP=1` (só faz sentido com um contexto bem maior).

As regras que valem em todo projeto, nos dois agentes (economizar o contexto do modelo local e usar o REA pelo comando), ficam em `wsl/prompts/regras-globais.md`. A instalação as copia para `~/.config/opencode/AGENTS.md` e `~/.claude/CLAUDE.md`, dentro da distro. Um desses arquivos trocado por um seu (sem a marca do kit na primeira linha) não é substituído.

## Plataforma híbrida

Fica em `LLM_HX/5 - Plataforma Hibrida`. A nuvem pensa, o local trabalha: o Claude Code ou o Codex
(pelos CLIs oficiais, com a assinatura já logada no Windows) planeja, distribui tarefas pequenas e revisa;
17 agentes locais, no modelo do llama.cpp, escrevem o código, rodam os testes e corrigem. O estado do
projeto fica na plataforma (SQLite), então dá para trocar de orquestrador — ou cair para o modelo local
quando a assinatura acaba — sem perder nada.

- Painel web (tema escuro/verde): chat, Kanban, agentes, modelos, mapa, terminal, logs, CPU/GPU/RAM/VRAM,
  tokens e custos, relatórios, autonomia, aprovações, auditoria e parada de emergência.
- Servidor MCP (`hx_*`) para Claude Code, Codex e OpenCode; API REST/WebSocket para o painel.
- Segurança: a plataforma roda como o usuário `hx` e tudo dentro dos projetos roda como `agente`, por uma
  única regra de sudo (`hx-run`); política de comandos, jaula de arquivos, git como ponto de restauração,
  auditoria encadeada por hash, dependências com hash.
- Benchmarks A–D (Codex sozinho, Claude Code sozinho, só local, nuvem+local) com métricas medidas.
- Anexos: fotos, prints e arquivos de referência (inclusive binários para engenharia reversa) mandados pelo
  chat (botão, arrastar ou Ctrl+V). Ficam em `anexos/` do projeto, só leitura para os agentes; quem tem visão
  vê as imagens, e o Claude Code e o Codex as recebem pelo MCP (`hx_read_attachment`).
- Qwen4 (oficial e Heretic) otimizado: raciocínio no formato que o molde dele aceita, amostragem da Qwen,
  raciocínio devolvido entre os passos, visão, e o orquestrador **Modelo local com ferramentas (Qwen4)** para
  rodar sem nuvem.

Código em `LLM_HX/9 - Sistema (nao mexer)/agente/wsl/hx`; documentação (diagnóstico, pesquisa e matriz
comparativa, arquitetura, segurança, decisões, benchmarks, operação e progresso) em `docs/hibrido/`.

## Restaurar

Copie cada pasta de volta para o lugar indicado na tabela. Os modelos e o ComfyUI precisam ser baixados de novo; o `LLM_HX/1 - Texto (LLMs)/INSTALAR-ATUALIZAR.bat` instala ou atualiza o llama.cpp e os modelos de texto. A distro do agente (C:\LLM\Agente) não fica aqui: o `0-INSTALAR-AGENTE.bat` cria uma nova.

Os projetos do agente ficam dentro da distro (`\\wsl.localhost\AgenteHX\home\agente\projetos`) e não entram neste backup. Cada projeto já tem o próprio git, então dá para guardar um projeto importante num repositório separado.
