"""API + MCP de verdade: sobe o servidor (uvicorn) numa porta livre e fala com ele como o
Claude Code/Codex falariam (Streamable HTTP com token Bearer)."""

import asyncio
import json
import socket
import threading
import time

import httpx
import httpx2
import pytest
import uvicorn
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from conftest import live_server_ok
from hx.server.app import create_app


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture
def server(cfg):
    cfg.port = free_port()
    app, plat = create_app(cfg)
    config = uvicorn.Config(app, host="127.0.0.1", port=cfg.port, log_level="warning", lifespan="on")
    srv = uvicorn.Server(config)
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    for _ in range(100):
        try:
            if httpx.get(f"http://127.0.0.1:{cfg.port}/api/health", timeout=1, trust_env=False).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    yield cfg, plat
    srv.should_exit = True
    th.join(timeout=10)


def test_auth_host_origin(server):
    cfg, plat = server
    base = f"http://127.0.0.1:{cfg.port}"
    c = httpx.Client(trust_env=False, timeout=10)
    assert c.get(base + "/api/health").status_code == 200
    assert c.get(base + "/").status_code == 200  # interface é pública (sem segredos)
    assert c.get(base + "/api/status").status_code == 401
    assert c.get(base + "/api/status", headers={"Authorization": "Bearer errado"}).status_code == 401
    h = {"Authorization": f"Bearer {plat.token}"}
    r = c.get(base + "/api/status", headers=h)
    assert r.status_code == 200 and r.json()["motor"] in ("executando", "pausado", "parado")
    assert "content-security-policy" in r.headers
    # DNS rebinding / CSRF
    assert c.get(base + "/api/status", headers={**h, "Host": "evil.example:80"}).status_code == 421
    assert c.post(base + "/api/control/pause", headers={**h, "Origin": "http://evil.example"}).status_code == 403
    # a ponte usa outro token: o token da interface não abre /api/host
    assert c.get(base + "/api/host/next?wait=0.1", headers=h).status_code == 401
    hb = {"Authorization": f"Bearer {plat.bridge.token}"}
    assert c.get(base + "/api/host/next?wait=0.1", headers=hb).status_code == 204


def test_controls_and_settings(server):
    cfg, plat = server
    base = f"http://127.0.0.1:{cfg.port}"
    h = {"Authorization": f"Bearer {plat.token}"}
    c = httpx.Client(trust_env=False, timeout=30, headers=h)
    assert c.put(base + "/api/settings", json={"autonomy": "autonomo", "command_policy": "restrito"}).status_code == 200
    s = c.get(base + "/api/settings").json()
    assert s["autonomy"] == "autonomo" and s["command_policy"] == "restrito"
    assert c.post(base + "/api/control/pause").json()["state"] == "pausado"
    assert c.post(base + "/api/control/resume").json()["state"] == "executando"
    p = c.post(base + "/api/projects", json={"name": "terminal-teste"}).json()
    r = c.post(base + "/api/terminal", json={"project_id": p["id"], "command": "echo ola && ls -a"})
    assert r.status_code == 200 and "ola" in r.json()["output"]
    r = c.post(base + "/api/terminal", json={"project_id": p["id"], "command": "sudo id"})
    assert r.status_code == 409 and not r.json()["needs_confirm"]
    agents = c.get(base + "/api/agents").json()["agents"]
    assert len(agents) >= 17 and {a["state"] for a in agents} <= {"disponivel", "ativo", "aguardando", "concluido", "falha", "desativado"}
    r = c.put(base + "/api/orchestrators", json={"primary": "local", "secondary": "codex"})
    assert r.json()["primary"] == "local"
    assert c.get(base + "/api/audit/verify").json()["integro"] is True
    g = c.get(base + "/api/graph").json()
    assert any(n["type"] == "agente" for n in g["nodes"])


def test_bench_suite_resolve_grupos(server):
    cfg, plat = server
    c = httpx.Client(base_url=f"http://127.0.0.1:{cfg.port}", trust_env=False, timeout=30,
                     headers={"Authorization": f"Bearer {plat.token}"})
    tudo = c.get("/api/bench/suite").json()
    assert len(tudo["tarefas"]) == 6 and "selecao" not in tudo and tudo["padrao"] == "pequenas"
    assert tudo["grupos"]["grandes"] == ["g1-estoque", "g2-calculadora", "g3-biblioteca"]
    assert all("ocultos" not in t and t["grupo"] in ("pequena", "grande") for t in tudo["tarefas"])
    assert c.get("/api/bench/suite", params={"selecao": ""}).json()["selecao"] == ["t1-texto", "t2-carrinho", "t3-tarefas"]
    r = c.get("/api/bench/suite", params={"selecao": "grandes"}).json()
    assert [t["id"] for t in r["tarefas"]] == r["selecao"] == tudo["grupos"]["grandes"]
    r = c.get("/api/bench/suite", params={"selecao": "xyz"})
    assert r.status_code == 400 and r.json()["erro"].startswith("tarefa de benchmark desconhecida: xyz")
    r = c.post("/api/bench/run", json={"cenarios": ["C"], "tarefas": ["xyz"]})
    assert r.status_code == 400 and r.json()["erro"].startswith("tarefa de benchmark desconhecida: xyz")


async def _mcp_session(cfg, plat, fn):
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {plat.token}"}, timeout=httpx2.Timeout(300))
    async with streamable_http_client(f"http://127.0.0.1:{cfg.port}/mcp", http_client=http) as streams:
        read, write = streams[0], streams[1]
        async with ClientSession(read, write) as session:
            await session.initialize()
            return await fn(session)


def _payload(res) -> dict:
    if getattr(res, "structured_content", None):
        return res.structured_content
    return json.loads(res.content[0].text)


def test_mcp_tools_listed_and_project_flow(server):
    cfg, plat = server

    async def flow(session):
        tools = await session.list_tools()
        names = {t.name for t in tools.tools}
        assert {"hx_create_tasks", "hx_wait", "hx_task_result", "hx_review_task", "hx_apply_patch",
                "hx_resume_project", "hx_run_tests"} <= names
        dicas = {t.name: t.annotations for t in tools.tools}
        assert dicas["hx_wait"].read_only_hint is True and dicas["hx_create_tasks"].destructive_hint is False
        assert dicas["hx_apply_patch"].destructive_hint is True
        assert all(d is not None and d.open_world_hint is False for d in dicas.values())
        p = _payload(await session.call_tool("hx_create_project", {"name": "mcp-teste", "description": "x"}))
        # ciclo de dependência é recusado
        bad = await session.call_tool("hx_create_tasks", {"project": p["id"], "tasks": [
            {"key": "a", "title": "A", "depends_on": ["b"]}, {"key": "b", "title": "B", "depends_on": ["a"]}]})
        assert bad.is_error and "ciclo" in bad.content[0].text, bad
        snap = _payload(await session.call_tool("hx_resume_project", {"project": p["id"]}))
        assert snap["projeto"]["nome"] == "mcp-teste"
        patch = ("diff --git a/LEIA.md b/LEIA.md\nnew file mode 100644\n--- /dev/null\n+++ b/LEIA.md\n@@ -0,0 +1 @@\n+ola\n")
        ap = _payload(await session.call_tool("hx_apply_patch", {"project": p["id"], "patch": patch, "message": "teste"}))
        assert ap["aplicado"] is True
        evil = ("--- a/../fora.txt\n+++ b/../fora.txt\n@@ -0,0 +1 @@\n+x\n")
        r = await session.call_tool("hx_apply_patch", {"project": p["id"], "patch": evil})
        assert r.is_error and "fora" in r.content[0].text, r
        return True

    assert asyncio.run(_mcp_session(cfg, plat, flow))


@pytest.mark.skipif(not live_server_ok(), reason="sem llama-server para teste ao vivo")
def test_mcp_delegation_end_to_end_live(server):
    """O que um orquestrador na nuvem faz: cria tarefas, espera, revisa e aprova — o trabalho é local."""
    cfg, plat = server

    async def flow(session):
        p = _payload(await session.call_tool("hx_create_project", {"name": "mcp-vivo"}))
        root = plat.store.get_project(p["id"])["path"]
        with open(root + "/verificar.sh", "w") as fh:
            fh.write("set -e\npython3 -c 'from saudacao import ola; assert ola(\"Ana\")==\"Olá, Ana!\"'\n")
        created = _payload(await session.call_tool("hx_create_tasks", {"project": p["id"], "tasks": [{
            "key": "t1", "title": "Criar saudacao.py",
            "spec": "Crie saudacao.py com a função ola(nome) que devolve exatamente 'Olá, ' + nome + '!'. "
                    "Rode bash verificar.sh e chame finish.", "complexity": 1}]}))
        tid = created["criadas"][0]["id"]
        st = {}
        for _ in range(10):
            st = _payload(await session.call_tool("hx_wait", {"task_ids": [tid], "timeout_s": 60}))
            if not st["tempo_esgotado"]:
                break
        assert st["tarefas"][0]["status"] == "revisao", st
        res = _payload(await session.call_tool("hx_task_result", {"task_id": tid}))
        assert res["verificacao"]["passou"] is True and res["tokens_locais"] > 0
        rv = _payload(await session.call_tool("hx_review_task", {"task_id": tid, "approve": True}))
        assert rv["status"] == "concluida"
        return res

    res = asyncio.run(_mcp_session(cfg, plat, flow))
    usage = plat.store.usage_summary()
    assert usage["local"]["input"] > 0
    print("resultado:", json.dumps(res, ensure_ascii=False)[:400])
