# LLM-HX — Plataforma Híbrida de Orquestração Multiagentes

A nuvem pensa, o local trabalha. Claude Code e Codex (pelos CLIs oficiais, com as assinaturas já logadas)
planejam, distribuem, supervisionam e revisam; os agentes locais (modelo no llama.cpp, dentro da distro
isolada `AgenteHX`) fazem a maior parte do trabalho operacional. O estado de cada projeto fica na
plataforma, então dá para trocar de orquestrador sem perder contexto.

**Começar:** `LLM_HX/5 - Plataforma Hibrida/1-ABRIR-LLM-HX.bat` (guia: `COMO-USAR.txt` da mesma pasta).

| Documento | Conteúdo |
|---|---|
| [01-diagnostico.md](01-diagnostico.md) | Ambiente, repositório existente, o que foi preservado, pontos de atenção |
| [02-pesquisa-e-matriz.md](02-pesquisa-e-matriz.md) | Os 22 projetos pesquisados, matriz comparativa com evidências e a decisão de reaproveitamento |
| [03-arquitetura.md](03-arquitetura.md) | Componentes, fluxos, CLI × MCP × API, ferramentas MCP, ciclo autônomo, limites, memória, nós distribuídos |
| [04-seguranca.md](04-seguranca.md) | Modelo de ameaças, separação de privilégios, controles e os testes executados |
| [05-modelos-e-benchmarks.md](05-modelos-e-benchmarks.md) | Modelos para 8 GB de VRAM, metodologia dos cenários A–D e resultados |
| [06-operacao.md](06-operacao.md) | Instalação, uso diário, onde ficam as coisas, problemas comuns |
| [07-orca.md](07-orca.md) | Orca: central de agentes, escolha do agente, trava de recursos |
| [adr/](adr/) | Decisões de arquitetura (ADR-001 a ADR-010) |
| [PROGRESSO.md](PROGRESSO.md) | Registro persistente do andamento: o que está pronto, testado e pendente |

**Código:** `LLM_HX/9 - Sistema (nao mexer)/agente/wsl/hx` (Python 3.12, ~7 mil linhas, testes em `tests/`).
Scripts do Windows em `LLM_HX/9 - Sistema (nao mexer)/agente/hx-*.ps1`.

**Rodar os testes (Linux/WSL, modo de desenvolvimento):**

```bash
cd "LLM_HX/9 - Sistema (nao mexer)/agente/wsl/hx"
python3 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.lock && .venv/bin/pip install "pytest==9.2.0" "pytest-asyncio==1.5.0"
.venv/bin/python -m pytest -q          # os testes "ao vivo" rodam se houver um llama-server em 127.0.0.1:8090
```
