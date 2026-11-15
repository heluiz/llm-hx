# HX Security — triagem estática inicial

Conecte ao Agente, escolha um projeto local e autorize sua leitura na tela Security.
Analisar Python usa AST da biblioteca padrão: não importa nem executa o código do
projeto. Seis regras sinalizam shell=True, eval/exec, desserialização pickle/marshal,
SQL construído dinamicamente, constantes com nomes sensíveis e debug=True.
São indícios para revisão, sujeitos a falsos positivos e negativos.

Limites por análise: 300 arquivos Python, 128 KiB por arquivo, 2 MiB no total e
200 achados. Dependências, .git, .agente, links e arquivos não regulares ficam de
fora. Cobertura informa arquivos ignorados, sintaxe não analisável e limites.
Não há análise de fluxo, aliases, dependências, CVEs, linguagens adicionais,
varredura de rede, exploração ou reteste automatizado. Zero achados não prova segurança.

O JSON local em `C:\LLM\HX-state\security` registra escopo aprovado, data,
achados, cobertura e SHA256 dos arquivos lidos. O HTML disponível na tela contém
achados e limitações, com conteúdo escapado. Valores de credenciais e trechos de
código não entram no relatório. Não enviar relatórios ou dados pessoais ao GitHub.

Esta versão não instala ferramentas de pentest nem concede escopo sobre redes.
Adaptadores de ferramentas, inventário de ativos, correlação CVE, relatórios PDF
e fluxo profissional de validação/reteste permanecem no plano.
