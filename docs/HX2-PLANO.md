# LLM-HX 2.0 — implementação por fases

## Decisão de arquitetura

Evoluir o kit existente. Manter llama.cpp/CUDA no Windows e OpenCode no AgenteHX.
Uma camada de supervisão Windows atende apenas em loopback e se comunica com
o agente por comandos fixos, sem dar a ele acesso geral ao host. A interface
consome APIs locais; ferramentas anunciam apenas o esquema necessário à tarefa.
Compartilhar uma GPU por vez, com reserva de recursos e pausa do pregão.

Primeiro incremento: Node já instalado, sem pacotes externos, para painel somente
leitura. Evita instalar uma segunda infraestrutura durante a auditoria. React e
FastAPI permanecem candidatos à interface e API definitivas; PostgreSQL fica para
a fase de histórico multiagente, quando houver migrações, backup e autenticação.

## Entregas e critérios de aceite

| Fase | Entrega | Aceite |
|---|---|---|
| 0 | Inventário, comparação, backup e diagnóstico | Hashes, estado observado e limitações documentados; nenhum peso excluído |
| 1 | Painel local de observabilidade | CPU/RAM/GPU/VRAM e catálogo reais, estados indisponíveis explícitos, somente loopback, testes de acesso e falha de coleta |
| 2 | Avaliação de modelos | Mesmos prompts e parâmetros registrados; medir tokens/s, pico RAM/VRAM, testes de código, raciocínio e argumentos de ferramentas; não executar código de resposta fora de sandbox |
| 3 | Chat e supervisor | Streaming local, fila de GPU, modelo escolhido, limites de contexto, pausa do pregão, cancelamento e recuperação após reinício |
| 4 | HX Developer | Adaptar loop existente; tarefas e eventos persistentes, validação, revisão e checkpoints; projeto demonstrativo concluído com testes |
| 5 | Ponte Windows e navegador | Ações nomeadas com escopo e confirmação de destruição; Playwright com perfil isolado; testes negativos de acesso a credenciais e diretórios |
| 6 | Histórico e interface completa | React/API se justificados, PostgreSQL com migrações, projetos/conversas/execuções e notificações; restaurar backup em teste |
| 7 | HX Security | Escopo e evidência de autorização por trabalho, ações passivas primeiro; adaptadores das ferramentas já disponíveis, relatórios HTML/PDF e reteste |
| 8 | HX Cyberlab e Professor | VMs isoladas, snapshots, egress controlado, aulas e exercícios com dados sintéticos; nunca executar malware no host |
| 9 | Qualificação | Testes ponta a ponta, auditoria da própria plataforma, limites de recursos, documentação e recuperação de falhas |

Cada fase depende da anterior validada. Instalar ferramentas grandes apenas quando
seu adaptador e o caso de uso estiverem definidos. Testes intrusivos, exclusões e
ações destrutivas aguardam autorização específica; diagnóstico não concede escopo
de pentest para redes externas.

## Próximas tarefas pequenas

- [x] Matriz inicial repetível com casos de raciocínio, programação estática e tool calling; correção automática sem executar respostas.
- [x] Avaliação de geração de código nos oito modelos, sandbox e três repetições por tarefa.
- [x] Supervisor de sessão com estados, processo próprio, cancelamento e recuperação de identidade.
- [x] Reserva exclusiva compartilhada com lançadores de texto e agente.
- [x] Coordenar atalhos de imagem/voz e fila FIFO limitada de desenvolvimento.
- [x] Chat via API local com streaming, limites de tokens e cancelamento.
- [x] Fila de chat e histórico local por pedido, com supervisor de sessão.
- [x] Recuperação após queda para reservas com identidade comprovada, preservando checkpoints de chat.
- [x] Reabertura de conversas concluídas e interrompidas na interface.
- [x] Integração das travas com os lançadores legados de texto e agente.
- [x] Persistir tarefas/execuções e registrar aprovação de edição, verificação e Git local por projeto.
- [x] Testar conclusão, cancelamento e retomada do agente com projeto demonstrativo e servidor local.
- [x] Security inicial: triagem AST de Python com escopo, cobertura, evidências e HTML.
- [x] Professor inicial: aulas, exercícios/progresso e SQL/integridade sintéticos.
- [ ] Ponte Windows/navegador e ferramentas MCP com permissões verificáveis.
- [x] Ponte Windows inicial: exportações sem sobrescrita, Explorer/Notepad, chave privada e aprovação por operação.
- [x] Pesquisa Playwright em páginas públicas exatas, perfil descartável e MCP de leitura por rodada.
- [x] Terminal inicial por projeto: somente leitura, sem rede, limites, histórico privado e interrupção.
- [ ] Formulários e catálogo genérico MCP com concessões próprias.
- [x] Catálogo dos adaptadores existentes, políticas por projeto e MCP de página/documento/auditoria.
- [x] Inventário TCP privado limitado, reteste estático e relatórios HTML/PDF.
- [x] Backup do estado e restauração conferida em diretório novo.
- [x] Navegação por objetivo e guias de uso, resultados e limites em vinte áreas.
- [x] Notificações locais, preferências da interface e consulta privada dos limites operacionais.
- [x] VM própria sem rede, testes sintéticos e restauração de snapshot comprovada.
- [x] Auditoria web/API limitada, serviços/versões, CPE/NVD e validação HTTP/SQLi sintética.
- [x] Cobertura por verificação, fontes/vínculos por hash e vereditos de reteste com controles.
- [x] Bearer com DPAPI e matriz de acesso declarada, duas contas/dois objetos, reteste limitado.
- [ ] Security profissional: adaptadores, ativos, CVEs, validação/reteste e PDF.
- [ ] Cyberlab avançado: VMs, snapshots e análise de amostras isoladas.

Estado 0.15: fase 4 com fila limitada e MCP de leitura/auditoria por trabalho;
painel com notificações e preferências locais.
Fase 5 parcial: documentos Windows e leitura pública com Playwright possuem
autorizações delimitadas; terminal offline disponível, interações gerais ainda faltam. As entregas
de 7/8 continuam delimitadas: inventário autorizado e VM sintética sem rede.
Bearer e matriz de acesso declarada estão disponíveis. Ainda faltam autenticação
por sessão/formulários e exploração genérica, análise avançada, automação geral, isolamento
Unix por projeto do Developer, configuração avançada de execução e migração de histórico para PostgreSQL.

## Revisão independente — prioridade atual

Revisão 0.16–0.18 entregue e validada: abertura/acesso, chat com sessão reutilizada,
contexto e histórico, isolamento por execução do Developer, erros seguros e projeto
compartilhado na interface. Propostas de separar cadastro do WSL, nome/SNI/CA, índice
de histórico e redesenho em hubs têm decisões explícitas na triagem independente;
não foram confundidas com falhas comprovadas ou aplicadas como migrações silenciosas.
