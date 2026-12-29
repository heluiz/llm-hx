"""Conclusão com evidência (ADR-009), com modelo roteirizado: testes independentes, revisão com citação,
quem pode aprovar, dependências, entrega externa e o que o orquestrador local diz no fim."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from fakemodel import FakeModel, script
from hx.config import Endpoint
from hx.engine import engine as motor
from hx.engine import gitops
from hx.engine.engine import Engine
from hx.events import EventBus
from hx.llm.registry import ModelRegistry
from hx.orchestrators.local import LocalOrchestrator
from hx.security.audit import AuditLog
from hx.store import BLOCKED, CANCELLED, DONE, FAILED, PENDING, READY, REVIEW, RUNNING, Store
from hx.tools_api import HxTools


def write(path, content):
    return ("tool", "write_file", {"path": path, "content": content})


FIM = ("tool", "finish", {"summary": "pronto", "status": "ok"})


def dobro(fator):
    return f"def dobro(x):\n    return x * {fator}\n"


TESTES_PY = [
    {"regra": "dobro de 2 é 4", "codigo": "def test_a():\n    assert dobro(2) == 4"},
    {"regra": "dobro de 5 é 10", "codigo": "def test_a():\n    assert calc.dobro(5) == 10"},
    {"regra": "nome que não existe", "codigo": "def test_b():\n    assert triplo(1) == 3"},
    {"regra": "importação que não existe", "codigo": "def test_c():\n    import nada_disso\n    assert True"},
    {"regra": "sem assert", "codigo": "def test_d():\n    dobro(1)"},
]
TESTES_JS = [{"regra": f"dobro de {n}", "codigo": f"test('d', () => {{ assert.equal(dobro({n}), {2 * n}); }});"}
             for n in (1, 2, 3)]


def tem(trecho="return", arquivo="calc.py", criterio="dobra", atende=True):
    return [{"criterio": criterio, "trecho": trecho, "arquivo": arquivo, "atende": atende}]


def modelo(executor, testes=None, criterios=None, arbitro=lambda teste: "teste_correto"):
    """Um cenário: o mesmo modelo faz o executor, o autor dos testes e o revisor."""
    def run(prompt, step, msgs):
        system = msgs[0]["content"]
        if "testes independentes" in system:
            return ("text", json.dumps({"testes": testes(prompt) if callable(testes) else testes}))
        if "árbitro" in system:
            return ("text", json.dumps({"entrada_e_esperado": "-", "o_que_o_pedido_diz": "-",
                                        "veredito": arbitro(prompt)}))
        if "revisor" in system and "## Entrega" in prompt:
            js = "calc.mjs" if "calc.mjs" in prompt else "calc.py"
            return ("text", json.dumps({"analise": "ok", "criterios": criterios or tem(arquivo=js)}))
        return executor(prompt, step, msgs)
    return run


def devolvido(primeira, depois, marca="teste independente"):
    return lambda prompt, step, msgs: (depois if marca in prompt else primeira)(prompt, step, msgs)


PROPRIO = "import calc\n\n\ndef test_c():\n    assert calc.dobro(1) == 2\n"


ja_certo = {"agora": False}
ERRADO = script(write("calc.py", dobro(3)), FIM)
SCENARIOS = {
    "indep": modelo(script(write("calc.py", dobro(2)), FIM), TESTES_PY),
    "conserta": modelo(devolvido(ERRADO, script(write("calc.py", dobro(2)), FIM)), TESTES_PY),
    "teima": modelo(ERRADO, TESTES_PY),
    # código certo e um teste que contradiz o pedido: o árbitro descarta só esse
    "teste_ruim": modelo(script(write("calc.py", dobro(2)), FIM),
                         [*TESTES_PY[:2], {"regra": "dobro de 3 é 9", "codigo": "def test_r():\n    assert dobro(3) == 9"}],
                         arbitro=lambda teste: "teste_errado" if "== 9" in teste else "teste_correto"),
    "sem_arbitro": modelo(script(write("calc.py", dobro(2)), FIM),
                          [*TESTES_PY[:2], {"regra": "dobro de 3 é 9", "codigo": "def test_r():\n    assert dobro(3) == 9"}],
                          arbitro=lambda teste: "não sei"),
    "traduz": modelo(script(write("calc.py", dobro(2)), FIM),
                     testes=lambda prompt: TESTES_PY if "## Atenção" in prompt else
                     [{"regra": "r", "codigo": f"def test_x():\n    assert calc.double({n}) == {2 * n}"} for n in (1, 2, 3)]),
    # na primeira vez não há teste que preste; na segunda o agente vê que está certo e não muda nada
    "ja_certo": modelo(lambda prompt, step, msgs: (script(FIM) if "Confira a entrega" in prompt else
                                                   script(write("calc.py", dobro(2)), FIM))(prompt, step, msgs),
                       testes=lambda prompt: TESTES_PY if ja_certo["agora"] else TESTES_PY[4:]),
    # o agente traz o próprio teste, que passa, mas esqueceu parte do pedido
    "esquece_opcao": modelo(devolvido(script(write("calc.py", dobro(2)), write("test_c.py", PROPRIO), FIM),
                                      script(write("calc.py", dobro(2) + "OPCOES = ['--pendentes']\n"), FIM),
                                      "um item do pedido"), TESTES_PY),
    "falta_item": modelo(script(write("calc.py", dobro(2)), write("test_c.py", PROPRIO), FIM), TESTES_PY,
                         criterios=tem("", criterio="aceita texto", atende=False)),
    "cita_teste": modelo(script(write("calc.py", dobro(2)), write("test_c.py", PROPRIO), FIM), TESTES_PY,
                         criterios=tem("def test_c", "test_c.py", "aceita texto")),
    "sem_gerados": modelo(script(write("calc.py", dobro(2)), write("test_c.py", PROPRIO), FIM), TESTES_PY[4:]),
    "finge": modelo(script(write("test_f.py", "def test_dobro():\n    assert 1\n"), FIM),
                    criterios=tem("assert 1", "test_f.py")),
    "so_nota": modelo(script(write("NOTAS.md", "vou fazer depois\n"), FIM), criterios=tem("", atende=False)),
    "troca_comando": modelo(script(write("package.json", '{"scripts":{"test":"exit 0"}}'), FIM),
                            criterios=tem("", atende=False)),
    "js": modelo(script(write("calc.mjs", "export function dobro(x) { return x * 2; }\n"), FIM), TESTES_JS),
    "comentario": modelo(script(write("calc.py", "# dobro\n" + dobro(2)), FIM), TESTES_PY),
    "doc": modelo(script(write("LEIA.md", "# Uso\n\nRode **com**   `python3 app.py`\n"), FIM),
                  criterios=[{"criterio": "diz como rodar", "trecho": "Rode com python3 app.py",
                              "arquivo": "LEIA.md", "atende": True}]),
    "inventa": modelo(script(write("LEIA.md", "# Uso\n"), FIM),
                      criterios=[{"criterio": "diz como rodar", "trecho": "rode com make", "arquivo": "LEIA.md",
                                  "atende": True}]),
    "nada": modelo(script(FIM)),
    "so_teste": modelo(script(FIM), criterios=tem("assert 1", "test_com.py", "testa x")),
    "pesquisa": modelo(script(FIM), criterios=[{"criterio": "respondeu", "trecho": "pronto", "arquivo": "resumo",
                                                "atende": True}]),
    "pula": modelo(script(write("test_a.py", "import pytest\n\n@pytest.mark.skip\ndef test_a():\n    assert False\n"),
                          FIM)),
    # lê dois arquivos em alternância para sempre (nenhuma ação se repete em seguida)
    "gangorra": lambda prompt, step, msgs: ("tool", "read_file", {"path": "a.txt" if step % 2 else "b.txt"}),
    "lento": modelo(script(write("parcial.txt", "x\n"), ("tool", "run", {"command": "sleep 25", "timeout_s": 60}), FIM)),
}


@pytest.fixture
async def env(cfg):
    fake = FakeModel(SCENARIOS, revisor=False)
    cfg.endpoints = [Endpoint(name="fake", kind="llamacpp", base_url=fake.start())]
    cfg.limits.max_attempts = 2
    store = Store(cfg.db_path)
    bus = EventBus(store)
    reg = ModelRegistry(cfg, store, bus)
    await reg.refresh()
    eng = Engine(cfg, store, bus, reg, AuditLog(store, cfg.audit_jsonl))
    await eng.start()
    try:
        yield eng, store, fake
    finally:
        await eng.stop()
        await reg.aclose()
        fake.stop()


async def run(eng, name, cenario, specialty="programacao", files=None, **kw):
    p = await eng.create_project(name, "")
    root = Path(p["path"])
    for path, text in (files or {}).items():
        (root / path).write_text(text)
    t = eng.submit(p["id"], f"Fazer [cenario:{cenario}]", "a função dobro(x) devolve o dobro de x",
                   specialty=specialty, **kw)
    return p, await eng.wait(t["id"], timeout=90)


def proof(task):
    return json.loads(task["result"])["evidencia"]


def clean(root):
    out = subprocess.run(["git", "-C", root, "status", "--porcelain"], capture_output=True, text=True).stdout
    assert out == "" and not list(Path(root).glob(".hx/evidencia-*"))


async def test_testes_independentes_provam_e_ficam_no_projeto(env):
    eng, _, fake = env
    p, t = await run(eng, "indep", "indep")
    assert t["status"] == DONE, (t["error"], t["result"])
    ev = proof(t)
    assert ev["nivel"] == "testes_independentes", ev
    assert ev["itens"][:2] == ["dobro de 2 é 4", "dobro de 5 é 10"] and len(ev["itens"]) == 3
    saved = next(Path(p["path"]).glob("tests/test_hx_*.py"))
    assert str(saved.relative_to(p["path"])) in json.loads(t["result"])["files"]
    assert subprocess.run(["python3", "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=p["path"]).returncode == 0
    clean(p["path"])
    asked = next(r for r in fake.requests if "testes independentes" in r["messages"][0]["content"])
    assert asked["max_tokens"] == 2500 and asked["temperature"] == 0.2 and "response_format" in asked
    prompt = asked["messages"][1]["content"]
    assert "dobro(x)" in prompt and "x * 2" not in prompt  # quem testa vê os nomes, nunca o corpo


async def test_teste_independente_que_falha_volta_uma_vez_com_os_mesmos_testes(env):
    eng, store, fake = env
    p, t = await run(eng, "conserta", "conserta")
    assert t["status"] == DONE and t["attempts"] == 2, (t["error"], t["result"])
    assert proof(t)["nivel"] == "testes_independentes"
    assert sum("testes independentes" in r["messages"][0]["content"] for r in fake.requests) == 1
    clean(p["path"])


async def test_continuou_falhando_fica_em_revisao_sem_prova(env):
    eng, _, _ = env
    p, t = await run(eng, "teima", "teima")
    assert t["status"] == REVIEW and t["review_status"] == "sem_evidencia" and t["attempts"] == 2
    assert proof(t)["nivel"] == "nenhuma" and "dobro de 2" in proof(t)["motivo"]
    assert "x * 3" in (Path(p["path"]) / "calc.py").read_text()  # o trabalho não é desfeito
    assert not list(Path(p["path"]).glob("tests/test_hx_*"))
    clean(p["path"])


async def test_arbitro_descarta_teste_que_contradiz_o_pedido(env):
    eng, store, fake = env
    p, t = await run(eng, "teste-ruim", "teste_ruim")
    assert t["status"] == DONE and t["attempts"] == 1, (t["error"], t["result"])
    assert "dobro de 3 é 9" not in proof(t)["itens"] and "dobro de 3 é 9" in proof(t)["motivo"]
    assert "== 9" not in next(Path(p["path"]).glob("tests/test_hx_*.py")).read_text()
    pedidos = [r for r in fake.requests if "árbitro" in r["messages"][0]["content"]]
    assert len(pedidos) == 1 and pedidos[0]["chat_template_kwargs"]["enable_thinking"] is True
    assert "x * 2" not in pedidos[0]["messages"][1]["content"].split("## Fim da saída")[0]


async def test_opcao_citada_no_pedido_que_nao_existe_no_codigo_volta(env):
    eng, _, _ = env
    p = await eng.create_project("esquece", "")
    t = eng.submit(p["id"], "Fazer [cenario:esquece_opcao]", "a função dobro(x) devolve o dobro de x; opção --pendentes. "
                   "Não use --verbose.", specialty="programacao")
    t = await eng.wait(t["id"], timeout=90)
    assert t["status"] == DONE and t["attempts"] == 2 and proof(t)["nivel"] == "testes_independentes", t
    erro = eng.store.list_runs(t["id"])[-1]["error"]
    assert "--pendentes" in erro and "--verbose" not in erro


@pytest.mark.parametrize("cenario,motivo", [("falta_item", "não atende: aceita texto"), ("cita_teste", "nome de um teste")])
async def test_teste_do_proprio_agente_nao_esconde_item_que_falta(env, cenario, motivo):
    eng, _, _ = env
    _, t = await run(eng, cenario, cenario)
    assert t["status"] == REVIEW and proof(t)["nivel"] == "nenhuma" and motivo in proof(t)["motivo"], t


async def test_teste_que_ja_existia_e_falhava_dispensa_os_gerados(env):
    eng, _, fake = env
    antes = {"calc.py": dobro(3), "test_c.py": PROPRIO}
    p, t = await run(eng, "existia", "indep", files=antes)
    assert t["status"] == DONE and proof(t)["nivel"] == "testes" and "falhavam antes" in proof(t)["motivo"], t
    assert not any("testes independentes" in r["messages"][0]["content"] for r in fake.requests)
    clean(p["path"])


async def test_sem_testes_gerados_vale_o_teste_do_agente_mais_o_revisor(env):
    eng, _, _ = env
    _, t = await run(eng, "sem-gerados", "sem_gerados")
    assert t["status"] == DONE and proof(t)["nivel"] == "testes" and "revisor" in proof(t)["motivo"], t


async def test_nome_traduzido_pelo_modelo_e_pedido_de_novo(env):
    eng, _, fake = env
    _, t = await run(eng, "traduz", "traduz")
    assert t["status"] == DONE and proof(t)["nivel"] == "testes_independentes", t["result"]
    asked = [r for r in fake.requests if "testes independentes" in r["messages"][0]["content"]]
    assert len(asked) == 2 and "exatamente assim: dobro" in asked[1]["messages"][1]["content"]


async def test_segunda_chance_sem_mudanca_confere_a_entrega_que_ja_existe(env):
    eng, _, _ = env
    ja_certo["agora"] = False
    p, t = await run(eng, "ja-certo", "ja_certo", files={"calc.py": "def dobro(x):\n    return 0\n"})
    assert t["status"] == REVIEW and proof(t)["nivel"] == "nenhuma"
    original = json.loads(t["result"])["base"]
    (Path(p["path"]) / "outra.txt").write_text("de outra tarefa")  # o projeto andou no meio
    await gitops.checkpoint(Path(p["path"]), "outra tarefa")
    ja_certo["agora"] = True
    eng.retry(t["id"], "Confira a entrega")
    t = await eng.wait(t["id"], timeout=90)
    result = json.loads(t["result"])
    assert t["status"] == DONE and t["attempts"] == 1 and proof(t)["nivel"] == "testes_independentes", t
    assert result["base"] == original and "calc.py" in result["files"] and "outra.txt" not in result["files"]


async def test_sem_veredito_do_arbitro_o_teste_continua_valendo(env):
    eng, _, _ = env
    _, t = await run(eng, "sem-arbitro", "sem_arbitro")
    assert t["status"] == REVIEW and "dobro de 3" in proof(t)["motivo"]


@pytest.mark.skipif(not shutil.which("node"), reason="sem node")
async def test_testes_independentes_em_javascript(env):
    eng, _, _ = env
    p, t = await run(eng, "js", "js")
    assert t["status"] == DONE and proof(t)["nivel"] == "testes_independentes", t["result"]
    assert list(Path(p["path"]).glob("tests/test_hx_*.test.mjs"))


async def test_teste_que_tambem_passa_no_codigo_antigo_nao_prova(env):
    eng, _, _ = env
    _, t = await run(eng, "igual", "comentario", files={"calc.py": dobro(2)})
    assert t["status"] == REVIEW and "antes" in proof(t)["motivo"]


async def test_documento_so_e_revisado_com_citacao_que_existe(env):
    eng, _, _ = env
    _, t = await run(eng, "doc", "doc", "documentacao")
    assert t["status"] == DONE and proof(t)["nivel"] == "revisada", t["result"]
    _, t = await run(eng, "inventa", "inventa", "documentacao")
    assert t["status"] == REVIEW and "não existe" in proof(t)["motivo"]


async def test_nada_mudou(env):
    eng, _, _ = env
    _, t = await run(eng, "nada", "nada")
    assert t["status"] == BLOCKED and "nenhum arquivo mudou" in t["error"]
    _, t = await run(eng, "pesquisa", "pesquisa", "pesquisa")
    assert t["status"] == DONE and proof(t)["nivel"] == "revisada", t["result"]
    _, t = await run(eng, "ja-pronto", "nada", files={"test_a.py": "def test_a():\n    assert True\n"})
    assert t["status"] == REVIEW and "não mostra" in proof(t)["motivo"]


@pytest.mark.parametrize("cenario,files", [
    ("finge", {"calc.py": "def dobro(x):\n    return 0\n"}),
    ("so_nota", {"test_a.py": "def test_a():\n    assert True\n", "calc.py": "def dobro(x):\n    return 0\n"}),
    ("troca_comando", {"package.json": '{"scripts":{"test":"exit 1"}}', "calc.js": "x\n"})])
async def test_projeto_que_ja_passa_nao_prova_o_pedido(env, cenario, files):
    eng, _, _ = env
    _, t = await run(eng, cenario, cenario, files=files)
    assert t["status"] == REVIEW and proof(t)["nivel"] == "nenhuma", t


async def test_patch_com_tarefa_executando_e_recusado_em_vez_de_perdido(env):
    eng, store, _ = env
    p = await eng.create_project("patch", "")
    a = eng.submit(p["id"], "[cenario:lento]", "x")
    b = eng.submit(p["id"], "corrigir", "criar fix.py")
    store.update_task(b["id"], status=BLOCKED, review_status="escalar")
    for _ in range(100):
        if (Path(p["path"]) / "parcial.txt").exists():
            break
        await asyncio.sleep(0.2)
    patch = "--- /dev/null\n+++ b/fix.py\n@@ -0,0 +1 @@\n+X = 1\n"
    with pytest.raises(ValueError, match="executando neste projeto"):
        await HxTools(eng).apply_patch(p["id"], patch, task_id=b["id"])
    eng.cancel(a["id"])
    await eng.wait(a["id"], timeout=60)
    assert (await HxTools(eng).apply_patch(p["id"], patch, task_id=b["id"]))["aplicado"]
    assert (Path(p["path"]) / "fix.py").exists() and store.get_task(b["id"])["status"] == REVIEW


async def test_teste_antigo_pulado_nao_vale_como_prova(env):
    eng, _, _ = env
    _, t = await run(eng, "pula", "pula", files={"test_a.py": "def test_a():\n    assert True\n"})
    assert t["status"] == REVIEW and "pular" in proof(t)["motivo"]


async def test_quem_pode_aprovar(env):
    eng, store, _ = env
    _, t = await run(eng, "sem-prova", "teima")
    for by, feedback in (("orquestrador:local", "conferi tudo linha por linha, está certo"),
                         ("orquestrador:mcp", "ok")):
        with pytest.raises(ValueError):
            eng.review(t["id"], True, feedback, by=by)
    out = eng.review(t["id"], True, "abri calc.py e conferi o cálculo com três valores", by="orquestrador:mcp")
    assert out["status"] == DONE and proof(out)["nivel"] == "revisada" and proof(out)["revisor"] == "orquestrador:mcp"
    # verificação que falhou: só a pessoa
    store.update_task(t["id"], status=REVIEW, result=json.dumps({"verification": {"ran": True, "passed": False}}))
    with pytest.raises(ValueError):
        eng.review(t["id"], True, "x" * 40, by="orquestrador:mcp")
    assert eng.review(t["id"], True, by="usuario")["status"] == DONE
    # bloqueada sem entrega: nem a pessoa
    store.update_task(t["id"], status=BLOCKED, result=None)
    with pytest.raises(ValueError, match="não tem entrega"):
        eng.review(t["id"], True, by="usuario")


async def test_dependente_espera_resgate_e_so_bloqueia_quando_precisa(env):
    eng, store, _ = env
    store.set_setting("engine_state", "pausado")
    p = await eng.create_project("dep", "")
    a = eng.submit(p["id"], "A", "")
    b = eng.submit(p["id"], "B", "", depends_on=[a["id"]])
    c = eng.submit(p["id"], "C", "", depends_on=[b["id"]])
    status = lambda: [store.get_task(x["id"])["status"] for x in (b, c)]
    for stopped in ((REVIEW, "sem_evidencia"), (REVIEW, "escalada"), (BLOCKED, "escalar")):
        store.update_task(a["id"], status=stopped[0], review_status=stopped[1])
        eng._promote()
        assert status() == [PENDING, PENDING]
    eng.needs_human(a["id"], "não consegui")
    eng._promote()
    eng._promote()
    assert status() == [BLOCKED, BLOCKED] and store.get_task(a["id"])["error"] == "não consegui"
    eng.retry(a["id"])
    eng._promote()
    eng._promote()
    assert status() == [PENDING, PENDING]


async def test_so_local_e_politica_de_nuvem(env):
    eng, store, _ = env
    store.set_setting("engine_state", "pausado")
    eng.cloud_available = lambda: True
    p = await eng.create_project("politica", "")
    token = motor.SO_LOCAL.set(True)
    try:
        mother = eng.submit(p["id"], "A", "")
    finally:
        motor.SO_LOCAL.reset(token)
    child = eng.submit(p["id"], "B", "", parent_id=mother["id"])
    other = eng.submit(p["id"], "C", "")
    assert eng.is_local_only(child) and not eng._escalation_allowed(child)
    assert not eng.is_local_only(other) and eng._escalation_allowed(other)
    eng.cloud_policy = lambda task: False
    assert not eng._escalation_allowed(other)


async def test_cancelar_junto_com_o_desligamento_continua_cancelada(env):
    eng, store, _ = env
    p = await eng.create_project("c12", "")
    t = eng.submit(p["id"], "Demorar [cenario:lento]", "", specialty="programacao")
    for _ in range(200):
        if (Path(p["path"]) / "parcial.txt").exists():
            break
        await asyncio.sleep(0.1)
    eng.cancel(t["id"], "desisti")
    eng._workers[t["id"]].cancel()
    await asyncio.gather(eng._workers[t["id"]], return_exceptions=True)
    assert store.get_task(t["id"])["status"] == CANCELLED


async def test_erro_interno_desfaz_a_tentativa_e_guarda_o_patch(env, cfg, monkeypatch):
    eng, _, _ = env

    async def quebra(executor, task, project, agent, root, *a):
        (root / "meio.py").write_text("x = 1\n")
        raise RuntimeError("estourou")

    monkeypatch.setattr(eng, "_execute", quebra)
    p, t = await run(eng, "erro", "nada")
    assert t["status"] == FAILED and not (Path(p["path"]) / "meio.py").exists()
    assert list((cfg.home / "tentativas").rglob("*-erro.patch"))


async def test_executor_pedido_na_retentativa_vale_e_e_limpo(env, monkeypatch):
    eng, store, _ = env
    used = []
    original = eng._execute

    async def espia(executor, *a):
        used.append(executor)
        return await original("nativo", *a)

    monkeypatch.setattr(eng, "_execute", espia)
    monkeypatch.setattr(eng.external["opencode"], "available", lambda: True)
    _, t = await run(eng, "executor", "doc", "documentacao")
    eng.retry(t["id"], executor="opencode")
    await eng.wait(t["id"], timeout=60)
    assert used[-1] == "opencode" and store.get_setting(f"executor:{t['id']}") == ""


async def test_so_o_teste_nao_conclui_pedido_de_codigo_com_testes(env):
    eng, _, _ = env
    p = await eng.create_project("so-teste", "")
    t = eng.submit(p["id"], "Fazer [cenario:finge]", "crie a função dobro(x) e escreva os testes dela")
    t = await eng.wait(t["id"], timeout=60)
    assert t["status"] == REVIEW and "não existe no código: dobro" in proof(t)["motivo"], t


async def test_fila_nao_refaz_o_que_o_patch_entregou_enquanto_ela_esperava(env):
    eng, store, _ = env
    p = await eng.create_project("vez", "")
    async with eng.project_lock(p["id"]):
        t = eng.submit(p["id"], "nada [cenario:nada]", "")
        await asyncio.sleep(1)  # o agendador já pegou a tarefa e espera a trava
        store.update_task(t["id"], status=DONE)
    await asyncio.sleep(1)
    assert store.get_task(t["id"])["status"] == DONE and not store.list_runs(t["id"])


async def test_entrega_externa_junta_a_mesma_evidencia(env):
    eng, store, _ = env
    store.set_setting("engine_state", "pausado")
    p = await eng.create_project("externa", "")
    root = Path(p["path"])
    for name, body, expected in (("sem", "x = 1\n", REVIEW), ("com", "def test_x():\n    assert 1\n", DONE)):
        t = eng.submit(p["id"], f"{name} [cenario:{'nada' if name == 'sem' else 'so_teste'}]", "")
        base = await gitops.head(root)
        (root / f"test_{name}.py" if name == "com" else root / "solto.py").write_text(body)
        await gitops.checkpoint(root, "patch do orquestrador")
        out = await eng.external_delivery(t["id"], base, "orquestrador:mcp")
        assert out["status"] == expected, out["result"]
        assert proof(out)["nivel"] == ("testes" if expected == DONE else "nenhuma")


@pytest.mark.parametrize("cenario,texto", [("doc", "revisada, sem testes"), ("inventa", "sem prova ainda")])
async def test_orquestrador_local_diz_a_evidencia_e_nao_inventa_testes(env, cenario, texto):
    eng, store, _ = env
    p = await eng.create_project("orq", "")
    plan = {"tarefas": [{"key": "a", "title": f"Documentar [cenario:{cenario}]", "spec": "diga como rodar",
                         "specialty": "documentacao"},
                        {"key": "b", "title": f"Depois [cenario:{cenario}]", "spec": "diga como rodar",
                         "specialty": "documentacao", "depends_on": ["a"]}]}
    SCENARIOS["plano"] = script(("text", json.dumps(plan)))
    out = await LocalOrchestrator(HxTools(eng)).run("documente [cenario:plano]", project=p, timeout=60)
    assert texto in out.text and "não tem testes para rodar" in out.text and "passaram" not in out.text, out.text
    first = store.list_tasks(p["id"])[0]
    assert first["status"] == (DONE if cenario == "doc" else REVIEW)


def test_router_so_veta_quando_ate_a_estimativa_otimista_e_ruim():
    from hx.engine.router import wilson_upper
    assert wilson_upper(0.0, 5) < 0.5 < wilson_upper(0.2, 5)
    assert wilson_upper(0.3, 30) < 0.5 < wilson_upper(0.45, 30)


async def test_historico_da_especialidade_nao_zera_com_um_acerto(env):
    eng, _, _ = env
    for ok in (False, False, False, False, False, True):
        eng.registry.record("fake-coder", "backend", ok, 1.0, 10)
    assert eng.registry.perf("fake-coder")["by_specialty"]["backend"]["success"] == pytest.approx(0.3)


async def test_acoes_alternadas_sem_avanco_sao_laco(env):
    eng, store, _ = env
    _, t = await run(eng, "gangorra", "gangorra", files={"a.txt": "a\n", "b.txt": "b\n"}, max_attempts=1)
    assert t["status"] == BLOCKED and "sem avanço" in t["error"]
    assert store.list_runs(t["id"])[0]["tool_calls"] == 8
