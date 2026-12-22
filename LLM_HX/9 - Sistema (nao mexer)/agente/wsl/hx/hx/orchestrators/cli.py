"""Claude Code, Codex e OpenCode como orquestradores, pelos modos não interativos OFICIAIS
(`claude -p`, `codex exec`, `opencode run`). A autenticação é a que o usuário já fez na
própria CLI — nada de extrair tokens. O orquestrador roda numa pasta vazia e só pode usar
as ferramentas hx_* (MCP): todo o trabalho acontece na área isolada dos agentes locais.
"""

from __future__ import annotations

import json
from typing import Any

from .base import EXIT_UNKNOWN, OrchResult, Orchestrator, Runner, classify_failure, safe_json

BLOCKED_CLAUDE_TOOLS = ["Bash", "Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch", "Task"]


def _short(s: str, n: int = 160) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


class ClaudeCodeOrchestrator(Orchestrator):
    id = "claude"
    name = "Claude Code"

    def __init__(self, runner: Runner, mcp_url: str, token: str, model: str = "", extra_args: list[str] | None = None):
        self.runner = runner
        self.mcp_url = mcp_url
        self.token = token
        self.model = model
        self.extra_args = extra_args or []

    async def available(self) -> tuple[bool, str]:
        return await self.runner.available("claude")

    def build(self, session_id: str, max_turns: int) -> tuple[list[str], dict[str, str]]:
        # alwaysLoad: as ferramentas hx_* entram já no início, sem a ida e volta extra do ToolSearch
        mcp_cfg = {"mcpServers": {"hx": {"type": "http", "url": self.mcp_url, "alwaysLoad": True,
                                         "headers": {"Authorization": f"Bearer {self.token}"}}}}
        argv = ["claude", "-p", "--output-format", "stream-json", "--verbose",
                "--mcp-config", "@@RUNDIR@@/mcp.json", "--strict-mcp-config",
                "--allowedTools", "mcp__hx", "--disallowedTools", *BLOCKED_CLAUDE_TOOLS,
                "--permission-mode", "dontAsk", "--max-turns", str(max_turns)]
        if self.model:
            argv += ["--model", self.model]
        if session_id:
            argv += ["--resume", session_id]
        argv += self.extra_args
        return argv, {"mcp.json": json.dumps(mcp_cfg)}

    async def run(self, prompt, *, project, session_id="", cancel=None, on_line=None, timeout=3600, max_turns=60):
        argv, files = self.build(session_id, max_turns)
        state: dict[str, Any] = {"result": None, "session": session_id, "last_text": ""}
        emit = on_line or (lambda s: None)

        def handle(line: str) -> None:
            ev = safe_json(line)
            if ev is None:
                if line.strip():
                    emit(_short(line))
                return
            t = ev.get("type")
            if t == "system" and ev.get("session_id"):
                state["session"] = ev["session_id"]
            elif t == "assistant":
                for block in (ev.get("message") or {}).get("content") or []:
                    if block.get("type") == "text" and block.get("text", "").strip():
                        state["last_text"] = block["text"]
                        emit("💬 " + _short(block["text"]))
                    elif block.get("type") == "tool_use":
                        emit(f"→ {block.get('name', '').replace('mcp__hx__', '')} {_short(json.dumps(block.get('input', {}), ensure_ascii=False), 120)}")
            elif t == "result":
                state["result"] = ev

        code, out = await self.runner.run(argv, prompt, {}, files, handle, timeout, cancel)
        res = state["result"] or {}
        usage = res.get("usage") or {}
        cache_read = int(usage.get("cache_read_input_tokens") or 0)
        cache_new = int(usage.get("cache_creation_input_tokens") or 0)
        r = OrchResult(status="ok", text=str(res.get("result") or state["last_text"] or ""),
                       session_id=str(res.get("session_id") or state["session"] or ""),
                       input_tokens=int(usage.get("input_tokens") or 0) + cache_read + cache_new,
                       output_tokens=int(usage.get("output_tokens") or 0), cached_tokens=cache_read,
                       cost_usd=float(res.get("total_cost_usd") or 0.0), cost_reported="total_cost_usd" in res,
                       turns=int(res.get("num_turns") or 0), raw_tail=out.splitlines()[-30:])
        if code == 130:
            r.status = "cancelado"
        elif not res or res.get("is_error") or code not in (0, EXIT_UNKNOWN):
            # código desconhecido (ponte) com evento "result" de sucesso conta como ok
            # com o evento "result", o motivo está nele: a conversa pode falar de quota ou 429 sem ser limite
            why = " ".join(str(res.get(k) or "") for k in ("result", "subtype", "errors")) if res else out
            r.status = classify_failure(why)
            r.error = ((why.strip() if res else "") or r.text or out)[-2000:]
        return r


class CodexOrchestrator(Orchestrator):
    id = "codex"
    name = "OpenAI Codex"

    def __init__(self, runner: Runner, mcp_url: str, token: str, model: str = "", extra_args: list[str] | None = None):
        self.runner = runner
        self.mcp_url = mcp_url
        self.token = token
        self.model = model
        self.extra_args = extra_args or []

    async def available(self) -> tuple[bool, str]:
        return await self.runner.available("codex")

    def build(self, session_id: str) -> tuple[list[str], dict[str, str]]:
        # Valores sem aspas: o Codex lê o valor como TOML e, se não for TOML válido, usa como texto.
        # Assim nenhuma aspa precisa atravessar o cmd/PowerShell do Windows.
        cfg = ["-c", f"mcp_servers.hx.url={self.mcp_url}",
               "-c", "mcp_servers.hx.bearer_token_env_var=HX_MCP_TOKEN",
               "-c", "mcp_servers.hx.tool_timeout_sec=300",
               # sem aprovação humana: no modo não interativo o Codex recusaria cada pedido (caixa de areia read-only)
               "-c", "approval_policy=never",
               # as ferramentas do LLM-HX (e só elas) vêm pré-aprovadas: a plataforma aplica as próprias regras
               "-c", "mcp_servers.hx.default_tools_approval_mode=approve"]
        base = ["codex", "exec"] + (["resume", session_id] if session_id else [])
        argv = base + ["--json", "--skip-git-repo-check", "--sandbox", "read-only", *cfg]
        if self.model:
            argv += ["--model", self.model]
        argv += self.extra_args + ["-"]
        return argv, {"HX_MCP_TOKEN": self.token}

    async def run(self, prompt, *, project, session_id="", cancel=None, on_line=None, timeout=3600, max_turns=60):
        argv, env = self.build(session_id)
        st: dict[str, Any] = {"thread": session_id, "text": "", "in": 0, "out": 0, "cached": 0, "turns": 0,
                              "failed": "", "completed": False, "mcp_calls": 0, "mcp_failed": 0, "mcp_error": ""}
        emit = on_line or (lambda s: None)

        def handle(line: str) -> None:
            ev = safe_json(line)
            if ev is None:
                if line.strip():
                    emit(_short(line))
                return
            t = ev.get("type", "")
            if t == "thread.started":
                st["thread"] = ev.get("thread_id", st["thread"])
            elif t == "turn.completed":
                u = ev.get("usage") or {}
                st["in"] += int(u.get("input_tokens") or 0)
                st["cached"] += int(u.get("cached_input_tokens") or 0)
                st["out"] += int(u.get("output_tokens") or 0) + int(u.get("reasoning_output_tokens") or 0)
                st["turns"] += 1
                st["completed"] = True
            elif t in ("turn.failed", "error"):
                err = ev.get("error") or {}
                st["failed"] = str(err.get("message") if isinstance(err, dict) else err or ev.get("message") or line)
            elif t.startswith("item."):
                item = ev.get("item") or {}
                it = item.get("type") or item.get("item_type") or ""
                if it == "agent_message" and t == "item.completed":
                    st["text"] = item.get("text", "")
                    emit("💬 " + _short(st["text"]))
                elif it == "mcp_tool_call" and t == "item.started":
                    st["mcp_calls"] += 1
                    emit(f"→ {item.get('tool', item.get('name', 'ferramenta'))} {_short(json.dumps(item.get('arguments', {}), ensure_ascii=False), 120)}")
                elif it == "mcp_tool_call" and t == "item.completed":
                    err = item.get("error")
                    if item.get("status") == "failed" or err:
                        msg = str((err.get("message") if isinstance(err, dict) else err) or "chamada recusada")
                        st["mcp_failed"] += 1
                        st["mcp_error"] = msg
                        emit(f"✕ {item.get('tool', 'ferramenta')}: {_short(msg, 160)}")

        code, out = await self.runner.run(argv, prompt, env, {}, handle, timeout, cancel)
        r = OrchResult(status="ok", text=st["text"], session_id=st["thread"], input_tokens=st["in"],
                       output_tokens=st["out"], cached_tokens=st["cached"], turns=st["turns"],
                       raw_tail=out.splitlines()[-30:])
        if code == 130:
            r.status = "cancelado"
        elif code not in (0, EXIT_UNKNOWN) or st["failed"] or not st["completed"]:
            r.status = classify_failure(st["failed"] or out)
            r.error = (st["failed"] or out)[-2000:]
        elif st["mcp_failed"] and st["mcp_failed"] >= st["mcp_calls"]:
            # terminou "normalmente", mas sem conseguir usar nenhuma ferramenta: não fez o trabalho
            r.status = "erro"
            r.error = (f"o Codex não conseguiu usar as ferramentas do LLM-HX ({st['mcp_failed']} chamada(s) "
                       f"recusada(s)): {st['mcp_error']}")[-2000:]
        return r


class OpenCodeOrchestrator(Orchestrator):
    id = "opencode"
    name = "OpenCode"

    def __init__(self, runner: Runner, mcp_url: str, token: str, model: str = "", source: str = "cloud"):
        self.runner = runner
        self.mcp_url = mcp_url
        self.token = token
        self.model = model
        self.source = source

    async def available(self) -> tuple[bool, str]:
        if not self.model:
            return False, "defina o modelo do OpenCode (ex.: openai/gpt-5.x ou llamacpp/local) nos ajustes"
        return await self.runner.available("opencode")

    async def run(self, prompt, *, project, session_id="", cancel=None, on_line=None, timeout=3600, max_turns=60):
        cfg = {"$schema": "https://opencode.ai/config.json", "model": self.model, "autoupdate": False,
               "share": "disabled",
               "mcp": {"hx": {"type": "remote", "url": self.mcp_url, "enabled": True,
                              "headers": {"Authorization": f"Bearer {self.token}"}}},
               "permission": {"edit": "deny", "bash": "deny", "webfetch": "deny", "external_directory": "deny"}}
        argv = ["opencode", "run", "--model", self.model, prompt]
        env = {"OPENCODE_CONFIG": "@@RUNDIR@@/opencode.json", "OPENCODE_DISABLE_AUTOUPDATE": "1"}
        lines: list[str] = []
        emit = on_line or (lambda s: None)

        def handle(line: str) -> None:
            lines.append(line)
            if line.strip():
                emit(_short(line))

        code, out = await self.runner.run(argv, "", env, {"opencode.json": json.dumps(cfg)}, handle, timeout, cancel)
        text = "\n".join(lines[-40:])
        r = OrchResult(status="ok", text=text, raw_tail=lines[-30:])
        if code == 130:
            r.status = "cancelado"
        elif code != 0:
            r.status = classify_failure(out)
            r.error = out[-2000:]
        return r
