"""Menos idas e voltas do orquestrador: criar já esperando, espera que devolve o resultado, aprovação da
última tarefa que já roda os testes do projeto, estado do projeto junto do pedido e ferramentas sem ToolSearch."""

from __future__ import annotations

import json

import pytest

from fakemodel import FakeModel, script
from hx.config import Endpoint
from hx.server.app import Platform

CODIGO = "def dobro(x):\n    return 2 * x\n"
TESTE = "from dobro import dobro\n\n\ndef test_dobro():\n    assert dobro(3) == 6\n"

SCENARIOS = {
    "padrao": script(("text", "ok")),
    "dobro": script(
        ("tool", "write_file", {"path": "dobro.py", "content": CODIGO}),
        ("tool", "write_file", {"path": "test_dobro.py", "content": TESTE}),
        ("tool", "finish", {"summary": "dobro.py criado com teste", "status": "ok"})),
}


@pytest.fixture
async def plat(cfg):
    fake = FakeModel(SCENARIOS)
    cfg.endpoints = [Endpoint(name="fake", kind="llamacpp", base_url=fake.start())]
    p = Platform(cfg)
    await p.registry.refresh()
    await p.engine.start()
    try:
        yield p
    finally:
        await p.engine.stop()
        await p.registry.aclose()
        fake.stop()


async def test_criar_ja_esperando_e_aprovar_a_ultima_roda_os_testes(plat):
    tools = plat.tools
    proj = await tools.create_project("idas-e-voltas", "teste")
    r = await tools.create_tasks(proj["id"], [{"key": "d", "title": "Criar dobro.py [cenario:dobro]",
                                                "spec": "dobro(x) = 2x com teste", "specialty": "programacao"}],
                                 by="orquestrador:mcp", wait_s=90)
    espera = r["espera"]
    assert espera["tempo_esgotado"] is False, espera
    (res,) = espera["resultados"]
    assert res["status"] == "revisao" and "dobro.py" in res["arquivos"]
    assert res["verificacao"]["passou"] is True and "dobro.py criado" in res["resumo"]
    aprovado = await tools.review_task(res["id"], True, by="orquestrador:mcp")
    assert aprovado["status"] == "concluida" and aprovado["tarefas_abertas"] == 0
    assert aprovado["testes_do_projeto"]["passou"] is True
    snap = await tools.resume_project(proj["id"])
    assert "dobro.py" in json.dumps(snap["arquivos_raiz"], ensure_ascii=False)


async def test_espera_devolve_o_resultado_e_o_pedido_leva_o_estado(plat):
    tools = plat.tools
    proj = await tools.create_project("espera-com-resultado", "teste")
    r = await tools.create_tasks(proj["id"], [{"title": "Criar dobro.py [cenario:dobro]", "specialty": "programacao"}],
                                 by="orquestrador:mcp")
    assert "espera" not in r
    w = await tools.wait([r["criadas"][0]["id"]], timeout_s=90)
    assert w["tempo_esgotado"] is False and w["resultados"][0]["verificacao"]["passou"] is True
    prompt = plat.orch._prompt("faça X", plat.store.get_project(proj["id"]))
    assert "Estado atual do projeto" in prompt and r["criadas"][0]["id"] in prompt
