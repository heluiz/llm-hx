"""Gerente de orquestradores: escolha (principal/secundário/contingência/revisor), cadeia de
contingência quando um atinge o limite ou cai, passagem de estado entre eles, orçamento de
tokens da nuvem e contabilidade (medido quando a CLI informa; estimado quando não)."""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

from ..config import Config
from ..engine import engine as engine_mod
from ..engine import gitops
from ..engine.engine import ENGINE_RUNNING, Engine
from ..engine.router import estimate_complexity
from ..events import EventBus
from ..hostbridge import HostBridge
from ..llm.profiles import model_profile
from ..llm.registry import prior_for
from ..security.redact import redact
from ..store import BLOCKED, DONE, READY, REVIEW, RUNNING, WAITING_APPROVAL, Store
from ..tools_api import EXTERNO, ORCHESTRATOR_GUIDE, HxTools
from . import politica
from .base import HostRunner, LocalRunner, OrchResult, Orchestrator
from .cli import ClaudeCodeOrchestrator, CodexOrchestrator, OpenCodeOrchestrator
from .local import LocalOrchestrator, LocalToolLoopOrchestrator, ToolLoopOrchestrator

# pedido a um orquestrador local com o servidor do modelo desligado (pausa do pregão, PAUSADO): espera
WAITING_MODEL = "aguardando_modelo"

ROLE_REVIEW = """Você é o REVISOR do LLM-HX. Revise a entrega da tarefa {task_id} (use hx_task_result e,
se precisar, hx_get_diff). Confira o pedido, os critérios de aceite e os testes. Termine chamando
hx_review_task com approve=true, ou approve=false e um retorno objetivo do que corrigir."""

# só o erro de sessão justifica recomeçar (e pagar) outra vez
SESSAO_PERDIDA = re.compile(r"(no conversation found|no rollout found|"
                            r"(session|conversation|thread|rollout)\b[^\n]{0,80}?(not found|expired|does not exist|invalid)|"
                            r"sess[aã]o[^\n]{0,60}?(expirada|inválida|não encontrada|inexistente))", re.I)

# quem usa o MCP de fora (o Claude Code da pessoa, por exemplo) pode ainda estar revisando a entrega
ESPERA_MCP_S = 600

RESGATE = """Uma tarefa dos agentes locais parou e não andou sozinha. Ajude uma única vez.
Projeto: {projeto} (id {pid}). Tarefa: {tid}.
Saídas permitidas (escolha uma): hx_retry_task com uma instrução nova e objetiva; hx_apply_patch com
task_id="{tid}" e a correção; hx_review_task, se a entrega já resolve (ou para pedir correção).

{historico}"""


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
            "opencode": OpenCodeOrchestrator(runner, self.mcp_url, api_token, ext.get("opencode", {}).get("model", ""),
                                             "local" if ext.get("opencode", {}).get("source") == "local" else "cloud"),
            "local": LocalOrchestrator(tools),
            "local-ferramentas": LocalToolLoopOrchestrator(tools),
        }
        api = ext.get("api", {})
        if api.get("base_url") and api.get("model"):
            # local só se o usuário disser, ou se for o próprio servidor do modelo local
            no_pc = any(e.location == "local" and e.base_url.rstrip("/") == api["base_url"].rstrip("/")
                        for e in cfg.endpoints)
            source = api.get("source") or ("local" if no_pc else "cloud")
            self.orchestrators["api"] = ToolLoopOrchestrator(tools, api["base_url"], api.get("api_key", ""), api["model"],
                                                             "local" if source == "local" else "cloud")
        self._runs: dict[str, asyncio.Task] = {}
        self._cancels: dict[str, asyncio.Event] = {}
        self._avail_cache: tuple[float, dict[str, Any]] = (0.0, {})
        # só conta orquestrador DE NUVEM (o local com ferramentas também roda na máquina)
        engine.cloud_available = lambda: any(v.get("available") and v.get("source") != "local"
                                             for v in self._avail_cache[1].values())
        engine.cloud_policy = self.cloud_policy
        self._resgate_loop: asyncio.Task | None = None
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

    # ------------------------------------------------------------------ política de nuvem (ADR-008)
    def fontes(self) -> dict[str, str]:
        return {oid: o.source for oid, o in self.orchestrators.items()}

    def modo(self, project: dict | None) -> str:
        return politica.modo(self.store, project, self.roles(), self.fontes())

    def chain(self, first: str | None = None, project: dict | None = None, message: str = "",
              pedido_local: bool = False) -> list[str]:
        m = self.modo(project)
        out = politica.cadeia(m, first or "", self.roles(), self.fontes(), estimate_complexity({"spec": message}),
                              pedido_local)
        if project and "local" not in [self.orchestrators[o].source for o in out] \
                and politica.orcamento(self.store, self.cfg.limits, project["id"], m):
            out.append("local")  # estourou o orçamento: segue no computador
        return out

    def _sem_nuvem(self, project_id: str, pedido_local: bool, role: str = "orquestrar") -> str:
        """Por que a nuvem não pode receber este trabalho agora (vazio = pode). Conferido na hora de cada
        chamada: o modo ou a classificação podem ter mudado enquanto o pedido esperava."""
        if pedido_local:
            return "pedido feito ao modelo local: fica só no computador"
        project = self.store.get_project(project_id)
        m = self.modo(project)
        if m == "so_local":
            return "projeto só no computador (sensível/secreto ou modo 'Só no computador'): nada vai para a nuvem"
        if role == "resgate":
            if not politica.resgate(self.store, project, m):
                return "o uso da nuvem não está autorizado para destravar tarefas deste projeto"
        elif not politica.MODOS[m]["cadeia"]:
            return f"modo '{politica.MODOS[m]['nome']}': a nuvem só entra para destravar tarefa que falhou"
        return politica.orcamento(self.store, self.cfg.limits, project_id, m)

    def cloud_policy(self, task: dict) -> bool:
        """O motor pode escalar esta tarefa para a nuvem? (Depois do resgate começado, não.)"""
        if self.store.get_setting(f"resgate:{task['id']}", "") or self.engine.is_local_only(task):
            return False
        if self._sem_nuvem(task["project_id"], False):
            return False
        # criada por um orquestrador de fora: devolver a ele não é mandar nada novo para a nuvem
        dono = str(task.get("created_by") or "").removeprefix("orquestrador:")
        if dono == "mcp" or self.fontes().get(dono) == "cloud":
            return True
        project = self.store.get_project(task["project_id"])
        return politica.resgate(self.store, project, self.modo(project))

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

    def _prompt(self, message: str, project: dict | None, handoff_from: str = "", reason: str = "",
                nuvem: bool = False) -> str:
        parts = [ORCHESTRATOR_GUIDE, self._executor_note()]
        if project:
            parts.append(f"Projeto: {project['name']} (id {project['id']}, classificação {project['classification']}).")
            note = self.engine.attachments.orchestrator_note(self.engine.attachments.list(project["id"]), project)
            if note:
                parts.append(note)
        if handoff_from:
            snap = json.dumps(self.tools.estado(project["id"], 8000), ensure_ascii=False) if project else "{}"
            parts.append(f"CONTINUAÇÃO: o orquestrador anterior ({handoff_from}) parou: {reason}. "
                         f"Retome do estado abaixo sem refazer o que já foi concluído.\n{snap}")
        elif project:
            # o estado vai junto do pedido: poupa a ida e volta do hx_resume_project
            snap = json.dumps(self.tools.estado(project["id"], 6000), ensure_ascii=False)
            parts.append(f"Estado atual do projeto (já está aqui; não precisa chamar hx_resume_project):\n{snap}")
        parts.append(f"# Pedido do usuário\n{message}")
        return "\n\n".join(parts)

    async def ensure_project(self, message: str, project_id: str | None = None, new_project_name: str | None = None,
                             classification: str = "interno", orchestrator: str | None = None) -> dict[str, Any]:
        """O projeto do pedido: o escolhido ou um novo com nome tirado da mensagem (sem repetir nomes)."""
        project = self.store.get_project(project_id) if project_id else None
        if project is None:
            name = new_project_name or " ".join(message.split()[:5])[:60] or f"projeto-{int(time.time())}"
            base, n = name, 2
            while self.store.get_project(name):
                name = f"{base} {n}"
                n += 1
            project = await self.engine.create_project(name, message, classification)
            if self.fontes().get(orchestrator or "") == "local":
                # o projeto nasce de um pedido local: nome, descrição e arquivos também ficam aqui
                self.store.set_setting(f"nuvem.modo:{project['id']}", "so_local")
        return project

    async def start(self, message: str, project_id: str | None = None, orchestrator: str | None = None,
                    role: str = "orquestrar", new_project_name: str | None = None,
                    classification: str = "interno") -> dict[str, Any]:
        project = await self.ensure_project(message, project_id, new_project_name, classification, orchestrator)
        pedido_local = engine_mod.SO_LOCAL.get() or self.fontes().get(orchestrator or "") == "local"
        chain = self.chain(orchestrator, project, message, pedido_local)
        if orchestrator and orchestrator in self.orchestrators and orchestrator not in chain:
            self.bus.publish("orquestrador", f"{self.orchestrators[orchestrator].name} não pode atender este pedido "
                             "(o trabalho fica no computador). Para mudar: Projetos, coluna 'uso da nuvem'", "warn", project["id"])
        if role == "revisar":
            # o "Modelo local" só planeja: o texto da revisão viraria tarefas novas. Sem revisor, a entrega
            # continua esperando a revisão
            chain = [c for c in chain if c != "local"]
        if not chain:
            raise ValueError("nenhum orquestrador configurado")
        run_id = self._launch(project, chain, message, role, pedido_local, message)
        return {"run_id": run_id, "project_id": project["id"], "chain": chain}

    def _launch(self, project: dict, chain: list[str], message: str, role: str, pedido_local: bool,
                titulo: str) -> str:
        run_id = self.store.create_orch_run(project["id"], chain[0], role, titulo[:4000])
        cancel = asyncio.Event()
        self._cancels[run_id] = cancel
        self._runs[run_id] = asyncio.create_task(
            self._execute(run_id, message, project, chain, role, cancel, pedido_local))
        self.bus.publish("orquestrador", f"pedido enviado a {self.orchestrators[chain[0]].name}", project_id=project["id"],
                         data={"run": run_id, "cadeia": chain})
        return run_id

    async def _execute(self, run_id: str, message: str, project: dict, chain: list[str], role: str,
                       cancel: asyncio.Event, pedido_local: bool = False) -> None:
        # vale para esta execução inteira: as tarefas que ela criar herdam (engine.submit)
        engine_mod.SO_LOCAL.set(pedido_local)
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
                motivo = self._sem_nuvem(project["id"], pedido_local, role) if orch.source != "local" else ""
                if motivo:
                    self.bus.publish("orcamento", f"pulando {orch.name}: {motivo}", "warn", project["id"])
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
                nuvem = orch.source != "local"
                # ferramentas chamadas em processo por um orquestrador de nuvem obedecem às mesmas regras do MCP
                EXTERNO.set(nuvem)
                session = "" if prev or role == "resgate" else \
                    (self.store.get_setting(f"session:{project['id']}:{oid}", "") or "")
                if role == "resgate":
                    prompt = f"{ORCHESTRATOR_GUIDE}\n\n{message}"
                else:
                    prompt = self._prompt(message, project, prev, reason, nuvem) if oid != "local" else message
                if nuvem:
                    prompt = redact(prompt)[0]

                def on_line(line: str, _oid=oid) -> None:
                    self.bus.publish("orquestrador", f"[{_oid}] {line}", project_id=project["id"],
                                     agent_id=f"orq:{_oid}", data={"run": run_id})

                t0 = time.monotonic()
                res = await orch.run(prompt, project=project, session_id=session, cancel=cancel, on_line=on_line,
                                     timeout=float(self.cfg.extra.get("orchestrator_timeout_s", 4 * 3600)),
                                     max_turns=self.cfg.orchestration.max_orchestrator_turns)
                if session and res.status in ("erro", "indisponivel") and SESSAO_PERDIDA.search(res.error or "") \
                        and not cancel.is_set() and not (nuvem and self._sem_nuvem(project["id"], pedido_local, role)):
                    # a sessão antiga sumiu: tenta uma vez do zero, com o estado do projeto
                    self.bus.publish("orquestrador", f"{orch.name}: sessão antiga falhou, recomeçando com o estado",
                                     "warn", project["id"])
                    self._account(project["id"], oid, orch, res, run_id)
                    first = res
                    prompt = self._prompt(message, project, oid, "sessão expirada", nuvem)
                    res = await orch.run(redact(prompt)[0] if nuvem else prompt, project=project,
                                         cancel=cancel, on_line=on_line,
                                         timeout=float(self.cfg.extra.get("orchestrator_timeout_s", 4 * 3600)),
                                         max_turns=self.cfg.orchestration.max_orchestrator_turns)
                    self._account(project["id"], oid, orch, res, run_id)
                    for campo in ("input_tokens", "output_tokens", "cached_tokens", "cost_usd", "turns"):
                        setattr(res, campo, getattr(res, campo) + getattr(first, campo))
                else:
                    self._account(project["id"], oid, orch, res, run_id)
                if res.session_id and role != "resgate":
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

    # ------------------------------------------------------------------ resgate de tarefa parada
    def start_rescue(self, interval: float = 10.0) -> None:
        if not self.store.get_setting("resgate.desde", 0):
            # tarefas que já estavam paradas antes de o resgate existir ficam como estão
            self.store.set_setting("resgate.desde", time.time())

        async def loop() -> None:
            while True:
                await asyncio.sleep(interval)
                try:
                    await self.rescue_once()
                except Exception as exc:  # noqa: BLE001 - o laço não pode morrer
                    self.bus.publish("sistema", f"erro no resgate: {exc}", "error")

        self._resgate_loop = asyncio.create_task(loop(), name="hx-resgate")

    async def stop_rescue(self) -> None:
        if self._resgate_loop:
            self._resgate_loop.cancel()
            await asyncio.gather(self._resgate_loop, return_exceptions=True)
            self._resgate_loop = None

    async def rescue_once(self) -> None:
        """Um passo do resgate: no máximo uma tarefa por projeto, e só com o projeto sem nada andando."""
        if self.engine.state != ENGINE_RUNNING:
            return
        paradas = ((BLOCKED, "escalar"), (REVIEW, "escalada"), (REVIEW, "sem_evidencia"))
        desde, agora = float(self.store.get_setting("resgate.desde", 0)), time.time()
        for project in self.store.list_projects():
            if project.get("orchestrator") == "benchmark":  # o benchmark mede o que sai sem ajuda
                continue
            tasks = self.store.list_tasks(project["id"])
            paradas_aqui = [t for t in tasks if (t["status"], t.get("review_status")) in paradas
                            and t["updated_at"] >= desde
                            and (t["created_by"] != "orquestrador:mcp" or agora - t["updated_at"] > ESPERA_MCP_S)]
            if not paradas_aqui or any(t["status"] in (READY, RUNNING, WAITING_APPROVAL) for t in tasks) \
                    or any(r["status"] in (RUNNING, WAITING_MODEL) for r in self.store.list_orch_runs(project["id"], 30)):
                continue
            task = paradas_aqui[0]
            try:
                await self._rescue(project, task)
            except Exception as exc:  # noqa: BLE001 - projeto com defeito (pasta apagada) não trava os outros
                self.engine.needs_human(task["id"], f"Não consegui preparar uma nova tentativa: {str(exc)[:500]}")

    async def _rescue(self, project: dict, task: dict) -> None:
        key = f"resgate:{task['id']}"
        feitas = str(self.store.get_setting(key, "")).split()
        # econômico: a segunda chance no computador (de graça) vem antes da nuvem
        espera_local = self.modo(project) == "economico" and "local" not in feitas
        pode_nuvem = "nuvem" not in feitas and not espera_local and not self.engine.is_local_only(task) \
            and not self._sem_nuvem(project["id"], False, "resgate")
        if pode_nuvem:
            avail = await self.availability()
            r = self.roles()
            ordem = [r["primary"], r["secondary"], r["fallback"], r["reviewer"], *self.orchestrators]
            chain = [o for o in dict.fromkeys(ordem) if o in self.orchestrators
                     and self.orchestrators[o].source != "local" and avail.get(o, {}).get("available")]
            if chain:
                historico = await self._historico(project, task)
                self.store.set_setting(key, " ".join([*feitas, "nuvem"]))  # gravado antes: reinício não repete
                self.bus.publish("escalonamento", f"pedindo ajuda da nuvem: {task['title']}", "warn", project["id"],
                                 task["id"])
                self._launch(project, chain, RESGATE.format(projeto=project["name"], pid=project["id"], tid=task["id"],
                                                            historico=historico),
                             "resgate", False, f"Resgate automático da tarefa: {task['title']}")
                return
        runs = self.store.list_runs(task["id"])
        erro = str(task.get("error") or (runs[0].get("error") if runs else "") or "sem detalhes")
        if "local" not in feitas:
            self.store.set_setting(key, " ".join([*feitas, "local"]))
            pedido = ("Ainda não há prova de que a entrega atende o pedido. Confira ponto por ponto e corrija o que faltar. "
                      "Se for código, inclua testes automatizados e rode-os, a não ser que o pedido proíba. "
                      "Se já estiver tudo certo, termine sem mudar nada."
                      if task.get("review_status") == "sem_evidencia" else "Tente uma abordagem diferente.")
            self.engine.retry(task["id"], f"Segunda chance. {pedido}\nO que aconteceu antes:\n{erro[-3000:]}",
                              by="resgate",
                              executor="opencode" if runs and runs[0].get("executor") == "nativo" else "nativo")
            self.bus.publish("escalonamento", f"tentando de novo no computador: {task['title']}", "warn",
                             project["id"], task["id"])
        else:
            self.engine.needs_human(task["id"], f"Já tentei de novo e não consegui confirmar que ficou pronto. "
                                    f"Preciso de você. Último problema: {erro[-1500:]}")

    async def _historico(self, project: dict, task: dict) -> str:
        """Pedido, erros e diff da tarefa, redigidos e curtos (vão para a nuvem)."""
        runs = self.store.list_runs(task["id"])  # da mais nova para a mais antiga
        parts = [f"# Pedido\n{task['title']}\n{str(task.get('spec') or '')[:3000]}",
                 f"# Critérios de aceite\n{str(task.get('acceptance') or '(não informados)')[:1500]}",
                 f"# Situação\n{str(task.get('error') or '')[-1500:]}"]
        parts += [f"# Erro de uma tentativa\n{str(r['error'])[-900:]}" for r in runs[:3] if r.get("error")]
        diff = ""
        try:
            entrega = json.loads(task.get("result") or "{}")
        except ValueError:
            entrega = {}
        if entrega.get("base"):
            _, diff = await gitops.git(Path(project["path"]), "diff", entrega["base"], entrega.get("commit") or "HEAD")
        elif runs:
            patch = self.engine._patch_path(project["id"], runs[0]["id"])  # noqa: SLF001
            if patch.is_file():
                diff = patch.read_text(encoding="utf-8", errors="replace")
        # redige antes de cortar: um corte no meio de um segredo escaparia da redação
        texto = redact("\n\n".join(parts))[0][:8000]
        if diff:
            texto += "\n\n# Diff da última tentativa\n" + redact(diff)[0]
        return texto[:12000]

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
        local = engine_mod.SO_LOCAL.get() or self.engine.is_local_only(t)
        if self.orchestrators[who].source != "local":
            motivo = self._sem_nuvem(t["project_id"], local, "revisar")
            if motivo:
                raise ValueError(f"revisão pela nuvem recusada: {motivo}")
        elif local and who in politica.VIA_MCP:
            raise ValueError("revisão recusada: este revisor usa o MCP, e a tarefa fica só no computador")
        res = await self.start(ROLE_REVIEW.format(task_id=task_id), t["project_id"], who, role="revisar")
        return res["run_id"]

    def wait_run(self, run_id: str) -> asyncio.Task | None:
        return self._runs.get(run_id)

    def ensure_dirs(self) -> None:
        Path(self.cfg.scratch_dir).mkdir(parents=True, exist_ok=True)
