"""Verificação automática: descobre e roda os testes do projeto.

Ordem: verificar.sh (convenção do agente do LLM-HX) > pytest > npm test > make test >
go test > cargo test > dotnet test. Sem testes, a verificação é "não aplicável" e o
resultado depende da revisão.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..agents.sandbox import Sandbox
from ..agents.workspace import Workspace


@dataclass
class VerifyResult:
    ran: bool
    passed: bool
    command: str = ""
    exit_code: int = 0
    output: str = ""
    seconds: float = 0.0

    def as_dict(self) -> dict:
        return {"ran": self.ran, "passed": self.passed, "command": self.command, "exit_code": self.exit_code,
                "output": self.output[-4000:], "seconds": round(self.seconds, 1)}


async def detect_command(root: Path, sandbox: Sandbox | None = None) -> str:
    """Descobre o comando de testes lendo a pasta COMO O AGENTE (ver agents/fsops.py)."""
    r = await Workspace(root, sandbox).call("detect_tests")
    return str(r.get("command") or "") if r.get("ok") else ""


async def run_verification(root: Path, sandbox: Sandbox, timeout: int = 900, command: str = "",
                           cancel=None) -> VerifyResult:
    cmd = command or await detect_command(root, sandbox)
    if not cmd:
        return VerifyResult(ran=False, passed=True, command="", output="nenhum teste encontrado")
    r = await sandbox.shell(cmd, root, timeout=timeout, label="verificacao", cancel=cancel)
    return VerifyResult(ran=True, passed=(r.exit_code == 0), command=cmd, exit_code=r.exit_code,
                        output=r.output, seconds=r.seconds)
