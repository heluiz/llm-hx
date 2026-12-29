"""Lado do servidor da ponte com o Windows (hx-host.ps1).

A plataforma roda na distro isolada; o Windows tem as coisas que não devem entrar na
distro: as CLIs oficiais já autenticadas (Claude Code, Codex), o llama-server com a GPU
e os sensores de hardware. A ponte é um cliente que SÓ faz conexões de saída para
127.0.0.1:8077, com um token próprio, e executa apenas ações de uma lista fechada:

  orchestrator.run   roda claude/codex/opencode em pasta vazia, só com as ferramentas hx_*
  model.start/stop   liga/desliga o llama-server com um modelo da pasta C:\\LLM\\models
  doctor             inventário de hardware e programas
  process.kill       derruba um job em andamento (parada de emergência)
  manut.ler/gerar    relatório do HX System Manager, sem caminhos pessoais (sem parâmetros)
"""

from __future__ import annotations

import asyncio
import secrets
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

ALLOWED_JOBS = {"orchestrator.run", "model.start", "model.stop", "model.status", "doctor", "process.kill",
                "manut.ler", "manut.gerar"}


@dataclass
class Job:
    id: str
    type: str
    params: dict[str, Any]
    created: float = field(default_factory=time.time)
    lines: asyncio.Queue = field(default_factory=asyncio.Queue)
    done: asyncio.Future | None = None
    result: dict[str, Any] = field(default_factory=dict)
    taken: bool = False


class HostBridge:
    def __init__(self, token: str | None = None):
        self.token = token or secrets.token_urlsafe(32)
        self._queue: asyncio.Queue[Job] = asyncio.Queue()
        self.jobs: dict[str, Job] = {}
        self.last_seen = 0.0
        self.inventory: dict[str, Any] = {}
        self.metrics: dict[str, Any] = {}
        self.metrics_at = 0.0

    @property
    def connected(self) -> bool:
        return time.time() - self.last_seen < 20

    def touch(self) -> None:
        self.last_seen = time.time()

    # ------------------------------------------------------------------ lado da plataforma
    def submit(self, jtype: str, params: dict[str, Any]) -> Job:
        if jtype not in ALLOWED_JOBS:
            raise ValueError(f"ação não permitida na ponte: {jtype}")
        job = Job(id=f"job_{uuid.uuid4().hex[:12]}", type=jtype, params=params,
                  done=asyncio.get_running_loop().create_future())
        self.jobs[job.id] = job
        self._queue.put_nowait(job)
        return job

    async def stream(self, job: Job, timeout: float) -> AsyncIterator[str]:
        """Linhas de saída do job até ele terminar (ou estourar o tempo)."""
        end = time.monotonic() + timeout
        assert job.done is not None
        while True:
            if job.done.done() and job.lines.empty():
                return
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise asyncio.TimeoutError
            try:
                line = await asyncio.wait_for(job.lines.get(), timeout=min(remaining, 2.0))
                yield line
            except asyncio.TimeoutError:
                if not self.connected and not job.taken and time.monotonic() - (end - timeout) > 30:
                    raise ConnectionError("a ponte do Windows não está conectada")
                continue

    async def action(self, jtype: str, params: dict[str, Any], timeout: float = 180) -> dict[str, Any]:
        if not self.connected:
            raise ConnectionError("a ponte do Windows não está conectada (abra o LLM-HX pelo atalho)")
        job = self.submit(jtype, params)
        assert job.done is not None
        try:
            await asyncio.wait_for(asyncio.shield(job.done), timeout)
        except asyncio.TimeoutError as exc:
            raise TimeoutError(f"a ponte não respondeu em {timeout:.0f}s ({jtype})") from exc
        return job.result

    def cancel(self, job_id: str) -> None:
        if job_id in self.jobs:
            try:
                self.submit("process.kill", {"job_id": job_id})
            except RuntimeError:
                pass

    def cancel_all(self) -> int:
        n = 0
        for j in list(self.jobs.values()):
            if j.done is not None and not j.done.done() and j.type == "orchestrator.run":
                self.cancel(j.id)
                n += 1
        return n

    # ------------------------------------------------------------------ lado da ponte (HTTP)
    async def next_job(self, wait: float = 25.0) -> dict[str, Any] | None:
        self.touch()
        try:
            job = await asyncio.wait_for(self._queue.get(), timeout=max(0.1, min(wait, 30.0)))
        except asyncio.TimeoutError:
            return None
        job.taken = True
        return {"id": job.id, "type": job.type, "params": job.params}

    def push_lines(self, job_id: str, lines: list[str]) -> None:
        self.touch()
        job = self.jobs.get(job_id)
        if job:
            for ln in lines[:5000]:
                job.lines.put_nowait(str(ln)[:20000])

    def finish(self, job_id: str, result: dict[str, Any]) -> None:
        self.touch()
        job = self.jobs.get(job_id)
        if job and job.done is not None and not job.done.done():
            job.result = result
            job.done.set_result(result)
        # limpeza de jobs antigos
        cutoff = time.time() - 3600
        for jid in [k for k, v in self.jobs.items() if v.created < cutoff and v.done is not None and v.done.done()]:
            self.jobs.pop(jid, None)

    def update_metrics(self, m: dict[str, Any]) -> None:
        self.touch()
        self.metrics = m
        self.metrics_at = time.time()

    def update_inventory(self, inv: dict[str, Any]) -> None:
        self.touch()
        self.inventory = inv
