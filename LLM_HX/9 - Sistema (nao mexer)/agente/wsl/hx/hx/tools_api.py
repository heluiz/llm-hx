"""Ferramentas que os ORQUESTRADORES usam (Claude Code, Codex, OpenCode, modelo local,
API compatível com OpenAI). Uma única implementação, exposta por MCP e chamada
diretamente pelos orquestradores internos.

Economia de tokens: as respostas são resumos compactos (status, resumo, diff --stat,
fim da saída dos testes). Conteúdo completo só sob pedido (hx_get_diff, hx_read_file),
sempre redigido e respeitando a classificação do projeto.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import json
import os
import re
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from .agents.registry import agent_states
from .agents.tools import t_list_dir, t_read_file
from .attachments import FOLDER as ATTACH_FOLDER
from .attachments import AttachmentError
from .engine import engine as engine_mod
from .engine import gitops
from .engine.engine import Engine, LimitError
from .engine.verify import run_verification
from .orchestrators import politica
from .security.policy import CommandPolicy, PathJail
from .security.redact import level_rank, redact_tree, safe_for_cloud
from .store import DONE, FINAL_STATES, REVIEW, RUNNING, WAITING_APPROVAL

# ligada quando quem chama a ferramenta está fora do computador (MCP ou orquestrador de nuvem em processo)
EXTERNO: ContextVar[bool] = ContextVar("hx_externo", default=False)
SO_LOCAL_ANEXO = "usuario:so_local"  # quem mandou o anexo junto de um pedido ao modelo local
RECUSA = ("este trabalho fica só no computador (projeto sensível/secreto, modo 'Só no computador' ou pedido feito "
          "ao modelo local): não é acessível pelo Claude, pelo Codex nem pelo MCP")

ORCHESTRATOR_GUIDE = """Você é o ORQUESTRADOR do LLM-HX: planeja, delega e revisa. Quem executa são os agentes
locais (modelos na máquina do usuário), por meio das ferramentas hx_*.
Cada chamada de ferramenta é uma ida e volta cara (relê todo o contexto): faça o mínimo de chamadas.
Fluxo:
1. O estado do projeto já vem na mensagem. Só chame hx_resume_project se precisar dos arquivos da raiz
   ou de um estado mais novo (projeto novo, sem pasta: hx_create_project).
2. Quebre o pedido no MENOR número de tarefas verificáveis, com critérios de aceite, e crie-as já esperando:
   hx_create_tasks com wait_s=240. A resposta traz o resultado das que terminarem (resumo, arquivos,
   diff --stat e o fim dos testes). Comece pela tarefa que cria os testes/verificar.sh quando fizer sentido.
3. Ainda há tarefas em andamento? hx_wait (até 240 s) — ele também devolve os resultados. Não chame
   hx_task_result para tarefas que já vieram com resultado; hx_get_diff só para revisar algo importante.
4. Revise cada tarefa em 'revisao' e aprove ou peça correção objetiva (hx_review_task). Ao aprovar a última
   tarefa aberta, a resposta já traz os testes do projeto: não rode hx_run_tests de novo.
5. Tarefa 'bloqueada': reescreva menor, dê instruções mais precisas (hx_retry_task) ou corrija você mesmo
   com hx_apply_patch (último recurso). Nunca crie subtarefas em cadeia sem fim.
   Toda entrega traz a evidência conferida pela plataforma ('evidencia'). Sem prova ("nenhuma") a tarefa fica em
   revisão: peça testes. Tarefa parada é resgatada uma vez; se chegar a você assim, use hx_retry_task com instrução
   nova, hx_apply_patch com task_id ou hx_review_task.
6. Termine com um resumo curto do que foi entregue.
Anexos do usuário (fotos, prints, binários, documentos para basear ou comparar) ficam em anexos/ no projeto:
veja com hx_list_attachments e hx_read_attachment (imagem vem como imagem; binário vem com a ficha: tipo,
arquitetura, strings). Cite o nome do anexo na spec da tarefa que deve usá-lo; se o modelo local não enxerga
imagens (hx_resources: visao=false), descreva na spec o que importa da imagem.
Não peça ao usuário para rodar comandos. Use somente as ferramentas hx_*."""


def _result(t: dict) -> dict:
    try:
        return json.loads(t["result"]) if t.get("result") else {}
    except ValueError:
        return {}


class HxTools:
    def __init__(self, engine: Engine, orchestrators=None, metrics=None):
        self.engine = engine
        self.store = engine.store
        self.orchestrators = orchestrators  # OrchestratorManager (para revisão por outro orquestrador)
        self.metrics = metrics  # callable -> dict de recursos
        # um só ponto de controle para tudo que o MCP e os orquestradores chamam
        for name in _METHOD.values():
            setattr(self, name, self._guardado(getattr(self, name)))

    # ------------------------------------------------------------------ o que pode sair do computador
    def _guardado(self, fn):
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        async def chamada(*args, **kwargs):
            if not EXTERNO.get():
                return await fn(*args, **kwargs)
            a = sig.bind(*args, **kwargs).arguments
            if a.get("project"):
                self._exige_exposto(self._project(a["project"]))
            for tid in [a.get("task_id"), a.get("parent_id"), *(a.get("task_ids") or [])]:
                if tid:
                    t = self._task(tid)
                    self._exige_exposto(self._project(t["project_id"]), t)
            return redact_tree(await fn(*args, **kwargs))

        return chamada

    def _exige_exposto(self, project: dict, task: dict | None = None) -> None:
        if politica.so_local(self.store, project) or (task and self.engine.is_local_only(task)):
            raise PermissionError(RECUSA)

    def _visivel(self, task_id: str) -> bool:
        if not EXTERNO.get():
            return True
        t = self.store.get_task(task_id)
        return not t or not self.engine.is_local_only(t)

    def anexos(self, project_id: str) -> list[dict]:
        """Os anexos do projeto; para quem está fora, sem os que vieram num pedido só local."""
        return [a for a in self.engine.attachments.list(project_id)
                if not (EXTERNO.get() and a.get("created_by") == SO_LOCAL_ANEXO)]

    def _anexos_ocultos(self, project_id: str) -> set[str]:
        return {a["name"] for a in self.engine.attachments.list(project_id)} - \
            {a["name"] for a in self.anexos(project_id)}

    def estado(self, project_id: str, max_chars: int = 12000) -> dict:
        """Estado do projeto; para quem está fora, sem as tarefas e decisões que ficam só no computador."""
        snap = self.engine.snapshot(project_id, max_chars)
        if EXTERNO.get():
            if "anexos" in snap:
                visiveis = {f"{ATTACH_FOLDER}/{a['name']}" for a in self.anexos(project_id)}
                snap["anexos"] = [a for a in snap["anexos"] if a["caminho"] in visiveis]
            snap["tarefas"] = [t for t in snap["tarefas"] if self._visivel(t["id"])]
            ocultas = {(d["title"], d["content"][:400]) for d in self.store.list_memory(project_id, "decisao", limit=200)
                       if str(d.get("source") or "").startswith("so_local:")}
            snap["decisoes"] = [d for d in snap["decisoes"] if (d["titulo"], d["texto"]) not in ocultas]
        return snap

    # ------------------------------------------------------------------ util
    def _project(self, ref: str) -> dict:
        p = self.store.get_project(ref)
        if not p:
            raise ValueError(f"projeto não encontrado: {ref}. Use hx_list_projects ou hx_create_project.")
        return p

    def _task(self, tid: str) -> dict:
        t = self.store.get_task(tid)
        if not t:
            raise ValueError(f"tarefa não encontrada: {tid}")
        return t

    def _cloud_text(self, text: str, project: dict, limit: int = 20000) -> str:
        return safe_for_cloud(text or "", project.get("classification", "interno"), limit)

    def _brief(self, t: dict) -> dict:
        r = _result(t)
        v = r.get("verification") or {}
        e = r.get("evidencia") or {}
        return {"id": t["id"], "titulo": t["title"], "status": t["status"], "agente": t.get("assigned_agent"),
                "tentativas": t.get("attempts"), "revisao": t.get("review_status"),
                "testes": None if not v else ("passou" if v.get("passed") else "falhou") if v.get("ran") else "sem testes",
                "evidencia": {"nivel": e.get("nivel"), "motivo": str(e.get("motivo") or "")[:240]} if e else None,
                "erro": (t.get("error") or "")[:240]}

    def _compact(self, t: dict) -> dict:
        """Resultado curto de uma tarefa que saiu de execução (vem junto da espera, sem outra chamada)."""
        p = self._project(t["project_id"])
        r = _result(t)
        v = r.get("verification") or {}
        out = {**self._brief(t), "resumo": self._cloud_text(r.get("summary", ""), p, 1500),
               "arquivos": r.get("files", [])[:30], "diff_stat": self._cloud_text(r.get("diff_stat", ""), p, 1500)}
        if v:
            out["verificacao"] = {"comando": v.get("command"), "passou": v.get("passed"),
                                  "fim_da_saida": self._cloud_text("\n".join(str(v.get("output", "")).splitlines()[-12:]), p, 1200)}
        return out

    # ------------------------------------------------------------------ consulta
    async def list_agents(self) -> dict:
        return {"agentes": [{"id": a["id"], "nome": a["name"], "especialidade": a["specialty"],
                             "estado": a["state"], "modelo": a.get("model") or "(padrão local)",
                             "ferramentas": a["tools"]} for a in agent_states(self.store) if a["enabled"]]}

    async def list_projects(self) -> dict:
        out = []
        for p in self.store.list_projects():
            if EXTERNO.get() and politica.so_local(self.store, p):
                continue
            tasks = [t for t in self.store.list_tasks(p["id"]) if self._visivel(t["id"])]
            out.append({"id": p["id"], "nome": p["name"], "classificacao": p["classification"],
                        "tarefas": len(tasks), "concluidas": sum(1 for t in tasks if t["status"] == DONE)})
        return {"projetos": out}

    async def resume_project(self, project: str) -> dict:
        p = self._project(project)
        snap = self.estado(p["id"])
        if level_rank(p["classification"]) >= level_rank("sensivel"):
            for t in snap["tarefas"]:
                t["resumo"] = "[retido localmente]"
                t["erro"] = "[retido localmente]" if t["erro"] else ""
        try:
            snap["arquivos_raiz"] = (await self.list_files(p["id"], ".", 1)).get("arquivos", "")
        except Exception:  # noqa: BLE001 - a lista é um extra; o estado vale sem ela
            snap["arquivos_raiz"] = ""
        return snap

    async def task_status(self, task_id: str = "", project: str = "") -> dict:
        if task_id:
            return self._brief(self._task(task_id))
        p = self._project(project)
        return {"projeto": p["name"], "tarefas": [self._brief(t) for t in self.store.list_tasks(p["id"])
                                                 if self._visivel(t["id"])]}

    async def wait(self, task_ids: list[str], timeout_s: int = 90, mode: str = "any") -> dict:
        """Espera até alguma (mode=any) ou todas (all) saírem de execução, ou o tempo acabar."""
        timeout_s = max(1, min(int(timeout_s or 90), 240))
        end = time.monotonic() + timeout_s
        ids = [i for i in task_ids if i]
        if not ids:
            raise ValueError("informe task_ids")

        def settled(t: dict) -> bool:
            return t["status"] in FINAL_STATES or t["status"] == REVIEW

        while True:
            await asyncio.sleep(0)  # sempre cede a vez ao laço de eventos
            tasks = [self._task(i) for i in ids]
            flags = [settled(t) for t in tasks]
            if (mode == "all" and all(flags)) or (mode != "all" and any(flags)) or time.monotonic() >= end:
                return {"tempo_esgotado": not ((mode == "all" and all(flags)) or (mode != "all" and any(flags))),
                        "tarefas": [self._brief(t) for t in tasks],
                        "resultados": [self._compact(t) for t, ok in zip(tasks, flags) if ok]}
            await asyncio.sleep(1.0)

    async def task_result(self, task_id: str) -> dict:
        t = self._task(task_id)
        p = self._project(t["project_id"])
        r = _result(t)
        v = r.get("verification") or {}
        runs = self.store.list_runs(task_id)
        return {**self._brief(t),
                "resumo": self._cloud_text(r.get("summary", ""), p, 4000),
                "arquivos": r.get("files", [])[:60], "diff_stat": self._cloud_text(r.get("diff_stat", ""), p, 4000),
                "verificacao": {"comando": v.get("command"), "passou": v.get("passed"),
                                "fim_da_saida": self._cloud_text("\n".join(str(v.get("output", "")).splitlines()[-25:]), p, 3000)}
                if v else None,
                "executor": r.get("executor"), "modelo": r.get("model"),
                "tokens_locais": sum((x["prompt_tokens"] or 0) + (x["completion_tokens"] or 0) for x in runs),
                "erro": self._cloud_text(t.get("error") or "", p, 3000)}

    async def get_diff(self, task_id: str, max_chars: int = 20000) -> dict:
        t = self._task(task_id)
        p = self._project(t["project_id"])
        r = _result(t)
        base, commit = r.get("base"), r.get("commit")
        if not base:
            return {"diff": "", "aviso": "esta tarefa ainda não tem entrega"}
        _, out = await gitops.git(Path(p["path"]), "diff", base, commit or "HEAD")
        return {"diff": self._cloud_text(out, p, max(1000, min(int(max_chars), 60000)))}

    async def list_files(self, project: str, path: str = ".", depth: int = 2) -> dict:
        p = self._project(project)
        root = Path(p["path"])
        ctx = self.engine._ctx(root, {}, p, {"id": "orq"}, asyncio.Event())  # noqa: SLF001
        ocultos = tuple(f"{n} (" for n in self._anexos_ocultos(p["id"]))
        lista = await t_list_dir(ctx, path, depth)
        return {"arquivos": "\n".join(x for x in lista.split("\n") if not (ocultos and x.strip().startswith(ocultos)))}

    async def read_file(self, project: str, path: str, start_line: int = 1, max_lines: int = 200) -> dict:
        p = self._project(project)
        root = Path(p["path"])
        alvo = os.path.realpath(os.path.join(root, path))
        if alvo in {os.path.realpath(root / ATTACH_FOLDER / n) for n in self._anexos_ocultos(p["id"])}:
            raise PermissionError(RECUSA)
        ctx = self.engine._ctx(root, {}, p, {"id": "orq"}, asyncio.Event())  # noqa: SLF001
        text = await t_read_file(ctx, path, start_line, min(int(max_lines or 200), 400))
        return {"conteudo": self._cloud_text(text, p, 30000)}

    async def resources(self) -> dict:
        reg = self.engine.registry
        await reg.refresh()
        tasks = self.store.list_tasks()
        q: dict[str, int] = {}
        for t in tasks:
            q[t["status"]] = q.get(t["status"], 0) + 1
        return {"motor": self.engine.state, "autonomia": self.engine.autonomy, "fila": q,
                "modelos": [{"id": m["id"], "status": m["status"], "contexto": m["context"],
                             "visao": bool(m.get("vision")),
                             "sucesso": (m.get("perf") or {}).get("success")} for m in reg.list()],
                "servidores": reg.health, "hardware": self.metrics() if self.metrics else None}

    async def memory_search(self, query: str, project: str = "") -> dict:
        pid = self._project(project)["id"] if project else None
        rows = self.store.search_memory(query, pid, limit=8)
        if EXTERNO.get():
            rows = [r for r in rows if self._memoria_exposta(r)]
        p = self._project(project) if project else {"classification": "interno"}
        return {"resultados": [{"tipo": r["kind"], "titulo": r["title"],
                                "texto": self._cloud_text(str(r["content"]), {"classification": max(
                                    r.get("classification") or "interno", p["classification"], key=level_rank)}, 800)}
                               for r in rows]}

    def _memoria_exposta(self, row: dict) -> bool:
        source = str(row.get("source") or "")
        if source.startswith("so_local:") or (source.startswith("tarefa:") and not self._visivel(source[7:])):
            return False
        p = self.store.get_project(row["project_id"]) if row.get("project_id") else None
        return not (p and politica.so_local(self.store, p)) and not politica.privado(row)

    # ------------------------------------------------------------------ anexos do usuário
    async def list_attachments(self, project: str) -> dict:
        p = self._project(project)
        mgr = self.engine.attachments
        return {"pasta": "anexos/", "anexos": [
            {"id": a["id"], "nome": a["name"], "caminho": mgr.rel(a), "tipo": a["kind"], "detalhe": a.get("detail"),
             "tamanho": a["size"], "sha256": a["sha256"]} for a in self.anexos(p["id"])]}

    async def read_attachment(self, project: str, name: str, max_side: int = 1568) -> dict:
        """Ficha do anexo para o orquestrador. Imagem: a própria imagem (reduzida) na chave _imagem,
        que o MCP entrega como imagem. Projeto sensível/secreto: só os metadados."""
        p = self._project(project)
        mgr = self.engine.attachments
        try:
            a = mgr.get(p["id"], name)
        except AttachmentError as exc:
            raise ValueError(str(exc)) from exc
        if a["id"] not in {x["id"] for x in self.anexos(p["id"])}:
            raise PermissionError(RECUSA)
        out: dict[str, Any] = {"nome": a["name"], "caminho": mgr.rel(a), "tipo": a["kind"], "detalhe": a.get("detail"),
                               "tamanho": a["size"], "sha256": a["sha256"]}
        if level_rank(p["classification"]) >= level_rank("sensivel"):
            out["conteudo"] = f"[retido localmente: projeto classificado como {p['classification']}]"
            return out
        if a["kind"] == "imagem":
            r = await mgr.image(p, a, max(256, min(int(max_side or 1568), 2048)))
            if r.get("b64"):
                out.update({"largura": r.get("width"), "altura": r.get("height"), "reduzida": r.get("resized")})
                out["_imagem"] = {"mime": r["mime"], "b64": r["b64"]}
            else:
                out["erro"] = r.get("error")
            return out
        info = await mgr.inspect(p, a)
        if info.get("error"):
            out["erro"] = info["error"]
            return out
        out["detalhe"] = info.get("detalhe") or out["detalhe"]
        if "previa" in info:
            out["previa"] = self._cloud_text(info["previa"], p, 12000)
            out["cortado"] = info.get("cortado")
            if info.get("cortado"):
                out["dica"] = f"o resto: hx_read_file com path={mgr.rel(a)}"
        if info.get("conteudo"):
            out["conteudo"] = self._cloud_text("\n".join(info["conteudo"]), p, 6000)
        if info.get("hexdump"):
            out["hexdump"] = info["hexdump"]
        if info.get("strings"):
            out["strings"] = self._cloud_text("\n".join(info["strings"]), p, 8000)
        return out

    # ------------------------------------------------------------------ ações
    async def create_project(self, name: str, description: str = "", classification: str = "interno",
                             by: str = "orquestrador") -> dict:
        if classification not in ("publico", "interno", "pessoal", "sensivel", "secreto"):
            classification = "interno"
        p = await self.engine.create_project(name, description, classification, orchestrator=by)
        if engine_mod.SO_LOCAL.get():  # nasce de um pedido local: nome e descrição também ficam aqui
            self.store.set_setting(f"nuvem.modo:{p['id']}", "so_local")
        return {"id": p["id"], "nome": p["name"], "classificacao": p["classification"]}

    async def create_tasks(self, project: str, tasks: list[dict[str, Any]], by: str = "orquestrador",
                           parent_id: str = "", wait_s: int = 0) -> dict:
        p = self._project(project)
        if not tasks:
            raise ValueError("lista de tarefas vazia")
        if len(tasks) > self.engine.cfg.limits.max_subtasks_per_task * 2:
            raise LimitError("muitas tarefas de uma vez: agrupe em lotes menores")
        keys: dict[str, str] = {}
        created = []
        pending = list(tasks)
        guard = 0
        while pending:
            guard += 1
            if guard > len(tasks) + 2:
                raise LimitError("dependências em ciclo ou chaves inexistentes: " +
                                 ", ".join(str(t.get("key") or t.get("title")) for t in pending))
            nxt = []
            for spec in pending:
                deps_raw = spec.get("depends_on") or []
                if any(d not in keys and not str(d).startswith("tsk_") for d in deps_raw):
                    nxt.append(spec)
                    continue
                deps = [keys.get(d, d) for d in deps_raw]
                t = self.engine.submit(
                    p["id"], str(spec.get("title") or "tarefa"), str(spec.get("spec") or ""), created_by=by,
                    depends_on=deps, parent_id=parent_id or None, specialty=str(spec.get("specialty") or "auto"),
                    priority=int(spec.get("priority") or 5), complexity=int(spec.get("complexity") or 0),
                    acceptance=str(spec.get("acceptance") or ""), files_scope=list(spec.get("files_scope") or []),
                    agent=spec.get("agent") or None)
                if spec.get("key"):
                    keys[str(spec["key"])] = t["id"]
                created.append({"key": spec.get("key"), "id": t["id"], "titulo": t["title"], "status": t["status"]})
            pending = nxt
        out: dict[str, Any] = {"criadas": created}
        if int(wait_s or 0) > 0:  # já espera aqui: poupa uma ida e volta do orquestrador
            out["espera"] = await self.wait([c["id"] for c in created], int(wait_s), mode="all")
        return out

    async def review_task(self, task_id: str, approve: bool, feedback: str = "", by: str = "orquestrador") -> dict:
        t = self.engine.review(task_id, bool(approve), feedback, by)
        out = self._brief(t)
        if approve:
            abertas = [x for x in self.store.list_tasks(t["project_id"])
                       if x["status"] not in FINAL_STATES and self._visivel(x["id"])]
            out["tarefas_abertas"] = len(abertas)
            if not abertas:  # era a última: os testes do projeto vêm junto (poupa o hx_run_tests)
                out["testes_do_projeto"] = await self.run_tests(t["project_id"])
        return out

    async def cancel_task(self, task_id: str, reason: str = "", by: str = "orquestrador") -> dict:
        return self._brief(self.engine.cancel(task_id, reason or "cancelada pelo orquestrador", by))

    async def retry_task(self, task_id: str, feedback: str = "", by: str = "orquestrador") -> dict:
        return self._brief(self.engine.retry(task_id, feedback, by))

    async def run_tests(self, project: str, command: str = "") -> dict:
        p = self._project(project)
        root = Path(p["path"])
        if command:
            d = CommandPolicy(self.engine.command_policy, root).check(command)
            if not d.allowed:
                raise PermissionError(f"comando recusado pela política: {d.reason}")
        v = await run_verification(root, self.engine.sandbox, self.engine.cfg.limits.max_command_seconds, command)
        resultado = ("ok" if v.passed else "falhou") if v.ran else "nenhum teste para rodar"
        self.engine.bus.publish("testes", f"testes do projeto {p['name']}: {resultado}",
                                project_id=p["id"], data=v.as_dict())
        return {"comando": v.command or "(nenhum teste encontrado)", "rodou": v.ran, "passou": v.passed,
                "codigo": v.exit_code,
                "fim_da_saida": self._cloud_text("\n".join(v.output.splitlines()[-40:]), p, 5000)}

    async def apply_patch(self, project: str, patch: str, message: str = "correção do orquestrador",
                          by: str = "orquestrador", task_id: str = "") -> dict:
        p = self._project(project)
        root = Path(p["path"])
        if task_id:
            t = self._task(task_id)
            if t["project_id"] != p["id"]:
                raise ValueError("essa tarefa é de outro projeto")
            if t["status"] in (RUNNING, WAITING_APPROVAL):
                raise ValueError("a tarefa ainda está executando: espere ou cancele antes do patch")
        if len(patch) > 400_000:
            raise ValueError("patch grande demais: divida em partes")
        lock = self.engine.project_lock(p["id"])
        if lock.locked():
            raise ValueError("há uma tarefa executando neste projeto: se ela falhar, o projeto volta atrás e o patch se "
                             "perderia. Espere com hx_wait (ou cancele a tarefa) e mande de novo")
        async with lock:
            return await self._apply_patch(p, root, patch, message, by, task_id)

    async def _apply_patch(self, p: dict, root: Path, patch: str, message: str, by: str, task_id: str) -> dict:
        jail = PathJail(root)
        for path in set(re.findall(r"^(?:\+\+\+|---) (?:[ab]/)?(\S+)", patch, re.M)):
            if path != "/dev/null":
                jail.resolve(path, for_write=True)
        data = (patch if patch.endswith("\n") else patch + "\n").encode("utf-8")
        code, out = await gitops.git(root, "apply", "--check", "--whitespace=nowarn", "-", stdin=data)
        if code != 0:
            return {"aplicado": False, "erro": out[-2000:]}
        base = await gitops.checkpoint(root, "hx: ponto antes do patch do orquestrador")
        await gitops.git(root, "apply", "--whitespace=nowarn", "-", stdin=data, check=True)
        commit = await gitops.checkpoint(root, f"hx: {message[:150]} (por {by})")
        self.engine.audit.record(by, "patch.aplicar", p["id"], details={"mensagem": message, "base": base, "commit": commit})
        self.engine.bus.publish("patch", f"{by} aplicou um patch: {message}", project_id=p["id"])
        out = {"aplicado": True, "commit": commit, "diff_stat": await gitops.diff_stat(root, base) if base else ""}
        if task_id:
            out["tarefa"] = self._brief(await self.engine.external_delivery(task_id, base, by))
        return out

    async def memory_add(self, project: str, kind: str, title: str, content: str, by: str = "orquestrador") -> dict:
        p = self._project(project)
        if kind not in ("decisao", "nota", "preferencia", "documentacao", "solucao", "erro"):
            kind = "nota"
        source = f"so_local:{by}" if engine_mod.SO_LOCAL.get() else by
        mid = self.store.add_memory(kind, title[:200], content[:8000], p["id"], [], p["classification"], source)
        return {"id": mid}

    async def request_review(self, task_id: str, reviewer: str = "", by: str = "orquestrador") -> dict:
        t = self._task(task_id)
        if self.orchestrators is None:
            raise ValueError("revisão externa indisponível")
        rid = await self.orchestrators.request_review(t["id"], reviewer or None)
        return {"revisao_iniciada": rid}


# Esquemas compartilhados (MCP e orquestradores internos)
TOOL_SPECS: list[tuple[str, str, dict[str, Any], list[str]]] = [
    ("hx_list_agents", "Lista os agentes locais, especialidades e estado.", {}, []),
    ("hx_list_projects", "Lista os projetos.", {}, []),
    ("hx_create_project", "Cria um projeto (pasta + git) na área isolada do agente.",
     {"name": {"type": "string"}, "description": {"type": "string"},
      "classification": {"type": "string", "enum": ["publico", "interno", "pessoal", "sensivel", "secreto"]}}, ["name"]),
    ("hx_resume_project", "Estado compacto de um projeto: tarefas, decisões e uso (para retomar).",
     {"project": {"type": "string"}}, ["project"]),
    ("hx_create_tasks", "Cria tarefas para os agentes locais. Use 'key' e 'depends_on' (chaves ou ids) para dependências.",
     {"project": {"type": "string"},
      "tasks": {"type": "array", "items": {"type": "object", "properties": {
          "key": {"type": "string"}, "title": {"type": "string"}, "spec": {"type": "string"},
          "acceptance": {"type": "string"}, "depends_on": {"type": "array", "items": {"type": "string"}},
          "specialty": {"type": "string"}, "priority": {"type": "integer"}, "complexity": {"type": "integer"},
          "files_scope": {"type": "array", "items": {"type": "string"}}, "agent": {"type": "string"}},
          "required": ["title"]}}}, ["project", "tasks"]),
    ("hx_task_status", "Status de uma tarefa (task_id) ou de todas de um projeto (project).",
     {"task_id": {"type": "string"}, "project": {"type": "string"}}, []),
    ("hx_wait", "Espera tarefas terminarem (até 240 s).",
     {"task_ids": {"type": "array", "items": {"type": "string"}}, "timeout_s": {"type": "integer"},
      "mode": {"type": "string", "enum": ["any", "all"]}}, ["task_ids"]),
    ("hx_task_result", "Resultado compacto: resumo, arquivos, diff --stat e fim da saída dos testes.",
     {"task_id": {"type": "string"}}, ["task_id"]),
    ("hx_get_diff", "Diff completo da entrega de uma tarefa (redigido).",
     {"task_id": {"type": "string"}, "max_chars": {"type": "integer"}}, ["task_id"]),
    ("hx_review_task", "Aprova a entrega ou pede correção com retorno objetivo.",
     {"task_id": {"type": "string"}, "approve": {"type": "boolean"}, "feedback": {"type": "string"}},
     ["task_id", "approve"]),
    ("hx_cancel_task", "Cancela uma tarefa.", {"task_id": {"type": "string"}, "reason": {"type": "string"}}, ["task_id"]),
    ("hx_retry_task", "Manda refazer uma tarefa com instruções novas.",
     {"task_id": {"type": "string"}, "feedback": {"type": "string"}}, ["task_id"]),
    ("hx_run_tests", "Roda os testes do projeto na área isolada.",
     {"project": {"type": "string"}, "command": {"type": "string"}}, ["project"]),
    ("hx_resources", "Modelos carregados, fila de tarefas e uso de hardware.", {}, []),
    ("hx_list_files", "Lista arquivos do projeto.",
     {"project": {"type": "string"}, "path": {"type": "string"}, "depth": {"type": "integer"}}, ["project"]),
    ("hx_read_file", "Lê um trecho de arquivo do projeto (prefira hx_task_result).",
     {"project": {"type": "string"}, "path": {"type": "string"}, "start_line": {"type": "integer"},
      "max_lines": {"type": "integer"}}, ["project", "path"]),
    ("hx_apply_patch", "Aplica um diff unificado no projeto (último recurso; fica auditado).",
     {"project": {"type": "string"}, "patch": {"type": "string"}, "message": {"type": "string"},
      "task_id": {"type": "string", "description": "tarefa que este patch resolve"}}, ["project", "patch"]),
    ("hx_memory_search", "Busca na memória persistente (decisões, erros, soluções).",
     {"query": {"type": "string"}, "project": {"type": "string"}}, ["query"]),
    ("hx_memory_add", "Registra decisão/nota na memória do projeto.",
     {"project": {"type": "string"}, "kind": {"type": "string", "enum": ["decisao", "nota", "preferencia", "documentacao"]},
      "title": {"type": "string"}, "content": {"type": "string"}}, ["project", "kind", "title", "content"]),
    ("hx_request_review", "Pede uma segunda revisão de uma tarefa ao orquestrador revisor configurado.",
     {"task_id": {"type": "string"}, "reviewer": {"type": "string"}}, ["task_id"]),
    ("hx_list_attachments", "Lista os anexos do usuário no projeto (fotos, prints, binários, documentos de referência).",
     {"project": {"type": "string"}}, ["project"]),
    ("hx_read_attachment", "Ficha de um anexo: tipo, tamanho, SHA-256 e prévia (texto), strings e começo em "
     "hexadecimal (binário) ou a imagem.",
     {"project": {"type": "string"}, "name": {"type": "string"}}, ["project", "name"]),
]

_METHOD = {
    "hx_list_agents": "list_agents", "hx_list_projects": "list_projects", "hx_create_project": "create_project",
    "hx_resume_project": "resume_project", "hx_create_tasks": "create_tasks", "hx_task_status": "task_status",
    "hx_wait": "wait", "hx_task_result": "task_result", "hx_get_diff": "get_diff", "hx_review_task": "review_task",
    "hx_cancel_task": "cancel_task", "hx_retry_task": "retry_task", "hx_run_tests": "run_tests",
    "hx_resources": "resources", "hx_list_files": "list_files", "hx_read_file": "read_file",
    "hx_apply_patch": "apply_patch", "hx_memory_search": "memory_search", "hx_memory_add": "memory_add",
    "hx_request_review": "request_review", "hx_list_attachments": "list_attachments",
    "hx_read_attachment": "read_attachment",
}
_ACTOR_TOOLS = {"hx_create_project", "hx_create_tasks", "hx_review_task", "hx_cancel_task", "hx_retry_task",
                "hx_apply_patch", "hx_memory_add", "hx_request_review"}


def openai_tool_schemas() -> list[dict[str, Any]]:
    return [{"type": "function", "function": {"name": n, "description": d,
             "parameters": {"type": "object", "properties": props, "required": req}}}
            for n, d, props, req in TOOL_SPECS]


async def call_tool(tools: HxTools, name: str, args: dict[str, Any], actor: str, keep_image: bool = False) -> dict:
    """Chamada genérica (orquestradores internos). Erros viram texto para o modelo corrigir."""
    meth = _METHOD.get(name)
    if not meth:
        return {"erro": f"ferramenta desconhecida: {name}"}
    fn = getattr(tools, meth)
    params = inspect.signature(fn).parameters
    kwargs = {k: v for k, v in (args or {}).items() if k in params}
    if name in _ACTOR_TOOLS:
        kwargs["by"] = actor
    try:
        res = await fn(**kwargs)
    except (ValueError, PermissionError, LimitError, TypeError) as exc:
        return {"erro": str(exc)}
    if isinstance(res, dict) and "_imagem" in res and not keep_image:
        res = {k: v for k, v in res.items() if k != "_imagem"}
        res["imagem"] = "não cabe nesta conversa (só texto): os agentes com visão a recebem junto da tarefa"
    return res
