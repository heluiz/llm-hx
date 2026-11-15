# ARTEX: avaliação para o LLM-HX

Revisão somente de leitura em 15/11/2026, fixada no commit
[f0be3ae](https://github.com/BaaRai/ARTEX/tree/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044).
Nenhum instalador executado, serviço iniciado ou código do ARTEX incorporado.

## O que aproveitar

| Referência | Aplicação possível no HX | Limite observado |
|---|---|---|
| [Cobertura](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/agent/coverage_ledger.go) | Registrar superfície, classe de risco, resultado e evidência; mostrar lacunas mesmo sem achado | O registro aceita evidência ausente e sinaliza lacuna; não equivale a alvo seguro |
| [Evidência versionada](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/docs/vulnerability-traffic-evidence.md) | Vincular controle, prova e verificação por hash, com versão usada no relatório | O ARTEX captura corpos e cabeçalhos; isso exige tratamento de segredos e retenção que não devemos importar automaticamente |
| [Reteste](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/agent/retester.go) | Exigir controles normais e mesmas precondições; separar reproduzido, corrigido e inconclusivo | Parte dessa lógica é um prompt; sua presença não garante cumprimento pelo modelo |
| [Orçamento hierárquico](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/agent/budget.go) e [janela de contexto](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/agent/noa_budget.go) | Limitar tarefa/rodada e recusar contexto estimado excessivo antes da inferência | Orçamentos de execução desativados por padrão; valores zero/ausentes são ilimitados |
| [Providers](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/agent/provider.go) | Referência de integração OpenAI-compatible/Ollama com modelos locais | Compatibilidade real com nosso llama.cpp, tool calling e memória ainda não testada |

## O que não incorporar diretamente

- O [guard](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/guard/guard.go) explica que regras de bloqueio podem ser desativadas e que um interceptor ausente não aplica essas regras. O [target gate](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/intercept/target_gate.go) retorna imediatamente quando desligado. Isso não substitui nossa validação obrigatória de destino nem isolamento do processo.
- O [marcador de saída não confiável](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/agent/untrusted_boundary.go), ativado por padrão, ajuda a delimitar dados de ferramentas. Não é sandbox nem garantia contra prompt injection.
- A [composição Docker](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/docker-compose.yml) acrescenta PostgreSQL e outro serviço. Para a RTX 4070 de 8 GB, qualquer integração de inferência precisaria respeitar a reserva única de GPU do HX; desempenho não foi medido.
- A [política do projeto](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/SECURITY.md) considera `main` instável e oferece correções somente para a linha oficial mais recente. Esta revisão de um commit não é auditoria de segurança.

## Licença e decisão

O repositório usa [GNU AGPLv3](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/LICENSE).
O HX não possui licença própria definida na raiz. Antes de copiar, adaptar ou
distribuir código, é necessário revisar compatibilidade e obrigações da AGPL;
separar por API não deve ser tratado como dispensa automática dessas obrigações.

Recomendação: aproveitar primeiro os conceitos de cobertura, evidência e reteste
na arquitetura existente, com implementação independente e limites obrigatórios.
Não substituir o HX nem instalar o ARTEX inteiro nesta etapa. Uma prova futura
com ARTEX deve usar versão fixada, dados sintéticos e ambiente separado, após
revisão da licença e dos recursos.
