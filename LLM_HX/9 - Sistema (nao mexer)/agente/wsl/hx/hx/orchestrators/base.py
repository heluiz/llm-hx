"""Tipos comuns e execução das CLIs (no próprio Linux ou no Windows pela ponte)."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from ..hostbridge import HostBridge

LineFn = Callable[[str], None]

# Sinais de limite de uso / indisponibilidade (para acionar a contingência)
_LIMIT = re.compile(r"(usage limit|rate.?limit|limit reached|limite de uso|quota|exceeded your|too many requests|"
                    r"\b429\b|hit your (usage )?limit|plan limit|credit balance|out of credits|overloaded|\b529\b)", re.I)
_UNAVAILABLE = re.compile(r"(not logged in|please run .*login|authentication|unauthorized|\b401\b|command not found|"
                          r"no such file|não é reconhecido|is not recognized|ENOENT|network error|ECONNREFUSED)", re.I)


@dataclass
class OrchResult:
    status: str  # ok | limite | indisponivel | erro | cancelado | orcamento
    text: str = ""
    session_id: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0
    cost_reported: bool = False  # True quando a própria CLI informou o custo
    turns: int = 0
    error: str = ""
    raw_tail: list[str] = field(default_factory=list)


def classify_failure(text: str) -> str:
    if _LIMIT.search(text or ""):
        return "limite"
    if _UNAVAILABLE.search(text or ""):
        return "indisponivel"
    return "erro"


# A ponte não conseguiu ler o código de saída da CLI (o Windows PowerShell 5.1 às vezes perde o
# ExitCode). Quem chamou decide pelo que a própria CLI escreveu (evento "result", "turn.completed").
EXIT_UNKNOWN = -1


def exit_code_of(value: Any) -> int:
    """Código de saída vindo da ponte: vazio ou inválido vira EXIT_UNKNOWN em vez de derrubar a execução."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return EXIT_UNKNOWN


class Runner:
    """Executa uma CLI e entrega as linhas de saída. Duas implementações: local e ponte."""

    where = "?"

    async def available(self, binary: str) -> tuple[bool, str]:
        raise NotImplementedError

    async def run(self, argv: list[str], stdin_text: str, env: dict[str, str], files: dict[str, str],
                  on_line: LineFn, timeout: float, cancel: asyncio.Event | None) -> tuple[int, str]:
        raise NotImplementedError


class LocalRunner(Runner):
    """A CLI está instalada e autenticada no mesmo Linux da plataforma."""

    where = "linux"

    def __init__(self, scratch: Path):
        self.scratch = scratch

    async def available(self, binary: str) -> tuple[bool, str]:
        path = shutil.which(binary)
        return (True, path) if path else (False, f"'{binary}' não está instalado neste Linux")

    async def run(self, argv, stdin_text, env, files, on_line, timeout, cancel):
        self.scratch.mkdir(parents=True, exist_ok=True)
        run_dir = Path(tempfile.mkdtemp(prefix="orq-", dir=self.scratch))
        for name, content in (files or {}).items():
            p = run_dir / name
            p.write_text(content, encoding="utf-8")
            os.chmod(p, 0o600)
        argv = [a.replace("@@RUNDIR@@", str(run_dir)) for a in argv]
        full_env = dict(os.environ)
        full_env.update(env or {})
        proc = await asyncio.create_subprocess_exec(*argv, cwd=str(run_dir), env=full_env,
                                                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.STDOUT, start_new_session=True)
        assert proc.stdin and proc.stdout
        proc.stdin.write((stdin_text or "").encode("utf-8"))
        await proc.stdin.drain()
        proc.stdin.close()
        tail: list[str] = []

        async def read() -> None:
            assert proc.stdout
            async for raw in proc.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\n")
                tail.append(line)
                del tail[:-400]
                on_line(line)

        reader = asyncio.create_task(read())
        waiter = asyncio.create_task(proc.wait())
        stopper = asyncio.create_task(cancel.wait()) if cancel else None
        done, _ = await asyncio.wait({waiter} | ({stopper} if stopper else set()), timeout=timeout,
                                     return_when=asyncio.FIRST_COMPLETED)
        if waiter not in done:
            try:
                os.killpg(proc.pid, 9)
            except ProcessLookupError:
                pass
            await proc.wait()
        if stopper:
            stopper.cancel()
        try:
            await asyncio.wait_for(reader, 5)
        except asyncio.TimeoutError:
            reader.cancel()
        shutil.rmtree(run_dir, ignore_errors=True)
        code = proc.returncode if waiter in done else (130 if cancel and cancel.is_set() else 124)
        return code, "\n".join(tail)


class HostRunner(Runner):
    """A CLI roda no Windows, com a autenticação que o usuário já tem, pela ponte hx-host."""

    where = "windows"

    def __init__(self, bridge: HostBridge):
        self.bridge = bridge

    async def available(self, binary: str) -> tuple[bool, str]:
        if not self.bridge.connected:
            return False, "ponte do Windows desconectada"
        clis = (self.bridge.inventory or {}).get("clis", {})
        info = clis.get(binary)
        if not info or not info.get("path"):
            return False, f"'{binary}' não encontrado no Windows"
        return True, f"{info.get('path')} {info.get('version', '')}".strip()

    async def run(self, argv, stdin_text, env, files, on_line, timeout, cancel):
        job = self.bridge.submit("orchestrator.run", {"argv": argv, "stdin": stdin_text, "env": env,
                                                      "files": files, "timeout_s": int(timeout)})
        tail: list[str] = []

        async def consume() -> None:
            async for line in self.bridge.stream(job, timeout + 60):
                tail.append(line)
                del tail[:-400]
                on_line(line)

        consumer = asyncio.create_task(consume())
        stopper = asyncio.create_task(cancel.wait()) if cancel else None
        done, _ = await asyncio.wait({consumer} | ({stopper} if stopper else set()), timeout=timeout + 90,
                                     return_when=asyncio.FIRST_COMPLETED)
        if consumer not in done:
            self.bridge.cancel(job.id)
            consumer.cancel()
            if stopper:
                stopper.cancel()
            return (130 if cancel and cancel.is_set() else 124), "\n".join(tail)
        if stopper:
            stopper.cancel()
        exc = consumer.exception()
        if exc:
            return 127, f"{exc}\n" + "\n".join(tail)
        result = job.result or {}
        err = result.get("error")
        return exit_code_of(result.get("exit_code", 1)), "\n".join(tail) + (f"\n{err}" if err else "")


class Orchestrator:
    id = "base"
    name = "Base"
    source = "cloud"  # cloud | local

    async def available(self) -> tuple[bool, str]:
        raise NotImplementedError

    async def run(self, prompt: str, *, project: dict | None, session_id: str = "", cancel: asyncio.Event | None = None,
                  on_line: LineFn | None = None, timeout: float = 3600, max_turns: int = 60) -> OrchResult:
        raise NotImplementedError


def safe_json(line: str) -> dict[str, Any] | None:
    line = line.strip()
    if not line.startswith("{"):
        return None
    try:
        v = json.loads(line)
        return v if isinstance(v, dict) else None
    except ValueError:
        return None


AsyncFn = Callable[..., Awaitable[Any]]
