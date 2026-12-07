"""As tarefas do benchmark são justas: os testes ocultos FALHAM nos arquivos iniciais e PASSAM com
uma solução de referência que segue o pedido (e os testes visíveis continuam passando)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from gabaritos_bench import GABARITOS
from hx.bench import suite


def _escreve(raiz: Path, arquivos: dict[str, str]) -> None:
    for rel, conteudo in arquivos.items():
        p = raiz / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(conteudo, encoding="utf-8")


def _pytest(raiz: Path, alvo: list[str]) -> subprocess.CompletedProcess:
    # como o benchmark roda: "python3 -m pytest" a partir da raiz do projeto (a raiz entra no sys.path)
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *alvo],
                          cwd=raiz, capture_output=True, text=True, timeout=180)


def _projeto(tmp_path: Path, tarefa: dict, solucao: dict[str, str] | None) -> Path:
    raiz = tmp_path / tarefa["id"]
    _escreve(raiz, tarefa["arquivos"])
    if solucao:
        _escreve(raiz, solucao)
    _escreve(raiz, {f"{suite.CHECK_DIR}/{rel}": txt for rel, txt in tarefa["ocultos"].items()})
    return raiz


def test_toda_tarefa_tem_gabarito_e_grupo():
    assert set(GABARITOS) == {t["id"] for t in suite.TASKS}
    assert {t["grupo"] for t in suite.TASKS} == {"pequena", "grande"}
    assert all(set(suite.public(t)) >= {"id", "grupo", "pedido", "arquivos"} and "ocultos" not in suite.public(t)
               for t in suite.TASKS)


@pytest.mark.parametrize("task_id", [t["id"] for t in suite.TASKS])
def test_ocultos_falham_no_inicio_e_passam_com_o_gabarito(tmp_path, task_id):
    tarefa = suite.get(task_id)
    inicio = _pytest(_projeto(tmp_path / "inicio", tarefa, None), [suite.CHECK_DIR])
    assert inicio.returncode != 0, inicio.stdout[-800:]
    raiz = _projeto(tmp_path / "gabarito", tarefa, GABARITOS[task_id])
    ocultos = _pytest(raiz, [suite.CHECK_DIR])
    assert ocultos.returncode == 0, ocultos.stdout[-2000:]
    visiveis = _pytest(raiz, [f"--ignore={suite.CHECK_DIR}"])
    assert visiveis.returncode in (0, 5), visiveis.stdout[-2000:]  # 5 = o projeto não tem testes próprios


def test_g3_comeca_com_os_testes_visiveis_falhando(tmp_path):
    tarefa = suite.get("g3-biblioteca")
    raiz = _projeto(tmp_path, tarefa, None)
    r = _pytest(raiz, [f"--ignore={suite.CHECK_DIR}"])
    assert r.returncode == 1 and "5 failed" in r.stdout  # os 4 erros derrubam os 5 testes


def test_sem_eval_nao_se_engana_com_comentario_nem_com_re_compile(tmp_path):
    tarefa = suite.get("g2-calculadora")
    calc = GABARITOS["g2-calculadora"]["calc.py"]
    alvo = [f"{suite.CHECK_DIR}/test_oculto_calc.py::test_sem_eval"]
    # comentário, docstring e re.compile não contam
    limpo = ('"""Sem eval() nem exec()."""\nimport re\n_NUM = re.compile(r"[0-9]+")  # nada de eval(x)\n' + calc)
    assert _pytest(_projeto(tmp_path / "limpo", tarefa, {"calc.py": limpo}), alvo).returncode == 0
    # chamar eval (mesmo num módulo auxiliar) ou importar ast reprova
    for nome, extra in (("eval", {"calc.py": calc + "\n\ndef _atalho(e):\n    return eval(e)\n"}),
                        ("aux", {"aux.py": "import ast\n"}), ("from", {"aux.py": "from ast import literal_eval\n"})):
        r = _pytest(_projeto(tmp_path / nome, tarefa, {"calc.py": calc, **extra}), alvo)
        assert r.returncode == 1, (nome, r.stdout[-800:])
