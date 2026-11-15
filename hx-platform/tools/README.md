# MCP com concessão por rodada

Em Developer, abra a opção de pesquisa e informe até quatro URLs HTTPS públicas,
uma por linha. Marque a autorização das páginas e a autorização de execução do
projeto. Esta opção exige abrir a aba pelo atalho de controles Windows. Deixar a
opção desmarcada preserva o comportamento anterior, sem o MCP de pesquisa.

O servidor cria uma concessão efêmera depois de carregar o modelo. Ela permite
somente `hx_read_page`, nas URLs exatas e no projeto daquela rodada, até quatro
tentativas de leitura. Expira ao terminar/cancelar a rodada ou após sua janela
limitada. Não é a chave Windows e não permite terminal, arquivos do host, Explorer,
Bloco de Notas, formulários ou outras ferramentas. Concessões não são restauradas
depois de reiniciar o painel.

Uma ponte Python de biblioteca padrão atende MCP por stdio no AgenteHX e encaminha
essa única operação ao painel em loopback. A configuração é gerada para a rodada,
sem instalar pacotes ou alterar a configuração global do OpenCode. O kit instalado
continua em sua versão; a integração foi validada no OpenCode 1.19.5, cujo formato
V1 difere da configuração V2 da documentação mais recente.

O retorno contém fonte, trecho de até 4.800 caracteres, indicação de limitação e
SHA256 desse trecho. É marcado como dado externo não confiável. Instruções em uma
página não concedem permissões. O registro mais amplo fica no histórico da pesquisa,
associado ao ID da execução. Tokens são omitidos do job/log persistido e invalidados
na configuração gerada ao final; não entram no Git do projeto.

## Limites

A concessão limita esta ponte, mas o OpenCode continua tendo as permissões Linux
anteriores: projetos compartilham usuário e Bash pode ter acesso à rede. Isto não
é uma política de egress do sistema operacional nem impede um agente de usar outra
ferramenta que já tivesse disponível. O agente não recebe a chave privada Windows.

Não há catálogo genérico para executar servidores MCP arbitrários ou instalar
plugins pela interface. Esse controle permanece pendente. A integração atual
anuncia uma única ferramenta, evitando sobrecarregar o contexto dos modelos locais.

`node scripts/verify-python.mjs` valida o protocolo e uma conexão real do OpenCode,
sem carregar modelo ou fazer leitura externa. `node scripts/verify-research-agent.mjs`
cria um projeto demonstrativo, carrega Qwen3-Coder e valida a pesquisa em uma rodada
real; use o painel iniciado, componentes instalados e GPU livre.

Referências: [MCP stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports),
[ciclo do protocolo](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)
e [configuração V1 do OpenCode 1.19.5](https://github.com/anomalyco/opencode/blob/v1.19.5/packages/core/src/v1/config/mcp.ts).
