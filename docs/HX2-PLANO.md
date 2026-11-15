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
- [ ] Avaliação mais ampla de geração de código com testes em sandbox e múltiplas repetições.
- [ ] Supervisor: estado idle/loading/running/pausing/stopping/error, com PID próprio.
- [ ] Fila e lock exclusivo da GPU compatíveis com os lançadores existentes.
- [x] Chat via API local com streaming, limites de tokens e cancelamento.
- [x] Fila de chat e histórico local por pedido, com supervisor de sessão.
- [x] Recuperação após queda para reservas com identidade comprovada, preservando checkpoints de chat.
- [x] Reabertura de conversas concluídas e interrompidas na interface.
- [ ] Integração das travas com os lançadores legados e retomada da fila de tarefas de desenvolvimento.
- [ ] Persistir tarefas/eventos e registrar aprovação por ação e projeto.
- [ ] Testar retomada do agente com projeto descartável e servidor local.
- [ ] Só depois liberar ações Windows, Security e Cyberlab em incrementos separados.
