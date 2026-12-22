"""Gerente de orquestradores: escolha (principal/secundário/contingência/revisor), cadeia de
contingência quando um atinge o limite ou cai, passagem de estado entre eles, orçamento de
tokens da nuvem e contabilidade (medido quando a CLI informa; estimado quando não)."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

from ..config import Config
from ..engine.engine import Engine
from ..events import EventBus
from ..hostbridge import HostBridge
from ..llm.profiles import model_profile
from ..llm.registry import prior_for
from ..store import RUNNING, Store
from ..tools_api import ORCHESTRATOR_GUIDE, HxTools
from .base import HostRunner, LocalRunner, OrchResult, Orchestrator
from .cli import ClaudeCodeOrchestrator, CodexOrchestrator, OpenCodeOrchestrator
from .local import LocalOrchestrator, LocalToolLoopOrchestrator, ToolLoopOrchestrator

# pedido a um orquestrador local com o servidor do modelo desligado (pausa do pregão, PAUSADO): espera
WAITING_MODEL = "aguardando_modelo"

ROLE_REVIEW = """Você é o REVISOR do LLM-HX. Revise a entrega da tarefa {task_id} (use hx_task_result e,
se precisar, hx_get_diff). Confira o pedido, os critérios de aceite e os testes. Termine chamando
hx_review_task com approve=true, ou approve=false e um retorno objetivo do que corrigir."""


class _AutoRunner:
    """Usa a CLI do Windows (ponte) se existir; senão, a do próprio Linux."""

    def __init__(self, host: HostRunner, local: LocalRunner):
        self.host, self.local = host, local
        self.where = "?"

    async def pick(self, binary: str):
        ok, _ = await self.host.available(binary)
        if ok:
            return self.host
        return self.local

    async def available(self, binary: str) -> tuple[bool, str]:
        ok, why = await self.host.available(binary)
        if ok:
            self.where = "windows"
            return True, f"Windows: {why}"
        ok2, why2 = await self.local.available(binary)
        self.where = "linux" if ok2 else "?"
        return (True, f"Linux: {why2}") if ok2 else (False, f"{why}; {why2}")

    async def run(self, argv, stdin_text, env, files, on_line, timeout, cancel):
        runner = await self.pick(argv[0])
        return await runner.run(argv, stdin_text, env, files, on_line, timeout, cancel)


class OrchestratorManager:
    def __init__(self, cfg: Config, store: Store, bus: EventBus, engine: Engine, tools: HxTools,
                 bridge: HostBridge, api_token: str):
        self.cfg = cfg
        self.store = store
        self.bus = bus
        self.engine = engine
        self.tools = tools
        self.bridge = bridge
        self.mcp_url = f"http://127.0.0.1:{cfg.port}/mcp"
        runner = _AutoRunner(HostRunner(bridge), LocalRunner(cfg.scratch_dir))
        ext = cfg.extra.get("orchestrators", {}) if isinstance(cfg.extra.get("orchestrators"), dict) else {}
        self.orchestrators: dict[str, Orchestrator] = {
            "claude": ClaudeCodeOrchestrator(runner, self.mcp_url, api_token, ext.get("claude", {}).get("model", ""),
                                             ext.get("claude", {}).get("extra_args", [])),
            "codex": CodexOrchestrator(runner, self.mcp_url, api_token, ext.get("codex", {}).get("model", ""),
                                       ext.get("codex", {}).get("extra_args", [])),
            "opencode": OpenCodeOrchestrator(runner, self.mcp_url, api_token, ext.get("opencode", {}).get("model", "")),
            "local": LocalOrchestrator(tools),
            "local-ferramentas": LocalToolLoopOrchestrator(tools),
        }
        api = ext.get("api", {})
        if api.get("base_url") and api.get("model"):
            self.orchestrators["api"] = ToolLoopOrchestrator(tools, api["base_url"], api.get("api_key", ""), api["model"],
                                                             api.get("source", "cloud"))
        self._runs: dict[str, asyncio.Task] = {}
        self._cancels: dict[str, asyncio.Event] = {}
        self._avail_cache: tuple[float, dict[str, Any]] = (0.0, {})
        # só conta orquestrador DE NUVEM (o local com ferramentas também roda na máquina)
        engine.cloud_available = lambda: any(v.get("available") and v.get("source") != "local"
                                             for v in self._avail_cache[1].values())
        engine.on_emergency.append(self.kill_all)
        engine.pause_reason = self.pause_reason
        tools.orchestrators = self

    def recover(self) -> int:
        """Execuções de orquestrador que estavam rodando quando a plataforma caiu: o processo
        morreu junto. As tarefas que ele criou continuam na fila do motor; o usuário retoma
        mandando outra mensagem (o orquestrador recebe o estado do projeto)."""
        n = 0
        for r in self.store.list_orch_runs(None, 500):
            if r["status"] in (RUNNING, WAITING_MODEL):
                self.store.update_orch_run(r["id"], status="interrompida", finished_at=time.time(),
                                           error="interrompida (reinício da plataforma); mande 'continue' para retomar")
                self.bus.publish("orquestrador", f"execução {r['id']} interrompida pelo reinício — as tarefas seguem na fila",
                                 "warn", r["project_id"], data={"run": r["id"], "resposta": ""})
                n += 1
        return n

    def pause_reason(self) -> str:
        """Por que o servidor do modelo está desligado de propósito, segundo a ponte do Windows
        ("pausa do pregao (volta as 13:30)", "pausado por voce"...). Vazio se a ponte não sabe."""
        m = self.bridge.metrics or {}
        if time.time() - self.bridge.metrics_at > 30:
            return ""
        return str(m.get("llama_pausa") or "")

    async def _wait_local_model(self, run_id: str, project: dict, orch_name: str, cancel: asyncio.Event) -> str:
        """O servidor do modelo está fora do ar: o pedido espera (como as tarefas na fila) em vez de falhar e
        passar para o próximo da cadeia. Devolve ok | cancelado | tempo."""
        why = self.pause_reason() or "desligado, pausado ou com a janela 1-LIGAR-SERVIDOR fechada"
        msg = (f"servidor do modelo local fora do ar ({why}): o pedido para {orch_name} espera e começa "
               "sozinho quando ele voltar")
        self.store.update_orch_run(run_id, status=WAITING_MODEL, result=msg)
        self.bus.publish("orquestrador", msg, "warn", project["id"], data={"run": run_id})
        ok = await self.engine.registry.wait_ready(
            cancel, float(self.cfg.extra.get("orchestrator_wait_model_s", 12 * 3600)),
            float(self.cfg.extra.get("orchestrator_wait_poll_s", 20)))
        if cancel.is_set():
            return "cancelado"
        if not ok:
            return "tempo"
        self.store.update_orch_run(run_id, status=RUNNING, result="")
        self.bus.publish("orquestrador", f"servidor do modelo local de volta: {orch_name} começando", "info",
                         project["id"], data={"run": run_id})
        return "ok"

    # ------------------------------------------------------------------ escolha
    def roles(self) -> dict[str, str]:
        o = self.cfg.orchestration
        return {"primary": self.store.get_setting("orq.primary", o.primary),
                "secondary": self.store.get_setting("orq.secondary", o.secondary),
                "fallback": self.store.get_setting("orq.fallback", o.fallback),
                "reviewer": self.store.get_setting("orq.reviewer", o.reviewer)}

    def set_roles(self, **roles: str) -> dict[str, str]:
        for k, v in roles.items():
            if k in ("primary", "secondary", "fallback", "reviewer") and (v in self.orchestrators or v in ("", "nenhum")):
                self.store.set_setting(f"orq.{k}", v)
        return self.roles()

    def chain(self, first: str | None = None) -> list[str]:
        r = self.roles()
        seq = [first, r["primary"], r["secondary"], r["fallback"]]
        out: list[str] = []
        for s in seq:
            if s and s in self.orchestrators and s not in out:
                out.append(s)
        return out

    async def availability(self, force: bool = False) -> dict[str, Any]:
        ts, cache = self._avail_cache
        if not force and time.time() - ts < 15 and cache:
            return cache
        out = {}
        for oid, o in self.orchestrators.items():
            try:
                ok, why = await o.available()
            except Exception as exc:  # noqa: BLE001
                ok, why = False, str(exc)
            out[oid] = {"id": oid, "name": o.name, "available": ok, "detail": why, "source": o.source}
        self._avail_cache = (time.time(), out)
        return out

    # ------------------------------------------------------------------ execução
    def _executor_note(self) -> str:
        """Quem executa agora (o orquestrador ajusta o tamanho das tarefas ao modelo local)."""
        reg = self.engine.registry
        try:
            _ep, model = reg.resolve(None)
        except Exception:  # noqa: BLE001 - servidor desligado
            return "Agentes locais: o servidor do modelo está desligado agora (as tarefas esperam na fila até ele voltar)."
        info = reg.models.get(model)
        prior = info.prior if info and info.prior else prior_for(model)
        prof = model_profile(model)
        vision = "sim" if info and info.vision else "não"
        ctx = info.context if info and info.context else 0
        tip = ("pode delegar tarefas médias (várias mudanças relacionadas numa tarefa só: menos idas e voltas)"
               if float(prior.get("tools", 0.6)) >= 0.85 else
               "prefira tarefas pequenas, com arquivos e comportamento exatos")
        fam = prior.get("family") or prof.label
        return (f"Agentes locais agora: {model} ({fam}), contexto {ctx or '?'} tokens, enxerga imagens: {vision}; "
                f"{tip}.")

    def _prompt(self, message: str, project: dict | None, handoff_from: str = "", reason: str = "") -> str:
        parts = [ORCHESTRATOR_GUIDE, self._executor_note()]
        if project:
            parts.append(f"Projeto: {project['name']} (id {project['id']}, classificação {project['classification']}).")
            note = self.engine.attachments.orchestrator_note(self.engine.attachments.list(project["id"]), project)
            if note:
                parts.append(note)
        if handoff_from:
            snap = json.dumps(self.engine.snapshot(project["id"], 8000), ensure_ascii=False) if project else "{}"
            parts.append(f"CONTINUAÇÃO: o orquestrador anterior ({handoff_from}) parou: {reason}. "
                         f"Retome do estado abaixo sem refazer o que já foi concluído.\n{snap}")
        elif project:
            # o estado vai junto do pedido: poupa a ida e volta do hx_resume_project
            snap = json.dumps(self.engine.snapshot(project["id"], 6000), ensure_ascii=False)
            parts.append(f"Estado atual do projeto (já está aqui; não precisa chamar hx_resume_project):\n{snap}")
        parts.append(f"# Pedido do usuário\n{message}")
        return "\n\n".join(parts)

    async def ensure_project(self, message: str, project_id: str | None = None, new_project_name: str | None = None,
                             classification: str = "interno") -> dict[str, Any]:
        """O projeto do pedido: o escolhido ou um novo com nome tirado da mensagem (sem repetir nomes)."""
        project = self.store.get_project(project_id) if project_id else None
        if project is None:
            name = new_project_name or " ".join(message.split()[:5])[:60] or f"projeto-{int(time.time())}"
            base, n = name, 2
            while self.store.get_project(name):
                name = f"{base} {n}"
                n += 1
            project = await self.engine.create_project(name, message, classification)
        return project

    async def start(self, message: str, project_id: str | None = None, orchestrator: str | None = None,
                    role: str = "orquestrar", new_project_name: str | None = None,
                    classification: str = "interno") -> dict[str, Any]:
        project = await self.ensure_project(message, project_id, new_project_name, classification)
        chain = self.chain(orchestrator)
        if role == "revisar":
            # o "Modelo local" só planeja: o texto da revisão viraria tarefas novas. Sem revisor, a entrega
            # continua esperando a revisão
            chain = [c for c in chain if c != "local"]
        if not chain:
            raise ValueError("nenhum orquestrador configurado")
        run_id = self.store.create_orch_run(project["id"], chain[0], role, message[:4000])
        cancel = asyncio.Event()
        self._cancels[run_id] = cancel
        self._runs[run_id] = asyncio.create_task(self._execute(run_id, message, project, chain, role, cancel))
        self.bus.publish("orquestrador", f"pedido enviado a {self.orchestrators[chain[0]].name}", project_id=project["id"],
                         data={"run": run_id, "cadeia": chain})
        return {"run_id": run_id, "project_id": project["id"], "chain": chain}

    async def _execute(self, run_id: str, message: str, project: dict, chain: list[str], role: str,
                       cancel: asyncio.Event) -> None:
        avail = await self.availability(force=True)
        prev, reason = "", ""
        final: OrchResult | None = None
        used = ""
        try:
            for oid in chain:
                orch = self.orchestrators[oid]
                if not avail.get(oid, {}).get("available"):
                    self.bus.publish("orquestrador", f"{orch.name} indisponível: {avail.get(oid, {}).get('detail')}", "warn",
                                     project["id"], data={"run": run_id})
                    prev, reason = prev or "", reason or "indisponível"
                    continue
                if orch.source == "cloud" and self.store.cloud_tokens_used(project["id"]) >= self.cfg.limits.cloud_token_budget:
                    self.bus.publish("orcamento", f"orçamento de tokens da nuvem do projeto esgotado: pulando {orch.name}",
                                     "warn", project["id"])
                    continue
                if orch.source == "local" and not await self.engine.registry.ready(max_age=0):
                    got = await self._wait_local_model(run_id, project, orch.name, cancel)
                    if got == "cancelado":
                        final, used = OrchResult(status="cancelado"), oid
                        break
                    if got != "ok":
                        prev, reason = orch.name, "indisponível: o servidor do modelo local não voltou a tempo"
                        continue
                used = oid
                self.store.update_orch_run(run_id, status=RUNNING)
                self.store.x("UPDATE orchestrator_runs SET orchestrator=? WHERE id=?", (oid, run_id))
                session = "" if prev else (self.store.get_setting(f"session:{project['id']}:{oid}", "") or "")
                prompt = self._prompt(message, project, prev, reason) if oid != "local" else message

                def on_line(line: str, _oid=oid) -> None:
                    self.bus.publish("orquestrador", f"[{_oid}] {line}", project_id=project["id"],
                                     agent_id=f"orq:{_oid}", data={"run": run_id})

                t0 = time.monotonic()
                res = await orch.run(prompt, project=project, session_id=session, cancel=cancel, on_line=on_line,
                                     timeout=float(self.cfg.extra.get("orchestrator_timeout_s", 4 * 3600)),
                                     max_turns=self.cfg.orchestration.max_orchestrator_turns)
                if session and res.status in ("erro", "indisponivel") and not cancel.is_set():
                    # a sessão antiga pode ter expirado: tenta uma vez do zero, com o estado do projeto
                    self.bus.publish("orquestrador", f"{orch.name}: sessão antiga falhou, recomeçando com o estado",
                                     "warn", project["id"])
                    res = await orch.run(self._prompt(message, project, oid, "sessão expirada"), project=project,
                                         cancel=cancel, on_line=on_line,
                                         timeout=float(self.cfg.extra.get("orchestrator_timeout_s", 4 * 3600)),
                                         max_turns=self.cfg.orchestration.max_orchestrator_turns)
                self._account(project["id"], oid, orch, res, run_id)
                if res.session_id:
                    self.store.set_setting(f"session:{project['id']}:{oid}", res.session_id)
                final = res
                self.store.update_orch_run(run_id, session_id=res.session_id, input_tokens=res.input_tokens,
                                           output_tokens=res.output_tokens, cached_tokens=res.cached_tokens,
                                           cost_usd=res.cost_usd, turns=res.turns)
                if res.status in ("limite", "indisponivel") and not cancel.is_set():
                    self.bus.publish("contingencia", f"{orch.name} parou ({res.status}): passando o projeto para o próximo",
                                     "warn", project["id"], data={"erro": res.error[-500:], "segundos": round(time.monotonic() - t0)})
                    prev, reason = orch.name, f"{res.status}: {res.error[-300:]}"
                    continue
                break
            if role == "revisar" and (final is None or final.status in ("limite", "indisponivel")):
                msg = "nenhum revisor disponível agora: a tarefa continua esperando a revisão"
                self.store.update_orch_run(run_id, status="falhou", finished_at=time.time(), error=msg)
                self.bus.publish("orquestrador", msg, "warn", project["id"], data={"run": run_id})
                return
            if final is None:
                self.store.update_orch_run(run_id, status="falhou", finished_at=time.time(),
                                           error="nenhum orquestrador disponível na cadeia")
                self.bus.publish("orquestrador", "nenhum orquestrador disponível", "error", project["id"])
                return
            status = {"ok": "concluida", "cancelado": "cancelada"}.get(final.status, "falhou")
            self.store.update_orch_run(run_id, status=status, finished_at=time.time(), result=final.text[-20000:],
                                       error=final.error[-4000:] if final.error else None)
            self.bus.publish("orquestrador", f"{self.orchestrators[used].name if used else '?'}: {status}",
                             "info" if status == "concluida" else "warn", project["id"],
                             data={"run": run_id, "resposta": final.text[-6000:], "erro": final.error[-1500:]})
        except asyncio.CancelledError:
            self.store.update_orch_run(run_id, status="cancelada", finished_at=time.time())
            raise
        except Exception as exc:  # noqa: BLE001
            self.store.update_orch_run(run_id, status="falhou", finished_at=time.time(), error=str(exc))
            self.bus.publish("orquestrador", f"erro: {exc}", "error", project["id"])
        finally:
            self._cancels.pop(run_id, None)

    def _account(self, project_id: str, oid: str, orch: Orchestrator, res: OrchResult, run_id: str) -> None:
        if not (res.input_tokens or res.output_tokens):
            return
        price = self.cfg.pricing.get(oid) or self.cfg.pricing.get("local" if orch.source == "local" else "claude", {})
        estimated_cost = ((res.input_tokens - res.cached_tokens) * price.get("input", 0) +
                          res.cached_tokens * price.get("cached", 0) + res.output_tokens * price.get("output", 0)) / 1e6
        cost = res.cost_usd if res.cost_reported else estimated_cost
        self.store.add_usage(orch.source, oid, getattr(orch, "model", "") or oid, res.input_tokens, res.output_tokens,
                             res.cached_tokens, round(cost, 6), not res.cost_reported, project_id, None, run_id)

    async def cancel(self, run_id: str) -> None:
        ev = self._cancels.get(run_id)
        if ev:
            ev.set()

    async def kill_all(self) -> None:
        for ev in self._cancels.values():
            ev.set()
        self.bridge.cancel_all()

    async def request_review(self, task_id: str, reviewer: str | None = None) -> str:
        t = self.store.get_task(task_id)
        if not t:
            raise ValueError("tarefa não encontrada")
        who = reviewer or self.roles()["reviewer"]
        if who not in self.orchestrators or who == "local":
            raise ValueError("configure um orquestrador revisor (claude, codex, opencode, api ou local-ferramentas)")
        res = await self.start(ROLE_REVIEW.format(task_id=task_id), t["project_id"], who, role="revisar")
        return res["run_id"]

    def wait_run(self, run_id: str) -> asyncio.Task | None:
        return self._runs.get(run_id)

    def ensure_dirs(self) -> None:
        Path(self.cfg.scratch_dir).mkdir(parents=True, exist_ok=True)
