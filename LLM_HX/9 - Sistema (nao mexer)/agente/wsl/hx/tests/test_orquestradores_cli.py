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


def test_codex_orquestrador_nao_pede_aprovacao_e_so_le():
    argv, _ = CodexOrchestrator(FakeRunner(0, []), "http://x/mcp", "t").build("")
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    pares = [(argv[i], argv[i + 1]) for i in range(len(argv) - 1)]
    assert ("-c", "approval_policy=never") in pares
    assert ("-c", "mcp_servers.hx.default_tools_approval_mode=approve") in pares


def _mcp(t, tool, status=None, error=None):
    item = {"type": "mcp_tool_call", "server": "hx", "tool": tool, "arguments": {}}
    if status:
        item["status"] = status
    if error:
        item["error"] = {"message": error}
    return _j({"type": t, "item": item})


async def test_codex_que_nao_consegue_usar_as_ferramentas_falha():
    recusado = [_j({"type": "thread.started", "thread_id": "t9"}),
                _mcp("item.started", "hx_resume_project"),
                _mcp("item.completed", "hx_resume_project", "failed", "user cancelled MCP tool call"),
                _j({"type": "item.completed", "item": {"type": "agent_message", "text": "Não consegui."}}),
                _j({"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 2}})]
    r = await CodexOrchestrator(FakeRunner(0, recusado), "http://x/mcp", "t").run("p", project={"id": "p"})
    assert r.status == "erro" and "ferramentas do LLM-HX" in r.error and "cancelled" in r.error
    misto = recusado[:3] + [_mcp("item.started", "hx_create_tasks"), _mcp("item.completed", "hx_create_tasks", "completed")] \
        + recusado[3:]
    r2 = await CodexOrchestrator(FakeRunner(0, misto), "http://x/mcp", "t").run("p", project={"id": "p"})
    assert r2.status == "ok"


def test_custo_informado_pela_cli_nao_vira_estimado():
    from types import SimpleNamespace

    from hx.orchestrators.base import OrchResult
    from hx.orchestrators.manager import OrchestratorManager

    gravados = []
    stub = SimpleNamespace(cfg=SimpleNamespace(pricing={"claude": {"input": 3.0, "output": 15.0, "cached": 0.3}}),
                           store=SimpleNamespace(add_usage=lambda *a, **k: gravados.append(a)))
    orq = SimpleNamespace(source="cloud", model="")
    informado = OrchResult(status="ok", input_tokens=1000, output_tokens=10, cached_tokens=800, cost_usd=0.5,
                           cost_reported=True)
    OrchestratorManager._account(stub, "p", "claude", orq, informado, "r1")
    sem_custo = OrchResult(status="ok", input_tokens=1000, output_tokens=10, cached_tokens=800)
    OrchestratorManager._account(stub, "p", "claude", orq, sem_custo, "r2")
    (a1, a2) = gravados
    assert a1[6] == 0.5 and a1[7] is False   # custo da CLI, marcado como informado
    assert a2[7] is True and a2[6] == round((200 * 3.0 + 800 * 0.3 + 10 * 15.0) / 1e6, 6)  # estimado pela tabela


def test_claude_carrega_as_ferramentas_hx_sem_toolsearch():
    argv, files = ClaudeCodeOrchestrator(FakeRunner(0, []), "http://x/mcp", "t").build("", 40)
    cfg = json.loads(files["mcp.json"])
    assert cfg["mcpServers"]["hx"]["alwaysLoad"] is True
    assert argv[argv.index("--allowedTools") + 1] == "mcp__hx"


def test_opencode_local_nao_desiste_em_5_minutos():
    from hx.agents.external import opencode_config
    opts = opencode_config("qwen36-35b-a3b", "http://127.0.0.1:8090/v1", 65536)["provider"]["llamacpp"]["options"]
    assert opts["timeout"] == opts["headerTimeout"] == opts["chunkTimeout"] == 1800000
