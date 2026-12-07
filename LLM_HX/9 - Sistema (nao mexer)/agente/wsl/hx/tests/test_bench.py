"""Benchmark: cenário C de ponta a ponta (orquestrador local + agente local, com modelo
roteirizado), ingestão de um resultado A/B vindo do Windows e o relatório."""

from __future__ import annotations

import asyncio
import contextlib
import json

import pytest

from fakemodel import FakeModel, script
from hx.bench import suite
from hx.config import Endpoint
from hx.server.app import Platform

TEXTO = ("import re, unicodedata\n\n\ndef slugify(s):\n"
         "    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode('ascii').lower()\n"
         "    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')\n\n\n"
         "def contar_palavras(s):\n    out = {}\n    for w in re.findall(r'\\w+', s.lower()):\n"
         "        out[w] = out.get(w, 0) + 1\n    return out\n")


def planner(prompt: str, step: int, msgs: list):
    if prompt.startswith("Você planeja trabalho"):
        plano = {"tarefas": [{"key": "t1", "title": "Criar texto.py [cenario:bench-t1]",
                              "spec": "criar texto.py e test_texto.py", "acceptance": "pytest passa",
                              "specialty": "programacao"}]}
        return ("text", json.dumps(plano, ensure_ascii=False))
    return ("text", "ok")


def planner_lento(prompt: str, step: int, msgs: list):
    if prompt.startswith("Você planeja trabalho"):
        return ("text", json.dumps({"tarefas": [{"key": "t1", "title": "Demorar [cenario:bench-lento]",
                                                  "spec": "x", "specialty": "programacao"}]}))
    return ("text", "ok")


def planner_que_escalaria(prompt: str, step: int, msgs: list):
    # complexidade 5 e "depurar" no título: o roteador mandaria a tarefa para o orquestrador da nuvem
    if prompt.startswith("Você planeja trabalho"):
        return ("text", json.dumps({"tarefas": [{"key": "t1", "title": "Depurar e criar texto.py [cenario:bench-t1]",
                                                  "spec": "criar texto.py e test_texto.py", "specialty": "programacao",
                                                  "complexity": 5}]}))
    return ("text", "ok")


SCENARIOS = {
    "padrao": planner,
    "bench-lento": script(("tool", "run", {"command": "sleep 40", "timeout_s": 60}),
                          ("tool", "finish", {"summary": "fim", "status": "ok"})),
    "bench-t1": script(
        ("tool", "write_file", {"path": "texto.py", "content": TEXTO}),
        ("tool", "write_file", {"path": "test_texto.py",
                                "content": "from texto import slugify\n\n\ndef test_a():\n    assert slugify('A b') == 'a-b'\n"}),
        ("tool", "finish", {"summary": "texto.py criado e testado", "status": "ok"})),
}


@pytest.fixture
async def plat(cfg):
    fake = FakeModel(SCENARIOS)
    cfg.endpoints = [Endpoint(name="fake", kind="llamacpp", base_url=fake.start())]
    p = Platform(cfg)
    await p.registry.refresh()
    await p.engine.start()
    p.orch.recover()
    from hx.bench.runner import BenchRunner
    p.bench = BenchRunner(p)
    p.bench_fake = fake
    try:
        yield p
    finally:
        await p.engine.stop()
        await p.registry.aclose()
        fake.stop()


async def test_cenario_c_local_de_ponta_a_ponta(plat):
    row = await plat.bench.run_orchestrated("C", suite.get("t1-texto"), "local", timeout_s=120)
    assert row["status"] == "concluida", row
    assert row["passed"] is True and row["visible_passed"] is True
    assert row["cloud_input"] == 0 and row["local_input"] > 0
    assert row["cost_kind"] == "sem uso da nuvem"
    assert row["tasks"] == 1
    plano = [r for r in plat.bench_fake.requests if r["messages"][0]["content"].startswith("Você planeja trabalho")]
    assert plano and plano[0]["response_format"]["type"] == "json_schema"  # saída presa ao esquema
    assert plano[0]["chat_template_kwargs"] == {"enable_thinking": False}


async def test_resultado_vindo_do_windows_e_relatorio(plat):
    t2 = suite.get("t2-carrinho")
    corrigido = t2["arquivos"]["carrinho.py"].replace(
        "sum(preco for _, preco, _ in self.itens)", "sum(preco * qtd for _, preco, qtd in self.itens)").replace(
        "sub = sub - 10", "sub = sub * 0.9")
    a = await plat.bench.ingest_solo({"scenario": "A", "task": "t2-carrinho", "seconds": 42.5, "exit_code": 0,
                                      "files": {"carrinho.py": corrigido, "test_carrinho.py": t2["arquivos"]["test_carrinho.py"],
                                                "../fora.txt": "x", ".git/config": "x"},
                                      "usage": {"input_tokens": 12000, "output_tokens": 800, "cached_tokens": 9000}})
    assert a["passed"] is True and a["cost_kind"] == "estimado pela tabela de preços"
    assert set(a["notes"]["ignorados"]) == {".git/config", "../fora.txt"}
    b = await plat.bench.ingest_solo({"scenario": "B", "task": "t2-carrinho", "seconds": 30, "exit_code": 0,
                                      "files": {"carrinho.py": t2["arquivos"]["carrinho.py"]},
                                      "usage": {"input_tokens": 5000, "output_tokens": 300, "cost_usd": 0.12}})
    assert b["passed"] is False and b["cost_kind"] == "informado pelo CLI" and b["cost_usd"] == 0.12
    with pytest.raises(ValueError):
        await plat.bench.ingest_solo({"scenario": "C", "task": "t2-carrinho"})
    rep = plat.bench.report()
    linhas = {s["cenario"]: s for s in rep["resumo"]}
    assert linhas["A"]["aprovadas_nos_testes_ocultos"] == 1 and linhas["B"]["aprovadas_nos_testes_ocultos"] == 0
    assert linhas["D"]["execucoes"] == 0
    assert "| D — Nuvem orquestra, local executa | 0 | não executado" in rep["markdown"]
    assert "12.000 / 800" in rep["markdown"]


async def test_planejador_local_sem_saida_estruturada_ainda_planeja(plat):
    plat.bench_fake.reject_response_format = True
    row = await plat.bench.run_orchestrated("C", suite.get("t1-texto"), "local", timeout_s=120)
    assert row["passed"] is True, row
    pedidos = [r for r in plat.bench_fake.requests if r["messages"][0]["content"].startswith("Você planeja trabalho")]
    assert "response_format" in pedidos[0] and "response_format" not in pedidos[-1]


async def test_tempo_esgotado_cancela_o_que_sobrou(plat):
    plat.bench_fake.scenarios["padrao"] = planner_lento
    row = await plat.bench.run_orchestrated("C", suite.get("t1-texto"), "local", timeout_s=4)
    assert row["status"] == "tempo" and row["passed"] is False
    abertas = [t for t in plat.store.list_tasks(row["project_id"])
               if t["status"] not in ("concluida", "falhou", "bloqueada", "cancelada")]
    assert abertas == []  # a fila fica livre para a próxima tarefa do benchmark


async def test_cenario_c_nao_manda_tarefa_para_a_nuvem(plat):
    # com o Claude Code conectado a nuvem aparece disponível, mas no C ninguém na nuvem orquestra: antes a tarefa
    # era escalada, o orquestrador local aprovava sem nenhum agente ter trabalhado e os ocultos falhavam
    plat.engine.cloud_available = lambda: True
    plat.bench_fake.scenarios["padrao"] = planner_que_escalaria
    row = await plat.bench.run_orchestrated("C", suite.get("t1-texto"), "local", timeout_s=120)
    assert row["status"] == "concluida" and row["passed"] is True, row
    assert row["notes"]["agentes_executaram"] is True
    assert [t["status"] for t in row["notes"]["tarefas"]] == ["concluida"]


async def test_orquestrador_local_nao_aprova_o_que_ninguem_executou(plat, monkeypatch):
    # mesmo que algo escale a tarefa, o orquestrador local devolve aos agentes em vez de aprovar; se insistir,
    # a revisão bloqueia e o benchmark marca a rodada como "sem execução"
    monkeypatch.setattr(plat.engine, "_escalation_allowed", lambda task: True)
    plat.bench_fake.scenarios["padrao"] = planner_que_escalaria
    row = await plat.bench.run_orchestrated("C", suite.get("t1-texto"), "local", timeout_s=120)
    assert row["status"] == "sem execução" and row["passed"] is False, row
    assert row["notes"]["agentes_executaram"] is False
    (tarefa,) = row["notes"]["tarefas"]
    assert tarefa["status"] == "bloqueada" and "reprovada" in tarefa["erro"]


async def test_rodada_sem_agente_fica_marcada_com_o_motivo(plat, monkeypatch):
    def quebra(*args, **kwargs):
        raise RuntimeError("roteador quebrou")
    monkeypatch.setattr(plat.engine.router, "decide", quebra)
    row = await plat.bench.run_orchestrated("C", suite.get("t1-texto"), "local", timeout_s=60)
    assert row["status"] == "sem execução" and row["passed"] is False, row
    assert "roteador quebrou" in row["notes"]["tarefas"][0]["erro"]


def _linha(scenario, task, orchestrator, ts, passed, cloud_in=1000, cached=600, seconds=10.0):
    return {"id": f"b{ts}", "ts": ts, "job": "j", "scenario": scenario, "task": task, "orchestrator": orchestrator,
            "status": "ok", "seconds": seconds, "cloud_input": cloud_in, "cloud_output": 100, "cloud_cached": cached,
            "cost_usd": 0.01, "cost_kind": "informado pelo CLI", "local_input": 0, "local_output": 0,
            "passed": passed, "interventions": 0}


async def test_relatorio_usa_a_rodada_mais_recente_e_separa_o_d(plat):
    st = plat.store
    st.add_bench_result(_linha("A", "t1-texto", "codex", 100, False, cloud_in=900000))  # rodada antiga (sem aprovação)
    st.add_bench_result(_linha("A", "t1-texto", "codex", 200, True, cloud_in=5000, cached=4000))  # refeita
    st.add_bench_result(_linha("D", "t1-texto", "claude", 150, True))
    st.add_bench_result(_linha("D", "t1-texto", "codex", 250, True))
    rep = plat.bench.report()
    linhas = {(s["cenario"], s["nome"]): s for s in rep["resumo"]}
    a = linhas[("A", "Codex sozinho")]
    assert a["execucoes"] == 1 and a["aprovadas_nos_testes_ocultos"] == 1
    assert a["tokens_nuvem_entrada"] == 5000 and a["tokens_nuvem_cache"] == 4000
    assert linhas[("D", "Claude Code orquestra, local executa")]["execucoes"] == 1
    assert linhas[("D", "Codex orquestra, local executa")]["execucoes"] == 1
    assert "| D — Codex orquestra, local executa | 1 | 1/1 |" in rep["markdown"]
    assert "| 5.000 / 100 | 4.000 |" in rep["markdown"]


PEQUENAS = ["t1-texto", "t2-carrinho", "t3-tarefas"]
GRANDES = ["g1-estoque", "g2-calculadora", "g3-biblioteca"]


def test_selecao_de_tarefas_por_grupo():
    def ids(spec):
        return [t["id"] for t in suite.select(spec)]
    assert ids(None) == ids([]) == ids("") == PEQUENAS  # o padrão continua o mesmo de antes
    assert ids("grandes") == ids(["Grande"]) == GRANDES
    assert ids("todas") == PEQUENAS + GRANDES
    assert ids("g2-calculadora,pequenas,t1-texto") == ["g2-calculadora", *PEQUENAS]  # na ordem, sem repetir
    with pytest.raises(KeyError):
        suite.select(["nao-existe"])


async def test_start_aceita_grupo_e_recusa_tarefa_desconhecida(plat):
    with pytest.raises(KeyError):
        plat.bench.start(["C"], ["nao-existe"], "local", 5)
    job = plat.bench.start(["C"], ["grandes"], "local", 5)
    assert job["tarefas"] == GRANDES
    plat.bench.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await plat.bench._task


async def test_relatorio_separa_tarefas_pequenas_e_grandes(plat):
    st = plat.store
    st.add_bench_result(_linha("B", "t1-texto", "claude", 100, True, cloud_in=1000))
    st.add_bench_result(_linha("B", "g1-estoque", "claude", 110, True, cloud_in=50000))
    st.add_bench_result(_linha("D", "g1-estoque", "claude", 120, False, cloud_in=20000))
    rep = plat.bench.report()
    linhas = {(s["grupo"], s["cenario"], s["nome"]): s for s in rep["resumo"]}
    assert linhas[("pequena", "B", "Claude Code sozinho")]["tokens_nuvem_entrada"] == 1000
    assert linhas[("grande", "B", "Claude Code sozinho")]["tokens_nuvem_entrada"] == 50000  # não soma com a pequena
    assert linhas[("grande", "D", "Claude Code orquestra, local executa")]["aprovadas_nos_testes_ocultos"] == 0
    assert linhas[("pequena", "D", "Nuvem orquestra, local executa")]["execucoes"] == 0
    assert {s["grupo_nome"] for s in rep["resumo"]} == {"Tarefas pequenas", "Tarefas grandes"}
    md = rep["markdown"]
    assert md.index("### Tarefas pequenas (t1-texto") < md.index("### Tarefas grandes (g1-estoque, g2-calculadora, g3-biblioteca)")


async def test_relatorio_vazio_mostra_so_as_pequenas(plat):
    rep = plat.bench.report()
    assert {s["grupo"] for s in rep["resumo"]} == {"pequena"} and all(s["execucoes"] == 0 for s in rep["resumo"])
    assert "### Tarefas grandes" not in rep["markdown"]
