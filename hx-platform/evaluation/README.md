# Avaliação local — hx-smoke-v1

Na pasta hx-platform, `AVALIAR-MODELOS.bat` avalia os oito modelos um por vez.
Para um modelo específico: `node evaluation/run.mjs qwen36-35b-a3b`.
Use `PARAR-AVALIACAO.bat` em outra janela para interromper. O cancelamento é
processado pelo controlador em aproximadamente 250 ms, seguido do encerramento
do processo de inferência que ele criou. Não encerra modelos de outros lançadores.

## O que se mede

Seis tarefas sintéticas iguais por modelo: duas de raciocínio, duas de programação
estática e duas chamadas de função. As funções anunciadas são fictícias; não
executam comandos nem acessam ativos de rede. A correção compara JSON e argumentos,
incluindo nome da ferramenta e ausência de campos extras. Não há eval, execução de
respostas nem envio de dados pessoais. Isto não substitui uma avaliação de geração
de código executada em sandbox, de projetos longos ou de resistência a instruções
maliciosas.

Temperatura 0, seed 42, contexto 4096, limite 384 tokens de resposta, raciocínio
desligado, oito threads, uma sequência, cache q8_0, ubatch 512 e margem de VRAM
768 MiB e load-mode none (sem mmap). Mesmos parâmetros em todos os modelos; não carrega tuned nem modifica os
ajustes existentes. Quantização, tamanho e arquitetura variam conforme os GGUFs
instalados. Não garante determinismo bit a bit. Respostas truncadas contam como
falhas se o JSON ou a chamada não corresponderem ao esperado.

Cada resposta registra latência, tokens e velocidade de decodificação informada
pelo servidor. O painel usa a mediana das velocidades presentes; ela não inclui
tempo de carga. RAM do processo, RAM livre do sistema e VRAM total são amostradas
aproximadamente a cada segundo, inclusive durante a carga. Máximos amostrados não
são picos exatos; RAM representa working set, e VRAM inclui o restante da GPU.

## Supervisão

Estados registrados: checking, loading, running, stopping e idle. Logs de eventos,
estado de sessão e resultados são gravados localmente em
`C:\LLM\HX-state\evaluations\<execucao>`. O histórico é compartilhado entre a cópia
do repositório e o painel da Área de Trabalho. `latest.json` aponta para o último
resultado; rodadas anteriores são mantidas. Nenhum histórico é enviado ao GitHub.
As rotas de monitoramento continuam somente leitura: avaliações são iniciadas pelo
comando local. O chat possui uma rota POST própria, com sessão e origem verificadas.

O controlador obtém uma trava exclusiva em C:\LLM, recusa outro llama-server ou
llama-bench e VRAM já ocupada acima de 512 MiB. A reserva prévia de RAM considera
o tamanho do GGUF menos o orçamento de VRAM, com 3 GiB de margem e mínimo de 6 GiB
livres. É uma estimativa, não um limite imposto pelo sistema operacional. Interrompe
o próprio servidor se detectar RAM livre abaixo de 2 GiB. Obedece à pausa do pregão
antes e durante a carga/inferência, usando America/Sao_Paulo. Config inválida impede
início. Lê preferencialmente o config do kit instalado na Área de Trabalho.

Inferência em loopback com chave efêmera e modo offline, sem interface llama web.
O processo de inferência recebe apenas variáveis de ambiente de sistema permitidas,
sem tokens de serviços externos. A coleta PowerShell/NVIDIA usa o ambiente usual do
Windows porque o NVML deste driver falha com o ambiente reduzido. O coletor é código
fixo local; ele não lê nem registra credenciais ou linhas de comando de terceiros.

## Limitações operacionais

Os atalhos atualizados de texto, agente, ComfyUI e Voicebox compartilham a trava.
Abertura direta dos executáveis e aplicações externas continuam fora dela.
A checagem prévia de processos/VRAM não elimina corridas com esses programas.

Cancelamento normal e erros controlados descarregam o modelo e liberam a reserva.
No próximo início do painel ou aquisição, reservas 0.4 podem ser recuperadas após
verificar identidade do controlador e servidor. Reservas antigas ou ambíguas exigem
revisão. Avaliações interrompidas não são reexecutadas automaticamente. Consulte o
[guia de recuperação](../runtime/README.md).

`LLMHX_ROOT` muda C:\LLM, `LLMHX_EVALUATIONS` muda o diretório de resultados e
`LLMHX_KIT` seleciona a pasta que contém config.json. Parâmetros não são recebidos
por HTTP. Logs e respostas brutas ficam locais; a API pública do painel retorna
apenas pontuações, tempos e consumo de recursos selecionados.

## Código executado — 0.10

`npm run evaluate-code` ou AVALIAR-CODIGO.bat avalia busca binária e união de
intervalos nos oito modelos, com três seeds e 50 entradas ocultas por resposta.
O Python gerado roda no Bubblewrap offline em arquivos temporários próprios,
com limites de CPU, memória, saída e tempo, sem acesso aos projetos.
Não é sandbox para malware. Resultados ficam em evaluations/<execução>/summary.json
e quality-latest.json. Cancelamento preserva o resultado parcial e libera a reserva.
