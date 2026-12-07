"""Ponte do Windows e leitura das CLIs orquestradoras.

Caso real (1a execução no Windows): o Windows PowerShell 5.1 perdeu o ExitCode do claude.exe, a ponte
mandou exit_code = null e a plataforma quebrou com "int() argument must be ... not 'NoneType'" logo
depois de um trabalho concluído (status "falhou" e 0 tokens). Código desconhecido não pode derrubar a
execução: vale o que a própria CLI escreveu.
"""

import asyncio
import json

from hx.hostbridge import HostBridge
from hx.orchestrators.base import EXIT_UNKNOWN, HostRunner, exit_code_of
from hx.orchestrators.cli import ClaudeCodeOrchestrator, CodexOrchestrator


def test_exit_code_of():
    assert exit_code_of(0) == 0
    assert exit_code_of(3) == 3
    assert exit_code_of("2") == 2
    assert exit_code_of(None) == EXIT_UNKNOWN
    assert exit_code_of("lixo") == EXIT_UNKNOWN


async def _host_side(bridge: HostBridge, lines: list[str], result: dict) -> dict:
    job = await bridge.next_job(wait=5)
    assert job is not None
    bridge.push_lines(job["id"], lines)
    bridge.finish(job["id"], result)
    return job


async def test_ponte_com_exit_code_nulo_nao_quebra():
    bridge = HostBridge()
    bridge.touch()
    runner = HostRunner(bridge)
    seen: list[str] = []
    host = asyncio.create_task(_host_side(bridge, ["linha 1", "linha 2"], {"exit_code": None}))
    code, out = await runner.run(["claude", "-p"], "oi", {}, {}, seen.append, 30, None)
    job = await host
    assert job["type"] == "orchestrator.run"
    assert code == EXIT_UNKNOWN
    assert seen == ["linha 1", "linha 2"]
    assert out.endswith("linha 2")


async def test_ponte_repassa_codigo_e_erro():
    bridge = HostBridge()
    bridge.touch()
    host = asyncio.create_task(_host_side(bridge, [], {"exit_code": 127, "error": "nao encontrei 'codex'"}))
    code, out = await HostRunner(bridge).run(["codex", "exec"], "", {}, {}, lambda s: None, 30, None)
    await host
    assert code == 127
    assert "nao encontrei 'codex'" in out


class FakeRunner:
    def __init__(self, code: int, lines: list[str]):
        self.code = code
        self.lines = lines

    async def available(self, binary: str):
        return True, binary

    async def run(self, argv, stdin_text, env, files, on_line, timeout, cancel):
        for ln in self.lines:
            on_line(ln)
        return self.code, "\n".join(self.lines)


def _j(obj: dict) -> str:
    return json.dumps(obj)


CLAUDE_OK = [
    _j({"type": "system", "subtype": "init", "session_id": "s1"}),
    _j({"type": "assistant", "message": {"content": [{"type": "text", "text": "Pronto, 7 testes passam."}]}}),
    _j({"type": "result", "subtype": "success", "is_error": False, "result": "Pronto, 7 testes passam.",
        "session_id": "s1", "num_turns": 12, "total_cost_usd": 0.0421,
        "usage": {"input_tokens": 30, "output_tokens": 900, "cache_read_input_tokens": 20000,
                  "cache_creation_input_tokens": None}}),
]


async def test_claude_codigo_desconhecido_com_resultado_ok():
    orq = ClaudeCodeOrchestrator(FakeRunner(EXIT_UNKNOWN, CLAUDE_OK), "http://x/mcp", "t")
    r = await orq.run("pedido", project={"id": "p"})
    assert r.status == "ok"
    assert r.session_id == "s1"
    assert (r.input_tokens, r.output_tokens, r.cached_tokens, r.turns) == (20030, 900, 20000, 12)
    assert r.cost_reported and abs(r.cost_usd - 0.0421) < 1e-9


async def test_claude_codigo_desconhecido_sem_resultado_falha():
    orq = ClaudeCodeOrchestrator(FakeRunner(EXIT_UNKNOWN, CLAUDE_OK[:2]), "http://x/mcp", "t")
    r = await orq.run("pedido", project={"id": "p"})
    assert r.status != "ok"


async def test_claude_codigo_conhecido_de_erro_vale_mais():
    orq = ClaudeCodeOrchestrator(FakeRunner(1, CLAUDE_OK), "http://x/mcp", "t")
    r = await orq.run("pedido", project={"id": "p"})
    assert r.status != "ok"


CODEX_OK = [
    _j({"type": "thread.started", "thread_id": "t1"}),
    _j({"type": "item.completed", "item": {"type": "agent_message", "text": "Feito."}}),
    _j({"type": "turn.completed", "usage": {"input_tokens": 500, "cached_input_tokens": 50,
                                            "output_tokens": 70, "reasoning_output_tokens": 30}}),
]


async def test_codex_codigo_desconhecido():
    ok = await CodexOrchestrator(FakeRunner(EXIT_UNKNOWN, CODEX_OK), "http://x/mcp", "t").run(
        "pedido", project={"id": "p"})
    assert ok.status == "ok"
    assert (ok.input_tokens, ok.output_tokens, ok.cached_tokens, ok.session_id) == (500, 100, 50, "t1")
    falhou = await CodexOrchestrator(
        FakeRunner(EXIT_UNKNOWN, CODEX_OK[:2] + [_j({"type": "turn.failed", "error": {"message": "boom"}})]),
        "http://x/mcp", "t").run("pedido", project={"id": "p"})
    assert falhou.status != "ok"
