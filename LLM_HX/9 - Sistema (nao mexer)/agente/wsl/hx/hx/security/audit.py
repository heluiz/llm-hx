"""Log de auditoria encadeado por hash (evidência de adulteração).

Cada registro guarda o hash do anterior: alterar ou apagar uma linha quebra a corrente
e `verify()` aponta onde. Uma cópia JSONL fica em logs/auditoria.jsonl para inspeção
fora da plataforma.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

from ..store import Store
from .redact import redact

GENESIS = "0" * 64


def _digest(prev: str, ts: float, actor: str, action: str, target: str, decision: str, details: str) -> str:
    payload = json.dumps([prev, round(ts, 6), actor, action, target, decision, details],
                         ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self, store: Store, jsonl_path: Path | None = None):
        self.store = store
        self.jsonl = jsonl_path
        self._lock = threading.Lock()

    def record(self, actor: str, action: str, target: str = "", decision: str = "ok",
               details: Any = None) -> str:
        det = details if isinstance(details, str) else json.dumps(details or {}, ensure_ascii=False, default=str)
        det, _ = redact(det, "secreto")
        with self._lock:
            row = self.store.one("SELECT hash FROM audit ORDER BY id DESC LIMIT 1")
            prev = row["hash"] if row else GENESIS
            ts = time.time()
            h = _digest(prev, ts, actor, action, target, decision, det)
            self.store.x("INSERT INTO audit(ts,actor,action,target,decision,details,prev_hash,hash) VALUES(?,?,?,?,?,?,?,?)",
                         (ts, actor, action, target, decision, det, prev, h))
            if self.jsonl:
                try:
                    self.jsonl.parent.mkdir(parents=True, exist_ok=True)
                    with self.jsonl.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps({"ts": ts, "actor": actor, "action": action, "target": target,
                                             "decision": decision, "details": det, "prev": prev, "hash": h},
                                            ensure_ascii=False) + "\n")
                except OSError:
                    pass
        return h

    def verify(self) -> tuple[bool, int | None]:
        prev = GENESIS
        for r in self.store.q("SELECT * FROM audit ORDER BY id"):
            if r["prev_hash"] != prev:
                return False, r["id"]
            h = _digest(prev, r["ts"], r["actor"], r["action"], r["target"], r["decision"], r["details"])
            if h != r["hash"]:
                return False, r["id"]
            prev = h
        return True, None

    def recent(self, limit: int = 200) -> list[dict]:
        return [dict(r) for r in self.store.q("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))]
