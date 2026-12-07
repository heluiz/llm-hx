"""Benchmarks A–D com métricas MEDIDAS (nada estimado é apresentado como medido).

A  Codex sozinho          — roda no Windows (hx-bench.ps1), o resultado volta por POST /api/bench/solo
B  Claude Code sozinho    — idem
C  só modelos locais      — orquestrador local planeja, agentes locais executam (dentro da plataforma)
D  nuvem orquestra, local executa — Claude Code ou Codex via MCP delegando aos agentes locais

Em todos os cenários a nota de qualidade vem dos mesmos testes ocultos, rodados como o usuário do
agente na mesma distro (mesmo Python), depois que o cenário termina.
"""

from __future__ import annotations

import asyncio
import json
import platform
import time
from pathlib import Path
from typing import Any

from ..agents.workspace import Workspace
from ..engine import gitops
from ..metrics import current_metrics
from ..store import FINAL_STATES, RUNNING, new_id
from . import suite

MAX_SOLO_FILES = 200
MAX_SOLO_BYTES = 2_000_000
SKIP_PARTS = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", "venv", suite.CHECK_DIR, ".hx"}


class BenchRunner:
    def __init__(self, plat: Any):
        self.plat = plat
        self.cfg = plat.cfg
        self.store = plat.store
        self.engine = plat.engine
        self.job: dict[str, Any] = {}
        self._task: asyncio.Task | None = None

    # ------------------------------------------------------------------ preparação e conferência
    async def _prepare(self, scenario: str, task: dict) -> dict:
        name = f"bench-{scenario.lower()}-{task['id']}-{time.strftime('%Y%m%d-%H%M%S')}"
        project = await self.engine.create_project(name, task["pedido"], "interno", orchestrator="benchmark")
        root = Path(project["path"])
        ws = Workspace(root, self.engine.sandbox)
        for rel, content in task["arquivos"].items():
            await ws.write(rel, content)
        await gitops.checkpoint(root, "bench: arquivos iniciais")
        return project

    async def check(self, project: dict, task: dict) -> dict:
        """Coloca os testes ocultos e roda (como o agente). Também roda os testes do próprio projeto."""
        root = Path(project["path"])
        ws = Workspace(root, self.engine.sandbox)
        for rel, content in task["ocultos"].items():
            await ws.write(f"{suite.CHECK_DIR}/{rel}", content)
        sb = self.engine.sandbox
        hidden = await sb.shell(suite.HIDDEN_CMD, root, timeout=300, label="bench")
        visible = await sb.shell(suite.VISIBLE_CMD, root, timeout=300, label="bench")
        return {
            "passed": hidden.exit_code == 0,
            "hidden_tail": hidden.output.strip().splitlines()[-1:] if hidden.output.strip() else [],
            # código 5 do pytest = nenhum teste do próprio projeto
            "visible_passed": None if visible.exit_code == 5 else visible.exit_code == 0,
            "visible_tail": visible.output.strip().splitlines()[-1:] if visible.output.strip() else [],
        }

    def _hardware(self) -> dict:
        m = current_metrics(self.plat.bridge)
        inv = getattr(self.plat.bridge, "inventory", None) or {}
        models = [x["id"] for x in self.plat.registry.list() if x.get("status") in ("carregado", "disponivel")][:4]
        return {"origem": m.get("source"), "cpu": inv.get("cpu") or platform.processor() or platform.machine(),
                "ram_gb": inv.get("ram_gb") or m.get("ram_total_gb"),
                "gpus": [g.get("name") for g in (m.get("gpus") or []) if isinstance(g, dict)],
                "modelos_locais": models}

    def _project_stats(self, project_id: str) -> dict:
        tasks = self.store.list_tasks(project_id)
        approvals = [a for a in self.store.list_approvals(None) if a.get("project_id") == project_id]
        return {"tasks": len(tasks), "attempts": sum(int(t.get("attempts") or 0) for t in tasks),
                "failures": sum(1 for t in tasks if t["status"] in ("falhou", "bloqueada")),
                "interventions": len(approvals)}

    def _executor_model(self, project_id: str) -> str:
        # uso dos agentes (tem tarefa); o do orquestrador local fica de fora
        for extra in ("AND task_id IS NOT NULL AND task_id != ''", ""):
            rows = self.store.q("SELECT model, SUM(output_tokens) o FROM usage WHERE project_id=? AND source!='cloud' "
                                f"{extra} GROUP BY model ORDER BY o DESC LIMIT 1", (project_id,))  # nosec B608
            if rows and rows[0]["model"]:
                return rows[0]["model"]
        return ""

    def _save(self, row: dict) -> dict:
        row = {"id": new_id("bch"), "ts": time.time(), "job": self.job.get("id", ""), **row}
        self.store.add_bench_result(row)
        return row

    # ------------------------------------------------------------------ cenários C e D (dentro da plataforma)
    async def run_orchestrated(self, scenario: str, task: dict, orchestrator: str, timeout_s: float) -> dict:
        project = await self._prepare(scenario, task)
        t0 = time.monotonic()
        started = await self.plat.orch.start(task["pedido"], project["id"], orchestrator=orchestrator)
        run_id = started["run_id"]
        status, errors = "tempo", ""
        while time.monotonic() - t0 < timeout_s:
            run = self.store.get_orch_run(run_id) or {}
            if run.get("status") not in (RUNNING, None):
                status = run["status"]
                errors = (run.get("error") or "")[-1500:]
                break
            await asyncio.sleep(2)
        else:
            await self.plat.orch.cancel(run_id)
        # tarefas delegadas que ainda estejam rodando terminam (ou o tempo acaba)
        while time.monotonic() - t0 < timeout_s:
            open_tasks = [t for t in self.store.list_tasks(project["id"]) if t["status"] not in FINAL_STATES
                          and t["status"] not in ("revisao", "bloqueada")]
            if not open_tasks:
                break
            await asyncio.sleep(2)
        seconds = time.monotonic() - t0
        # o que sobrou (tempo esgotado) é cancelado: só conta o que foi entregue e commitado, e a fila
        # fica livre para a próxima tarefa do benchmark
        for t in self.store.list_tasks(project["id"]):
            if t["status"] not in FINAL_STATES:
                try:
                    self.engine.cancel(t["id"], "benchmark: tempo esgotado", by="benchmark")
                except ValueError:
                    pass
        end = time.monotonic() + 90
        while time.monotonic() < end and any(t["status"] == RUNNING for t in self.store.list_tasks(project["id"])):
            await asyncio.sleep(1)
        run = self.store.get_orch_run(run_id) or {}
        usage = self.store.usage_summary(project["id"])
        chk = await self.check(project, task)
        orch_used = run.get("orchestrator") or orchestrator
        # o que aconteceu com cada tarefa: explica um "falhou" sem precisar abrir o projeto
        tarefas = self.store.list_tasks(project["id"])
        resumo_tarefas = [{"titulo": t["title"][:120], "status": t["status"], "agente": t.get("assigned_agent") or "",
                           "tentativas": int(t.get("attempts") or 0), "revisao": t.get("review_status") or "",
                           "erro": (t.get("error") or "")[:300]} for t in tarefas]
        agentes_executaram = any(self.store.list_runs(t["id"], 1) for t in tarefas)
        if scenario == "C" and status == "concluida" and not agentes_executaram:
            status = "sem execução"  # o orquestrador local terminou sem nenhum agente trabalhar: não foi tentativa
        return self._save({
            "scenario": scenario, "task": task["id"], "orchestrator": orch_used,
            "executor_model": self._executor_model(project["id"]), "project_id": project["id"], "status": status,
            "seconds": round(seconds, 1),
            "cloud_input": usage["cloud"]["input"], "cloud_output": usage["cloud"]["output"],
            "cloud_cached": usage["cloud"]["cached"], "cost_usd": round(usage["cloud"]["cost_usd"], 4),
            "cost_kind": self._cost_kind(project["id"]),
            "local_input": usage["local"]["input"], "local_output": usage["local"]["output"],
            "passed": chk["passed"], "visible_passed": chk["visible_passed"], **self._project_stats(project["id"]),
            "errors": errors, "hardware": self._hardware(),
            "notes": {"ocultos": chk["hidden_tail"], "visiveis": chk["visible_tail"], "run": run_id,
                      "tarefas": resumo_tarefas, "agentes_executaram": agentes_executaram},
        })

    def _cost_kind(self, project_id: str) -> str:
        rows = self.store.q("SELECT DISTINCT estimated FROM usage WHERE project_id=? AND source='cloud'", (project_id,))
        kinds = {int(r["estimated"]) for r in rows}
        if not kinds:
            return "sem uso da nuvem"
        return "estimado pela tabela de preços" if kinds == {1} else ("informado pelo CLI" if kinds == {0} else "misto")

    # ------------------------------------------------------------------ cenários A e B (vindos do Windows)
    async def ingest_solo(self, payload: dict) -> dict:
        scenario = str(payload.get("scenario", "")).upper()
        if scenario not in ("A", "B"):
            raise ValueError("cenário deve ser A (Codex sozinho) ou B (Claude Code sozinho)")
        task = suite.get(str(payload.get("task", "")))
        files = payload.get("files") or {}
        if not isinstance(files, dict) or len(files) > MAX_SOLO_FILES:
            raise ValueError("arquivos inválidos")
        total = sum(len(str(v).encode("utf-8")) for v in files.values())
        if total > MAX_SOLO_BYTES:
            raise ValueError("arquivos grandes demais para o benchmark")
        project = await self._prepare(scenario, task)
        ws = Workspace(Path(project["path"]), self.engine.sandbox)
        written, skipped = 0, []
        for rel, content in files.items():
            rel = str(rel).replace("\\", "/").lstrip("/")
            if not rel or any(part in SKIP_PARTS for part in rel.split("/")) or not isinstance(content, str):
                skipped.append(rel)
                continue
            try:
                await ws.write(rel, content)  # a jaula do fsops recusa caminhos fora do projeto
                written += 1
            except PermissionError:
                skipped.append(rel)
        await gitops.checkpoint(Path(project["path"]), f"bench: resultado do cenário {scenario}")
        chk = await self.check(project, task)
        usage = payload.get("usage") or {}
        cin, cout = int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
        cached = int(usage.get("cached_tokens") or 0)
        cost = usage.get("cost_usd")
        cost_kind = "informado pelo CLI"
        if cost is None:
            price = self.cfg.pricing.get("codex" if scenario == "A" else "claude", {})
            cost = ((cin - cached) * price.get("input", 0) + cached * price.get("cached", 0)
                    + cout * price.get("output", 0)) / 1e6
            cost_kind = "estimado pela tabela de preços"
        exit_code = payload.get("exit_code")
        return self._save({
            "scenario": scenario, "task": task["id"], "orchestrator": "codex" if scenario == "A" else "claude",
            "executor_model": str(payload.get("model") or ""), "project_id": project["id"],
            "status": "concluida" if exit_code == 0 else f"saida {exit_code}",
            "seconds": round(float(payload.get("seconds") or 0), 1),
            "cloud_input": cin, "cloud_output": cout, "cloud_cached": cached, "cost_usd": round(float(cost), 4),
            "cost_kind": cost_kind, "local_input": 0, "local_output": 0,
            "passed": chk["passed"], "visible_passed": chk["visible_passed"],
            "tasks": 1, "attempts": int(payload.get("turns") or 0), "failures": 0 if exit_code == 0 else 1,
            "interventions": 0, "errors": str(payload.get("error") or "")[-1500:],
            "hardware": payload.get("hardware") or {},
            "notes": {"ocultos": chk["hidden_tail"], "visiveis": chk["visible_tail"], "arquivos": written,
                      "ignorados": skipped[:20], "ambiente": payload.get("environment") or {}},
        })

    # ------------------------------------------------------------------ trabalho em segundo plano
    def start(self, scenarios: list[str], task_ids: list[str] | None, orchestrator: str = "claude",
              timeout_s: float = 2400) -> dict:
        if self._task and not self._task.done():
            raise RuntimeError("já existe um benchmark rodando")
        bad = [s for s in scenarios if s not in ("C", "D")]
        if bad:
            raise ValueError("pela plataforma rodam os cenários C e D; A e B rodam no Windows (hx-bench.ps1)")
        tasks = suite.select(task_ids)  # ids e/ou grupos (pequenas, grandes, todas); vazio = as pequenas
        self.job = {"id": new_id("job"), "inicio": time.time(), "cenarios": scenarios, "tarefas": [t["id"] for t in tasks],
                    "orquestrador": orchestrator, "feitos": [], "atual": None, "estado": "executando", "erro": ""}
        self._task = asyncio.create_task(self._run_all(scenarios, tasks, orchestrator, timeout_s))
        return dict(self.job)

    async def _run_all(self, scenarios: list[str], tasks: list[dict], orchestrator: str, timeout_s: float) -> None:
        try:
            for scenario in scenarios:
                orch = "local" if scenario == "C" else orchestrator
                for task in tasks:
                    self.job["atual"] = f"{scenario}/{task['id']}"
                    self.plat.bus.publish("benchmark", f"cenário {scenario} ({orch}) — {task['id']}")
                    row = await self.run_orchestrated(scenario, task, orch, timeout_s)
                    self.job["feitos"].append(row["id"])
            self.job["estado"] = "concluido"
        except asyncio.CancelledError:
            self.job["estado"] = "cancelado"
            raise
        except Exception as exc:  # noqa: BLE001
            self.job["estado"] = "erro"
            self.job["erro"] = str(exc)
            self.plat.bus.publish("benchmark", f"erro no benchmark: {exc}", "error")
        finally:
            self.job["atual"] = None
            self.job["fim"] = time.time()

    def cancel(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()

    def status(self) -> dict:
        return {"job": dict(self.job), "resultados": self.store.list_bench_results(200)}

    # ------------------------------------------------------------------ relatório
    def report(self) -> dict:
        rows = self.store.list_bench_results(500)
        # vale a rodada mais recente de cada tarefa: refazer um cenário substitui a rodada anterior
        latest: dict[tuple[str, str, str], dict] = {}
        for r in rows:  # mais recentes primeiro
            latest.setdefault((r["scenario"], r["task"], r["orchestrator"] or ""), r)
        rows = list(latest.values())
        # tarefas pequenas e grandes não se misturam: cada grupo tem a sua tabela
        resumo: list[dict] = []
        lines: list[str] = []
        for gid in ("pequena", "grande", "outra"):
            rs = [r for r in rows if suite.grupo_de(r["task"]) == gid]
            if not rs and not (gid == "pequena" and not rows):
                continue
            parte = _resumo(rs)
            for s in parte:
                s["grupo"], s["grupo_nome"] = gid, suite.NOMES_GRUPOS[gid]
            resumo += parte
            tarefas = suite.ids_do_grupo(gid) or sorted({r["task"] for r in rs})
            lines += [f"### {suite.NOMES_GRUPOS[gid]} ({', '.join(tarefas)})", "", *_tabela(parte), ""]
        lines += ["Cada linha usa a rodada mais recente de cada tarefa. A entrada da nuvem inclui a parte lida do "
                  "cache (a releitura do contexto), mais barata que a entrada nova."]
        return {"resumo": resumo, "markdown": "\n".join(lines), "resultados": rows}


NOMES = {"A": "Codex sozinho", "B": "Claude Code sozinho", "C": "Somente modelos locais",
         "D": "Nuvem orquestra, local executa"}
ORQ = {"claude": "Claude Code", "codex": "Codex", "opencode": "OpenCode", "local": "orquestrador local"}


def _resumo(rows: list[dict]) -> list[dict]:
    by: dict[str, list[dict]] = {}
    for r in rows:  # o D é separado por orquestrador (Claude e Codex não se misturam)
        key = f"D:{r['orchestrator'] or '?'}" if r["scenario"] == "D" else r["scenario"]
        by.setdefault(key, []).append(r)
    resumo = []
    for key in ["A", "B", "C"] + (sorted(k for k in by if k.startswith("D:")) or ["D"]):
        sc = key[0]
        nome = f"{ORQ.get(key[2:], key[2:])} orquestra, local executa" if key.startswith("D:") else NOMES[sc]
        rs = by.get(key, [])
        if not rs:
            resumo.append({"cenario": sc, "nome": nome, "execucoes": 0})
            continue
        n = len(rs)
        resumo.append({
            "cenario": sc, "nome": nome, "execucoes": n,
            "aprovadas_nos_testes_ocultos": sum(1 for r in rs if r["passed"]),
            "segundos_medio": round(sum(r["seconds"] for r in rs) / n, 1),
            "tokens_nuvem_total": sum(r["cloud_input"] + r["cloud_output"] for r in rs),
            "tokens_nuvem_entrada": sum(r["cloud_input"] for r in rs),
            "tokens_nuvem_cache": sum(r["cloud_cached"] or 0 for r in rs),
            "tokens_nuvem_saida": sum(r["cloud_output"] for r in rs),
            "tokens_locais_total": sum(r["local_input"] + r["local_output"] for r in rs),
            "custo_usd_total": round(sum(r["cost_usd"] for r in rs), 4),
            "tipos_de_custo": sorted({r["cost_kind"] for r in rs}),
            "intervencoes": sum(r["interventions"] for r in rs),
        })
    return resumo


def _tabela(resumo: list[dict]) -> list[str]:
    lines = ["| Cenário | Execuções | Testes ocultos OK | Tempo médio (s) | Tokens nuvem (entrada/saída) | "
             "Entrada em cache | Tokens locais | Custo nuvem (US$) | Intervenções |",
             "|---|---|---|---|---|---|---|---|---|"]
    for s in resumo:
        if not s["execucoes"]:
            lines.append(f"| {s['cenario']} — {s['nome']} | 0 | não executado | — | — | — | — | — | — |")
            continue
        lines.append(
            f"| {s['cenario']} — {s['nome']} | {s['execucoes']} | {s['aprovadas_nos_testes_ocultos']}/{s['execucoes']} | "
            f"{s['segundos_medio']} | {_n(s['tokens_nuvem_entrada'])} / {_n(s['tokens_nuvem_saida'])} | "
            f"{_n(s['tokens_nuvem_cache'])} | {_n(s['tokens_locais_total'])} | "
            f"{s['custo_usd_total']} ({'; '.join(s['tipos_de_custo'])}) | {s['intervencoes']} |")
    return lines


def _n(x: int) -> str:
    return f"{int(x):,}".replace(",", ".")


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str)
