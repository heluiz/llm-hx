"""Motor de tarefas: fila com dependências (DAG), execução com git de segurança,
verificação, tentativas com retorno da falha, aprovações, pausa/parada de emergência
e retomada depois de reiniciar o computador."""

from __future__ import annotations

import asyncio
import contextvars
import json
import re
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

from ..agents.external import ExternalExecutor
from ..agents.native import ExecResult, NativeExecutor, build_task_prompt
from ..attachments import FOLDER as ATTACH_FOLDER
from ..attachments import Attachments
from ..agents.registry import agent_for_specialty, seed_agents
from ..agents.sandbox import Sandbox, kill_all
from ..agents.tools import ToolContext, t_list_dir
from ..agents.workspace import Workspace
from ..config import Config
from ..events import EventBus
from ..llm.profiles import model_profile, qwen4_effort
from ..llm.registry import ModelRegistry
from ..security.audit import AuditLog
from ..security.policy import CommandPolicy
from ..store import (BLOCKED, CANCELLED, DONE, FAILED, FINAL_STATES, PENDING, READY, REVIEW, RUNNING,
                     WAITING_APPROVAL, Store)
from . import evidencia, gitops
from .router import Router, needs_reasoning
from .verify import run_verification

ENGINE_RUNNING, ENGINE_PAUSED, ENGINE_STOPPED = "executando", "pausado", "parado"
# ligada pelo gerente quando o pedido é só local: as tarefas criadas nesse contexto herdam
SO_LOCAL: contextvars.ContextVar[bool] = contextvars.ContextVar("hx_so_local", default=False)


def _result(task: dict) -> dict:
    try:
        return json.loads(task.get("result") or "{}") or {}
    except ValueError:
        return {}


def slugify(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip().lower()).strip("-.")
    return s[:60] or f"projeto-{int(time.time())}"


class LimitError(ValueError):
    """Pedido recusado por limite de segurança (profundidade, quantidade, ciclo)."""


class Engine:
    def __init__(self, cfg: Config, store: Store, bus: EventBus, registry: ModelRegistry, audit: AuditLog):
        self.cfg = cfg
        self.store = store
        self.bus = bus
        self.registry = registry
        self.audit = audit
        self.sandbox = Sandbox(cfg.sandbox_mode, cfg.run_as, cfg.exec_wrapper, cfg.limits.max_output_chars)
        gitops.configure(self.sandbox)
        self._model_ok = True
        self.external = {"opencode": ExternalExecutor("opencode", self.sandbox),
                         "claude-local": ExternalExecutor("claude-local", self.sandbox)}
        self.attachments = Attachments(cfg, store, self.sandbox, bus, audit)
        # motivo de o servidor do modelo estar desligado de propósito (a ponte do Windows sabe); o gerente
        # dos orquestradores liga isto
        self.pause_reason: Callable[[], str] = lambda: ""
        self.router = Router(store, registry, {k: v.available() for k, v in self.external.items()})
        self._workers: dict[str, asyncio.Task] = {}
        self._cancel: dict[str, asyncio.Event] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._wake = asyncio.Event()
        self._loop_task: asyncio.Task | None = None
        self._approvals: dict[str, asyncio.Future] = {}
        self.cloud_available: Callable[[], bool] = lambda: False
        self.cloud_policy: Callable[[dict], bool] = lambda task: True
        self.on_emergency: list[Callable[[], Awaitable[None]]] = []

    # ------------------------------------------------------------------ ajustes
    @property
    def state(self) -> str:
        return self.store.get_setting("engine_state", ENGINE_RUNNING)

    def setting(self, key: str, default: Any) -> Any:
        return self.store.get_setting(key, default)

    @property
    def autonomy(self) -> str:
        return self.setting("autonomy", self.cfg.orchestration.autonomy)

    @property
    def command_policy(self) -> str:
        return self.setting("command_policy", self.cfg.command_policy)

    @property
    def readonly_files(self) -> tuple[str, ...]:
        """Arquivos que o agente pode criar mas não trocar (a verificação do projeto)."""
        return tuple(self.cfg.extra.get("readonly_files", ["verificar.sh"]))

    @property
    def max_parallel(self) -> int:
        return int(self.setting("max_parallel_tasks", self.cfg.limits.max_parallel_tasks))

    @property
    def reasoning(self) -> str:
        """auto | sempre | nunca — quando o modelo local deve "pensar" antes de agir."""
        return self.setting("raciocinio", self.cfg.extra.get("raciocinio", "auto"))

    def _wants_thinking(self, task: dict) -> bool:
        mode = self.reasoning
        if mode in ("sempre", "nunca"):
            return mode == "sempre"
        # auto: tarefa simples vai direto; pensa quando é complexa, pede raciocínio ou já falhou antes
        return (int(task.get("complexity") or 2) >= 3 or needs_reasoning(task)
                or int(task.get("attempts") or 1) > 1)

    def _reasoning_plan(self, task: dict, model: str) -> tuple[bool, str]:
        """(pensar?, esforço) da tarefa para o modelo. Qwen4 tem esforço próprio (low/high/off)."""
        if model_profile(model).is_qwen4:
            return qwen4_effort(self.reasoning, int(task.get("complexity") or 2), needs_reasoning(task),
                                int(task.get("attempts") or 1))
        thinking = self._wants_thinking(task)
        return thinking, "high" if thinking else "off"

    # ------------------------------------------------------------------ ciclo de vida
    async def start(self) -> None:
        self.bus.attach_loop(asyncio.get_running_loop())
        seed_agents(self.store)
        await self._recover_after_restart()
        self._loop_task = asyncio.create_task(self._scheduler(), name="hx-scheduler")
        self.bus.publish("sistema", f"motor iniciado (estado: {self.state}, autonomia: {self.autonomy})")

    async def stop(self) -> None:
        if self._loop_task:
            self._loop_task.cancel()
        for t in list(self._workers.values()):
            t.cancel()
        await asyncio.gather(*self._workers.values(), return_exceptions=True)
        if self._loop_task:
            await asyncio.gather(self._loop_task, return_exceptions=True)

    async def _recover_after_restart(self) -> None:
        """Tarefas que estavam 'executando' quando a plataforma caiu voltam para a fila,
        com o projeto restaurado ao ponto de antes da tentativa (o parcial vira patch)."""
        for t in self.store.list_tasks(status=RUNNING) + self.store.list_tasks(status=WAITING_APPROVAL):
            runs = [r for r in self.store.list_runs(t["id"]) if r["status"] == RUNNING]
            proj = self.store.get_project(t["project_id"])
            if runs and proj:
                r = runs[0]
                root = Path(proj["path"])
                if r.get("commit_before") and await gitops.is_repo(root):
                    await gitops.save_and_rollback(root, r["commit_before"],
                                                   self._patch_path(proj["id"], f"{r['id']}-interrompida"))
                self.store.finish_run(r["id"], status=FAILED, error="interrompida (reinício da plataforma)")
            pedido = self.store.get_setting(f"cancelar:{t['id']}", "")
            if pedido:
                self.store.update_task(t["id"], status=CANCELLED, error=pedido, finished_at=time.time())
                self.store.set_setting(f"cancelar:{t['id']}", "")
                self.bus.publish("tarefa", f"cancelada (pedido anterior ao reinício): {t['title']}", "warn",
                                 t["project_id"], t["id"])
                continue
            self.store.update_task(t["id"], status=READY, attempts=max(0, int(t["attempts"] or 1) - 1))
            self.bus.publish("tarefa", f"retomada após reinício: {t['title']}", "warn", t["project_id"], t["id"])

    # ------------------------------------------------------------------ projetos
    async def create_project(self, name: str, description: str = "", classification: str = "interno",
                             path: str | None = None, orchestrator: str | None = None) -> dict:
        if self.store.get_project(name):
            raise ValueError(f"já existe um projeto chamado '{name}'")
        root = Path(path).expanduser() if path else self.cfg.projects_dir / slugify(name)
        root = root.resolve()
        base = self.cfg.projects_dir.resolve()
        if path and base not in root.parents and root != base:
            raise PermissionError(f"projetos ficam dentro de {base}")
        if self.sandbox.mode == "sudo-user" and root.parent != base:
            raise PermissionError(f"no modo isolado cada projeto fica direto em {base}")
        await gitops.ensure_repo(root, base)
        if description:
            w = await Workspace(root, self.sandbox).write("PEDIDO.md", f"# {name}\n\n{description}\n",
                                                          only_if_missing=True)
            if w.get("written"):
                await gitops.checkpoint(root, "hx: pedido do projeto")
        p = self.store.create_project(name, str(root), description, classification, orchestrator)
        self.audit.record("usuario", "projeto.criar", p["id"], details={"nome": name, "classificacao": classification})
        self.bus.publish("projeto", f"projeto criado: {name}", project_id=p["id"], data={"path": str(root)})
        return p

    # ------------------------------------------------------------------ tarefas
    def submit(self, project_id: str, title: str, spec: str = "", *, created_by: str = "usuario",
               depends_on: list[str] | None = None, parent_id: str | None = None, specialty: str = "auto",
               priority: int = 5, complexity: int = 0, acceptance: str = "", files_scope: list[str] | None = None,
               agent: str | None = None, max_attempts: int | None = None) -> dict:
        proj = self.store.get_project(project_id)
        if not proj:
            raise ValueError(f"projeto não encontrado: {project_id}")
        lim = self.cfg.limits
        total = len(self.store.list_tasks(proj["id"]))
        if total >= lim.max_tasks_per_project:
            raise LimitError(f"limite de {lim.max_tasks_per_project} tarefas por projeto")
        depth = 0
        if parent_id:
            parent = self.store.get_task(parent_id)
            if not parent or parent["project_id"] != proj["id"]:
                raise ValueError("tarefa-mãe inválida")
            depth = int(parent["depth"] or 0) + 1
            if depth > lim.max_delegation_depth:
                raise LimitError(f"profundidade máxima de delegação ({lim.max_delegation_depth}) atingida — "
                                 "evita delegação em ciclo")
            siblings = [t for t in self.store.list_tasks(proj["id"]) if t.get("parent_id") == parent_id]
            if len(siblings) >= lim.max_subtasks_per_task:
                raise LimitError(f"limite de {lim.max_subtasks_per_task} subtarefas por tarefa")
        for dep in depends_on or []:
            d = self.store.get_task(dep)
            if not d or d["project_id"] != proj["id"]:
                raise ValueError(f"dependência inválida: {dep}")
        if agent and not self.store.get_agent(agent):
            raise ValueError(f"agente desconhecido: {agent}")
        t = self.store.create_task(proj["id"], title.strip()[:300], spec, specialty=specialty or "auto",
                                   priority=int(priority), complexity=int(complexity or 0), depends_on=depends_on,
                                   parent_id=parent_id, depth=depth, created_by=created_by, acceptance=acceptance,
                                   files_scope=files_scope, assigned_agent=agent,
                                   max_attempts=int(max_attempts or lim.max_attempts))
        if SO_LOCAL.get():
            self.store.set_setting(f"so_local:{t['id']}", 1)
        self.audit.record(created_by, "tarefa.criar", t["id"], details={"titulo": title, "projeto": proj["name"]})
        self.bus.publish("tarefa", f"nova tarefa: {t['title']}", project_id=proj["id"], task_id=t["id"],
                         data={"criada_por": created_by, "depende_de": depends_on or []})
        self._wake.set()
        return t

    def add_dependency(self, task_id: str, depends_on: str) -> None:
        if self.store.would_cycle(task_id, depends_on):
            raise LimitError("essa dependência criaria um ciclo")
        self.store.add_dependency(task_id, depends_on)

    def cancel(self, task_id: str, reason: str = "cancelada", by: str = "usuario") -> dict:
        t = self.store.get_task(task_id)
        if not t:
            raise ValueError("tarefa não encontrada")
        if t["status"] in FINAL_STATES:
            return t
        ev = self._cancel.get(task_id)
        if ev:
            # gravado no banco: se a plataforma cair antes de o trabalhador terminar de cancelar,
            # a retomada após o reinício respeita o pedido (não executa a tarefa de novo)
            self.store.set_setting(f"cancelar:{task_id}", reason)
            ev.set()
        else:
            self.store.update_task(task_id, status=CANCELLED, error=reason, finished_at=time.time())
        self.audit.record(by, "tarefa.cancelar", task_id, details={"motivo": reason})
        self.bus.publish("tarefa", f"cancelamento pedido: {t['title']}", "warn", t["project_id"], task_id)
        self._wake.set()
        return self.store.get_task(task_id) or t

    def retry(self, task_id: str, feedback: str = "", by: str = "usuario", executor: str = "") -> dict:
        t = self.store.get_task(task_id)
        if not t:
            raise ValueError("tarefa não encontrada")
        if t["status"] in (RUNNING, WAITING_APPROVAL):
            raise ValueError("a tarefa ainda está executando")
        if feedback:
            self.store.set_setting(f"feedback:{task_id}", feedback[:6000])
        self.store.set_setting(f"executor:{task_id}", executor)
        self.store.update_task(task_id, status=READY, attempts=0, error=None, finished_at=None, review_status=None)
        self.audit.record(by, "tarefa.repetir", task_id, details={"retorno": feedback[:500]})
        self._wake.set()
        return self.store.get_task(task_id) or t

    def review(self, task_id: str, approve: bool, feedback: str = "", by: str = "orquestrador") -> dict:
        t = self.store.get_task(task_id)
        if not t:
            raise ValueError("tarefa não encontrada")
        if t["status"] not in (REVIEW, DONE, BLOCKED):
            raise ValueError(f"tarefa em '{t['status']}' não está para revisão")
        if approve:
            self._check_approval(t, feedback, by)
            self.bus.publish("revisao", f"aprovada por {by}: {t['title']}", project_id=t["project_id"], task_id=task_id)
        else:
            reviews = int(self.store.get_setting(f"reviews:{task_id}", 0)) + 1
            self.store.set_setting(f"reviews:{task_id}", reviews)
            if reviews > 3:
                self.store.update_task(task_id, status=BLOCKED, review_status="reprovada",
                                       error="reprovada 3 vezes na revisão: precisa de decisão humana")
            else:
                self.store.set_setting(f"feedback:{task_id}", feedback[:6000] or "revisão pediu correções")
                self.store.update_task(task_id, status=READY, attempts=0, review_status="correcao")
            self.bus.publish("revisao", f"correção pedida por {by}: {t['title']}", "warn", t["project_id"], task_id,
                             data={"retorno": feedback[:1000]})
        self.audit.record(by, "tarefa.revisar", task_id, "aprovada" if approve else "reprovada",
                          {"retorno": feedback[:500]})
        self._wake.set()
        return self.store.get_task(task_id) or t

    def _check_approval(self, t: dict, feedback: str, by: str) -> None:
        """Quem pode aprovar o quê (ADR-009); aprovando, grava a tarefa concluída."""
        person, local = by == "usuario", by.startswith("orquestrador:local")
        result = _result(t)
        if not result and (t["status"] == BLOCKED or not person):
            raise ValueError("esta tarefa não tem entrega para aprovar: peça uma nova tentativa")
        check = result.get("verification") or {}
        if not person and check.get("ran") and not check.get("passed"):
            raise ValueError("os testes falharam: só a pessoa pode aprovar assim mesmo")
        fields: dict[str, Any] = {"status": DONE, "review_status": "aprovada", "error": None}
        proof = result.get("evidencia") or {}
        if proof.get("nivel") == "nenhuma":
            if local:
                raise ValueError("sem prova de que funciona: o orquestrador local não aprova esta tarefa")
            if not person and len(feedback.strip()) < 30:
                raise ValueError("sem prova ainda: para aprovar, diga em feedback o que você conferiu "
                                 "(pelo menos 30 caracteres)")
            who = "você" if person else by
            result["evidencia"] = {**proof, "nivel": "revisada", "revisor": by,
                                   "motivo": f"aprovada por {who}" + (f": {feedback[:500]}" if feedback else "")}
            fields["result"] = json.dumps(result, ensure_ascii=False)
        self.store.update_task(t["id"], **fields)

    def needs_human(self, task_id: str, motivo: str) -> dict:
        t = self.store.get_task(task_id)
        if not t:
            raise ValueError("tarefa não encontrada")
        self.store.update_task(task_id, review_status="precisa_humano", error=motivo)
        self.bus.publish("tarefa", f"precisa de você: {t['title']} — {motivo}", "warn", t["project_id"], task_id)
        self._wake.set()
        return self.store.get_task(task_id) or t

    def is_local_only(self, task: dict) -> bool:
        t: dict[str, Any] = task
        for _ in range(8):
            if not t:
                break
            if self.store.get_setting(f"so_local:{t['id']}", 0):
                return True
            t = self.store.get_task(t["parent_id"]) if t.get("parent_id") else {}
        return False

    def project_lock(self, project_id: str) -> asyncio.Lock:
        return self._locks.setdefault(project_id, asyncio.Lock())

    async def external_delivery(self, task_id: str, base: str, by: str) -> dict:
        """Um patch do orquestrador já foi commitado para esta tarefa: junta a evidência e conclui.
        Quem chama segura a trava do projeto (project_lock) desde antes do patch: sem ela, a volta atrás de outra
        tarefa apagaria o patch antes da conferência."""
        t = self.store.get_task(task_id)
        if not t:
            raise ValueError("tarefa não encontrada")
        project = self.store.get_project(t["project_id"])
        if t["status"] in (RUNNING, WAITING_APPROVAL):
            raise ValueError("a tarefa ainda está executando")
        root = Path(project["path"])
        verify = await run_verification(root, self.sandbox, timeout=self.cfg.limits.max_command_seconds)
        summary = f"patch aplicado por {by}"
        specialty = self.router.classify(t, project)["specialty"]
        before = await self._unproven(t, root)
        proof = await self._proof(t, project, root, base, summary, specialty, verify, antes=before)
        commit = await gitops.checkpoint(root, f"hx: evidência da entrega [{task_id}]")
        files = set(await gitops.changed_files(root, base)) | set(before["files"] if before else [])
        base = before["base"] if before else base
        result = {"summary": summary, "files": sorted(files),
                  "diff_stat": await gitops.diff_stat(root, base), "commit": commit, "base": base,
                  "verification": verify.as_dict(), "executor": "orquestrador", "model": by,
                  "attempt": int(t.get("attempts") or 0), "tokens_local": 0, "evidencia": proof}
        proven = proof["nivel"] != "nenhuma"
        self.store.update_task(task_id, status=DONE if proven else REVIEW,
                               review_status=None if proven else "sem_evidencia",
                               result=json.dumps(result, ensure_ascii=False), error=None, finished_at=time.time())
        for key in ("feedback", "executor"):
            self.store.set_setting(f"{key}:{task_id}", "")
        self.audit.record(by, "tarefa.entrega_externa", task_id, details={"nivel": proof["nivel"]})
        self.bus.publish("tarefa", f"{'concluída' if proven else 'sem prova ainda'}: {t['title']}",
                         project_id=project["id"], task_id=task_id)
        self._wake.set()
        return self.store.get_task(task_id) or t

    async def _unproven(self, task: dict, root: Path) -> dict | None:
        """A entrega desta tarefa que ficou no projeto sem prova (a nova conferência vale para ela também)."""
        try:
            r = json.loads(task.get("result") or "{}")
        except ValueError:
            return None
        if (r.get("evidencia") or {}).get("nivel") != "nenhuma" or not r.get("base") or not r.get("files"):
            return None
        code, _ = await gitops.git(root, "cat-file", "-e", f"{r['base']}^{{commit}}")
        return r if code == 0 else None

    async def _proof(self, task: dict, project: dict, root: Path, base: str, summary: str, specialty: str,
                     verify, **kw: Any) -> dict:
        try:
            return await evidencia.coletar(self, task, project, root, base, summary, specialty, verify, **kw)
        except Exception as exc:  # noqa: BLE001 - não conseguir conferir não derruba a tarefa
            return {"nivel": "nenhuma", "motivo": f"não consegui conferir: {str(exc)[:300]}", "itens": []}

    async def wait(self, task_id: str, timeout: float = 60.0) -> dict:
        end = time.monotonic() + max(0.0, timeout)
        while True:
            t = self.store.get_task(task_id)
            if not t:
                raise ValueError("tarefa não encontrada")
            if t["status"] in FINAL_STATES or t["status"] == REVIEW or time.monotonic() >= end:
                return t
            await asyncio.sleep(0.5)

    # ------------------------------------------------------------------ controle
    def pause(self, by: str = "usuario") -> None:
        self.store.set_setting("engine_state", ENGINE_PAUSED)
        self.audit.record(by, "motor.pausar")
        self.bus.publish("sistema", "execução pausada: nada novo começa", "warn")

    def resume(self, by: str = "usuario") -> None:
        self.store.set_setting("engine_state", ENGINE_RUNNING)
        self.audit.record(by, "motor.retomar")
        self.bus.publish("sistema", "execução retomada")
        self._wake.set()

    async def emergency_stop(self, by: str = "usuario", reason: str = "botão de emergência") -> dict:
        self.store.set_setting("engine_state", ENGINE_STOPPED)
        self.audit.record(by, "motor.emergencia", decision="parado", details={"motivo": reason})
        for ev in self._cancel.values():
            ev.set()
        killed = kill_all()
        for fut in list(self._approvals.values()):
            if not fut.done():
                fut.set_result(False)
        for cb in list(self.on_emergency):
            try:
                await cb()
            except Exception as exc:  # noqa: BLE001
                self.bus.publish("sistema", f"falha ao parar componente: {exc}", "error")
        for t in list(self._workers.values()):
            t.cancel()
        await asyncio.gather(*self._workers.values(), return_exceptions=True)
        self.bus.publish("sistema", f"PARADA DE EMERGÊNCIA ({reason}): {killed} processo(s) derrubado(s)", "error")
        return {"state": ENGINE_STOPPED, "killed_processes": killed}

    # ------------------------------------------------------------------ aprovações
    async def request_approval(self, kind: str, request: dict[str, Any], project_id: str | None = None,
                               task_id: str | None = None) -> bool:
        risk = str(request.get("risco", "medio"))
        if risk in ("alto", "critico"):
            self.audit.record("politica", f"aprovacao.{kind}", task_id or "", "negada", request)
            return False
        if self.autonomy == "autonomo":
            self.audit.record("politica", f"aprovacao.{kind}", task_id or "", "auto-aprovada", request)
            self.bus.publish("aprovacao", f"auto-aprovado ({kind}) no modo autônomo", "warn", project_id, task_id,
                             data=request)
            return True
        aid = self.store.create_approval(kind, request, project_id, task_id)
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._approvals[aid] = fut
        if task_id:
            self.store.update_task(task_id, status=WAITING_APPROVAL)
        self.bus.publish("aprovacao", f"aprovação necessária: {kind}", "warn", project_id, task_id,
                         data={"approval_id": aid, **request})
        timeout = float(self.cfg.extra.get("approval_timeout_s", 900))
        try:
            ok = bool(await asyncio.wait_for(fut, timeout))
        except asyncio.TimeoutError:
            ok = False
            self.store.decide_approval(aid, False, "tempo esgotado")
        finally:
            self._approvals.pop(aid, None)
            if task_id:
                t = self.store.get_task(task_id)
                if t and t["status"] == WAITING_APPROVAL:
                    self.store.update_task(task_id, status=RUNNING)
        self.audit.record("usuario", f"aprovacao.{kind}", task_id or "", "aprovada" if ok else "negada", request)
        return ok

    def decide(self, approval_id: str, approve: bool, by: str = "usuario") -> None:
        self.store.decide_approval(approval_id, approve, by)
        fut = self._approvals.get(approval_id)
        if fut and not fut.done():
            fut.set_result(approve)

    # ------------------------------------------------------------------ agendador
    async def _scheduler(self) -> None:
        while True:
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                pass
            self._wake.clear()
            try:
                self._promote()
                if self.state == ENGINE_RUNNING and await self._model_ready():
                    self._dispatch()
            except Exception as exc:  # noqa: BLE001 — o agendador não pode morrer
                self.bus.publish("sistema", f"erro no agendador: {exc}", "error")

    async def _model_ready(self) -> bool:
        """Sem servidor de modelo as tarefas esperam na fila (não queimam tentativas)."""
        if not self.store.list_tasks(status=READY):
            return True
        ok = await self.registry.ready()
        if ok != self._model_ok:
            self._model_ok = ok
            if ok:
                self.bus.publish("modelo", "servidor do modelo local de volta: retomando a fila")
            else:
                why = self.pause_reason() or "desligado, pausado ou na pausa do pregão"
                self.bus.publish("modelo", f"servidor do modelo local fora do ar ({why}): as tarefas esperam na fila "
                                 "sem gastar tentativas", "warn")
        return ok

    def _broken_dependency(self, task_id: str) -> bool:
        """Dependência que não vai se resolver sozinha. Esperando resgate (revisão, "escalar") não conta."""
        for dep in (self.store.get_task(task_id) or {}).get("depends_on") or []:
            d = self.store.get_task(dep) or {}
            if d.get("status") in (FAILED, CANCELLED) or d.get("review_status") == "precisa_humano":
                return True
            if d.get("status") == BLOCKED and d.get("review_status") != "escalar":
                return True
        return False

    def _promote(self) -> None:
        for t in self.store.list_tasks(status=BLOCKED):
            if t.get("review_status") == "dependencia" and not self._broken_dependency(t["id"]):
                self.store.update_task(t["id"], status=PENDING, review_status=None, error=None)
        for t in self.store.list_tasks(status=PENDING):
            if self._broken_dependency(t["id"]):
                self.store.update_task(t["id"], status=BLOCKED, review_status="dependencia",
                                       error="uma dependência falhou, foi cancelada ou precisa de você")
                self.bus.publish("tarefa", f"bloqueada (dependência): {t['title']}", "warn", t["project_id"], t["id"])
            elif self.store.deps_satisfied(t["id"])[0]:
                self.store.update_task(t["id"], status=READY)

    def _dispatch(self) -> None:
        self._workers = {k: v for k, v in self._workers.items() if not v.done()}
        busy_projects = {self.store.get_task(tid)["project_id"] for tid in self._workers if self.store.get_task(tid)}
        for t in self.store.list_tasks(status=READY):
            if len(self._workers) >= self.max_parallel:
                break
            if t["id"] in self._workers or t["project_id"] in busy_projects:
                continue
            self._cancel[t["id"]] = asyncio.Event()
            self._workers[t["id"]] = asyncio.create_task(self._work(t["id"]), name=f"hx-task-{t['id']}")
            busy_projects.add(t["project_id"])

    def _escalation_allowed(self, task: dict[str, Any]) -> bool:
        """Escalar devolve a tarefa ao orquestrador da nuvem. Quando quem orquestra é o modelo local (o
        cenário "só local", ou a contingência sem nuvem), não há ninguém na nuvem esperando a tarefa: ela
        segue nos agentes locais, mesmo com o Claude Code ou o Codex conectados. Subtarefas herdam."""
        if self.is_local_only(task):
            return False
        t: dict[str, Any] = task
        for _ in range(8):
            if str(t.get("created_by") or "").startswith("orquestrador:local"):
                return False
            if not t.get("parent_id"):
                break
            t = self.store.get_task(t["parent_id"]) or {}
        return bool(self.cloud_available() and self.cloud_policy(task))

    # ------------------------------------------------------------------ execução
    async def _work(self, task_id: str) -> None:
        cancel = self._cancel.setdefault(task_id, asyncio.Event())
        task = self.store.get_task(task_id)
        if not task:
            return
        project = self.store.get_project(task["project_id"])
        if not project:
            return
        lock = self._locks.setdefault(project["id"], asyncio.Lock())
        root = Path(project["path"])
        base = ""
        run_id = ""
        kept = False  # trabalho mantido na pasta para o executor responder a um teste independente
        tests: dict | None = None
        try:
            async with lock:
                if self.store.get_task(task_id)["status"] != READY:
                    return  # enquanto esperava a vez, um patch do orquestrador entregou esta tarefa
                self.store.update_task(task_id, status=RUNNING, started_at=task.get("started_at") or time.time())
                self.bus.publish("tarefa", f"executando: {task['title']}", project_id=project["id"], task_id=task_id)
                await gitops.ensure_repo(root, self.cfg.projects_dir)
                feedback = self.store.get_setting(f"feedback:{task_id}", "") or ""
                before = await self._unproven(task, root)
                last_error = ""
                start_attempt = int(task.get("attempts") or 0) + 1
                max_att = int(task.get("max_attempts") or self.cfg.limits.max_attempts)
                for attempt in range(start_attempt, max_att + 1):
                    if cancel.is_set():
                        break
                    task = self.store.get_task(task_id) or task
                    agent = (self.store.get_agent(task["assigned_agent"]) if task.get("assigned_agent") else None)
                    cls = self.router.classify(task, project)
                    agent = agent or agent_for_specialty(self.store, cls["specialty"])
                    route = self.router.decide(task, project, agent, attempt,
                                               not kept and self._escalation_allowed(task))
                    wanted = self.store.get_setting(f"executor:{task_id}", "")
                    if route.target != "escalar" and wanted in ("nativo", "opencode") \
                            and (wanted == "nativo" or self.external[wanted].available()):
                        route.executor = wanted
                    self.store.update_task(task_id, attempts=attempt, assigned_agent=route.agent_id,
                                           route=json.dumps(route.as_dict(), ensure_ascii=False),
                                           specialty=route.specialty, complexity=route.complexity,
                                           privacy=route.privacy)
                    self.bus.publish("roteamento", f"{route.target}/{route.executor} → {route.agent_id} "
                                     f"(complexidade {route.complexity}, {route.privacy})", project_id=project["id"],
                                     task_id=task_id, agent_id=route.agent_id, data=route.as_dict())
                    if route.target == "escalar":
                        self.store.update_task(task_id, status=REVIEW, review_status="escalada",
                                               error="; ".join(route.reasons))
                        self.bus.publish("escalonamento", f"escalada para o orquestrador: {task['title']}", "warn",
                                         project["id"], task_id, data={"motivos": route.reasons})
                        return
                    if not kept:
                        base = await gitops.checkpoint(
                            root, f"hx: ponto de restauração antes de {task_id} (tentativa {attempt})")
                    run_id = self.store.create_run(task_id, route.agent_id, route.model, route.executor, attempt, base)
                    res = await self._execute(route.executor, task, project, agent or {}, root, feedback, run_id, cancel)
                    if res.status == "erro_modelo" and not await self.registry.ready(max_age=0):
                        # o servidor caiu (pausa do pregão, PAUSADO, janela fechada): devolve à fila sem contar tentativa
                        await gitops.save_and_rollback(root, base, self._patch_path(project["id"], f"{run_id}-sem-modelo"))
                        self.store.finish_run(run_id, status=FAILED, error="servidor do modelo indisponível")
                        run_id = ""
                        self.store.update_task(task_id, status=READY, attempts=attempt - 1)
                        self.bus.publish("modelo", f"servidor do modelo caiu durante '{task['title']}': volta para a fila",
                                         "warn", project["id"], task_id)
                        return
                    if res.status == "cancelado" or cancel.is_set():
                        self.store.set_setting(f"cancelar:{task_id}", "")
                        await gitops.save_and_rollback(root, base, self._patch_path(project["id"], f"{run_id}-cancelada"))
                        self.store.finish_run(run_id, status=CANCELLED, error="cancelada")
                        run_id = ""
                        break
                    # verificar.sh & cia. são só leitura: a mudança feita por outro caminho (terminal) é desfeita
                    restored = await gitops.restore_if_changed(root, base, self.readonly_files)
                    if restored:
                        names = ", ".join(restored)
                        self.audit.record("politica", "somente_leitura.restaurado", task_id, "restaurado",
                                          {"arquivos": restored})
                        self.bus.publish("seguranca", f"o agente mudou {names} (só leitura): mudança desfeita", "warn",
                                         project["id"], task_id)
                        res.summary = (f"{res.summary}\n" if res.summary else "") + \
                            f"[plataforma] {names} é só leitura para o agente: a mudança foi desfeita."
                    verify = None
                    if res.status == "ok":
                        verify = await run_verification(root, self.sandbox, timeout=self.cfg.limits.max_command_seconds,
                                                        cancel=cancel)
                    deleted = await gitops.deleted_count(root, base)
                    destructive = deleted > self.cfg.limits.max_deleted_files_per_task
                    files = await gitops.changed_files(root, base)
                    stat = await gitops.diff_stat(root, base)
                    ok = res.status == "ok" and (verify is None or verify.passed) and not destructive
                    proof: dict[str, Any] = {}
                    if ok:
                        proof = await self._proof(task, project, root, base, res.summary, route.specialty, verify,
                                                  cancel=cancel, testes=tests, run_id=run_id, antes=before,
                                                  pode_devolver=tests is None and attempt < max_att)
                        if cancel.is_set():
                            self.store.set_setting(f"cancelar:{task_id}", "")
                            await gitops.save_and_rollback(root, base,
                                                           self._patch_path(project["id"], f"{run_id}-cancelada"))
                            kept = False
                            self.store.finish_run(run_id, status=CANCELLED, error="cancelada")
                            run_id = ""
                            break
                        if proof.get("retorno"):
                            # não é erro certo: o trabalho fica e o executor responde, contra os mesmos testes
                            feedback, tests, kept = proof["retorno"], proof["testes"], True
                            last_error = feedback
                            self.store.finish_run(run_id, status=FAILED, prompt_tokens=res.prompt_tokens,
                                                  completion_tokens=res.completion_tokens, tool_calls=res.tool_calls,
                                                  diff_stat=stat, log_path=res.transcript, error=feedback[:4000])
                            run_id = ""
                            self.bus.publish("tarefa", f"a conferência não aprovou, devolvida ao agente: "
                                             f"{task['title']}", "warn", project["id"], task_id, route.agent_id)
                            continue
                        ok = not proof.get("falha")
                        files = await gitops.changed_files(root, base)
                        stat = await gitops.diff_stat(root, base)
                    self.registry.record(route.model, route.specialty, ok, res.seconds, res.completion_tokens)
                    if ok:
                        commit = await gitops.checkpoint(root, f"hx: {task['title'][:120]} [{task_id}]")
                        self.store.finish_run(run_id, status=DONE, prompt_tokens=res.prompt_tokens,
                                              completion_tokens=res.completion_tokens, tool_calls=res.tool_calls,
                                              verification=verify.as_dict() if verify else None, diff_stat=stat,
                                              log_path=res.transcript, commit_after=commit, exit_code=0)
                        run_id, kept = "", False
                        proven = proof["nivel"] != "nenhuma"
                        needs_review = not proven or (task.get("created_by", "").startswith("orquestrador")
                                                      and self.autonomy != "autonomo")
                        review_status = "sem_evidencia" if not proven else "pendente" if needs_review else None
                        proof = {k: proof[k] for k in ("nivel", "motivo", "itens")}
                        if before:
                            files = sorted({*files, *before["files"]})
                            stat = await gitops.diff_stat(root, before["base"])
                        result = {"summary": res.summary, "files": files, "diff_stat": stat, "commit": commit,
                                  "base": before["base"] if before else base, "verification": verify.as_dict() if verify else None,
                                  "executor": route.executor, "model": route.model, "attempt": attempt,
                                  "tokens_local": res.prompt_tokens + res.completion_tokens, "evidencia": proof}
                        self.store.update_task(task_id, status=REVIEW if needs_review else DONE,
                                               review_status=review_status,
                                               result=json.dumps(result, ensure_ascii=False), error=None,
                                               finished_at=time.time())
                        self.store.add_memory("resultado", task["title"], res.summary[:4000], project["id"],
                                              [route.specialty], route.privacy, f"tarefa:{task_id}")
                        if attempt > 1 and last_error:
                            self.store.add_memory("solucao", f"Corrigido: {task['title']}",
                                                  f"Erro: {last_error[:1500]}\nSolução: {res.summary[:1500]}",
                                                  project["id"], [route.specialty], route.privacy, f"tarefa:{task_id}")
                        self.store.set_setting(f"feedback:{task_id}", "")
                        self.store.set_setting(f"executor:{task_id}", "")
                        outcome = ("sem prova ainda" if not proven else "para revisão" if needs_review
                                   else "concluída")
                        self.bus.publish("tarefa", f"{outcome}: {task['title']}",
                                         project_id=project["id"], task_id=task_id, agent_id=route.agent_id,
                                         data={"arquivos": files[:30], "testes": verify.as_dict() if verify else None})
                        return
                    feedback = proof.get("falha") or self._feedback(res, verify, destructive, deleted)
                    kept = False
                    last_error = feedback
                    patch = await gitops.save_and_rollback(root, base, self._patch_path(project["id"], run_id))
                    self.store.finish_run(run_id, status=FAILED, prompt_tokens=res.prompt_tokens,
                                          completion_tokens=res.completion_tokens, tool_calls=res.tool_calls,
                                          verification=verify.as_dict() if verify else None, diff_stat=stat,
                                          log_path=res.transcript, error=feedback[:4000],
                                          exit_code=verify.exit_code if verify else 1)
                    run_id = ""
                    self.store.add_memory("erro", f"Falha: {task['title']}", feedback[:3000], project["id"],
                                          [route.specialty], route.privacy, f"tarefa:{task_id}")
                    self.bus.publish("tarefa", f"tentativa {attempt}/{max_att} falhou: {task['title']}", "warn",
                                     project["id"], task_id, route.agent_id,
                                     data={"motivo": feedback[:800], "patch_guardado": patch})
                if kept:
                    await gitops.save_and_rollback(root, base, self._patch_path(project["id"], f"{task_id}-mantida"))
                if cancel.is_set():
                    self.store.set_setting(f"cancelar:{task_id}", "")
                    self.store.update_task(task_id, status=CANCELLED, error="cancelada", finished_at=time.time())
                    self.bus.publish("tarefa", f"cancelada: {task['title']}", "warn", project["id"], task_id)
                    return
                self.store.update_task(task_id, status=BLOCKED, error=last_error[:4000] or "tentativas esgotadas",
                                       finished_at=time.time(), review_status="escalar")
                self.store.set_setting(f"executor:{task_id}", "")
                self.bus.publish("escalonamento", f"bloqueada após {max_att} tentativas: {task['title']} — "
                                 "o orquestrador/humano decide o próximo passo", "error", project["id"], task_id)
        except asyncio.CancelledError:
            # parada de emergência ou desligamento: restaura o projeto e devolve à fila
            if base:
                try:
                    await asyncio.shield(gitops.save_and_rollback(
                        root, base, self._patch_path(project["id"], f"{run_id or task_id}-interrompida")))
                except Exception:  # noqa: BLE001
                    pass
            if run_id:
                self.store.finish_run(run_id, status=FAILED, error="interrompida")
            t = self.store.get_task(task_id)
            pedido = self.store.get_setting(f"cancelar:{task_id}", "")
            if t and t["status"] not in FINAL_STATES:
                if pedido:
                    self.store.update_task(task_id, status=CANCELLED, error=pedido, finished_at=time.time())
                    self.store.set_setting(f"cancelar:{task_id}", "")
                else:
                    self.store.update_task(task_id, status=READY, attempts=max(0, int(t["attempts"] or 1) - 1))
            raise
        except Exception as exc:  # noqa: BLE001
            if base and (run_id or kept):  # depois do commit não se desfaz nada
                try:
                    await gitops.save_and_rollback(root, base,
                                                   self._patch_path(project["id"], f"{run_id or task_id}-erro"))
                except Exception as undo:  # noqa: BLE001
                    self.bus.publish("tarefa", f"não consegui desfazer a tentativa: {undo}", "error",
                                     project["id"], task_id)
            self.store.update_task(task_id, status=FAILED, error=f"erro interno: {exc}", finished_at=time.time())
            if run_id:
                self.store.finish_run(run_id, status=FAILED, error=str(exc))
            self.bus.publish("tarefa", f"erro interno em {task_id}: {exc}", "error", project["id"], task_id)
        finally:
            self._cancel.pop(task_id, None)
            self._wake.set()

    @staticmethod
    def _feedback(res: ExecResult, verify, destructive: bool, deleted: int) -> str:
        parts = []
        if res.status != "ok":
            parts.append(f"O executor terminou com status '{res.status}': {res.summary[:1500]}")
        if verify is not None and verify.ran and not verify.passed:
            tail = "\n".join(verify.output.strip().splitlines()[-60:])
            parts.append(f"A verificação `{verify.command}` falhou (código {verify.exit_code}):\n{tail[-4000:]}")
        if destructive:
            parts.append(f"Alteração destrutiva bloqueada: {deleted} arquivos apagados (acima do limite).")
        return "\n\n".join(parts) or "falhou sem detalhes"

    async def _execute(self, executor: str, task: dict, project: dict, agent: dict, root: Path, feedback: str,
                       run_id: str, cancel: asyncio.Event) -> ExecResult:
        ep_name, model = self.registry.resolve(agent.get("model") or None)
        client = self.registry.client(ep_name)
        info = self.registry.models.get(model)
        vision = bool(info and info.vision)
        tree = (await t_list_dir(self._ctx(root, agent, project, task, cancel), ".", 1))[:3000]
        mem_rows = self.store.search_memory(task["title"], project["id"], limit=4)
        memory = "\n".join(f"- [{m['kind']}] {m['title']}: {str(m['content'])[:300]}" for m in mem_rows)
        atts = self.attachments.list(project["id"])
        images: list[dict[str, Any]] = []
        inline: list[str] = []
        can_view = vision and executor not in ("opencode", "claude-local")  # só o executor nativo manda imagens
        if atts:
            try:
                await self.attachments.sync(project)  # a cópia em anexos/ volta se sumiu ou mudou
                if can_view:
                    images, inline = await self.attachments.images_for_task(project, task, atts)
            except Exception as exc:  # noqa: BLE001 - anexo com problema não derruba a tarefa
                self.bus.publish("anexo", f"não consegui preparar os anexos: {exc}", "warn", project["id"], task["id"])
        att_text = self.attachments.prompt_section(atts, can_view, inline)
        prompt = build_task_prompt(task, tree, memory, feedback, attachments=att_text)
        log_dir = self.cfg.logs_dir / "execucoes"
        log_dir.mkdir(parents=True, exist_ok=True)

        def on_usage(pin: int, pout: int, cached: int) -> None:
            self.store.add_usage("local", ep_name, model, pin, pout, cached, 0.0, False, project["id"], task["id"], run_id)

        def on_event(kind: str, msg: str, data: dict) -> None:
            self.bus.publish(kind, msg, project_id=project["id"], task_id=task["id"], agent_id=agent.get("id"), data=data)

        if executor in ("opencode", "claude-local"):
            ext = self.external[executor]
            ctx_len = self.registry.models.get(model).context if model in self.registry.models else 32768
            res = await ext.run(task_text=prompt, root=root, ws=Workspace(root, self.sandbox), model=model,
                                base_url=client.root_url,
                                ctx=ctx_len or 32768, timeout=self.cfg.limits.task_timeout_s,
                                log_path=log_dir / f"{run_id}.log", cancel=cancel)
            if res.prompt_tokens or res.completion_tokens:
                on_usage(res.prompt_tokens, res.completion_tokens, 0)
            return res

        profile = model_profile(model)
        thinking, effort = self._reasoning_plan(self.store.get_task(task["id"]) or task, model)  # tentativa atual
        context = info.context if info and info.context else 16384
        native = NativeExecutor(max_steps=self.cfg.limits.native_max_steps,
                                context_tokens=context,
                                max_tokens=profile.max_tokens(thinking, context),
                                token_budget=self.cfg.limits.local_token_budget_per_task,
                                # variáveis do molde: Qwen4 (esforço validado), Qwen 3.x e GPT-OSS
                                chat_extra={"chat_template_kwargs": profile.thinking_kwargs(thinking, effort)},
                                sampling=profile.sampling(thinking, "codigo"),
                                reasoning_roundtrip=profile.reasoning_roundtrip, vision=vision)
        how = ("ligado" + (f", esforço {effort}" if profile.is_qwen4 else "")) if thinking else "desligado"
        self.bus.publish("roteamento", f"raciocínio do modelo: {how} ({self.reasoning})"
                         + (f"; {len(images)} imagem(ns) de referência junto" if images else ""),
                         project_id=project["id"], task_id=task["id"], agent_id=agent.get("id"))
        ctx = self._ctx(root, agent, project, task, cancel)
        try:
            return await asyncio.wait_for(
                native.run(client=client, model=model, agent=agent, task=task, ctx=ctx,
                           slot=lambda: self.registry.slot(ep_name), prompt=prompt, on_event=on_event,
                           on_usage=on_usage, transcript_path=log_dir / f"{run_id}.json", images=images),
                timeout=self.cfg.limits.task_timeout_s)
        except asyncio.TimeoutError:
            return ExecResult(status="tempo", summary=f"tempo da tentativa esgotado ({self.cfg.limits.task_timeout_s}s)")

    def _ctx(self, root: Path, agent: dict, project: dict, task: dict, cancel: asyncio.Event) -> ToolContext:
        perms = agent.get("permissions") or {}
        level = perms.get("command_policy") or self.command_policy
        # o nível global mais restrito vence o do agente
        order = ["restrito", "padrao", "livre"]
        level = min(level, self.command_policy, key=order.index) if level in order else self.command_policy
        return ToolContext(
            # anexos/ é só leitura para as ferramentas do agente (a plataforma grava pelo fsops)
            root=root, ws=Workspace(root, self.sandbox, readonly=(*self.readonly_files, ATTACH_FOLDER)),
            policy=CommandPolicy(level, root),
            sandbox=self.sandbox, max_output_chars=self.cfg.limits.max_output_chars,
            max_file_bytes=self.cfg.limits.max_file_bytes, command_timeout=self.cfg.limits.max_command_seconds,
            approve=lambda kind, req: self.request_approval(kind, req, project["id"], task["id"]),
            allow_network=bool(perms.get("network")) and self.autonomy == "autonomo", cancel=cancel,
            memory_search=lambda q: self.store.search_memory(q, project["id"], limit=6))

    def _patch_path(self, project_id: str, name: str) -> Path:
        """Tentativas que falharam ficam na pasta de dados da plataforma (o agente não as altera)."""
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:120]
        return self.cfg.home / "tentativas" / re.sub(r"[^A-Za-z0-9._-]+", "_", project_id) / f"{safe}.patch"

    # ------------------------------------------------------------------ estado para orquestradores
    def snapshot(self, project_id: str, max_chars: int = 12000) -> dict[str, Any]:
        """Resumo compacto do projeto para um orquestrador (novo ou de contingência) continuar."""
        p = self.store.get_project(project_id)
        if not p:
            raise ValueError("projeto não encontrado")
        tasks = self.store.list_tasks(p["id"])
        counts: dict[str, int] = {}
        for t in tasks:
            counts[t["status"]] = counts.get(t["status"], 0) + 1
        def brief(t: dict) -> dict:
            res = {}
            try:
                res = json.loads(t["result"]) if t.get("result") else {}
            except ValueError:
                pass
            return {"id": t["id"], "titulo": t["title"], "status": t["status"], "agente": t.get("assigned_agent"),
                    "tentativas": t.get("attempts"), "depende_de": t.get("depends_on"),
                    "resumo": (res.get("summary") or "")[:300], "erro": (t.get("error") or "")[:300],
                    "revisao": t.get("review_status")}
        decisions = self.store.list_memory(p["id"], "decisao", limit=20)
        snap = {"projeto": {"id": p["id"], "nome": p["name"], "descricao": p["description"],
                            "classificacao": p["classification"], "resumo": p.get("summary")},
                "contagem": counts, "tarefas": [brief(t) for t in tasks],
                "decisoes": [{"titulo": d["title"], "texto": d["content"][:400]} for d in decisions],
                "uso": self.store.usage_summary(p["id"]), "estado_motor": self.state}
        atts = self.attachments.list(p["id"])
        if atts:  # arquivos de referência do usuário (o plano cita o anexo na tarefa que deve usá-lo)
            snap["anexos"] = [{"caminho": f"{ATTACH_FOLDER}/{a['name']}", "tipo": a["kind"], "detalhe": a.get("detail"),
                               "tamanho": a["size"]} for a in atts]
        txt = json.dumps(snap, ensure_ascii=False)
        while len(txt) > max_chars and snap["tarefas"]:
            done_idx = next((i for i, t in enumerate(snap["tarefas"]) if t["status"] == DONE), None)
            if done_idx is None:
                snap["tarefas"].pop(0)
            else:
                snap["tarefas"].pop(done_idx)
            snap["omitidas"] = snap.get("omitidas", 0) + 1
            txt = json.dumps(snap, ensure_ascii=False)
        return snap
