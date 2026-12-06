"""Teste de ponta a ponta com um modelo local DE VERDADE (llama-server).

Pulado automaticamente se não houver servidor em HX_TEST_MODEL_URL.
Na nuvem de desenvolvimento usamos o Qwen3.5-2B (CPU, 2 núcleos) — prova a mecânica
de delegação, não a qualidade; no Predator rode com o modelo de produção.
"""

import json
import os

import pytest

from conftest import live_server_ok
from hx.engine.engine import Engine
from hx.events import EventBus
from hx.llm.registry import ModelRegistry
from hx.security.audit import AuditLog
from hx.store import DONE, REVIEW, Store

pytestmark = [pytest.mark.live, pytest.mark.skipif(not live_server_ok(), reason="sem llama-server para teste ao vivo")]


async def test_delegacao_real_cria_codigo_e_passa_nos_testes(cfg):
    store = Store(cfg.db_path)
    bus = EventBus(store)
    reg = ModelRegistry(cfg, store, bus)
    await reg.refresh()
    assert reg.list(), "o servidor não listou modelos"
    eng = Engine(cfg, store, bus, reg, AuditLog(store, cfg.audit_jsonl))
    await eng.start()
    try:
        p = await eng.create_project("calc-teste", "Biblioteca de matemática simples")
        root = p["path"]
        # verificação do projeto (o agente não pode editar verificar.sh)
        with open(os.path.join(root, "verificar.sh"), "w") as fh:
            fh.write("set -e\npython3 -c 'from soma import soma; assert soma(2,3)==5; assert soma(-1,1)==0; print(\"ok\")'\n")
        t = eng.submit(p["id"], "Criar soma.py",
                       "Crie o arquivo soma.py na raiz com a função soma(a, b) que devolve a + b. "
                       "Depois rode `bash verificar.sh` para conferir e chame finish.",
                       specialty="programacao", complexity=1)
        done = await eng.wait(t["id"], timeout=600)
        runs = store.list_runs(t["id"])
        print("status:", done["status"], "| tentativas:", done["attempts"], "| runs:",
              [(r["status"], r["prompt_tokens"], r["completion_tokens"], r["tool_calls"]) for r in runs])
        assert done["status"] in (DONE, REVIEW), done.get("error")
        res = json.loads(done["result"])
        assert res["verification"]["passed"] is True
        assert os.path.exists(os.path.join(root, "soma.py"))
        usage = store.usage_summary(p["id"])
        assert usage["local"]["input"] > 0 and usage["cloud"]["input"] == 0
    finally:
        await eng.stop()
        await reg.aclose()
