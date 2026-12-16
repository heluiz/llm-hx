"""Banco SQLite da plataforma: projetos, tarefas, execuções, eventos, uso de tokens,
memória, auditoria e nós. É o estado que sobrevive a reinícios e permite que outro
orquestrador continue de onde o anterior parou.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at REAL);
CREATE TABLE IF NOT EXISTS projects(
  id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, path TEXT NOT NULL, description TEXT,
  status TEXT NOT NULL DEFAULT 'ativo', classification TEXT NOT NULL DEFAULT 'interno',
  orchestrator TEXT, summary TEXT, created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS tasks(
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, parent_id TEXT, title TEXT NOT NULL,
  spec TEXT, kind TEXT, specialty TEXT, status TEXT NOT NULL, priority INTEGER DEFAULT 5,
  complexity INTEGER DEFAULT 3, privacy TEXT DEFAULT 'interno', assigned_agent TEXT,
  route TEXT, attempts INTEGER DEFAULT 0, max_attempts INTEGER DEFAULT 3, depth INTEGER DEFAULT 0,
  created_by TEXT, acceptance TEXT, files_scope TEXT, review_status TEXT,
  result TEXT, error TEXT, lease_owner TEXT, lease_until REAL,
  created_at REAL, updated_at REAL, started_at REAL, finished_at REAL);
CREATE INDEX IF NOT EXISTS ix_tasks_project ON tasks(project_id, status);
CREATE TABLE IF NOT EXISTS task_deps(task_id TEXT NOT NULL, depends_on TEXT NOT NULL,
  PRIMARY KEY(task_id, depends_on));
CREATE TABLE IF NOT EXISTS runs(
  id TEXT PRIMARY KEY, task_id TEXT NOT NULL, agent_id TEXT, model TEXT, executor TEXT,
  attempt INTEGER, status TEXT, started_at REAL, finished_at REAL,
  prompt_tokens INTEGER DEFAULT 0, completion_tokens INTEGER DEFAULT 0, tool_calls INTEGER DEFAULT 0,
  exit_code INTEGER, verification TEXT, diff_stat TEXT, log_path TEXT, error TEXT,
  commit_before TEXT, commit_after TEXT, node TEXT);
CREATE INDEX IF NOT EXISTS ix_runs_task ON runs(task_id);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, project_id TEXT, task_id TEXT, agent_id TEXT,
  kind TEXT, level TEXT, message TEXT, data TEXT);
CREATE INDEX IF NOT EXISTS ix_events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS usage(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, project_id TEXT, task_id TEXT,
  source TEXT, provider TEXT, model TEXT, input_tokens INTEGER DEFAULT 0, output_tokens INTEGER DEFAULT 0,
  cached_tokens INTEGER DEFAULT 0, cost_usd REAL DEFAULT 0, estimated INTEGER DEFAULT 1, ref TEXT);
CREATE INDEX IF NOT EXISTS ix_usage_project ON usage(project_id, source);
CREATE TABLE IF NOT EXISTS agents(
  id TEXT PRIMARY KEY, name TEXT, specialty TEXT, model TEXT, executor TEXT, tools TEXT,
  permissions TEXT, enabled INTEGER DEFAULT 1, config TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS memory(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, kind TEXT, title TEXT, content TEXT,
  tags TEXT, classification TEXT DEFAULT 'interno', source TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, actor TEXT, action TEXT, target TEXT,
  decision TEXT, details TEXT, prev_hash TEXT, hash TEXT);
CREATE TABLE IF NOT EXISTS orchestrator_runs(
  id TEXT PRIMARY KEY, project_id TEXT, orchestrator TEXT, role TEXT, status TEXT,
  session_id TEXT, prompt TEXT, started_at REAL, finished_at REAL,
  input_tokens INTEGER DEFAULT 0, output_tokens INTEGER DEFAULT 0, cached_tokens INTEGER DEFAULT 0,
  cost_usd REAL DEFAULT 0, result TEXT, error TEXT, turns INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS approvals(
  id TEXT PRIMARY KEY, ts REAL, project_id TEXT, task_id TEXT, kind TEXT, request TEXT,
  status TEXT, decided_at REAL, decided_by TEXT);
CREATE TABLE IF NOT EXISTS bench_results(
  id TEXT PRIMARY KEY, ts REAL, job TEXT, scenario TEXT, task TEXT, orchestrator TEXT, executor_model TEXT,
  project_id TEXT, status TEXT, seconds REAL, cloud_input INTEGER, cloud_output INTEGER, cloud_cached INTEGER,
  cost_usd REAL, cost_kind TEXT, local_input INTEGER, local_output INTEGER, passed INTEGER, visible_passed INTEGER,
  tasks INTEGER, attempts INTEGER, failures INTEGER, interventions INTEGER, errors TEXT, hardware TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS attachments(
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, name TEXT NOT NULL, size INTEGER, sha256 TEXT,
  mime TEXT, kind TEXT, detail TEXT, note TEXT, created_by TEXT, created_at REAL);
CREATE INDEX IF NOT EXISTS ix_attachments_project ON attachments(project_id, name);
CREATE TABLE IF NOT EXISTS nodes(
  id TEXT PRIMARY KEY, name TEXT, url TEXT, token_hash TEXT, status TEXT, capabilities TEXT,
  last_seen REAL, created_at REAL);
"""

FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(title, content, tags, content='memory', content_rowid='id');
CREATE TRIGGER IF NOT EXISTS memory_ai AFTER INSERT ON memory BEGIN
  INSERT INTO memory_fts(rowid, title, content, tags) VALUES (new.id, new.title, new.content, new.tags);
END;
CREATE TRIGGER IF NOT EXISTS memory_ad AFTER DELETE ON memory BEGIN
  INSERT INTO memory_fts(memory_fts, rowid, title, content, tags) VALUES('delete', old.id, old.title, old.content, old.tags);
END;
"""

# Estados de tarefa (o Kanban da interface usa estes nomes)
PENDING = "pendente"        # esperando dependências ou vaga
READY = "pronta"            # dependências ok, aguardando executor
RUNNING = "executando"
REVIEW = "revisao"          # concluída pelo executor, aguardando revisão do orquestrador
DONE = "concluida"
FAILED = "falhou"
BLOCKED = "bloqueada"       # esgotou tentativas / precisa de humano
CANCELLED = "cancelada"
WAITING_APPROVAL = "aguardando_aprovacao"
ACTIVE_STATES = (PENDING, READY, RUNNING, WAITING_APPROVAL)
FINAL_STATES = (DONE, FAILED, BLOCKED, CANCELLED)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _j(v: Any) -> str | None:
    if v is None:
        return None
    return json.dumps(v, ensure_ascii=False)


def _uj(v: str | None, default: Any = None) -> Any:
    if not v:
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default


class Store:
    """Acesso ao banco. Uma conexão, protegida por trava (o motor é assíncrono e
    as operações são curtas)."""

    def __init__(self, path: Path | str):
        self.path = str(path)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        with self._lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA foreign_keys=ON")
            self.conn.execute("PRAGMA busy_timeout=5000")
            self.conn.executescript(SCHEMA)
            try:
                self.conn.executescript(FTS)
                self.fts = True
            except sqlite3.OperationalError:
                self.fts = False
            self.conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))

    # ------------------------------------------------------------------ util
    def q(self, sql: str, args: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self.conn.execute(sql, tuple(args)))

    def one(self, sql: str, args: Iterable[Any] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self.conn.execute(sql, tuple(args)).fetchone()

    def x(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self._lock:
            cur = self.conn.execute(sql, tuple(args))
            return cur.lastrowid or cur.rowcount

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    # ------------------------------------------------------------------ settings
    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return _uj(row["value"], default) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        self.x("INSERT INTO settings(key, value, updated_at) VALUES(?,?,?) "
               "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
               (key, _j(value), time.time()))

    def all_settings(self) -> dict[str, Any]:
        return {r["key"]: _uj(r["value"]) for r in self.q("SELECT key, value FROM settings")}

    # ------------------------------------------------------------------ projects
    def create_project(self, name: str, path: str, description: str = "",
                       classification: str = "interno", orchestrator: str | None = None) -> dict:
        pid = new_id("prj")
        now = time.time()
        self.x("INSERT INTO projects(id,name,path,description,classification,orchestrator,created_at,updated_at)"
               " VALUES(?,?,?,?,?,?,?,?)", (pid, name, path, description, classification, orchestrator, now, now))
        return self.get_project(pid)  # type: ignore[return-value]

    def get_project(self, pid_or_name: str) -> dict | None:
        row = self.one("SELECT * FROM projects WHERE id=? OR name=?", (pid_or_name, pid_or_name))
        return dict(row) if row else None

    def list_projects(self) -> list[dict]:
        return [dict(r) for r in self.q("SELECT * FROM projects ORDER BY updated_at DESC")]

    PROJECT_FIELDS = {"name", "description", "status", "classification", "orchestrator", "summary"}

    def update_project(self, pid: str, **fields: Any) -> None:
        if not fields:
            return
        bad = set(fields) - self.PROJECT_FIELDS
        if bad:
            raise ValueError(f"campos inválidos: {bad}")
        fields["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE projects SET {cols} WHERE id=?", (*fields.values(), pid))  # nosec B608 - colunas validadas em PROJECT_FIELDS

    # ------------------------------------------------------------------ tasks
    TASK_FIELDS = {"title", "spec", "kind", "specialty", "status", "priority", "complexity", "privacy",
                   "assigned_agent", "route", "attempts", "max_attempts", "depth", "created_by",
                   "acceptance", "files_scope", "review_status", "result", "error", "lease_owner",
                   "lease_until", "started_at", "finished_at", "parent_id"}

    def create_task(self, project_id: str, title: str, spec: str = "", *, kind: str = "codigo",
                    specialty: str = "programacao", priority: int = 5, complexity: int = 3,
                    privacy: str = "interno", depends_on: list[str] | None = None,
                    parent_id: str | None = None, depth: int = 0, created_by: str = "usuario",
                    acceptance: str = "", files_scope: list[str] | None = None,
                    max_attempts: int = 3, assigned_agent: str | None = None) -> dict:
        tid = new_id("tsk")
        now = time.time()
        status = PENDING if depends_on else READY
        with self._lock:
            self.conn.execute("BEGIN")
            try:
                self.conn.execute(
                    "INSERT INTO tasks(id,project_id,parent_id,title,spec,kind,specialty,status,priority,complexity,"
                    "privacy,depth,created_by,acceptance,files_scope,max_attempts,assigned_agent,created_at,updated_at)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (tid, project_id, parent_id, title, spec, kind, specialty, status, priority, complexity,
                     privacy, depth, created_by, acceptance, _j(files_scope or []), max_attempts,
                     assigned_agent, now, now))
                for dep in depends_on or []:
                    self.conn.execute("INSERT OR IGNORE INTO task_deps(task_id, depends_on) VALUES(?,?)", (tid, dep))
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise
        return self.get_task(tid)  # type: ignore[return-value]

    def get_task(self, tid: str) -> dict | None:
        row = self.one("SELECT * FROM tasks WHERE id=?", (tid,))
        if not row:
            return None
        t = dict(row)
        t["files_scope"] = _uj(t.get("files_scope"), [])
        t["depends_on"] = [r["depends_on"] for r in self.q("SELECT depends_on FROM task_deps WHERE task_id=?", (tid,))]
        return t

    def list_tasks(self, project_id: str | None = None, status: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM tasks WHERE 1=1", []
        if project_id:
            sql += " AND project_id=?"
            args.append(project_id)
        if status:
            sql += " AND status=?"
            args.append(status)
        sql += " ORDER BY priority ASC, created_at ASC"
        out = []
        deps: dict[str, list[str]] = {}
        for r in self.q("SELECT task_id, depends_on FROM task_deps"):
            deps.setdefault(r["task_id"], []).append(r["depends_on"])
        for r in self.q(sql, args):
            t = dict(r)
            t["files_scope"] = _uj(t.get("files_scope"), [])
            t["depends_on"] = deps.get(t["id"], [])
            out.append(t)
        return out

    def update_task(self, tid: str, **fields: Any) -> None:
        bad = set(fields) - self.TASK_FIELDS
        if bad:
            raise ValueError(f"campos inválidos: {bad}")
        if "files_scope" in fields:
            fields["files_scope"] = _j(fields["files_scope"])
        fields["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE tasks SET {cols} WHERE id=?", (*fields.values(), tid))  # nosec B608 - colunas validadas em TASK_FIELDS

    def add_dependency(self, tid: str, depends_on: str) -> None:
        if self.would_cycle(tid, depends_on):
            raise ValueError("dependência criaria um ciclo")
        self.x("INSERT OR IGNORE INTO task_deps(task_id, depends_on) VALUES(?,?)", (tid, depends_on))

    def would_cycle(self, tid: str, new_dep: str) -> bool:
        """Verdadeiro se tid -> new_dep fecharia um ciclo (new_dep já depende de tid)."""
        if tid == new_dep:
            return True
        seen, stack = set(), [new_dep]
        while stack:
            cur = stack.pop()
            if cur == tid:
                return True
            if cur in seen:
                continue
            seen.add(cur)
            stack.extend(r["depends_on"] for r in self.q("SELECT depends_on FROM task_deps WHERE task_id=?", (cur,)))
        return False

    def deps_satisfied(self, tid: str) -> tuple[bool, bool]:
        """(todas concluídas?, alguma falhou/cancelou?)"""
        rows = self.q("SELECT t.status FROM task_deps d JOIN tasks t ON t.id=d.depends_on WHERE d.task_id=?", (tid,))
        done = all(r["status"] == DONE for r in rows)
        broken = any(r["status"] in (FAILED, BLOCKED, CANCELLED) for r in rows)
        return done, broken

    # ------------------------------------------------------------------ runs
    def create_run(self, task_id: str, agent_id: str, model: str, executor: str, attempt: int,
                   commit_before: str | None = None, node: str | None = None) -> str:
        rid = new_id("run")
        self.x("INSERT INTO runs(id,task_id,agent_id,model,executor,attempt,status,started_at,commit_before,node)"
               " VALUES(?,?,?,?,?,?,?,?,?,?)",
               (rid, task_id, agent_id, model, executor, attempt, RUNNING, time.time(), commit_before, node))
        return rid

    def finish_run(self, rid: str, **fields: Any) -> None:
        allowed = {"status", "prompt_tokens", "completion_tokens", "tool_calls", "exit_code", "verification",
                   "diff_stat", "log_path", "error", "commit_after"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        fields["finished_at"] = time.time()
        if "verification" in fields and not isinstance(fields["verification"], str):
            fields["verification"] = _j(fields["verification"])
        cols = ", ".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE runs SET {cols} WHERE id=?", (*fields.values(), rid))  # nosec B608 - colunas filtradas por lista fixa

    def list_runs(self, task_id: str | None = None, limit: int = 200) -> list[dict]:
        if task_id:
            rows = self.q("SELECT * FROM runs WHERE task_id=? ORDER BY started_at DESC LIMIT ?", (task_id, limit))
        else:
            rows = self.q("SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ events
    def add_event(self, kind: str, message: str, level: str = "info", project_id: str | None = None,
                  task_id: str | None = None, agent_id: str | None = None, data: Any = None) -> dict:
        ts = time.time()
        eid = self.x("INSERT INTO events(ts,project_id,task_id,agent_id,kind,level,message,data) VALUES(?,?,?,?,?,?,?,?)",
                     (ts, project_id, task_id, agent_id, kind, level, message, _j(data)))
        return {"id": eid, "ts": ts, "project_id": project_id, "task_id": task_id, "agent_id": agent_id,
                "kind": kind, "level": level, "message": message, "data": data}

    def list_events(self, after_id: int = 0, limit: int = 300, project_id: str | None = None,
                    task_id: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM events WHERE id>?", [after_id]
        if project_id:
            sql += " AND project_id=?"
            args.append(project_id)
        if task_id:
            sql += " AND task_id=?"
            args.append(task_id)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        rows = [dict(r) for r in self.q(sql, args)]
        for r in rows:
            r["data"] = _uj(r["data"])
        return list(reversed(rows))

    # ------------------------------------------------------------------ usage
    def add_usage(self, source: str, provider: str, model: str, input_tokens: int, output_tokens: int,
                  cached_tokens: int = 0, cost_usd: float = 0.0, estimated: bool = True,
                  project_id: str | None = None, task_id: str | None = None, ref: str | None = None) -> None:
        self.x("INSERT INTO usage(ts,project_id,task_id,source,provider,model,input_tokens,output_tokens,"
               "cached_tokens,cost_usd,estimated,ref) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
               (time.time(), project_id, task_id, source, provider, model, int(input_tokens or 0),
                int(output_tokens or 0), int(cached_tokens or 0), float(cost_usd or 0), 1 if estimated else 0, ref))

    def usage_summary(self, project_id: str | None = None) -> dict[str, Any]:
        sql = ("SELECT source, provider, SUM(input_tokens) i, SUM(output_tokens) o, SUM(cached_tokens) c, "
               "SUM(cost_usd) usd, COUNT(*) n FROM usage")
        args: list[Any] = []
        if project_id:
            sql += " WHERE project_id=?"
            args.append(project_id)
        sql += " GROUP BY source, provider"
        out: dict[str, Any] = {"cloud": {"input": 0, "output": 0, "cached": 0, "cost_usd": 0.0, "calls": 0},
                               "local": {"input": 0, "output": 0, "cached": 0, "cost_usd": 0.0, "calls": 0},
                               "by_provider": []}
        for r in self.q(sql, args):
            bucket = out["cloud" if r["source"] == "cloud" else "local"]
            bucket["input"] += r["i"] or 0
            bucket["output"] += r["o"] or 0
            bucket["cached"] += r["c"] or 0
            bucket["cost_usd"] += r["usd"] or 0.0
            bucket["calls"] += r["n"] or 0
            out["by_provider"].append({"source": r["source"], "provider": r["provider"], "input": r["i"] or 0,
                                       "output": r["o"] or 0, "cached": r["c"] or 0,
                                       "cost_usd": round(r["usd"] or 0.0, 4), "calls": r["n"]})
        return out

    def cloud_tokens_used(self, project_id: str) -> int:
        row = self.one("SELECT COALESCE(SUM(input_tokens+output_tokens),0) t FROM usage WHERE project_id=? AND source='cloud'",
                       (project_id,))
        return int(row["t"]) if row else 0

    def local_tokens_for_task(self, task_id: str) -> int:
        row = self.one("SELECT COALESCE(SUM(input_tokens+output_tokens),0) t FROM usage WHERE task_id=? AND source='local'",
                       (task_id,))
        return int(row["t"]) if row else 0

    # ------------------------------------------------------------------ agents
    def upsert_agent(self, a: dict) -> None:
        self.x("INSERT INTO agents(id,name,specialty,model,executor,tools,permissions,enabled,config,updated_at)"
               " VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,"
               " specialty=excluded.specialty, model=excluded.model, executor=excluded.executor,"
               " tools=excluded.tools, permissions=excluded.permissions, enabled=excluded.enabled,"
               " config=excluded.config, updated_at=excluded.updated_at",
               (a["id"], a.get("name"), a.get("specialty"), a.get("model", ""), a.get("executor", "nativo"),
                _j(a.get("tools", [])), _j(a.get("permissions", {})), 1 if a.get("enabled", True) else 0,
                _j(a.get("config", {})), time.time()))

    def list_agents(self) -> list[dict]:
        out = []
        for r in self.q("SELECT * FROM agents ORDER BY id"):
            a = dict(r)
            a["tools"] = _uj(a["tools"], [])
            a["permissions"] = _uj(a["permissions"], {})
            a["config"] = _uj(a["config"], {})
            a["enabled"] = bool(a["enabled"])
            out.append(a)
        return out

    def get_agent(self, aid: str) -> dict | None:
        for a in self.list_agents():
            if a["id"] == aid:
                return a
        return None

    # ------------------------------------------------------------------ memory
    def add_memory(self, kind: str, title: str, content: str, project_id: str | None = None,
                   tags: list[str] | None = None, classification: str = "interno", source: str = "") -> int:
        return self.x("INSERT INTO memory(project_id,kind,title,content,tags,classification,source,created_at)"
                      " VALUES(?,?,?,?,?,?,?,?)",
                      (project_id, kind, title, content, " ".join(tags or []), classification, source, time.time()))

    def search_memory(self, query: str, project_id: str | None = None, limit: int = 10) -> list[dict]:
        rows: list[sqlite3.Row]
        terms = [t for t in "".join(c if c.isalnum() else " " for c in query).split() if len(t) > 1]
        if self.fts and terms:
            match = " OR ".join(f'"{t}"' for t in terms[:12])
            sql = ("SELECT m.*, bm25(memory_fts) score FROM memory_fts JOIN memory m ON m.id=memory_fts.rowid "
                   "WHERE memory_fts MATCH ?")
            args: list[Any] = [match]
            if project_id:
                sql += " AND (m.project_id=? OR m.project_id IS NULL)"
                args.append(project_id)
            sql += " ORDER BY score LIMIT ?"
            args.append(limit)
            rows = self.q(sql, args)
        else:
            like = f"%{query}%"
            sql = "SELECT *, 0 score FROM memory WHERE (title LIKE ? OR content LIKE ?)"
            args = [like, like]
            if project_id:
                sql += " AND (project_id=? OR project_id IS NULL)"
                args.append(project_id)
            sql += " ORDER BY created_at DESC LIMIT ?"
            args.append(limit)
            rows = self.q(sql, args)
        return [dict(r) for r in rows]

    def list_memory(self, project_id: str | None = None, kind: str | None = None, limit: int = 100) -> list[dict]:
        sql, args = "SELECT * FROM memory WHERE 1=1", []
        if project_id:
            sql += " AND project_id=?"
            args.append(project_id)
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        sql += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in self.q(sql, args)]

    # ------------------------------------------------------------------ attachments (anexos do usuário)
    def add_attachment(self, project_id: str, name: str, size: int, sha256: str, mime: str, kind: str,
                       detail: str = "", note: str = "", created_by: str = "usuario") -> dict:
        """Grava o anexo; um anexo com o mesmo nome no projeto é substituído (nova versão)."""
        aid = new_id("anx")
        with self._lock:
            self.conn.execute("DELETE FROM attachments WHERE project_id=? AND name=?", (project_id, name))
            self.conn.execute(
                "INSERT INTO attachments(id,project_id,name,size,sha256,mime,kind,detail,note,created_by,created_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (aid, project_id, name, int(size), sha256, mime, kind, detail, note, created_by, time.time()))
        return self.get_attachment(project_id, aid)  # type: ignore[return-value]

    def list_attachments(self, project_id: str) -> list[dict]:
        return [dict(r) for r in self.q("SELECT * FROM attachments WHERE project_id=? ORDER BY created_at, name",
                                         (project_id,))]

    def get_attachment(self, project_id: str, ref: str) -> dict | None:
        row = self.one("SELECT * FROM attachments WHERE project_id=? AND (id=? OR name=?)", (project_id, ref, ref))
        return dict(row) if row else None

    def delete_attachment(self, project_id: str, attachment_id: str) -> None:
        self.x("DELETE FROM attachments WHERE project_id=? AND id=?", (project_id, attachment_id))

    # ------------------------------------------------------------------ orchestrator runs
    def create_orch_run(self, project_id: str | None, orchestrator: str, role: str, prompt: str) -> str:
        oid = new_id("orq")
        self.x("INSERT INTO orchestrator_runs(id,project_id,orchestrator,role,status,prompt,started_at)"
               " VALUES(?,?,?,?,?,?,?)", (oid, project_id, orchestrator, role, RUNNING, prompt, time.time()))
        return oid

    def update_orch_run(self, oid: str, **fields: Any) -> None:
        allowed = {"status", "session_id", "finished_at", "input_tokens", "output_tokens", "cached_tokens",
                   "cost_usd", "result", "error", "turns"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE orchestrator_runs SET {cols} WHERE id=?", (*fields.values(), oid))  # nosec B608 - colunas filtradas por lista fixa

    def list_orch_runs(self, project_id: str | None = None, limit: int = 50) -> list[dict]:
        if project_id:
            rows = self.q("SELECT * FROM orchestrator_runs WHERE project_id=? ORDER BY started_at DESC LIMIT ?",
                          (project_id, limit))
        else:
            rows = self.q("SELECT * FROM orchestrator_runs ORDER BY started_at DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def get_orch_run(self, oid: str) -> dict | None:
        row = self.one("SELECT * FROM orchestrator_runs WHERE id=?", (oid,))
        return dict(row) if row else None

    # ------------------------------------------------------------------ benchmarks
    BENCH_COLS = ("id", "ts", "job", "scenario", "task", "orchestrator", "executor_model", "project_id", "status",
                  "seconds", "cloud_input", "cloud_output", "cloud_cached", "cost_usd", "cost_kind", "local_input",
                  "local_output", "passed", "visible_passed", "tasks", "attempts", "failures", "interventions",
                  "errors", "hardware", "notes")

    def add_bench_result(self, row: dict[str, Any]) -> None:
        vals = []
        for c in self.BENCH_COLS:
            v = row.get(c)
            if c in ("hardware", "notes"):
                v = _j(v or {})
            elif c in ("passed", "visible_passed"):
                v = None if v is None else (1 if v else 0)
            vals.append(v)
        marks = ",".join("?" * len(self.BENCH_COLS))
        self.x(f"INSERT INTO bench_results({','.join(self.BENCH_COLS)}) VALUES({marks})", vals)  # nosec B608 - colunas fixas

    def list_bench_results(self, limit: int = 200) -> list[dict]:
        out = []
        for r in self.q("SELECT * FROM bench_results ORDER BY ts DESC LIMIT ?", (limit,)):
            d = dict(r)
            d["hardware"] = _uj(d["hardware"], {})
            d["notes"] = _uj(d["notes"], {})
            d["passed"] = None if d["passed"] is None else bool(d["passed"])
            d["visible_passed"] = None if d["visible_passed"] is None else bool(d["visible_passed"])
            out.append(d)
        return out

    # ------------------------------------------------------------------ approvals
    def create_approval(self, kind: str, request: dict, project_id: str | None = None,
                        task_id: str | None = None) -> str:
        aid = new_id("apr")
        self.x("INSERT INTO approvals(id,ts,project_id,task_id,kind,request,status) VALUES(?,?,?,?,?,?,?)",
               (aid, time.time(), project_id, task_id, kind, _j(request), "pendente"))
        return aid

    def decide_approval(self, aid: str, approve: bool, by: str = "usuario") -> None:
        self.x("UPDATE approvals SET status=?, decided_at=?, decided_by=? WHERE id=? AND status='pendente'",
               ("aprovada" if approve else "negada", time.time(), by, aid))

    def get_approval(self, aid: str) -> dict | None:
        row = self.one("SELECT * FROM approvals WHERE id=?", (aid,))
        if not row:
            return None
        d = dict(row)
        d["request"] = _uj(d["request"], {})
        return d

    def list_approvals(self, status: str | None = "pendente") -> list[dict]:
        rows = self.q("SELECT * FROM approvals WHERE (? IS NULL OR status=?) ORDER BY ts DESC LIMIT 100",
                      (status, status))
        out = []
        for r in rows:
            d = dict(r)
            d["request"] = _uj(d["request"], {})
            out.append(d)
        return out
