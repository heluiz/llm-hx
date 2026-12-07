"""Roteador: especialidade pelo pedido (pedido de código que cita testes ou README continua sendo código)."""

import pytest

from hx.bench import suite
from hx.engine.router import guess_specialty


@pytest.mark.parametrize("texto,esperado", [
    ("Escreva testes para o módulo carrinho.py", "testes"),
    ("Aumente a cobertura de testes do projeto", "testes"),
    ("Atualize o README com a instalação", "documentacao"),
    ("Crie uma API REST com FastAPI", "backend"),
    ("Configure o pipeline de CI/CD com GitHub Actions e Docker", "devops"),
    ("Corrija o bug em soma.py e rode os testes", "programacao"),
    ("Crie soma.py e test_soma.py com pytest", "programacao"),
    ("Os testes estão falhando: encontre e corrija os erros no pacote loja/ e rode os testes", "programacao"),
    ("Acrescente o método renovar e crie testes para ele", "programacao"),
])
def test_especialidade(texto, esperado):
    assert guess_specialty(texto, texto) == esperado


def test_tarefas_do_benchmark_vao_para_programacao():
    for t in suite.TASKS:
        assert guess_specialty(t["pedido"], t["pedido"][:120]) == "programacao", t["id"]


def test_plano_sem_tarefas_que_so_rodam_testes():
    from hx.orchestrators.local import prune_plan
    plano = [{"key": "t1", "title": "Criar módulo texto.py com slugify"},
             {"key": "t2", "title": "Executar testes para slugify", "depends_on": ["t1"]},
             {"key": "t3", "title": "Criar test_texto.py para contar_palavras", "depends_on": ["t2"]},
             {"key": "t4", "title": "Verificar se o projeto está pronto"},
             {"key": "t5", "title": "Executar pytest total no projeto"}]
    out = prune_plan(plano)
    assert [t["key"] for t in out] == ["t1", "t3"]
    assert out[1]["depends_on"] == []
    so_teste = [{"key": "t1", "title": "Rodar os testes"}]
    assert prune_plan(so_teste) == so_teste  # nunca deixa o plano vazio
