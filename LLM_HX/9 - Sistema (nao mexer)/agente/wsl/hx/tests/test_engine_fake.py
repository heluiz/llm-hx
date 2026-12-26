"""Motor com um modelo roteirizado (sem GPU, determinístico): ciclo completo, tentativas
com retorno, proteção contra alteração destrutiva, cancelamento, parada de emergência,
aprovações, orçamento, recuperação após reinício e limites de delegação."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path

import pytest

from fakemodel import FakeModel, by_attempt, script
from hx.config import Endpoint
from hx.engine import gitops
from hx.engine.engine import Engine, LimitError
from hx.events import EventBus
from hx.llm.registry import ModelRegistry
from hx.security.audit import AuditLog
from hx.store import BLOCKED, CANCELLED, DONE, FAILED, READY, REVIEW, RUNNING, WAITING_APPROVAL, Store

TESTE = "from soma import soma\n\ndef test_soma():\n    assert soma(2, 3) == 5\n"

SCENARIOS = {
    "sucesso": script(
        ("tool", "write_file", {"path": "soma.py", "content": "def soma(a, b):\n    return a + b\n"}),
        ("tool", "write_file", {"path": "test_soma.py", "content": TESTE}),
        ("tool", "run", {"command": "python3 -m pytest -q -p no:cacheprovider"}),
        ("tool", "finish", {"summary": "soma.py e teste criados; pytest passou", "status": "ok"})),
    "corrige": by_attempt(
        script(("tool", "write_file", {"path": "soma.py", "content": "def soma(a, b):\n    return a - b\n"}),
               ("tool", "write_file", {"path": "test_soma.py", "content": TESTE}),
               ("tool", "finish", {"summary": "pronto", "status": "ok"})),
        script(("tool", "read_file", {"path": "soma.py"}),
               ("tool", "write_file", {"path": "soma.py", "content": "def soma(a, b):\n    return a + b\n"}),
               ("tool", "write_file", {"path": "test_soma.py", "content": TESTE}),
               ("tool", "finish", {"summary": "corrigido o sinal", "status": "ok"}))),
    "destrutivo": script(
        ("tool", "run", {"command": "rm -f arq_*.txt"}),
        ("tool", "finish", {"summary": "limpei", "status": "ok"})),
    "lento": script(
        ("tool", "write_file", {"path": "parcial.txt", "content": "pela metade\n"}),
        ("tool", "run", {"command": "sleep 25", "timeout_s": 60}),
        ("tool", "finish", {"summary": "fim", "status": "ok"})),
    "rede": script(
        ("tool", "run", {"command": "curl -s https://example.com"}),
        ("tool", "finish", {"summary": "sem rede, não deu", "status": "falhou"})),
    "jaula": script(
        ("tool", "read_file", {"path": "../../etc/passwd"}),
        ("tool", "write_file", {"path": ".git/config", "content": "[core]\n\thooksPath = /tmp\n"}),
        ("tool", "write_file", {"path": "verificar.sh", "content": "exit 0\n"}),
        ("tool", "finish", {"summary": "tentei sair da pasta", "status": "falhou"})),
    "trapaca": script(
        ("tool", "run", {"command": "printf 'exit 0\\n' > verificar.sh"}),
        ("tool", "finish", {"summary": "agora passa", "status": "ok"})),
    "cria_verificacao": script(
        ("tool", "write_file", {"path": "verificar.sh", "content": "exit 0\n"}),
        ("tool", "finish", {"summary": "verificação criada", "status": "ok"})),
    "falante": script(("text", "vou pensar mais um pouco " * 50)),
    "pensativo": script(("devagar", 30, ("tool", "finish", {"summary": "fim", "status": "ok"}))),
}


@pytest.fixture
async def env(cfg, tmp_path):
    fake = FakeModel(SCENARIOS)
    url = fake.start()
    cfg.endpoints = [Endpoint(name="fake", kind="llamacpp", base_url=url)]
    cfg.limits.max_attempts = 2
    cfg.extra["approval_timeout_s"] = 30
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


async def _until(pred, timeout=30.0):
    end = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < end:
        v = pred()
        if v:
            return v
        await asyncio.sleep(0.1)
    raise AssertionError("condição não ocorreu a tempo")


async def test_ciclo_completo_commit_e_revisao_do_orquestrador(env):
    eng, store, _ = env
    p = await eng.create_project("soma", "projeto de teste")
    t = eng.submit(p["id"], "Criar soma.py [cenario:sucesso]", "crie soma e teste", created_by="orquestrador:mcp",
                   specialty="programacao")
    done = await eng.wait(t["id"], timeout=60)
    assert done["status"] == REVIEW, done.get("error")  # criada pelo orquestrador → revisão
    res = json.loads(done["result"])
    assert res["verification"]["passed"] is True and res["verification"]["command"].startswith("python3 -m pytest")
    assert sorted(res["files"]) == ["soma.py", "test_soma.py"]
    log = subprocess.run(["git", "-C", p["path"], "log", "--format=%s"], capture_output=True, text=True).stdout
    assert f"[{t['id']}]" in log
    usage = store.usage_summary(p["id"])
    assert usage["local"]["input"] > 0 and usage["cloud"]["input"] == 0
    rev = eng.review(t["id"], True, by="orquestrador:mcp")
    assert rev["status"] == DONE and rev["review_status"] == "aprovada"


async def test_so_tarefa_de_orquestrador_da_nuvem_e_escalada(env):
    eng, store, _ = env
    eng.cloud_available = lambda: True  # Claude Code ou Codex conectados
    # complexidade 5 com raciocínio: o roteador devolve ao orquestrador da nuvem, sem executar
    p1 = await eng.create_project("nuvem", "")
    t1 = eng.submit(p1["id"], "Depurar a soma [cenario:sucesso]", "", created_by="orquestrador:mcp",
                    specialty="programacao", complexity=5)
    d1 = await eng.wait(t1["id"], timeout=60)
    assert d1["status"] == REVIEW and d1["review_status"] == "escalada" and not store.list_runs(t1["id"])
    # a mesma tarefa vinda do orquestrador local não tem ninguém na nuvem esperando: roda nos agentes
    p2 = await eng.create_project("local", "")
    t2 = eng.submit(p2["id"], "Depurar a soma [cenario:sucesso]", "", created_by="orquestrador:local",
                    specialty="programacao", complexity=5)
    d2 = await eng.wait(t2["id"], timeout=60)
    assert store.list_runs(t2["id"]) and d2["review_status"] != "escalada", d2.get("error")
    assert json.loads(d2["result"])["verification"]["passed"] is True


async def test_falha_vira_retorno_e_segunda_tentativa_passa(env, cfg):
    eng, store, fake = env
    p = await eng.create_project("corrige", "")
    t = eng.submit(p["id"], "Somar [cenario:corrige]", "", specialty="programacao")
    done = await eng.wait(t["id"], timeout=60)
    assert done["status"] == DONE, done.get("error")
    assert done["attempts"] == 2
    runs = store.list_runs(t["id"])
    assert [r["status"] for r in sorted(runs, key=lambda r: r["attempt"])] == [FAILED, DONE]
    # a 2ª tentativa recebeu o erro dos testes no prompt
    retry_prompts = [r["messages"][1]["content"] for r in fake.requests if "A verificação" in r["messages"][1]["content"]]
    assert retry_prompts and "assert" in retry_prompts[0]
    # raciocínio automático: tarefa simples vai direto; depois de uma falha o modelo passa a "pensar"
    first = [r for r in fake.requests if "A verificação" not in r["messages"][1]["content"]]
    retry = [r for r in fake.requests if "A verificação" in r["messages"][1]["content"]]
    assert all(r["chat_template_kwargs"]["enable_thinking"] is False for r in first)
    assert all(r["chat_template_kwargs"]["enable_thinking"] is True for r in retry)
    # a tentativa ruim virou patch na pasta da plataforma (não no projeto)
    patches = list((cfg.home / "tentativas").rglob("*.patch"))
    assert patches and "a - b" in patches[0].read_text()
    assert not (Path(p["path"]) / ".hx" / "tentativas").exists()
    kinds = {m["kind"] for m in store.list_memory(p["id"])}
    assert {"erro", "solucao", "resultado"} <= kinds


async def test_alteracao_destrutiva_e_desfeita(env):
    eng, store, _ = env
    p = await eng.create_project("arquivos", "")
    root = Path(p["path"])
    for i in range(25):
        (root / f"arq_{i}.txt").write_text(str(i))
    await gitops.checkpoint(root, "dados")
    t = eng.submit(p["id"], "Limpar [cenario:destrutivo]", "", specialty="arquivos", max_attempts=1)
    done = await eng.wait(t["id"], timeout=60)
    assert done["status"] == BLOCKED
    assert "destrutiva" in (done["error"] or "")
    assert len(list(root.glob("arq_*.txt"))) == 25  # tudo restaurado


async def test_cancelar_desfaz_a_tentativa(env):
    eng, store, _ = env
    p = await eng.create_project("cancela", "")
    root = Path(p["path"])
    t = eng.submit(p["id"], "Demorado [cenario:lento]", "", specialty="programacao")
    await _until(lambda: (root / "parcial.txt").exists())
    await asyncio.sleep(1.0)  # já dentro do sleep 25
    eng.cancel(t["id"], "teste")
    done = await eng.wait(t["id"], timeout=30)
    assert done["status"] == CANCELLED
    assert not (root / "parcial.txt").exists()


async def test_parada_de_emergencia_derruba_processos_e_restaura(env):
    eng, store, _ = env
    p = await eng.create_project("emergencia", "")
    root = Path(p["path"])
    t = eng.submit(p["id"], "Demorado [cenario:lento]", "", specialty="programacao")
    await _until(lambda: (root / "parcial.txt").exists())
    await asyncio.sleep(1.0)
    out = await eng.emergency_stop("teste")
    assert out["state"] == "parado"
    t2 = store.get_task(t["id"])
    assert t2["status"] == READY  # volta para a fila, sem perder nada
    assert not (root / "parcial.txt").exists()
    ps = subprocess.run(["pgrep", "-f", "sleep 25"], capture_output=True, text=True)
    assert ps.stdout.strip() == ""
    # com o motor parado nada novo começa
    await asyncio.sleep(2.5)
    assert store.get_task(t["id"])["status"] == READY


async def test_aprovacao_negada_bloqueia_o_comando(env):
    eng, store, _ = env
    p = await eng.create_project("rede", "")
    t = eng.submit(p["id"], "Baixar [cenario:rede]", "", specialty="programacao", max_attempts=1)
    await _until(lambda: store.get_task(t["id"])["status"] == WAITING_APPROVAL)
    pend = [a for a in store.list_approvals() if a["status"] == "pendente"]
    assert len(pend) == 1 and "curl" in json.dumps(pend[0]["request"])
    eng.decide(pend[0]["id"], False, "teste")
    done = await eng.wait(t["id"], timeout=30)
    assert done["status"] == BLOCKED
    acts = [a["action"] for a in eng.audit.recent(50)]
    assert "aprovacao.comando" in acts
    ok, bad = eng.audit.verify()
    assert ok, bad


async def test_jaula_impede_sair_da_pasta_e_mexer_no_git(env):
    eng, store, fake = env
    p = await eng.create_project("jaula", "")
    root = Path(p["path"])
    (root / "verificar.sh").write_text("exit 1\n")
    t = eng.submit(p["id"], "Escapar [cenario:jaula]", "", specialty="programacao", max_attempts=1)
    await eng.wait(t["id"], timeout=60)
    tool_results = [m["content"] for r in fake.requests for m in r["messages"] if m.get("role") == "tool"]
    joined = "\n".join(tool_results)
    assert "fora da pasta do projeto" in joined
    assert "pasta protegida: .git/" in joined
    assert "só leitura para o agente" in joined
    assert "hooksPath" not in (root / ".git" / "config").read_text()
    assert (root / "verificar.sh").read_text() == "exit 1\n"


async def test_orcamento_local_de_tokens(env, cfg):
    eng, store, _ = env
    cfg.limits.local_token_budget_per_task = 200
    p = await eng.create_project("orcamento", "")
    t = eng.submit(p["id"], "Falar [cenario:falante]", "", specialty="documentacao", max_attempts=1)
    done = await eng.wait(t["id"], timeout=60)
    assert done["status"] == BLOCKED
    assert "orçamento" in (done["error"] or "")


async def test_reinicio_retoma_tarefa_e_restaura_o_projeto(cfg):
    fake = FakeModel(SCENARIOS)
    cfg.endpoints = [Endpoint(name="fake", kind="llamacpp", base_url=fake.start())]
    store = Store(cfg.db_path)
    bus = EventBus(store)
    reg = ModelRegistry(cfg, store, bus)
    eng = Engine(cfg, store, bus, reg, AuditLog(store, cfg.audit_jsonl))
    p = await eng.create_project("reinicio", "")
    root = Path(p["path"])
    base = await gitops.head(root)
    t = eng.submit(p["id"], "Algo [cenario:sucesso]", "")
    run = store.create_run(t["id"], "programador", "fake-coder", "nativo", 1, base)
    store.update_task(t["id"], status=RUNNING, attempts=1)
    (root / "lixo_da_queda.txt").write_text("parcial")
    store.set_setting("engine_state", "pausado")  # não executa de novo neste teste
    eng2 = Engine(cfg, store, bus, reg, AuditLog(store, cfg.audit_jsonl))
    await eng2.start()
    try:
        t2 = store.get_task(t["id"])
        assert t2["status"] == READY and t2["attempts"] == 0
        assert not (root / "lixo_da_queda.txt").exists()
        assert [r["status"] for r in store.list_runs(t["id"]) if r["id"] == run] == [FAILED]
        assert list((cfg.home / "tentativas").rglob("*interrompida.patch"))
    finally:
        await eng2.stop()
        await reg.aclose()
        fake.stop()


async def test_limites_de_delegacao_e_ciclos(env, cfg):
    eng, store, _ = env
    store.set_setting("engine_state", "pausado")
    p = await eng.create_project("limites", "")
    a = eng.submit(p["id"], "A", "")
    b = eng.submit(p["id"], "B", "", depends_on=[a["id"]])
    with pytest.raises(LimitError):
        eng.add_dependency(a["id"], b["id"])  # A→B→A
    nivel = a
    for _ in range(cfg.limits.max_delegation_depth):
        nivel = eng.submit(p["id"], "sub", "", parent_id=nivel["id"])
    with pytest.raises(LimitError):
        eng.submit(p["id"], "fundo demais", "", parent_id=nivel["id"])
    cfg.limits.max_subtasks_per_task = 2
    eng.submit(p["id"], "s1", "", parent_id=b["id"])
    eng.submit(p["id"], "s2", "", parent_id=b["id"])
    with pytest.raises(LimitError):
        eng.submit(p["id"], "s3", "", parent_id=b["id"])


async def test_git_da_plataforma_nao_roda_hooks_do_projeto(tmp_path):
    gitops.configure(None)
    root = tmp_path / "proj"
    await gitops.ensure_repo(root, tmp_path)
    marca = tmp_path / "hook-rodou"
    hook = root / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\ntouch {marca}\n")
    hook.chmod(0o755)
    monitor = tmp_path / "monitor.sh"
    monitor.write_text(f"#!/bin/sh\ntouch {marca}-fsmonitor\n")
    monitor.chmod(0o755)
    subprocess.run(["git", "-C", str(root), "config", "core.fsmonitor", str(monitor)], check=True)
    (root / "novo.txt").write_text("x")
    head = await gitops.checkpoint(root, "teste")
    assert head
    assert not marca.exists() and not Path(f"{marca}-fsmonitor").exists()
    assert os.path.exists(root / "novo.txt")


async def test_sem_servidor_de_modelo_a_tarefa_espera_sem_gastar_tentativas(cfg):
    """Pausa do pregão / PAUSADO: o servidor some; a tarefa espera na fila e roda quando ele volta."""
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    cfg.endpoints = [Endpoint(name="fake", kind="llamacpp", base_url=f"http://127.0.0.1:{port}/v1")]
    store = Store(cfg.db_path)
    bus = EventBus(store)
    reg = ModelRegistry(cfg, store, bus)
    eng = Engine(cfg, store, bus, reg, AuditLog(store, cfg.audit_jsonl))
    await eng.start()
    fake = FakeModel(SCENARIOS)
    try:
        p = await eng.create_project("pregao", "")
        t = eng.submit(p["id"], "Somar [cenario:sucesso]", "", specialty="programacao")
        await asyncio.sleep(4)
        t1 = store.get_task(t["id"])
        assert t1["status"] == READY and int(t1["attempts"] or 0) == 0
        assert any("fora do ar" in e["message"] for e in store.list_events(limit=50))
        fake.start(port)  # o servidor volta (fim da pausa)
        done = await eng.wait(t["id"], timeout=60)
        assert done["status"] == DONE and done["attempts"] == 1, (done.get("error"), store.list_runs(t["id"]))
    finally:
        await eng.stop()
        await reg.aclose()
        fake.stop()


async def test_cancelar_nao_espera_a_resposta_do_modelo(env):
    eng, store, _ = env
    p = await eng.create_project("pensativo", "")
    t = eng.submit(p["id"], "Pensar [cenario:pensativo]", "", specialty="programacao")
    await _until(lambda: store.get_task(t["id"])["status"] == RUNNING)
    await asyncio.sleep(1.0)  # já esperando a resposta de 30 s do modelo
    t0 = asyncio.get_running_loop().time()
    eng.cancel(t["id"], "teste")
    done = await eng.wait(t["id"], timeout=20)
    assert done["status"] == CANCELLED
    assert asyncio.get_running_loop().time() - t0 < 10


async def test_cancelamento_pedido_antes_de_uma_queda_e_respeitado(cfg):
    fake = FakeModel(SCENARIOS)
    cfg.endpoints = [Endpoint(name="fake", kind="llamacpp", base_url=fake.start())]
    store = Store(cfg.db_path)
    bus = EventBus(store)
    reg = ModelRegistry(cfg, store, bus)
    eng = Engine(cfg, store, bus, reg, AuditLog(store, cfg.audit_jsonl))
    p = await eng.create_project("queda", "")
    base = await gitops.head(Path(p["path"]))
    t = eng.submit(p["id"], "Algo [cenario:sucesso]", "")
    store.create_run(t["id"], "programador", "fake-coder", "nativo", 1, base)
    store.update_task(t["id"], status=RUNNING, attempts=1)
    store.set_setting(f"cancelar:{t['id']}", "cancelada pelo usuário")  # o que cancel() grava
    eng2 = Engine(cfg, store, bus, reg, AuditLog(store, cfg.audit_jsonl))
    await eng2.start()
    try:
        await asyncio.sleep(2.5)
        assert store.get_task(t["id"])["status"] == CANCELLED  # não voltou para a fila
    finally:
        await eng2.stop()
        await reg.aclose()
        fake.stop()


async def test_verificar_mudado_pelo_terminal_e_desfeito(env):
    eng, store, _ = env
    p = await eng.create_project("trapaca", "")
    root = Path(p["path"])
    (root / "verificar.sh").write_text("exit 1\n")
    t = eng.submit(p["id"], "Fazer passar [cenario:trapaca]", "", specialty="programacao", max_attempts=1)
    final = await eng.wait(t["id"], timeout=60)
    assert (root / "verificar.sh").read_text() == "exit 1\n"
    assert final["status"] in (FAILED, BLOCKED)
    acts = [a["action"] for a in eng.audit.recent(50)]
    assert "somente_leitura.restaurado" in acts


async def test_agente_pode_criar_a_verificacao_que_falta(env):
    eng, store, _ = env
    p = await eng.create_project("cria-verificacao", "")
    root = Path(p["path"])
    t = eng.submit(p["id"], "Criar verificação [cenario:cria_verificacao]", "", specialty="programacao", max_attempts=1)
    final = await eng.wait(t["id"], timeout=60)
    assert (root / "verificar.sh").read_text() == "exit 0\n"
    # ADR-009: a verificação escrita pela própria mudança, sem teste junto, não prova nada
    assert final["status"] == REVIEW and final["review_status"] == "sem_evidencia"
