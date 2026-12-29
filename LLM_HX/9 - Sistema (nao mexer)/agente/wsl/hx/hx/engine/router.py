"""Roteamento inteligente: classifica a tarefa e decide quem executa.

Critérios: especialidade, complexidade, urgência, necessidade de raciocínio, recursos
disponíveis, custo, privacidade e histórico de desempenho de cada modelo.
Regra de ouro: local primeiro; escala para o orquestrador na nuvem só quando o local
não dá conta (complexidade alta ou falhas repetidas) E a privacidade permite.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from ..security.redact import classify, level_rank

_SPECIALTY_KW: list[tuple[str, tuple[str, ...]]] = [
    ("testes", ("teste", "pytest", "unittest", "cobertura", "test ", "tdd")),
    ("frontend", ("html", "css", "interface", "tela", "react", "vue", "frontend", "botão", "layout", "ui ")),
    ("banco_de_dados", ("sql", "banco de dados", "tabela", "migração", "sqlite", "postgres", "query", "esquema")),
    ("devops", ("docker", "ci/cd", "integração contínua", "pipeline", "deploy", "github actions", "instalador",
                "script de instalação", "kubernetes", "systemd")),
    ("documentacao", ("documenta", "readme", "manual", "tutorial", "guia", "docstring")),
    ("ciberseguranca", ("segurança", "vulnerab", "owasp", "injeção", "xss", "senha", "criptograf", "hardening")),
    ("auditoria", ("auditar", "auditoria", "conferir entrega", "conformidade")),
    ("desempenho", ("desempenho", "performance", "otimiz", "lento", "latência", "benchmark")),
    ("revisao", ("revis", "code review", "analise o código", "analisar o código")),
    ("pesquisa", ("pesquis", "comparar", "levantamento", "estado da arte", "fontes")),
    ("navegador", ("página web", "site", "scraping", "navegador", "baixar página")),
    ("arquivos", ("renomear", "organizar arquivos", "converter arquivos", "pastas")),
    ("terminal", ("terminal", "comando", "shell", "bash")),
    ("backend", ("api", "endpoint", "servidor", "backend", "rota", "fastapi", "flask")),
    ("planejamento", ("planej", "decompor", "dividir em tarefas", "roadmap")),
    ("gestao", ("status do projeto", "cronograma", "kanban", "andamento")),
]

_HARD_KW = ("arquitetura", "refator", "migrar", "concorrência", "distribuído", "criptograf", "otimizar algoritmo",
            "segurança", "protocolo", "race condition", "deadlock", "do zero", "sistema completo", "multiplataforma")
_REASONING_KW = ("por que", "investigar", "depurar", "debug", "causa raiz", "provar", "projetar", "decidir")


@dataclass
class RouteDecision:
    target: str  # local | escalar
    executor: str  # nativo | opencode | claude-local | orquestrador
    agent_id: str
    model: str
    specialty: str
    complexity: int
    privacy: str
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


_NOISE = re.compile(r"(bash\s+verificar\.sh|verificar\.sh|rode os testes|rodar os testes|chame finish|"
                    r"chame a ferramenta finish|use (o|a) terminal para testar)", re.I)
_CODE_FILE = re.compile(r"\b[\w/.-]+\.(py|js|ts|tsx|jsx|go|rs|java|cs|cpp|c|rb|php|kt|swift)\b", re.I)
# pedido de escrever/alterar código (mesmo que mencione testes ou README de passagem)
_PROG_INTENT = re.compile(r"\b(crie|criar|implemente|implementar|adicione|adicionar|acrescente|acrescentar|corrija|"
                          r"corrigir|desenvolva|construa|refatore|escreva)\b[^.\n]{0,80}?\b(m[oó]dulo|fun[cç][aãõ]o|"
                          r"fun[cç][oõ]es|classe|m[eé]todo|script|programa|pacote|cli|api|op[cç][aã]o|"
                          r"[\w/-]+\.(py|js|ts|tsx|go|rs|java|cs|rb|php))", re.I)
# a tarefa é sobre testes em si ("escreva testes para...", "aumente a cobertura")
_TEST_FOCUS = re.compile(r"^\s*(escreva|crie|adicione|aumente|melhore|gere)\s+(os\s+|mais\s+|novos\s+)?"
                         r"(testes|a cobertura)\b|^\s*testes?\b", re.I)


def guess_specialty(text: str, title: str = "") -> str:
    """Pontua palavras-chave (o título pesa 3x). Instruções de verificação não contam."""
    body = _NOISE.sub(" ", text.lower())
    head = _NOISE.sub(" ", title.lower())
    best, score = "programacao", 0
    for spec, kws in _SPECIALTY_KW:
        s = sum(body.count(k) for k in kws) + 3 * sum(head.count(k) for k in kws)
        if s > score:
            best, score = spec, s
    if best in ("terminal", "arquivos") and _CODE_FILE.search(title + " " + text):
        return "programacao"
    if best in ("testes", "documentacao") and _PROG_INTENT.search(f"{title}\n{text}") \
            and not _TEST_FOCUS.search(title or text):
        return "programacao"
    return best


def estimate_complexity(task: dict[str, Any]) -> int:
    text = f"{task.get('title', '')}\n{task.get('spec', '')}".lower()
    c = 2
    if len(text) > 600:
        c += 1
    if len(text) > 2000:
        c += 1
    c += min(2, sum(1 for k in _HARD_KW if k in text))
    if len(task.get("files_scope") or []) > 5:
        c += 1
    if re.search(r"\b(simples|pequen|rápid|só |apenas|renomear|corrigir typo)\b", text):
        c -= 1
    return max(1, min(5, c))


def needs_reasoning(task: dict[str, Any]) -> bool:
    text = f"{task.get('title', '')}\n{task.get('spec', '')}".lower()
    return any(k in text for k in _REASONING_KW)


def wilson_upper(p: float, n: int, z: float = 1.96) -> float:
    """Limite superior de Wilson (95%) para a taxa de sucesso observada p em n execuções."""
    z2 = z * z / n
    return (p + z2 / 2 + z * math.sqrt(p * (1 - p) / n + z2 / (4 * n))) / (1 + z2)


class Router:
    def __init__(self, store, registry, external_available: dict[str, bool] | None = None):
        self.store = store
        self.registry = registry
        self.external_available = external_available or {}

    def classify(self, task: dict[str, Any], project: dict[str, Any] | None) -> dict[str, Any]:
        text = f"{task.get('title', '')}\n{task.get('spec', '')}\n{task.get('acceptance', '')}"
        spec = task.get("specialty") or ""
        if not spec or spec == "auto":
            spec = guess_specialty(text, str(task.get("title", "")))
        complexity = int(task.get("complexity") or 0) or estimate_complexity(task)
        privacy = classify(text, default=(project or {}).get("classification", "interno"))
        if project and level_rank(project.get("classification", "interno")) > level_rank(privacy):
            privacy = project["classification"]
        return {"specialty": spec, "complexity": complexity, "privacy": privacy,
                "reasoning": needs_reasoning(task), "urgent": int(task.get("priority") or 5) <= 2}

    def decide(self, task: dict[str, Any], project: dict[str, Any] | None, agent: dict[str, Any] | None,
               attempt: int = 1, cloud_available: bool = True) -> RouteDecision:
        cls = self.classify(task, project)
        reasons: list[str] = []
        agent_id = (agent or {}).get("id", "programador")
        model_pref = (agent or {}).get("model") or ""
        try:
            _, model = self.registry.resolve(model_pref or None)
        except Exception:  # noqa: BLE001 — sem modelo carregado ainda
            model = model_pref or ""
        perf = self.registry.perf(model) if model else {}
        spec_perf = (perf.get("by_specialty") or {}).get(cls["specialty"], {})
        # veto só quando até a estimativa otimista é ruim. "success" é média móvel com peso 0,3: equivale a
        # umas 6 execuções, por isso o total de execuções não entra na conta
        runs = min(int(spec_perf.get("runs", 0)), 6)
        weak_history = runs >= 5 and wilson_upper(float(spec_perf.get("success", 1.0)), runs) < 0.5
        private = level_rank(cls["privacy"]) >= level_rank("sensivel")

        escalate = False
        if cls["complexity"] >= 5 and cls["reasoning"]:
            escalate, _ = True, reasons.append("complexidade 5 com raciocínio pesado")
        if weak_history:
            escalate, _ = True, reasons.append(f"histórico fraco do modelo em {cls['specialty']} ({spec_perf})")
        max_att = int(task.get("max_attempts") or 3)
        if attempt > max_att:
            escalate, _ = True, reasons.append("tentativas locais esgotadas")
        if escalate and private:
            escalate = False
            reasons.append("privacidade: dados sensíveis ficam no local (sem escalar)")
        if escalate and not cloud_available:
            escalate = False
            reasons.append("nenhum orquestrador na nuvem disponível: segue local")
        if escalate:
            return RouteDecision("escalar", "orquestrador", agent_id, model, cls["specialty"], cls["complexity"],
                                 cls["privacy"], reasons)

        executor = (agent or {}).get("executor") or "nativo"
        if executor == "auto" or executor == "nativo":
            if cls["complexity"] >= 4 and cls["specialty"] in ("programacao", "backend", "frontend", "testes") \
                    and self.external_available.get("opencode"):
                executor = "opencode"
                reasons.append("tarefa de código grande: harness OpenCode com o modelo local")
            else:
                executor = "nativo"
                reasons.append("executor nativo (prompt curto, econômico para modelo local)")
        elif not self.external_available.get(executor, False):
            reasons.append(f"{executor} indisponível: usando executor nativo")
            executor = "nativo"
        if attempt > 1:
            reasons.append(f"tentativa {attempt}: com o retorno da falha anterior")
        return RouteDecision("local", executor, agent_id, model, cls["specialty"], cls["complexity"],
                             cls["privacy"], reasons)
