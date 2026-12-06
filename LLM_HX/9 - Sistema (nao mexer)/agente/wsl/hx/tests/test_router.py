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
])
def test_especialidade(texto, esperado):
    assert guess_specialty(texto, texto) == esperado


def test_tarefas_do_benchmark_vao_para_programacao():
    for t in suite.TASKS:
        assert guess_specialty(t["pedido"], t["pedido"][:120]) == "programacao", t["id"]
