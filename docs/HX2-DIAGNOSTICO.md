# LLM-HX 2.0 — diagnóstico inicial

Inspeção em 14/11/2026 (America/Sao_Paulo). Base Git: `cb60d69`.
Escopo: inventário dos 106 arquivos versionados, leitura dos componentes centrais,
validação sintática de 8 scripts PowerShell e 18 JSON, comparação por SHA256 com
o kit instalado e execução do diagnóstico existente dentro do AgenteHX.
Isto não equivale a uma auditoria de segurança completa nem a testes ponta a ponta.

## Estado observado

- Windows: RTX 4070 Laptop, 8188 MiB, driver 616.56; 32 GB RAM.
- llama.cpp build b12210 instalado com bibliotecas CUDA em `C:\LLM\llama.cpp`.
- Oito modelos principais e quatro projetores GGUF em `C:\LLM\models`.
  Total lógico dos GGUFs: 120,99 GiB (sem ler os pesos para inventariar).
  Oficial, Heretic e APEX são variantes distintas, não duplicatas comprovadas.
- Há oito perfis em `C:\LLM\tuned`; só três estão no repositório remoto.
  Exemplo histórico: Qwen3.6 oficial registra 43,1 tokens/s de geração e
  895 tokens/s de leitura em 11/11. São medições anteriores, não novos benchmarks.
- Aproximadamente 354 GiB livres no volume C: no início da inspeção.
- Texto, imagem e voz compartilham a GPU de 8 GB: preservar execução exclusiva.
- Nenhum serviço de inferência estava escutando nas portas verificadas, incluindo
  8090 do agente. Docker CLI está instalado, mas o daemon estava desligado.
- AgenteHX: Ubuntu 24.04.5; OpenCode 1.19.5; Claude Code 2.1.319;
  Node 24.22.2; Python 3.12.3; REA 6.5.0; Ghidra 12.1.4;
  Java 21; JADX e Pyright presentes. Diagnóstico existente: sem falhas.
- Usuário agente sem sudo; automount e interoperabilidade Windows desativados.
  Quatro projetos Git encontrados, preservados no backup.
- O kit da Área de Trabalho corresponde por hash aos arquivos `LLM_HX/` do GitHub.
  Não havia checkout Git nessa pasta; foi criado um checkout separado em
  `C:\Users\heluiz\Documents\GitHub\llm-hx`.
- O GitHub é público, embora o README dissesse privado. Não publicar inventários
  pessoais, projetos WSL, logs, credenciais nem backups nesse repositório.

## Preservar

Lançadores, pausa do pregão, configurações tuned, escolha de modelos, templates
Jinja corrigidos, modo conversa e loop com checkpoints Git, locks de projeto,
limites de rodadas, verificação e relatórios. Preservar ComfyUI, Voicebox e seus
workflows. REA por CLI continua adequado ao contexto local; não habilitar seu
MCP de 207 ferramentas indiscriminadamente.

## Corrigir e acrescentar

1. Corrigir a indicação de visibilidade do GitHub e proteger artefatos locais no Git.
2. Consolidar inventário e telemetria sem iniciar modelos ou distros automaticamente.
3. Separar resultados históricos de desempenho de avaliações novas de qualidade.
4. O loop atual permite shell amplo dentro da distro; padrões deny de comandos
   não constituem uma barreira completa. A futura ponte Windows precisa de uma
   API com ações limitadas, permissões persistentes e auditoria; não expor shell
   arbitrário por HTTP nem montar C: para facilitar a automação.
5. A parada atual por arquivo é cooperativa entre rodadas. Falta um supervisor
   com cancelamento imediato, estado persistente e recuperação de processos.
6. Faltam painel, chat unificado, catálogo MCP sob demanda, histórico estruturado,
   perfis por projeto, Security e Cyberlab com autorização e isolamento próprios.
7. O instalador baixa ferramentas e atualiza pacotes; não executá-lo para uma
   modernização de interface. Atualizações deverão ser fixadas e verificadas.

## Backup e recuperação

Backup local: `C:\LLM\Backups\hx2-baseline-20261114`.
Contém ZIP do kit instalado, cópia de tuned e .wslconfig, bundle Git,
manifesto dos modelos e tar do kit WSL e projetos (sem node_modules, venv e logs
de rodadas). SHA256 dos primeiros artefatos em SHA256.json; hash do tar registrado
na coleta. Não é uma imagem completa da distro: pacotes e pesos não foram duplicados.
Os modelos originais permanecem intactos; manifesto não substitui backup dos pesos.

Restaurar o kit ZIP e tuned somente com serviços parados, após salvar qualquer
trabalho posterior. Inspecionar o tar antes de recuperar arquivos WSL específicos.
O bundle permite reconstruir o histórico Git. A nova interface é independente;
parar seu processo Node não afeta os lançadores anteriores.

## Espaço e exclusões

Pesos identificados em ComfyUI: aproximadamente 14,24 GiB (10 arquivos).
Pesos identificados em voz: aproximadamente 19,79 GiB; a medição por nomes pode
contar links/cache e não equivale a blocos físicos recuperáveis.
Não há prova de desuso. Exclusão aprovada: nenhuma; recuperação autorizada: 0 bytes.
Projetores visuais e variantes não são redundância automática. A lista definitiva
depende de comparação de conteúdo, referências em workflows e preferência de uso.

## Limites desta etapa

Ainda não foram comparadas qualidade de programação, raciocínio e tool calling
entre todos os modelos. O agente não executou uma tarefa de desenvolvimento real
nesta inspeção. Não houve varredura de rede, pentest ou execução de amostras.
Docker/Kali não foram iniciados. Nenhuma reinstalação, exclusão ou push foi feito.
Uma medição nova e curta de throughput do Gemma está no registro de progresso;
não é diretamente comparável ao tune anterior nem mede capacidade de programação.
