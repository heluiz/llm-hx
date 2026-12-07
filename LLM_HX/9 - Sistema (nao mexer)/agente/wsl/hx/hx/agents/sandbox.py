"""Execução isolada de processos dos agentes.

Modos:
  same-user   o processo roda com o mesmo usuário da plataforma (desenvolvimento/testes)
  sudo-user   o processo roda como o usuário do agente (padrão "agente") por meio do
              wrapper hx-run, liberado no sudoers só para ele. Assim os executores não
              leem o banco, o token da API nem a auditoria da plataforma.

Sempre: grupo de processos próprio (o botão de emergência derruba tudo), ambiente sem
segredos, tempo limite e saída limitada.
"""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from ..security.redact import sanitize_env

_RUNNING: dict[int, str] = {}  # pid -> rótulo (para a parada de emergência)
_TAGS: dict[int, str] = {}  # pid do sudo -> marca da execução (modo isolado)
_ISOLATED: list[str] = []  # ["sudo", "-n", "-u", agente, "--", hx-run] quando há modo isolado


@dataclass
class ProcResult:
    exit_code: int
    output: str
    timed_out: bool
    seconds: float
    cancelled: bool = False


def running_processes() -> dict[int, str]:
    return dict(_RUNNING)


def _isolated_kill(*args: str) -> int:
    """No modo isolado o SIGKILL no sudo não chega aos filhos: quem derruba é o hx-run, como o agente."""
    if not _ISOLATED:
        return 0
    try:
        r = subprocess.run([*_ISOLATED, *args], capture_output=True, text=True, timeout=20,  # nosec B603
                           stdin=subprocess.DEVNULL)
        return int((r.stdout or "0").strip().splitlines()[-1] or 0)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


def kill_all(sig: int = signal.SIGKILL) -> int:
    """Derruba todos os processos dos agentes (parada de emergência). Devolve quantos."""
    n = 0
    for pid in list(_RUNNING):
        try:
            os.killpg(pid, sig)
            n += 1
        except (ProcessLookupError, PermissionError):
            pass
        _RUNNING.pop(pid, None)
        _TAGS.pop(pid, None)
    return max(n, _isolated_kill("--kill-all"))


class Sandbox:
    def __init__(self, mode: str = "same-user", run_as: str = "agente", wrapper: str = "",
                 max_output_chars: int = 12000, extra_env: dict[str, str] | None = None):
        self.mode = mode
        self.run_as = run_as
        self.wrapper = wrapper
        self.max_output_chars = max_output_chars
        self.extra_env = extra_env or {}
        if mode == "sudo-user" and wrapper:
            _ISOLATED[:] = ["sudo", "-n", "-u", run_as, "--", wrapper]

    def build_argv(self, argv: list[str], cwd: Path, timeout: int, env_extra: dict[str, str] | None = None,
                   tag: str = "") -> list[str]:
        if self.mode == "sudo-user":
            if not self.wrapper:
                raise RuntimeError("modo sudo-user exige o caminho do hx-run (sandbox.exec_wrapper)")
            env_args: list[str] = []
            for k, v in {**self.extra_env, **(env_extra or {})}.items():
                env_args += ["--env", f"{k}={v}"]
            tag_args = ["--tag", tag] if tag else []
            return ["sudo", "-n", "-u", self.run_as, "--", self.wrapper, "--cwd", str(cwd),
                    "--timeout", str(timeout), *tag_args, *env_args, "--", *argv]
        return argv

    def tool_dirs(self) -> list[str]:
        """Pastas onde as ferramentas do usuário do agente costumam ficar (OpenCode, Claude Code)."""
        home = f"/home/{self.run_as}" if self.mode == "sudo-user" else os.path.expanduser("~")
        return [f"{home}/.opencode/bin", f"{home}/.local/bin", "/usr/local/bin", "/usr/bin"]

    def env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        base = sanitize_env(dict(os.environ))
        base.update({"HX_SANDBOX": "1", "GIT_TERMINAL_PROMPT": "0", "PYTHONDONTWRITEBYTECODE": "1",
                     "PIP_DISABLE_PIP_VERSION_CHECK": "1", "NO_COLOR": "1"})
        base.update(self.extra_env)
        if extra:
            base.update(extra)
        return base

    async def run(self, argv: list[str], cwd: Path, timeout: int = 600, label: str = "agente",
                  env_extra: dict[str, str] | None = None, stdin_data: bytes | None = None,
                  cancel: asyncio.Event | None = None, keep_env: bool = False,
                  log_path: Path | None = None, cap_bytes: int | None = None) -> ProcResult:
        tag = uuid.uuid4().hex[:16] if self.mode == "sudo-user" else ""
        full = self.build_argv(argv, cwd, timeout, env_extra, tag=tag)
        env = dict(os.environ) if keep_env else self.env(env_extra)
        if keep_env and env_extra:
            env.update(env_extra)
        # no modo isolado quem entra na pasta do projeto é o hx-run (como o agente);
        # a plataforma não precisa (nem deve) usar a pasta do agente como diretório atual
        local_cwd = "/" if self.mode == "sudo-user" else str(cwd)
        t0 = time.monotonic()
        proc = await asyncio.create_subprocess_exec(
            *full, cwd=local_cwd, env=env,
            stdin=asyncio.subprocess.PIPE if stdin_data is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, start_new_session=True)
        _RUNNING[proc.pid] = label
        if tag:
            _TAGS[proc.pid] = tag
        chunks: list[bytes] = []
        size = 0
        cap = cap_bytes or self.max_output_chars * 4
        log_fh = log_path.open("ab") if log_path else None

        async def reader() -> None:
            nonlocal size
            assert proc.stdout is not None
            while True:
                b = await proc.stdout.read(65536)
                if not b:
                    break
                if log_fh:
                    log_fh.write(b)
                    log_fh.flush()
                if size < cap:
                    chunks.append(b[: cap - size])
                size += len(b)

        async def feeder() -> None:
            if stdin_data is not None and proc.stdin is not None:
                try:
                    proc.stdin.write(stdin_data)
                    await proc.stdin.drain()
                finally:
                    proc.stdin.close()

        timed_out = cancelled = False
        rtask = asyncio.create_task(reader())
        ftask = asyncio.create_task(feeder())
        wtask = asyncio.create_task(proc.wait())
        ctask = asyncio.create_task(cancel.wait()) if cancel else None
        try:
            waits = {wtask} | ({ctask} if ctask else set())
            done, _ = await asyncio.wait(waits, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
            if wtask not in done:
                timed_out = ctask not in done if ctask else True
                cancelled = bool(ctask and ctask in done)
                self._kill(proc.pid)
                try:
                    await asyncio.wait_for(proc.wait(), 10)
                except asyncio.TimeoutError:
                    pass
        except asyncio.CancelledError:
            self._kill(proc.pid)
            raise
        finally:
            if ctask:
                ctask.cancel()
            try:
                await asyncio.wait_for(rtask, 5)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                rtask.cancel()
            ftask.cancel()
            _RUNNING.pop(proc.pid, None)
            _TAGS.pop(proc.pid, None)
            if log_fh:
                log_fh.close()
        out = b"".join(chunks).decode("utf-8", errors="replace")
        if size > cap:
            out += f"\n...[saída cortada: {size - cap} bytes a mais]"
        code = proc.returncode if proc.returncode is not None else -9
        if timed_out:
            code = 124
        return ProcResult(code, out, timed_out, time.monotonic() - t0, cancelled)

    async def shell(self, command: str, cwd: Path, timeout: int = 600, **kw) -> ProcResult:
        return await self.run(["bash", "-c", command], cwd, timeout, **kw)

    async def mkproj(self, name: str) -> ProcResult:
        """Cria /home/<agente>/projetos/<name> como o usuário do agente (modo sudo-user)."""
        if self.mode != "sudo-user":
            raise RuntimeError("mkproj só existe no modo sudo-user")
        argv = ["sudo", "-n", "-u", self.run_as, "--", self.wrapper, "--mkproj", name]
        t0 = time.monotonic()
        proc = await asyncio.create_subprocess_exec(*argv, cwd="/", env=self.env(), stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.STDOUT, stdin=asyncio.subprocess.DEVNULL)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), 60)
        except asyncio.TimeoutError:
            proc.kill()
            return ProcResult(124, "tempo esgotado", True, time.monotonic() - t0)
        return ProcResult(proc.returncode or 0, out.decode("utf-8", errors="replace"), False, time.monotonic() - t0)

    @staticmethod
    def _kill(pid: int) -> None:
        tag = _TAGS.get(pid)
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(pid, sig)
            except (ProcessLookupError, PermissionError):
                break
            time.sleep(0.2)
        if tag:  # o que o agente deixou rodando (inclusive em segundo plano) também cai
            _isolated_kill("--kill-tag", tag)
