# Ponte Windows — incremento 0.7

Inicie `ABRIR-PAINEL.bat`. Para habilitar os controles Windows, use
`ABRIR-CONTROLES-WINDOWS.bat` na mesma pasta. O segundo atalho usa a chave privada
gerada pelo servidor e abre o painel no navegador padrão. A aba guarda a chave
na sessão e remove seu valor do endereço visível. A chave muda ao reiniciar o
servidor; reabra o atalho depois do reinício. Abrir somente 127.0.0.1:8077 permite
consultar a telemetria pública. Chat, histórico, projetos e ferramentas exigem
também a chave privada Windows.
Use uma instância do painel por raiz de dados.

Em Ferramentas Windows, carregue os projetos, escolha projeto, ação e exportação
e marque a autorização para aquela operação. A autorização é limpa após o pedido
e quando o escopo muda. Existem somente três ações:

- Exportar SPEC.md, PLAN.md, PROGRESS.md e RELATORIO.md existentes no projeto WSL.
  Cada exportação usa um novo ID em `C:\LLM\HX-workspaces\<projeto>\<id>` e guarda
  hashes SHA256 e metadados. Nunca sobrescreve exportações anteriores, nem altera
  o projeto original. Documentos truncados interrompem a exportação; resultados
  incompletos ficam preservados no disco e não entram na lista de exportações.
- Abrir a pasta dessa exportação no Explorer.
- Abrir o PLAN.md dessa exportação no Bloco de Notas. Editar a cópia não atualiza
  o projeto WSL. Os hashes registram o conteúdo exportado, sem atestar edições posteriores.

A API não aceita caminho do host, executável, argumento de shell, URL externa ou
código para executar. Projeto/ID e cada diretório são validados; links de diretório
e arquivos de controle simbólicos são recusados. Apenas os documentos fixos são
copiados, sem scripts, binários, .env ou arquivos arbitrários do projeto.

## Chave e evidências

A chave fica em `%LOCALAPPDATA%\LLM-HX\controls\<hash-da-raiz>\control-key.txt`,
com ACL protegida e acesso concedido somente ao usuário Windows atual. Não exige
elevação nem muda permissões de C:\LLM. Esse diretório não fica
montado no AgenteHX; o agente não recebe a chave por prompt, API ou ambiente.
`/api/session` fornece somente a sessão comum do painel. Os endpoints Windows
exigem adicionalmente `X-HX-Windows`; escritas também exigem origem local e
aprovação da operação. Sem preparar a chave privada, o controle fica desabilitado.
Falha ao ocupar a porta não gira a chave do servidor que já está funcionando.

`C:\LLM\HX-state\windows\events.jsonl` registra projeto, exportação, ação, data e resultado,
sem conteúdo de documentos ou chave. Falha ao registrar a aprovação impede a ação.
Logs acima de 8 MiB exigem revisão; não são apagados automaticamente.
Explorer/Notepad recebem uma solicitação: não há garantia de foco na janela, nem
controle geral de cliques, teclado, processos ou credenciais. Administradores e
outros programas do mesmo usuário Windows continuam fora desta barreira de confiança.

O WSL continua sem disco C:, interop ou sudo. A ponte não dá ao OpenCode controle
Windows automático. Pesquisa Playwright, concessões MCP e terminal offline
somente leitura já têm adaptadores próprios.
