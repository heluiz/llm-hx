"""Barramento de eventos: grava no banco (logs em tempo real, histórico) e entrega às
assinaturas (WebSocket da interface). Mensagens passam por redação de segredos."""

from __future__ import annotations

import asyncio
import json
import threading
from typing import Any

from .security.redact import redact
from .store import Store


class EventBus:
    def __init__(self, store: Store):
        self.store = store
        self._subs: set[asyncio.Queue] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, maxsize: int = 1000) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        with self._lock:
            self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._subs.discard(q)

    def publish(self, kind: str, message: str, level: str = "info", project_id: str | None = None,
                task_id: str | None = None, agent_id: str | None = None, data: Any = None) -> dict:
        message, _ = redact(str(message), "secreto")
        if data is not None:
            try:
                txt, found = redact(json.dumps(data, ensure_ascii=False, default=str), "secreto")
                data = json.loads(txt) if found else data
            except (TypeError, ValueError):
                data = {"texto": str(data)[:2000]}
        ev = self.store.add_event(kind, message, level, project_id, task_id, agent_id, data)
        self._fanout(ev)
        return ev

    def _fanout(self, ev: dict) -> None:
        with self._lock:
            subs = list(self._subs)
        if not subs:
            return

        def deliver() -> None:
            for q in subs:
                try:
                    q.put_nowait(ev)
                except asyncio.QueueFull:
                    pass  # assinante lento: perde eventos, o histórico fica no banco

        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is not None and (self._loop is None or running is self._loop):
            deliver()
        elif self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(deliver)
