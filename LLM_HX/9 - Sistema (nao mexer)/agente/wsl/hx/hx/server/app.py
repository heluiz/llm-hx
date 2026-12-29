"""Aplicação web: interface (estática), API REST, WebSocket de eventos, MCP em /mcp e
endpoints da ponte do Windows em /api/host/*.

Segurança: só 127.0.0.1 por padrão; token Bearer em tudo que não é arquivo estático;
checagem de Host/Origin (contra DNS rebinding e CSRF); cabeçalhos de segurança.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import platform
import shutil
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

from .. import __version__
from ..agents.registry import SPECIALTIES, agent_states
from ..attachments import AttachmentError
from ..config import Config
from ..engine import gitops
from ..engine.engine import Engine, LimitError
from ..events import EventBus
from ..hostbridge import HostBridge
from ..mcp_server import build_mcp
from ..bench import suite as bench_suite_mod
from ..bench.runner import BenchRunner
from ..metrics import current_metrics
from ..llm.registry import ModelRegistry
from ..orchestrators import politica
from ..orchestrators.manager import OrchestratorManager
from ..security.audit import AuditLog
from ..security.policy import CommandPolicy
from ..security.redact import redact
from ..store import Store
from ..tools_api import HxTools

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class NoCacheStatic(StaticFiles):
    """Arquivos do painel com "Cache-Control: no-cache": depois de uma atualização o navegador confere a
    versão (ETag) a cada carga em vez de continuar com o app.js antigo."""

    async def get_response(self, path: str, scope: Any) -> Response:
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


class Platform:
    """Todos os componentes vivos, criados uma vez."""

    def __init__(self, cfg: Config):
        cfg.ensure_dirs()
        self.cfg = cfg
        self.token = cfg.api_token()
        self.store = Store(cfg.db_path)
        self.bus = EventBus(self.store)
        self.audit = AuditLog(self.store, cfg.audit_jsonl)
        self.registry = ModelRegistry(cfg, self.store, self.bus)
        self.engine = Engine(cfg, self.store, self.bus, self.registry, self.audit)
        bridge_token_path = cfg.home / "bridge-token"
        if not bridge_token_path.exists():
            import os
            import secrets
            fd = os.open(bridge_token_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(secrets.token_urlsafe(32) + "\n")
        self.bridge = HostBridge(bridge_token_path.read_text().strip())
        self.registry.host_action = lambda action, params: self.bridge.action(action, params, timeout=240)
        self.tools = HxTools(self.engine, metrics=lambda: current_metrics(self.bridge))
        self.orch = OrchestratorManager(cfg, self.store, self.bus, self.engine, self.tools, self.bridge, self.token)
        self.started = time.time()


# ---------------------------------------------------------------------- utilidades
def ok(data: Any, status: int = 200) -> JSONResponse:
    return JSONResponse(data, status_code=status)


def err(msg: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"erro": msg}, status_code=status)


async def body(request: Request) -> dict[str, Any]:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except (ValueError, json.JSONDecodeError):
        return {}


def _task_view(t: dict) -> dict:
    t = dict(t)
    for k in ("result", "route"):
        if t.get(k):
            try:
                t[k] = json.loads(t[k])
            except (TypeError, ValueError):
                pass
    return t


# ---------------------------------------------------------------------- segurança (ASGI)
class Guard:
    """Host/Origin + token. Estáticos e /api/health são públicos (não contêm segredos)."""

    def __init__(self, app, plat: Platform):
        self.app = app
        self.plat = plat
        port = plat.cfg.port
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        if plat.cfg.allow_lan:
            self.hosts.add("*")
        self.origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}"}

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        path = scope.get("path", "")
        host = headers.get("host", "")
        if "*" not in self.hosts and host not in self.hosts:
            return await self._deny(scope, send, 421, "host não permitido")
        origin = headers.get("origin")
        if origin and origin not in self.origins and not path.startswith("/api/host/"):
            return await self._deny(scope, send, 403, "origem não permitida")
        public = path in ("/", "/index.html", "/api/health", "/favicon.ico") or path.startswith("/static/")
        if not public:
            want = self.plat.bridge.token if path.startswith("/api/host/") else self.plat.token
            got = ""
            auth = headers.get("authorization", "")
            if auth.lower().startswith("bearer "):
                got = auth[7:].strip()
            if not got and scope["type"] == "websocket":
                from urllib.parse import parse_qs
                got = (parse_qs(scope.get("query_string", b"").decode()).get("token") or [""])[0]
            if not got or not hmac.compare_digest(got, want):
                return await self._deny(scope, send, 401, "token ausente ou inválido")
        if scope["type"] == "http":
            async def send_wrapper(message):
                if message["type"] == "http.response.start":
                    hs = list(message.get("headers", []))
                    hs += [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"),
                           (b"referrer-policy", b"no-referrer"),
                           (b"content-security-policy",
                            b"default-src 'self'; connect-src 'self' ws: wss:; img-src 'self' data:; "
                            b"style-src 'self'; script-src 'self'; frame-ancestors 'none'")]
                    message["headers"] = hs
                await send(message)
            return await self.app(scope, receive, send_wrapper)
        return await self.app(scope, receive, send)

    @staticmethod
    async def _deny(scope, send, status: int, msg: str):
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 4401 if status == 401 else 4403})
            return
        payload = json.dumps({"erro": msg}).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())]})
        await send({"type": "http.response.body", "body": payload})


# ---------------------------------------------------------------------- aplicação
def create_app(cfg: Config) -> tuple[Starlette, Platform]:
    plat = Platform(cfg)
    S, E, R = plat.store, plat.engine, plat.registry

    mcp = build_mcp(plat.tools)
    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/mcp", host="127.0.0.1",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[f"127.0.0.1:{cfg.port}", f"localhost:{cfg.port}", "127.0.0.1:*", "localhost:*"],
            allowed_origins=[f"http://127.0.0.1:{cfg.port}", f"http://localhost:{cfg.port}"]))

    @asynccontextmanager
    async def lifespan(app):
        async with mcp_app.router.lifespan_context(mcp_app):
            try:
                await R.refresh()
            except Exception as exc:  # noqa: BLE001
                plat.bus.publish("modelo", f"servidor de modelos indisponível: {exc}", "warn")
            await E.start()
            plat.orch.recover()
            plat.orch.start_rescue()
            plat.audit.record("sistema", "plataforma.iniciar", details={"versao": __version__, "porta": cfg.port})
            try:
                yield
            finally:
                await plat.orch.stop_rescue()
                await E.stop()
                await R.aclose()

    # ------------------------------------------------------------------ status / painel
    async def health(request: Request):
        return ok({"ok": True, "versao": __version__})

    async def status(request: Request):
        tasks = S.list_tasks()
        counts: dict[str, int] = {}
        for t in tasks:
            counts[t["status"]] = counts.get(t["status"], 0) + 1
        return ok({"versao": __version__, "motor": E.state, "autonomia": E.autonomy, "politica": E.command_policy,
                   "paralelo": E.max_parallel, "ponte": plat.bridge.connected, "tarefas": counts,
                   "servidores": R.health, "modelos": len(R.models), "aprovacoes": len(S.list_approvals()),
                   "orquestradores": plat.orch.roles(), "desde": plat.started, "sandbox": cfg.sandbox_mode})

    # ------------------------------------------------------------------ projetos e tarefas
    async def projects(request: Request):
        if request.method == "POST":
            b = await body(request)
            try:
                p = await E.create_project(str(b.get("name", "")).strip(), str(b.get("description", "")),
                                           str(b.get("classification", "interno")))
            except (ValueError, PermissionError) as exc:
                return err(str(exc))
            return ok(p, 201)
        out = []
        for p in S.list_projects():
            ts = S.list_tasks(p["id"])
            out.append({**p, "tarefas": len(ts), "concluidas": sum(1 for t in ts if t["status"] == "concluida"),
                        "nuvem_modo": S.get_setting(f"nuvem.modo:{p['id']}", "") or politica.AUTOMATICO,
                        "nuvem_efetivo": plat.orch.modo(p), "nuvem_travado": politica.privado(p)})
        return ok(out)

    async def project_nuvem(request: Request):
        p = S.get_project(request.path_params["pid"])
        if not p:
            return err("projeto não encontrado", 404)
        v = str((await body(request)).get("modo", ""))
        if v != politica.AUTOMATICO and v not in politica.MODOS:
            return err("modo desconhecido")
        S.set_setting(f"nuvem.modo:{p['id']}", v)
        plat.audit.record("usuario", "projeto.nuvem", p["id"], details={"modo": v})
        return ok({"nuvem_modo": v, "nuvem_efetivo": plat.orch.modo(p), "nuvem_travado": politica.privado(p)})

    async def project_detail(request: Request):
        pid = request.path_params["pid"]
        try:
            snap = E.snapshot(pid, 200000)
        except ValueError as exc:
            return err(str(exc), 404)
        return ok({**snap, "tasks": [_task_view(t) for t in S.list_tasks(snap["projeto"]["id"])],
                   "orchestrator_runs": S.list_orch_runs(snap["projeto"]["id"], 30),
                   "anexos": E.attachments.list(snap["projeto"]["id"])})

    # ------------------------------------------------------------------ anexos (arquivos de referência)
    async def _raw_upload(request: Request) -> tuple[str, bytes] | JSONResponse:
        """Corpo cru (application/octet-stream) + ?name=...: sem multipart, sem dependência a mais."""
        limit = cfg.limits.max_attachment_bytes
        try:
            declared = int(request.headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        if declared > limit:
            return err(f"arquivo grande demais (limite {limit // (1024 * 1024)} MB)", 413)
        name = str(request.query_params.get("name") or "").strip()
        if not name:
            return err("informe o nome do arquivo (?name=)")
        data = await request.body()
        if len(data) > limit:
            return err(f"arquivo grande demais (limite {limit // (1024 * 1024)} MB)", 413)
        return name, data

    async def uploads(request: Request):
        got = await _raw_upload(request)
        if isinstance(got, JSONResponse):
            return got
        try:
            meta = E.attachments.stage(*got)
        except AttachmentError as exc:
            return err(str(exc), 413 if "grande" in str(exc) else 400)
        return ok(meta, 201)

    async def project_attachments(request: Request):
        p = S.get_project(request.path_params["pid"])
        if not p:
            return err("projeto não encontrado", 404)
        if request.method == "GET":
            return ok(E.attachments.list(p["id"]))
        try:
            if (request.headers.get("content-type") or "").startswith("application/json"):
                b = await body(request)
                rec = await E.attachments.attach_upload(p, str(b.get("upload_id") or ""), "usuario")
            else:
                got = await _raw_upload(request)
                if isinstance(got, JSONResponse):
                    return got
                rec = await E.attachments.add(p, got[0], got[1], "usuario")
        except AttachmentError as exc:
            return err(str(exc), 413 if "grande" in str(exc) else 400)
        except (OSError, PermissionError) as exc:
            return err(f"não consegui gravar o anexo na pasta do projeto: {exc}", 500)
        return ok(rec, 201)

    async def project_attachment_delete(request: Request):
        p = S.get_project(request.path_params["pid"])
        if not p:
            return err("projeto não encontrado", 404)
        try:
            return ok(await E.attachments.remove(p, request.path_params["aid"], "usuario"))
        except AttachmentError as exc:
            return err(str(exc), 404)

    async def tasks(request: Request):
        if request.method == "POST":
            b = await body(request)
            try:
                t = E.submit(str(b.get("project_id", "")), str(b.get("title", "")).strip(), str(b.get("spec", "")),
                             created_by="usuario", depends_on=b.get("depends_on") or [],
                             specialty=str(b.get("specialty") or "auto"), priority=int(b.get("priority") or 5),
                             complexity=int(b.get("complexity") or 0), acceptance=str(b.get("acceptance") or ""),
                             files_scope=b.get("files_scope") or [], agent=b.get("agent") or None)
            except (ValueError, LimitError) as exc:
                return err(str(exc))
            return ok(_task_view(t), 201)
        pid = request.query_params.get("project")
        return ok([_task_view(t) for t in S.list_tasks(pid or None)])

    async def task_detail(request: Request):
        t = S.get_task(request.path_params["tid"])
        if not t:
            return err("tarefa não encontrada", 404)
        return ok({**_task_view(t), "runs": S.list_runs(t["id"]), "events": S.list_events(task_id=t["id"], limit=200)})

    async def task_action(request: Request):
        tid, action = request.path_params["tid"], request.path_params["action"]
        b = await body(request)
        try:
            if action == "cancel":
                t = E.cancel(tid, str(b.get("reason") or "cancelada pelo usuário"))
            elif action == "retry":
                t = E.retry(tid, str(b.get("feedback") or ""))
            elif action == "review":
                t = E.review(tid, bool(b.get("approve")), str(b.get("feedback") or ""), by="usuario")
            elif action == "request-review":
                rid = await plat.orch.request_review(tid, b.get("reviewer") or None)
                return ok({"run_id": rid})
            else:
                return err("ação desconhecida", 404)
        except (ValueError, LimitError) as exc:
            return err(str(exc))
        return ok(_task_view(t))

    async def task_diff(request: Request):
        res = await plat.tools.get_diff(request.path_params["tid"], 200000)
        return ok(res)

    # ------------------------------------------------------------------ agentes
    async def agents(request: Request):
        return ok({"agents": agent_states(S), "specialties": SPECIALTIES})

    async def agent_update(request: Request):
        aid = request.path_params["aid"]
        a = S.get_agent(aid)
        if not a:
            return err("agente não encontrado", 404)
        b = await body(request)
        for k in ("name", "model", "executor", "tools", "permissions", "enabled", "specialty"):
            if k in b:
                a[k] = b[k]
        if a.get("executor") not in ("nativo", "opencode", "claude-local", "auto"):
            return err("executor inválido")
        if "prompt" in b:
            a.setdefault("config", {})["prompt"] = str(b["prompt"])[:2000]
        S.upsert_agent(a)
        plat.audit.record("usuario", "agente.alterar", aid, details={k: b[k] for k in b if k != "prompt"})
        return ok(a)

    # ------------------------------------------------------------------ modelos
    async def models(request: Request):
        if request.query_params.get("refresh"):
            await R.refresh()
        return ok({"models": R.list(), "servers": R.health, "catalog": plat.bridge.inventory.get("models", []),
                   "llama": plat.bridge.inventory.get("llama", {})})

    async def model_action(request: Request):
        mid, action = request.path_params["mid"], request.path_params["action"]
        try:
            res = await (R.load(mid) if action == "load" else R.unload(mid))
        except Exception as exc:  # noqa: BLE001
            return err(str(exc))
        plat.audit.record("usuario", f"modelo.{action}", mid)
        return ok(res)

    # ------------------------------------------------------------------ orquestradores e chat
    async def orchestrators(request: Request):
        if request.method == "PUT":
            b = await body(request)
            roles = plat.orch.set_roles(**{k: str(v) for k, v in b.items()})
            plat.audit.record("usuario", "orquestradores.definir", details=roles)
            return ok(roles)
        return ok({"roles": plat.orch.roles(), "available": await plat.orch.availability(
            force=bool(request.query_params.get("refresh")))})

    async def chat(request: Request):
        b = await body(request)
        msg = str(b.get("message", "")).strip()
        if not msg:
            return err("mensagem vazia")
        if E.state == "parado":
            return err("a plataforma está em parada de emergência: retome antes", 409)
        uploads = [str(x) for x in (b.get("attachments") or []) if x][:20]
        attached: list[str] = []
        preso = False
        try:
            project_id = b.get("project_id") or None
            if uploads:
                # os anexos entram no projeto ANTES do pedido: o orquestrador já os vê no estado inicial
                project = await plat.orch.ensure_project(msg, project_id, b.get("project_name") or None,
                                                         str(b.get("classification") or "interno"),
                                                         b.get("orchestrator") or None)
                project_id = project["id"]
                if plat.orch.fontes().get(b.get("orchestrator") or "") == "local" and \
                        not politica.so_local(S, project):
                    # o arquivo fica no projeto e um pedido de nuvem futuro o leria: o projeto inteiro fica aqui
                    S.set_setting(f"nuvem.modo:{project['id']}", "so_local")
                    preso = True
                    E.bus.publish("nuvem", "o projeto ficou “Só no computador”: recebeu anexo num pedido local "
                                  "(mude em Projetos)", "warn", project["id"])
                for uid in uploads:
                    attached.append((await E.attachments.attach_upload(project, uid, "usuario"))["name"])
            res = await plat.orch.start(msg, project_id, b.get("orchestrator") or None,
                                        new_project_name=b.get("project_name") or None,
                                        classification=str(b.get("classification") or "interno"))
        except (ValueError, PermissionError, OSError) as exc:
            return err(str(exc))
        return ok({**res, "anexos": attached, "ficou_so_local": preso}, 202)

    async def orch_runs(request: Request):
        return ok(S.list_orch_runs(request.query_params.get("project") or None, 50))

    async def orch_run_cancel(request: Request):
        await plat.orch.cancel(request.path_params["rid"])
        return ok({"ok": True})

    # ------------------------------------------------------------------ ajustes, controle, aprovações
    SETTABLE = {"autonomy": ("manual", "supervisionado", "autonomo"), "command_policy": ("restrito", "padrao", "livre"),
                "raciocinio": ("auto", "sempre", "nunca")}
    # chave na tela -> (chave guardada, valores aceitos)
    NUVEM = ("nuvem.modo", (politica.AUTOMATICO, *politica.MODOS))

    async def settings(request: Request):
        if request.method == "PUT":
            b = await body(request)
            changed = {}
            for k, v in b.items():
                if k in SETTABLE and v in SETTABLE[k]:
                    S.set_setting(k, v)
                    changed[k] = v
                elif k == "nuvem_modo" and v in NUVEM[1]:
                    S.set_setting(NUVEM[0], v)
                    changed[k] = v
                elif k == "max_parallel_tasks":
                    S.set_setting(k, max(1, min(int(v), 8)))
                    changed[k] = v
            plat.audit.record("usuario", "ajustes.alterar", details=changed)
            plat.bus.publish("sistema", f"ajustes alterados: {changed}")
            return ok({"changed": changed})
        lim = cfg.limits.__dict__
        return ok({"autonomy": E.autonomy, "command_policy": E.command_policy, "max_parallel_tasks": E.max_parallel,
                   "raciocinio": E.reasoning, "nuvem_modo": S.get_setting(NUVEM[0], "") or politica.AUTOMATICO,
                   "nuvem_modos": [{"id": politica.AUTOMATICO, "nome": "Automático",
                                    "frase": "Segue o orquestrador principal. Tarefa parada só vai à nuvem se "
                                             "o principal for de nuvem."},
                                   *({"id": i, "nome": m["nome"], "frase": m["frase"]}
                                     for i, m in politica.MODOS.items())],
                   "limits": lim, "sandbox_mode": cfg.sandbox_mode, "projects_dir": str(cfg.projects_dir),
                   "pricing": cfg.pricing})

    async def control(request: Request):
        action = request.path_params["action"]
        if action == "pause":
            E.pause()
        elif action == "resume":
            E.resume()
        elif action == "emergency":
            return ok(await E.emergency_stop())
        else:
            return err("ação desconhecida", 404)
        return ok({"state": E.state})

    async def approvals(request: Request):
        return ok(S.list_approvals(request.query_params.get("status", "pendente") or None))

    async def approval_decide(request: Request):
        b = await body(request)
        E.decide(request.path_params["aid"], bool(b.get("approve")), "usuario")
        return ok({"ok": True})

    # ------------------------------------------------------------------ eventos, métricas, relatórios
    async def events(request: Request):
        q = request.query_params
        return ok(S.list_events(int(q.get("after", 0) or 0), int(q.get("limit", 300) or 300),
                                q.get("project") or None, q.get("task") or None))

    async def metrics(request: Request):
        return ok(current_metrics(plat.bridge))

    async def usage(request: Request):
        pid = request.query_params.get("project") or None
        return ok({"summary": S.usage_summary(pid), "pricing": cfg.pricing,
                   "nota": "Custos são ESTIMATIVAS (equivalente em API). Assinaturas não cobram por token."})

    async def reports(request: Request):
        runs = S.list_runs(limit=5000)
        by_model: dict[str, dict[str, Any]] = {}
        for r in runs:
            m = by_model.setdefault(r["model"] or "?", {"runs": 0, "ok": 0, "failed": 0, "seconds": 0.0, "in": 0, "out": 0})
            m["runs"] += 1
            m["ok"] += 1 if r["status"] == "concluida" else 0
            m["failed"] += 1 if r["status"] == "falhou" else 0
            if r["finished_at"] and r["started_at"]:
                m["seconds"] += r["finished_at"] - r["started_at"]
            m["in"] += r["prompt_tokens"] or 0
            m["out"] += r["completion_tokens"] or 0
        for m in by_model.values():
            m["success_rate"] = round(m["ok"] / m["runs"], 3) if m["runs"] else None
            m["avg_seconds"] = round(m["seconds"] / m["runs"], 1) if m["runs"] else None
            m["tok_s"] = round(m["out"] / m["seconds"], 2) if m["seconds"] else None
        orch = S.list_orch_runs(None, 500)
        fontes = plat.orch.fontes()
        na_nuvem = [o for o in orch if fontes.get(o["orchestrator"]) != "local"]
        return ok({"by_model": by_model, "agents": [{"id": a["id"], "name": a["name"], **a["metrics"]} for a in agent_states(S)],
                   "usage": S.usage_summary(), "orchestrator_runs": {
                       "total": len(orch), "ok": sum(1 for o in orch if o["status"] == "concluida"),
                       "cloud_in": sum(o["input_tokens"] or 0 for o in na_nuvem),
                       "cloud_out": sum(o["output_tokens"] or 0 for o in na_nuvem)},
                   "perf": {m["id"]: m.get("perf") for m in R.list()}})

    async def graph(request: Request):
        pid = request.query_params.get("project") or None
        ts = S.list_tasks(pid)
        nodes: dict[str, dict] = {}
        edges: dict[tuple[str, str], dict] = {}
        avail = (await plat.orch.availability())
        for oid, info in avail.items():
            nodes[f"orq:{oid}"] = {"id": f"orq:{oid}", "label": info["name"], "type": "orquestrador",
                                   "state": "disponivel" if info["available"] else "indisponivel"}
        for a in agent_states(S):
            nodes[f"ag:{a['id']}"] = {"id": f"ag:{a['id']}", "label": a["name"], "type": "agente", "state": a["state"]}
        for m in R.list():
            nodes[f"mod:{m['id']}"] = {"id": f"mod:{m['id']}", "label": m["id"], "type": "modelo", "state": m["status"]}
        nodes["user"] = {"id": "user", "label": "Usuário", "type": "usuario", "state": "disponivel"}
        for t in ts:
            src = t.get("created_by") or "usuario"
            src_id = "user" if src == "usuario" else ("orq:" + src.split(":", 1)[1] if ":" in src else f"orq:{src}")
            if src_id not in nodes:
                nodes[src_id] = {"id": src_id, "label": src, "type": "orquestrador", "state": "disponivel"}
            if t.get("assigned_agent"):
                dst = f"ag:{t['assigned_agent']}"
                e = edges.setdefault((src_id, dst), {"source": src_id, "target": dst, "count": 0, "last": ""})
                e["count"] += 1
                e["last"] = t["status"]
                try:
                    model = json.loads(t["route"]).get("model") if t.get("route") else None
                except ValueError:
                    model = None
                if model and f"mod:{model}" in nodes:
                    e2 = edges.setdefault((dst, f"mod:{model}"), {"source": dst, "target": f"mod:{model}", "count": 0, "last": ""})
                    e2["count"] += 1
                    e2["last"] = t["status"]
        return ok({"nodes": list(nodes.values()), "edges": list(edges.values())})

    async def audit(request: Request):
        if request.path_params.get("action") == "verify":
            good, bad = plat.audit.verify()
            return ok({"integro": good, "primeiro_registro_alterado": bad})
        return ok(plat.audit.recent(int(request.query_params.get("limit", 200) or 200)))

    async def terminal(request: Request):
        b = await body(request)
        p = S.get_project(str(b.get("project_id", "")))
        if not p:
            return err("escolha um projeto", 404)
        cmd = str(b.get("command", "")).strip()
        root = Path(p["path"])
        d = CommandPolicy(E.command_policy, root).check(cmd)
        if not d.allowed:
            if d.needs_approval and b.get("confirm") is True:
                plat.audit.record("usuario", "terminal.confirmado", p["id"], "aprovada", {"comando": cmd, "motivo": d.reason})
            else:
                plat.audit.record("usuario", "terminal", p["id"], "negada", {"comando": cmd, "motivo": d.reason})
                return ok({"allowed": False, "needs_confirm": d.needs_approval, "reason": d.reason, "risk": d.risk}, 409)
        plat.bus.publish("terminal", f"$ {cmd}", project_id=p["id"])
        r = await E.sandbox.shell(cmd, root, timeout=min(int(b.get("timeout_s") or 120), cfg.limits.max_command_seconds),
                                  label="terminal")
        out, _ = redact(r.output, "secreto")
        plat.audit.record("usuario", "terminal", p["id"], "ok", {"comando": cmd, "codigo": r.exit_code})
        return ok({"allowed": True, "exit_code": r.exit_code, "output": out[-20000:], "seconds": round(r.seconds, 2),
                   "timed_out": r.timed_out})

    async def doctor(request: Request):
        local = {"python": sys.version.split()[0], "plataforma": platform.platform(), "sandbox": cfg.sandbox_mode,
                 "fts5": S.fts, "home": str(cfg.home), "projetos": str(cfg.projects_dir)}
        for b in ("git", "opencode", "claude", "codex", "node", "bash", "nvidia-smi"):
            local[b] = shutil.which(b) or ""
        await R.refresh()
        return ok({"linux": local, "servidores_de_modelo": R.health, "modelos": R.list(),
                   "windows": plat.bridge.inventory, "ponte_conectada": plat.bridge.connected,
                   "executores_externos": {k: v.available() for k, v in E.external.items()}})

    async def maintenance(request: Request):
        gerar = request.method == "POST"
        try:  # sem parâmetros: a ponte decide o que ler ou rodar
            res = await plat.bridge.action("manut.gerar" if gerar else "manut.ler", {}, timeout=960 if gerar else 60)
        except (ConnectionError, TimeoutError) as exc:
            return err(str(exc), 503)
        if not res.get("ok"):
            return err(str(res.get("error") or "falha na ponte"), 502)
        if gerar:
            plat.audit.record("usuario", "manutencao.gerar", "hx_manager")
        return ok(res)

    async def project_git(request: Request):
        p = S.get_project(request.path_params["pid"])
        if not p:
            return err("projeto não encontrado", 404)
        _, log = await gitops.git(Path(p["path"]), "log", "--oneline", "-n", "40")
        return ok({"log": log})

    # ------------------------------------------------------------------ ponte do Windows
    async def host_next(request: Request):
        job = await plat.bridge.next_job(float(request.query_params.get("wait", 25)))
        return ok(job) if job else Response(status_code=204)

    async def host_lines(request: Request):
        b = await body(request)
        plat.bridge.push_lines(request.path_params["jid"], [str(x) for x in (b.get("lines") or [])])
        return ok({"ok": True})

    async def host_done(request: Request):
        b = await body(request)
        plat.bridge.finish(request.path_params["jid"], b)
        return ok({"ok": True})

    async def host_metrics(request: Request):
        plat.bridge.update_metrics(await body(request))
        return ok({"ok": True})

    async def host_hello(request: Request):
        inv = await body(request)
        plat.bridge.update_inventory(inv)
        plat.bus.publish("ponte", f"ponte do Windows conectada ({inv.get('computer', '?')})", data={
            "clis": {k: v.get("version") for k, v in (inv.get("clis") or {}).items()}})
        plat.audit.record("ponte", "ponte.conectar", details={"computador": inv.get("computer")})
        return ok({"ok": True, "versao": __version__})

    # ------------------------------------------------------------------ WebSocket
    async def ws(websocket: WebSocket):
        await websocket.accept()
        q = plat.bus.subscribe()
        try:
            await websocket.send_json({"type": "hello", "versao": __version__})
            last_metrics = 0.0
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=2.0)
                    await websocket.send_json({"type": "event", "event": ev})
                except asyncio.TimeoutError:
                    pass
                if time.time() - last_metrics > 3:
                    last_metrics = time.time()
                    await websocket.send_json({"type": "metrics", "metrics": current_metrics(plat.bridge),
                                               "state": E.state})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            plat.bus.unsubscribe(q)

    async def index(request: Request):
        # no-cache: depois de uma atualização o navegador confere a versão (ETag) em vez de usar a velha
        return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    # ------------------------------------------------------------------ benchmarks (cenários A–D)
    bench = BenchRunner(plat)
    plat.bench = bench

    async def bench_suite(request: Request):
        out = {"grupos": {g: bench_suite_mod.ids_do_grupo(v) for g, v in bench_suite_mod.GRUPOS.items()},
               "padrao": bench_suite_mod.PADRAO, "orquestradores": list(plat.orch.orchestrators)}
        if "selecao" not in request.query_params:
            return ok({"tarefas": [bench_suite_mod.public(t) for t in bench_suite_mod.TASKS], **out})
        # o hx-bench.ps1 manda o que o usuário pediu (-Tarefas grandes, ids...) e recebe só essas tarefas
        try:
            chosen = bench_suite_mod.select(request.query_params["selecao"])
        except KeyError as exc:
            return err(str(exc.args[0] if exc.args else exc), 400)
        return ok({"tarefas": [bench_suite_mod.public(t) for t in chosen], "selecao": [t["id"] for t in chosen], **out})

    async def bench_run(request: Request):
        b = await body(request)
        scen = [str(x).upper() for x in (b.get("cenarios") or ["C", "D"])]
        try:
            job = bench.start(scen, b.get("tarefas") or None, str(b.get("orquestrador") or "claude"),
                              float(b.get("timeout_s") or 2400))
        except RuntimeError as exc:
            return err(str(exc), 409)
        except ValueError as exc:
            return err(str(exc), 400)
        except KeyError as exc:  # str(KeyError) põe aspas na mensagem
            return err(str(exc.args[0] if exc.args else exc), 400)
        plat.audit.record("usuario", "bench.iniciar", ",".join(scen), "permitido", {"job": job["id"]})
        return ok(job)

    async def bench_status(request: Request):
        return ok(bench.status())

    async def bench_report(request: Request):
        return ok(bench.report())

    async def bench_cancel(request: Request):
        bench.cancel()
        return ok({"ok": True})

    async def bench_solo(request: Request):
        b = await body(request)
        try:
            row = await bench.ingest_solo(b)
        except (ValueError, KeyError, PermissionError, OSError) as exc:
            return err(str(exc), 400)
        plat.audit.record("usuario", "bench.solo", f"{row['scenario']}/{row['task']}", "permitido", {"id": row["id"]})
        return ok(row)

    routes = [
        Route("/", index), Route("/index.html", index),
        Route("/api/health", health), Route("/api/status", status),
        Route("/api/projects", projects, methods=["GET", "POST"]),
        Route("/api/projects/{pid}", project_detail), Route("/api/projects/{pid}/git", project_git),
        Route("/api/projects/{pid}/nuvem", project_nuvem, methods=["PUT"]),
        Route("/api/projects/{pid}/attachments", project_attachments, methods=["GET", "POST"]),
        Route("/api/projects/{pid}/attachments/{aid}", project_attachment_delete, methods=["DELETE"]),
        Route("/api/uploads", uploads, methods=["POST"]),
        Route("/api/tasks", tasks, methods=["GET", "POST"]), Route("/api/tasks/{tid}", task_detail),
        Route("/api/tasks/{tid}/diff", task_diff), Route("/api/tasks/{tid}/{action}", task_action, methods=["POST"]),
        Route("/api/agents", agents), Route("/api/agents/{aid}", agent_update, methods=["PUT"]),
        Route("/api/models", models), Route("/api/models/{mid:path}/{action}", model_action, methods=["POST"]),
        Route("/api/orchestrators", orchestrators, methods=["GET", "PUT"]),
        Route("/api/chat", chat, methods=["POST"]), Route("/api/orchestrator-runs", orch_runs),
        Route("/api/orchestrator-runs/{rid}/cancel", orch_run_cancel, methods=["POST"]),
        Route("/api/settings", settings, methods=["GET", "PUT"]),
        Route("/api/control/{action}", control, methods=["POST"]),
        Route("/api/approvals", approvals), Route("/api/approvals/{aid}", approval_decide, methods=["POST"]),
        Route("/api/events", events), Route("/api/metrics", metrics), Route("/api/usage", usage),
        Route("/api/reports", reports), Route("/api/graph", graph), Route("/api/audit", audit),
        Route("/api/audit/{action}", audit), Route("/api/terminal", terminal, methods=["POST"]),
        Route("/api/doctor", doctor),
        Route("/api/maintenance", maintenance, methods=["GET", "POST"]),
        Route("/api/bench/suite", bench_suite), Route("/api/bench/run", bench_run, methods=["POST"]),
        Route("/api/bench/status", bench_status), Route("/api/bench/report", bench_report),
        Route("/api/bench/cancel", bench_cancel, methods=["POST"]), Route("/api/bench/solo", bench_solo, methods=["POST"]),
        Route("/api/host/next", host_next), Route("/api/host/jobs/{jid}/lines", host_lines, methods=["POST"]),
        Route("/api/host/jobs/{jid}/done", host_done, methods=["POST"]),
        Route("/api/host/metrics", host_metrics, methods=["POST"]), Route("/api/host/hello", host_hello, methods=["POST"]),
        WebSocketRoute("/ws", ws),
        *mcp_app.routes,
        Mount("/static", app=NoCacheStatic(directory=str(WEB_DIR)), name="static"),
    ]
    app = Starlette(routes=routes, lifespan=lifespan)
    return Guard(app, plat), plat  # type: ignore[return-value]
