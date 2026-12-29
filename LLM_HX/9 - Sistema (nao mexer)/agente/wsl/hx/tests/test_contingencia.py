"""Contingência: limite do Claude/Codex, revisão sem orquestrador na nuvem e classificação das falhas."""
from __future__ import annotations

import json

import pytest

from hx.orchestrators.base import OrchResult
from hx.orchestrators.cli import ClaudeCodeOrchestrator, CodexOrchestrator


class FakeRunner:
    def __init__(self, lines, code=1):
        self.lines, self.code = lines, code

    async def run(self, argv, stdin_text, env, files, on_line, timeout, cancel):
        for ln in self.lines:
            on_line(ln)
        return self.code, "\n".join(self.lines)


def claude_lines(result, subtype="success", said="o sistema de quota responde 429 quando passa do rate limit"):
    return [json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": said}]}}),
            json.dumps({"type": "result", "subtype": subtype, "is_error": True, "result": result})]


@pytest.mark.parametrize("lines,status", [
    (claude_lines("You've hit your usage limit · resets 6pm"), "limite"),
    (claude_lines("", "error_max_turns"), "erro"),  # a conversa fala de quota e 429, mas o motivo é outro
    (["Claude usage limit reached"], "limite"),     # parou antes de qualquer evento
    (["Invalid API key · Please run /login"], "indisponivel"),
])
async def test_claude_classifica_pelo_erro_e_nao_pela_conversa(lines, status):
    r = await ClaudeCodeOrchestrator(FakeRunner(lines), "http://x/mcp", "t").run("oi", project=None)
    assert r.status == status


@pytest.mark.parametrize("message,status", [
    ("You've hit your usage limit.", "limite"), ("stream disconnected before completion", "erro")])
async def test_codex_classifica_pelo_erro_e_nao_pela_conversa(message, status):
    lines = [json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "a quota devolve 429"}}),
             json.dumps({"type": "turn.failed", "error": {"message": message}})]
    r = await CodexOrchestrator(FakeRunner(lines), "http://x/mcp", "t").run("oi", project=None)
    assert r.status == status


# ---------------------------------------------------------------- cadeia: nuvem no limite
class NoLimite:
    source = "cloud"

    def __init__(self, oid):
        self.id = self.name = oid
        self.calls = 0

    async def available(self):
        return True, "ok"

    async def run(self, prompt, **_):
        self.calls += 1
        return OrchResult(status="limite", error="usage limit reached")


@pytest.fixture
async def plat(cfg):
    from fakemodel import FakeModel
    from hx.config import Endpoint
    from hx.server.app import Platform
    from test_bench import SCENARIOS
    fake = FakeModel(SCENARIOS)
    cfg.endpoints = [Endpoint(name="fake", kind="llamacpp", base_url=fake.start())]
    p = Platform(cfg)
    await p.registry.refresh()
    await p.engine.start()
    for oid in ("claude", "codex"):
        p.orch.orchestrators[oid] = NoLimite(oid)
    p.orch.set_roles(primary="claude", secondary="codex", fallback="local", reviewer="codex")
    try:
        yield p
    finally:
        await p.engine.stop()
        fake.stop()


async def test_limite_do_claude_e_do_codex_passa_para_o_modelo_local(plat):
    run = await plat.orch.start("crie o texto.py", new_project_name="contingencia")
    await plat.orch.wait_run(run["run_id"])
    done = next(r for r in plat.store.list_orch_runs(None, 10) if r["id"] == run["run_id"])
    assert (done["status"], done["orchestrator"]) == ("concluida", "local")
    assert plat.orch.orchestrators["claude"].calls == plat.orch.orchestrators["codex"].calls == 1


async def test_revisao_nao_vira_tarefa_nova_no_modelo_local(plat):
    """O 'Modelo local' só planeja: com a nuvem no limite ele criaria tarefas a partir do texto da revisão."""
    p = await plat.engine.create_project("revisao", "teste")
    created = await plat.tools.create_tasks(p["id"], [{"key": "t1", "title": "x", "spec": "x"}], by="teste")
    tid = created["criadas"][0]["id"]
    before = len(plat.store.list_tasks(p["id"]))
    run_id = await plat.orch.request_review(tid)
    await plat.orch.wait_run(run_id)
    run = next(r for r in plat.store.list_orch_runs(None, 10) if r["id"] == run_id)
    assert run["status"] == "falhou" and "revis" in run["error"]
    assert len(plat.store.list_tasks(p["id"])) == before
