"""Porta única de acesso aos arquivos de um projeto.

No modo sudo-user a plataforma (usuário "hx") nunca abre arquivos dentro da pasta do
projeto: cada operação roda o fsops.py como o usuário do agente, via hx-run, e volta em
JSON. Assim um link simbólico plantado (ou trocado no meio da operação) por um comando do
agente não consegue fazer a plataforma ler/escrever o token, o banco ou a auditoria.
No modo same-user (desenvolvimento/testes) as mesmas funções rodam no próprio processo.
"""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from typing import Any

from . import fsops
from .sandbox import Sandbox

FSOPS_PATH = str(Path(fsops.__file__).resolve())


class Workspace:
    def __init__(self, root: Path, sandbox: Sandbox | None, protected: tuple[str, ...] = fsops.DEFAULT_PROTECTED,
                 readonly: tuple[str, ...] = (), timeout: int = 120):
        self.root = Path(root)
        self.sandbox = sandbox
        self.protected = tuple(protected)
        self.readonly = tuple(readonly)
        self.timeout = timeout

    @property
    def isolated(self) -> bool:
        return bool(self.sandbox and self.sandbox.mode == "sudo-user")

    async def call(self, op: str, **args: Any) -> dict:
        req = {"op": op, "args": args, "protected": list(self.protected), "readonly": list(self.readonly)}
        if not self.isolated:
            return await asyncio.to_thread(fsops.handle, str(self.root), req)
        assert self.sandbox is not None
        res = await self.sandbox.run(["python3", "-I", FSOPS_PATH], self.root, timeout=self.timeout, label="arquivos",
                                     stdin_data=json.dumps(req, ensure_ascii=False).encode("utf-8"),
                                     cap_bytes=32_000_000)
        idx = res.output.rfind(fsops.MARK)
        if idx < 0:
            return {"ok": False, "error": "falha ao acessar os arquivos do projeto: "
                    + (res.output.strip()[-300:] or f"código {res.exit_code}")}
        try:
            return json.loads(res.output[idx + len(fsops.MARK):].strip().splitlines()[0])
        except (ValueError, IndexError) as exc:
            return {"ok": False, "error": f"resposta inválida do fsops: {exc}"}

    async def text(self, op: str, **args: Any) -> str:
        """Resultado pronto para o modelo ('negado: ...' / 'erro: ...' quando falha)."""
        r = await self.call(op, **args)
        if r.get("ok"):
            return str(r.get("text", ""))
        return ("negado: " if r.get("denied") else "erro: ") + str(r.get("error"))

    async def cat(self, path: str, allow_protected: bool = False, max_bytes: int = 2_000_000) -> str | None:
        r = await self.call("cat", path=path, allow_protected=allow_protected, max_bytes=max_bytes)
        return r.get("content") if r.get("ok") else None

    async def write(self, path: str, content: str, allow_protected: bool = False, max_bytes: int = 2_000_000,
                    only_if_missing: bool = False) -> dict:
        r = await self.call("write", path=path, content=content, allow_protected=allow_protected,
                            max_bytes=max_bytes, only_if_missing=only_if_missing)
        if not r.get("ok"):
            raise PermissionError(r.get("error")) if r.get("denied") else OSError(r.get("error"))
        return r

    async def put_bytes(self, path: str, data: bytes, under: str, chunk: int = 8 << 20,
                        max_bytes: int = 200_000_000) -> dict:
        """Grava um arquivo binário em partes (o pedido vai em JSON pela entrada do fsops)."""
        r: dict = {}
        total = len(data)
        starts = list(range(0, total, chunk)) or [0]
        for i, off in enumerate(starts):
            piece = data[off:off + chunk]
            final = i == len(starts) - 1
            r = await self.call("put", path=path, b64=base64.b64encode(piece).decode("ascii"), part=i, final=final,
                                under=under, max_bytes=max_bytes)
            if not r.get("ok"):
                raise PermissionError(r.get("error")) if r.get("denied") else OSError(r.get("error"))
            if final and not r.get("written"):
                raise OSError(str(r.get("text") or "não gravou"))
        return r

    async def stat(self, *paths: str) -> dict[str, str | None]:
        r = await self.call("stat", paths=list(paths))
        return r.get("items", {}) if r.get("ok") else {p: None for p in paths}

    async def ensure_root(self, projects_dir: Path) -> None:
        """Cria a pasta do projeto (como o usuário do agente, no modo isolado)."""
        if not self.isolated:
            self.root.mkdir(parents=True, exist_ok=True)
            return
        # no modo isolado a plataforma nem consulta a pasta do agente: o hx-run (como o agente)
        # faz um mkdir -p, que não altera nada se a pasta já existir
        if self.root.parent.resolve() != Path(projects_dir).resolve():
            raise PermissionError(f"no modo isolado os projetos ficam direto em {projects_dir}")
        assert self.sandbox is not None
        r = await self.sandbox.mkproj(self.root.name)
        if r.exit_code != 0:
            raise OSError(f"não consegui criar a pasta do projeto: {r.output.strip()[-300:]}")
