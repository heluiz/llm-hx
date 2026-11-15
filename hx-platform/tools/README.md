# Ferramentas e MCP — 0.10

Abra o painel pelo atalho Windows. Em Ferramentas e MCP, selecione o projeto e
habilite/desabilite adaptadores conhecidos. Habilitar não executa nada: cada ação
conserva sua aprovação e escopo. Salvar preserva a política anterior, revoga os
MCPs do projeto e solicita parada dos trabalhos afetados. Admissão de Developer e
Terminal é serializada com mudanças da política, evitando tarefas escaparem da
captura de cancelamento enquanto aguardam consultas.

No Developer, selecione os MCPs necessários e autorize a execução:

- `hx_read_page`: uma a quatro URLs públicas HTTPS exatas previamente aprovadas.
- `hx_read_project_document`: somente SPEC.md, PLAN.md, PROGRESS.md e RELATORIO.md.
- `hx_audit_project`: AST Python do projeto da concessão, até vinte indícios no retorno.

Há quatro chamadas no total por execução, compartilhadas por ferramentas e rodadas.
Não há argumento que permita trocar o projeto ou ler caminho arbitrário. Retornos
são limitados; documentos/páginas trazem hash do trecho e aviso de dado não confiável.
A concessão aleatória expira no fim/cancelamento ou após sua janela. Políticas são
conferidas por chamada; contador e revogação são conferidos após esperas assíncronas.

A ponte Python atende MCP por stdio sem novas dependências. A configuração V1 foi
validada no OpenCode 1.19.5 existente, sob o nome compatível `hx_browser`. O token
é omitido dos registros Windows e invalidado na configuração ao terminar. Não é
a chave privada Windows e não concede políticas, terminal, Explorer ou VM.

Políticas ficam na pasta privada `controls/<hash>/tool-policies`. Registro inválido
falha fechado. O catálogo não aceita instalar/executar servidores MCP arbitrários.
A concessão limita esta ponte: o Developer continua com as permissões normais do
usuário Linux compartilhado, incluindo Bash. Use apenas código confiável e nenhum
segredo nesse usuário; não há isolamento de sistema operacional por projeto.

`npm run verify-python` valida os três esquemas e a conexão OpenCode sem modelo.
`node scripts/verify-local-mcp.mjs` cria projeto próprio e valida documentos/AST
numa execução real com Qwen3-Coder. `verify-research-agent.mjs` valida pesquisa real.
