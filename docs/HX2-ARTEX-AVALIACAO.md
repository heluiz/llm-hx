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

## Aplicação no HX e uso de modelos

Os conceitos de cobertura, vínculo de evidências e reteste foram implementados
independentemente no HX 0.14, sem copiar código ou iniciar ARTEX.

O ARTEX aceita [Ollama e endpoints OpenAI-compatible](https://github.com/BaaRai/ARTEX/blob/f0be3ae51f8c63a89b58095cbf6d7ce041d7d044/agent/provider.go).
Isso permite configurar um endpoint llama.cpp compatível; a combinação específica
com nossos modelos ainda requer prova prática de tool calling, contexto e memória.
Não instala pesos por conta dessa configuração. Dentro de Docker, localhost é o
container: o endereço do servidor no host e a restrição de acesso precisam ser
configurados corretamente, sem publicar a inferência na rede desnecessariamente.

Para esta RTX 4070 de 8 GB, começar com um modelo local e um worker é a opção a
avaliar primeiro, respeitando a reserva de GPU do HX. A compatibilidade de protocolo
não mede a qualidade do planejamento autônomo. Para tarefas mais complexas, comparar
um modelo de API em laboratório pequeno com orçamento explícito antes de adotar;
conteúdo enviado ao provider passa a sair da máquina. Nenhuma API paga foi ativada.

Se “cloud” significava Claude, tanto Claude quanto OpenAI são configurados aqui
por API. [ChatGPT e API têm cobranças separadas](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform).
Em 15/11/2026, [planos Pro/Business elegíveis podem ativar créditos de API](https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions);
Plus não é elegível para esse benefício. A [documentação do Claude](https://support.claude.com/en/articles/9876003-why-is-claude-api-usage-billed-separately-from-my-paid-claude-plan)
também separa os produtos e informa créditos mensais em Max, Ultra e Team. Verificar
elegibilidade, ativação, saldo e limites reais da conta; assinatura não significa
uso irrestrito da API nem login direto da assinatura no ARTEX.

O ARTEX é mais amplo como ferramenta especializada de pentest autônomo, segundo
seus módulos e documentação. O HX tem escopo mais abrangente de central local:
chat, programação, imagem/voz, GPU e laboratório. Essa comparação funcional não é
benchmark nem atestado de confiabilidade do ARTEX.
