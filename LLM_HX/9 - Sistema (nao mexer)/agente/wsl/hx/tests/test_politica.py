"""Política de nuvem (ADR-008). Os orquestradores de nuvem aqui são espiões que anotam qualquer chamada:
nenhum caminho pode alcançá-los quando o trabalho é só do computador."""

from __future__ import annotations

import asyncio
import json
import shutil

import httpx
import httpx2
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from hx.config import Endpoint
from hx.engine import engine as engine_mod
from hx.orchestrators import politica
from hx.orchestrators.base import OrchResult
from hx.server.app import Platform
from hx.store import BLOCKED, DONE, REVIEW
from hx.tools_api import EXTERNO, SO_LOCAL_ANEXO
from test_api_mcp import server as _server  # noqa: F401 - mesmo servidor real dos testes do MCP

MORTO = "http://127.0.0.1:9/v1"  # nunca fala com servidor de modelo de verdade
SEGREDO = "PALAVRA-QUE-NAO-SAI"
CHAVE = "sk-ant-" + "a1" * 20


class Espiao:
    def __init__(self, oid, source="cloud", resultados=(), acao=None):
        self.id = self.name = oid
        self.source = source
        self.prompts: list[str] = []
        self.resultados = list(resultados)
        self.acao = acao

    async def available(self):
        return True, "ok"

    async def run(self, prompt, **kw):
        self.prompts.append(prompt)
        if self.acao:
            await self.acao(prompt, kw)
        return self.resultados.pop(0) if self.resultados else OrchResult(status="ok", text="feito")


@pytest.fixture
async def plat(cfg):
    cfg.endpoints = [Endpoint(name="morto", kind="llamacpp", base_url=MORTO)]
    p = Platform(cfg)

    async def pronto(*a, **k):
        return True

    p.registry.ready = pronto
    for oid in ("claude", "codex", "opencode", "api"):
        p.orch.orchestrators[oid] = Espiao(oid)
    for oid in ("local", "local-ferramentas"):
        p.orch.orchestrators[oid] = Espiao(oid, "local")
    p.orch.set_roles(primary="claude", secondary="codex", fallback="local", reviewer="codex")
    yield p
    await p.registry.aclose()


def nuvem(p) -> list[str]:
    return [x for o in p.orch.orchestrators.values() if o.source != "local" for x in o.prompts]


async def projeto(p, nome="p", classe="interno", modo=""):
    pr = await p.engine.create_project(nome, "descrição", classe)
    if modo:
        p.store.set_setting(f"nuvem.modo:{pr['id']}", modo)
    return pr


def parada(p, pr, estado=(BLOCKED, "escalar"), **kw):
    t = p.engine.submit(pr["id"], kw.pop("titulo", "tarefa"), kw.pop("spec", "faça"), **kw)
    p.store.update_task(t["id"], status=estado[0], review_status=estado[1], error="o teste falhou")
    return p.store.get_task(t["id"])


async def pedir(p, pr, **kw):
    run = await p.orch.start(kw.pop("msg", "faça x"), pr["id"], **kw)
    await p.orch.wait_run(run["run_id"])
    return run


async def resgatar(p):
    await p.orch.rescue_once()
    await asyncio.gather(*p.orch._runs.values())


SO_NO_PC = [("interno", "so_local", None), ("sensivel", "", None), ("secreto", "nuvem_primeiro", None),
            ("interno", "", "local"), ("interno", "nuvem_primeiro", "local-ferramentas"), ("interno", "", "opencode-local")]


@pytest.mark.parametrize("classe,modo,escolhido", SO_NO_PC)
async def test_cadeia_e_contingencia_nunca_chegam_a_nuvem(plat, classe, modo, escolhido):
    if escolhido == "opencode-local":  # local, mas fala pelo MCP: fica fora do pedido privado
        plat.orch.orchestrators["opencode"].source = "local"
        escolhido = "opencode"
    for oid in ("local", "local-ferramentas"):  # o local cai: a contingência não pode ir à nuvem
        plat.orch.orchestrators[oid].resultados = [OrchResult(status="indisponivel", error="caiu")] * 3
    pr = await projeto(plat, classe=classe, modo=modo)
    run = await pedir(plat, pr, orchestrator=escolhido)
    assert nuvem(plat) == [] and plat.orch.orchestrators["opencode"].prompts == []
    assert all(plat.orch.orchestrators[o].source == "local" for o in run["chain"])
    # escolher a nuvem num projeto privado também não vale
    if classe != "interno" or modo == "so_local":
        await pedir(plat, pr, orchestrator="claude")
        assert nuvem(plat) == []


async def test_controle_sem_restricao_a_contingencia_chega_a_nuvem(plat):
    plat.orch.set_roles(primary="local", secondary="claude")
    plat.orch.orchestrators["local"].resultados = [OrchResult(status="indisponivel", error="caiu")]
    await pedir(plat, await projeto(plat), msg=f"use a chave {CHAVE}")
    assert len(nuvem(plat)) == 1 and CHAVE not in nuvem(plat)[0] and "REDIGIDO" in nuvem(plat)[0]


async def test_modo_mudado_enquanto_esperava_vale_na_hora(plat):
    pr = await projeto(plat)
    plat.orch.set_roles(primary="local", secondary="claude")

    async def vira_secreto(*_):
        plat.store.update_project(pr["id"], classification="secreto")

    local = plat.orch.orchestrators["local"]
    local.acao, local.resultados = vira_secreto, [OrchResult(status="indisponivel", error="caiu")]
    await pedir(plat, pr)
    assert nuvem(plat) == []


def test_tabela_de_modos():
    fontes = {"claude": "cloud", "codex": "cloud", "local": "local", "local-ferramentas": "local"}
    nuvem_1 = {"primary": "claude", "secondary": "codex", "fallback": "local"}
    local_1 = {"primary": "local", "secondary": "claude", "fallback": "local-ferramentas"}
    c = politica.cadeia
    assert c("so_local", "claude", nuvem_1, fontes, 5, False) == ["local"]
    assert c("economico", "", nuvem_1, fontes, 5, False) == ["local"]
    assert c("local_contingencia", "", local_1, fontes, 2, False) == ["local", "claude", "local-ferramentas"]
    assert c("local_contingencia", "", nuvem_1, fontes, 2, False) == ["local", "claude", "codex"]
    assert c("nuvem_primeiro", "", local_1, fontes, 2, False)[0] == "claude"
    assert c("hibrido", "", local_1, fontes, 4, False)[0] == "claude"
    assert c("hibrido", "", local_1, fontes, 3, False)[0] == "local"


async def test_projeto_novo_de_pedido_local_nasce_so_no_computador(plat):
    run = await plat.orch.start(f"crie {SEGREDO}", new_project_name="novo", orchestrator="local")
    await plat.orch.wait_run(run["run_id"])
    assert politica.so_local(plat.store, plat.store.get_project(run["project_id"]))
    await pedir(plat, plat.store.get_project(run["project_id"]))
    assert nuvem(plat) == []


async def test_tarefas_e_subtarefas_de_pedido_local_herdam(plat):
    pr = await projeto(plat)

    async def planeja(*_):
        await plat.tools.create_tasks(pr["id"], [{"title": SEGREDO}], by="orquestrador:local")
        await plat.tools.memory_add(pr["id"], "decisao", SEGREDO, SEGREDO, by="orquestrador:local")

    plat.orch.orchestrators["local"].acao = planeja
    await pedir(plat, pr, orchestrator="local")
    mae = plat.store.list_tasks(pr["id"])[0]
    filha = plat.engine.submit(pr["id"], SEGREDO + " filha", parent_id=mae["id"], created_by="agente:programador")
    plat.engine.cloud_available = lambda: True
    for t in (mae, filha):
        assert plat.engine.is_local_only(t) and not plat.engine.cloud_policy(t)
        assert not plat.engine._escalation_allowed(t)
    # um pedido posterior, pela nuvem, não recebe essas tarefas nem as decisões delas
    await pedir(plat, pr)
    assert len(nuvem(plat)) == 1 and SEGREDO not in nuvem(plat)[0]
    assert engine_mod.SO_LOCAL.get() is False  # a marca vale só dentro daquela execução


async def test_escalada_de_tarefa(plat):
    plat.engine.cloud_available = lambda: True
    aberto = await projeto(plat, "aberto")
    t = plat.engine.submit(aberto["id"], "x")
    assert plat.engine._escalation_allowed(t)  # controle
    for nome, classe, modo in [("s", "sensivel", ""), ("m", "interno", "so_local"), ("e", "interno", "economico")]:
        pr = await projeto(plat, nome, classe, modo)
        assert not plat.engine._escalation_allowed(plat.engine.submit(pr["id"], "x"))
    plat.store.set_setting(f"resgate:{t['id']}", "local")  # depois do resgate, não volta a escalar
    assert not plat.engine._escalation_allowed(t)
    plat.orch.set_roles(primary="local")  # principal local sem modo escolhido: ninguém na nuvem resgataria
    assert not plat.engine._escalation_allowed(plat.engine.submit(aberto["id"], "y"))


async def test_revisao_externa(plat):
    for nome, classe, modo in [("s", "secreto", ""), ("m", "interno", "so_local"), ("e", "interno", "economico")]:
        t = parada(plat, await projeto(plat, nome, classe, modo), (REVIEW, "pendente"))
        with pytest.raises(ValueError, match="recusada"):
            await plat.orch.request_review(t["id"])
        with pytest.raises(ValueError, match="recusada"):
            await plat.tools.request_review(t["id"], "claude", by="orquestrador:local-ferramentas")
    aberto = await projeto(plat, "aberto")
    token = engine_mod.SO_LOCAL.set(True)
    local = parada(plat, aberto, (REVIEW, "pendente"))
    engine_mod.SO_LOCAL.reset(token)
    with pytest.raises(ValueError, match="só no computador"):
        await plat.orch.request_review(local["id"])
    with pytest.raises(ValueError, match="MCP"):
        plat.orch.orchestrators["opencode"].source = "local"
        await plat.orch.request_review(local["id"], "opencode")
    assert nuvem(plat) == []
    await plat.orch.wait_run(await plat.orch.request_review(parada(plat, aberto, (REVIEW, "pendente"))["id"]))
    assert len(nuvem(plat)) == 1  # controle


@pytest.mark.parametrize("classe,modo,principal,privada", [
    ("sensivel", "", "claude", False), ("interno", "so_local", "claude", False),
    ("interno", "", "local", False), ("interno", "economico", "claude", True)])
async def test_resgate_sem_nuvem(plat, classe, modo, principal, privada):
    plat.orch.set_roles(primary=principal)
    pr = await projeto(plat, classe=classe, modo=modo)
    token = engine_mod.SO_LOCAL.set(privada)
    t = parada(plat, pr)
    engine_mod.SO_LOCAL.reset(token)
    await resgatar(plat)
    assert nuvem(plat) == [] and plat.store.get_task(t["id"])["status"] == "pronta"
    assert plat.store.get_setting(f"resgate:{t['id']}") == "local"
    plat.store.update_task(t["id"], status=REVIEW, review_status="sem_evidencia")
    await resgatar(plat)
    final = plat.store.get_task(t["id"])
    assert final["review_status"] == "precisa_humano" and final["status"] == REVIEW and nuvem(plat) == []


async def test_resgate_uma_vez_na_nuvem_uma_no_local_depois_pessoa(plat):
    pr = await projeto(plat, modo="hibrido")
    t = parada(plat, pr, spec=f"pedido com {CHAVE} " + "z" * 20000)
    outra = parada(plat, pr)
    run = plat.store.create_run(t["id"], "programador", "m", "nativo", 1, "")
    plat.store.finish_run(run, status="falhou", error="AssertionError no fim")
    patch = plat.engine._patch_path(pr["id"], run)
    patch.parent.mkdir(parents=True, exist_ok=True)
    patch.write_text("+linha do diff\n", encoding="utf-8")
    await resgatar(plat)
    (prompt,) = nuvem(plat)
    for pedaco in (t["id"], "hx_retry_task", "hx_apply_patch", "hx_review_task", "AssertionError", "linha do diff"):
        assert pedaco in prompt
    assert CHAVE not in prompt and outra["id"] not in prompt
    assert len(await plat.orch._historico(pr, t)) <= 12000
    await resgatar(plat)  # a nuvem não resolveu: agora o local, trocando o executor (e sem repetir a nuvem)
    assert plat.store.get_setting(f"executor:{t['id']}") == "opencode" and len(nuvem(plat)) == 1
    assert plat.store.get_task(outra["id"])["status"] == BLOCKED  # um por vez no projeto
    plat.store.update_task(t["id"], status=BLOCKED, review_status="escalar", error="de novo")
    await resgatar(plat)
    assert plat.store.get_task(t["id"])["review_status"] == "precisa_humano" and len(nuvem(plat)) == 1


async def test_projeto_quebrado_nao_trava_o_resgate_dos_outros(plat):
    pares = [(pr, parada(plat, pr)) for pr in [await projeto(plat, "um"), await projeto(plat, "dois")]]
    for _, t in pares:
        plat.store.update_task(t["id"], result=json.dumps({"base": "abc"}))
    primeiro = plat.store.list_projects()[0]["id"]
    (quebrada,), (boa,) = [[t for pr, t in pares if (pr["id"] == primeiro) is v] for v in (True, False)]
    shutil.rmtree(plat.store.get_project(primeiro)["path"])
    await resgatar(plat)
    assert plat.store.get_task(quebrada["id"])["review_status"] == "precisa_humano"
    assert plat.store.get_setting(f"resgate:{boa['id']}") == "nuvem"


async def test_projeto_e_anexo_de_pedido_local_nao_aparecem_para_a_nuvem(plat):
    aberto = await projeto(plat, "aberto")
    await plat.engine.attachments.add(aberto, "cliente.txt", SEGREDO.encode(), SO_LOCAL_ANEXO)
    await plat.engine.attachments.add(aberto, "tela.txt", b"publico", "usuario")
    token = engine_mod.SO_LOCAL.set(True)
    await plat.tools.create_project(SEGREDO, SEGREDO)
    engine_mod.SO_LOCAL.reset(token)
    assert "cliente.txt" in str(await plat.tools.list_attachments(aberto["id"]))
    token = EXTERNO.set(True)
    visto = str([await plat.tools.list_projects(), await plat.tools.resume_project(aberto["id"]),
                 await plat.tools.list_attachments(aberto["id"]), plat.orch._prompt("x", aberto, nuvem=True)])
    assert SEGREDO not in visto and "cliente.txt" not in visto and "tela.txt" in visto
    for chamada in (plat.tools.read_attachment(aberto["id"], "cliente.txt"),
                    plat.tools.read_file(aberto["id"], "x/../anexos/cliente.txt")):
        with pytest.raises(PermissionError):
            await chamada
    EXTERNO.reset(token)


async def test_economico_tenta_no_computador_antes_da_nuvem(plat):
    pr = await projeto(plat, modo="economico")
    t = parada(plat, pr)
    await resgatar(plat)
    assert nuvem(plat) == [] and plat.store.get_task(t["id"])["status"] == "pronta"
    plat.store.update_task(t["id"], status=BLOCKED, review_status="escalar", error="de novo")
    await resgatar(plat)
    assert len(nuvem(plat)) == 1
    await resgatar(plat)
    assert plat.store.get_task(t["id"])["review_status"] == "precisa_humano" and len(nuvem(plat)) == 1


async def test_resgate_nao_mexe_em_tarefa_antiga_nem_atropela_o_mcp(plat):
    pr = await projeto(plat)
    antiga = parada(plat, pr)
    plat.orch.start_rescue(interval=3600)  # primeira vez que a plataforma sobe com o resgate
    await plat.orch.stop_rescue()
    do_mcp = parada(plat, pr, created_by="orquestrador:mcp")
    await resgatar(plat)
    assert nuvem(plat) == [] and {plat.store.get_task(x["id"])["status"] for x in (antiga, do_mcp)} == {BLOCKED}
    plat.store.x("UPDATE tasks SET updated_at=updated_at+? WHERE id=?", (-3600, do_mcp["id"]))
    plat.store.set_setting("resgate.desde", 1)
    plat.store.x("DELETE FROM tasks WHERE id=?", (antiga["id"],))
    await resgatar(plat)
    assert len(nuvem(plat)) == 1  # passou o tempo de quem usa o MCP


async def test_escalada_volta_a_quem_e_da_nuvem(plat):
    plat.orch.set_roles(primary="local")  # automático: tarefa do usuário não sobe sozinha
    pr = await projeto(plat)
    assert plat.orch.cloud_policy(parada(plat, pr, created_by="orquestrador:mcp"))
    assert plat.orch.cloud_policy(parada(plat, pr, created_by="orquestrador:claude"))
    assert not plat.orch.cloud_policy(parada(plat, pr))
    assert not plat.orch.cloud_policy(parada(plat, await projeto(plat, "s", "secreto"), created_by="orquestrador:mcp"))


async def test_resgate_espera_motor_e_orquestrador(plat):
    pr = await projeto(plat)
    t = parada(plat, pr)
    plat.engine.pause()
    await resgatar(plat)
    plat.engine.resume()
    run = plat.store.create_orch_run(pr["id"], "claude", "orquestrar", "x")
    await resgatar(plat)
    assert nuvem(plat) == [] and plat.store.get_task(t["id"])["status"] == BLOCKED
    plat.store.update_orch_run(run, status="concluida")
    await resgatar(plat)
    assert len(nuvem(plat)) == 1


async def test_orcamento_por_modo_e_por_dia(plat):
    pr = await projeto(plat, modo="economico")
    plat.store.add_usage("cloud", "claude", "c", 400_000, 0, project_id=pr["id"])  # acima de 10% de 3 milhões
    t = parada(plat, pr)
    plat.store.set_setting(f"resgate:{t['id']}", "local")  # a vez seria da nuvem
    await resgatar(plat)
    assert nuvem(plat) == [] and plat.store.get_task(t["id"])["review_status"] == "precisa_humano"
    plat.store.set_setting("cloud_token_budget_day", 100)
    plat.orch.set_roles(fallback="nenhum")
    run = await pedir(plat, await projeto(plat, "outro"))
    assert nuvem(plat) == [] and "local" in run["chain"]  # estourou: segue no computador


async def test_nuvem_em_processo_obedece_como_o_mcp(plat):
    secreto = await projeto(plat, SEGREDO, "secreto")
    aberto = await projeto(plat, "aberto")
    vistos: list = []

    async def usa_ferramentas(*_):
        vistos.append(EXTERNO.get())
        vistos.append(await plat.tools.list_projects())
        with pytest.raises(PermissionError):
            await plat.tools.read_file(secreto["id"], "PEDIDO.md")

    plat.orch.orchestrators["claude"].acao = usa_ferramentas
    await pedir(plat, aberto)
    assert vistos[0] is True and SEGREDO not in str(vistos[1])
    assert SEGREDO in str(await plat.tools.list_projects())  # o local em processo não é afetado


async def test_so_recomeca_se_a_sessao_sumiu_e_conta_as_duas(plat):
    pr = await projeto(plat)
    claude = plat.orch.orchestrators["claude"]
    plat.store.set_setting(f"session:{pr['id']}:claude", "s1")
    claude.resultados = [OrchResult(status="erro", error="error_max_turns", input_tokens=10)]
    await pedir(plat, pr)
    assert len(claude.prompts) == 1
    claude.resultados = [OrchResult(status="erro", error="No conversation found with session ID: s1", input_tokens=10),
                         OrchResult(status="ok", input_tokens=20)]
    run = await pedir(plat, pr)
    assert len(claude.prompts) == 3 and plat.store.get_orch_run(run["run_id"])["input_tokens"] == 30
    assert plat.store.cloud_tokens_used(pr["id"]) == 40


async def test_patch_com_tarefa_junta_evidencia_e_testes_sem_teste(plat):
    pr = await projeto(plat)
    t = parada(plat, pr)
    r = await plat.tools.run_tests(pr["id"])
    assert r["rodou"] is False
    patch = "diff --git a/n.txt b/n.txt\nnew file mode 100644\n--- /dev/null\n+++ b/n.txt\n@@ -0,0 +1 @@\n+oi\n"
    out = await plat.tools.apply_patch(pr["id"], patch, task_id=t["id"])
    assert out["aplicado"] and out["tarefa"]["status"] in (DONE, REVIEW) and out["tarefa"]["evidencia"]["nivel"]
    outro = await projeto(plat, "outro")
    with pytest.raises(ValueError, match="outro projeto"):
        await plat.tools.apply_patch(outro["id"], patch, task_id=t["id"])


def test_api_configurada_no_servidor_local_e_local(cfg):
    cfg.endpoints = [Endpoint(name="morto", kind="llamacpp", base_url=MORTO)]
    cfg.extra["orchestrators"] = {"api": {"base_url": MORTO, "model": "m"}}
    assert Platform(cfg).orch.orchestrators["api"].source == "local"
    cfg.extra["orchestrators"] = {"api": {"base_url": "https://exemplo.invalid/v1", "model": "m"},
                                  "opencode": {"model": "x/y"}}
    p = Platform(cfg)
    assert p.orch.orchestrators["api"].source == p.orch.orchestrators["opencode"].source == "cloud"


# ---------------------------------------------------------------- MCP de verdade e API
@pytest.fixture
def server(cfg, request):
    cfg.endpoints = [Endpoint(name="morto", kind="llamacpp", base_url=MORTO)]
    cfg2, plat = request.getfixturevalue("_server")
    plat.engine.pause()  # nada executa: só as ferramentas
    return cfg2, plat


def test_mcp_nenhuma_ferramenta_entrega_o_que_e_so_do_computador(server):
    cfg, plat = server

    async def monta():
        secreto = await plat.engine.create_project(SEGREDO, SEGREDO, "secreto")
        aberto = await plat.engine.create_project("aberto", "ok", "interno")
        ts = plat.engine.submit(secreto["id"], SEGREDO, SEGREDO)
        token = engine_mod.SO_LOCAL.set(True)
        tl = plat.engine.submit(aberto["id"], SEGREDO, SEGREDO)
        engine_mod.SO_LOCAL.reset(token)
        plat.store.add_memory("resultado", "nota", f"{SEGREDO} nota", aberto["id"], [], "interno", f"tarefa:{tl['id']}")
        plat.store.add_memory("decisao", "nota", f"{SEGREDO} nota", secreto["id"], [], "secreto", "usuario")
        return secreto, aberto, ts, tl

    secreto, aberto, ts, tl = asyncio.run(monta())
    extras = {"tasks": [{"title": "x"}], "approve": True, "patch": "x", "name": "a", "path": "PEDIDO.md",
              "kind": "nota", "title": "t", "content": "c", "query": "nota", "mode": "any", "timeout_s": 1}

    async def fluxo(session):
        textos, cobertas = [], set()

        async def chamar(nome, args):
            r = await session.call_tool(nome, args)
            texto = " ".join(getattr(c, "text", "") for c in r.content)
            textos.append(texto)
            return r, texto

        for tool in (await session.list_tools()).tools:
            esquema = tool.input_schema
            props, req = esquema.get("properties", {}), esquema.get("required", [])
            base = {k: extras[k] for k in req if k in extras}
            alvos = []
            if "project" in props:
                alvos.append({"project": secreto["id"]})
                alvos.append({"project": SEGREDO})  # pelo nome também
            for tid in (ts["id"], tl["id"]):
                if "task_id" in props:
                    a = {"task_id": tid}
                    if "project" in req:  # o patch no projeto aberto apontando para a tarefa local
                        a["project"] = aberto["id"]
                    alvos.append(a)
                if "task_ids" in props:
                    alvos.append({"task_ids": [tid]})
            for alvo in alvos:
                r, texto = await chamar(tool.name, {**base, **alvo})
                assert r.is_error and "só no computador" in texto, (tool.name, alvo, texto)
                cobertas.add(tool.name)
        # as que não recebem alvo (ou o alvo é opcional) respondem sem nada do que é privado
        for nome, args in [("hx_list_agents", {}), ("hx_list_projects", {}), ("hx_resources", {}),
                           ("hx_memory_search", {"query": "nota"}), ("hx_resume_project", {"project": aberto["id"]}),
                           ("hx_task_status", {"project": aberto["id"]})]:
            r, texto = await chamar(nome, args)
            assert not r.is_error, (nome, texto)
            cobertas.add(nome)
        todas = {t.name for t in (await session.list_tools()).tools}
        assert todas - cobertas == {"hx_create_project"}  # não recebe nem devolve conteúdo existente
        return textos

    async def roda():
        http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {plat.token}"}, timeout=httpx2.Timeout(60))
        async with streamable_http_client(f"http://127.0.0.1:{cfg.port}/mcp", http_client=http) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                return await fluxo(session)

    textos = asyncio.run(roda())
    # a própria mensagem de recusa não repete o alvo, e nenhuma resposta traz o conteúdo
    assert not [t for t in textos if SEGREDO in t]
    assert plat.store.get_task(tl["id"])["status"] != "cancelada" and nenhuma_execucao(plat)


def nenhuma_execucao(plat) -> bool:
    return plat.store.list_orch_runs(None, 10) == []


def test_api_de_modo_da_nuvem(server):
    cfg, plat = server
    c = httpx.Client(base_url=f"http://127.0.0.1:{cfg.port}", trust_env=False, timeout=30,
                     headers={"Authorization": f"Bearer {plat.token}"})
    assert c.put("/api/settings", json={"nuvem_modo": "economico"}).json()["changed"] == {"nuvem_modo": "economico"}
    s = c.get("/api/settings").json()
    assert s["nuvem_modo"] == "economico" and {m["id"] for m in s["nuvem_modos"]} == {"automatico", *politica.MODOS}
    pid = c.post("/api/projects", json={"name": "modo", "classification": "secreto"}).json()["id"]
    r = c.put(f"/api/projects/{pid}/nuvem", json={"modo": "nuvem_primeiro"}).json()
    assert r["nuvem_efetivo"] == "so_local" and r["nuvem_travado"]
    assert c.put(f"/api/projects/{pid}/nuvem", json={"modo": "tudo"}).status_code == 400
    assert c.get("/api/projects").json()[0]["nuvem_modo"] == "nuvem_primeiro"
