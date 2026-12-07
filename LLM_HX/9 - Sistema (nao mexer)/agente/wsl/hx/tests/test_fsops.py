"""Operações de arquivo dos agentes (agents/fsops.py) — as mesmas funções rodam no
processo (modo same-user) ou como o usuário do agente (modo sudo-user)."""

import json
import os
import subprocess
import sys

from hx.agents import fsops
from hx.agents.workspace import FSOPS_PATH, Workspace


def call(root, op, protected=None, readonly=None, **args):
    return fsops.handle(str(root), {"op": op, "args": args, "protected": protected or [], "readonly": readonly or []})


def test_escreve_le_edita_e_procura(tmp_path):
    assert call(tmp_path, "write", path="pkg/a.py", content="x = 1\ny = 2\n")["text"].startswith("ok: criado pkg/a.py")
    r = call(tmp_path, "read", path="pkg/a.py")
    assert "    1| x = 1" in r["text"] and "    2| y = 2" in r["text"]
    assert call(tmp_path, "edit", path="pkg/a.py", old="y = 2", new="y = 3")["written"] is True
    assert "y = 3" in (tmp_path / "pkg/a.py").read_text()
    assert "aparece 2 vezes" in call(tmp_path, "edit", path="pkg/a.py", old="= ", new="=")["text"]
    assert "espaços/indentação" in call(tmp_path, "edit", path="pkg/a.py", old="x  =  1", new="x = 9")["text"]
    assert "pkg/a.py:2: y = 3" in call(tmp_path, "search", pattern=r"y = \d")["text"]
    assert "a.py" in call(tmp_path, "list", path=".", depth=3)["text"]


def test_nao_sai_da_pasta_nem_por_link(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    segredo = tmp_path / "segredo.txt"
    segredo.write_text("TOKEN-SECRETO")
    os.symlink(segredo, proj / "atalho.txt")
    os.symlink(tmp_path, proj / "pasta-de-fora")
    for path in ("../segredo.txt", str(segredo), "atalho.txt", "pasta-de-fora/segredo.txt"):
        r = call(proj, "read", path=path)
        assert r["ok"] is False and r["denied"] is True, (path, r)
        assert "fora da pasta do projeto" in r["error"]
    w = call(proj, "write", path="pasta-de-fora/novo.txt", content="x")
    assert w["denied"] is True and not (tmp_path / "novo.txt").exists()
    # a busca e a listagem ignoram links (não vazam conteúdo de fora)
    assert "TOKEN-SECRETO" not in call(proj, "search", pattern="TOKEN")["text"]
    assert "segredo" not in call(proj, "list", path=".", depth=3)["text"].replace("pasta-de-fora", "")


def test_pastas_protegidas_e_somente_leitura(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("[core]\n")
    (tmp_path / "verificar.sh").write_text("exit 0\n")
    prot = list(fsops.DEFAULT_PROTECTED)
    assert call(tmp_path, "read", protected=prot, path=".git/config")["error"] == "pasta protegida: .git/"
    assert call(tmp_path, "write", protected=prot, path=".git/hooks/pre-commit", content="x")["denied"]
    r = call(tmp_path, "write", protected=prot, readonly=["verificar.sh"], path="verificar.sh", content="exit 1")
    assert r["denied"] and "só leitura" in r["error"]
    assert call(tmp_path, "read", protected=prot, readonly=["verificar.sh"], path="verificar.sh")["ok"]
    # a plataforma pode escrever a config do OpenCode em .hx/ (allow_protected é só dela)
    assert call(tmp_path, "write", protected=prot, path=".hx/opencode.json", content="{}", allow_protected=True)["ok"]


def test_detecta_comando_de_testes(tmp_path):
    assert call(tmp_path, "detect_tests")["command"] == ""
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"test": "vitest run"}}))
    assert call(tmp_path, "detect_tests")["command"] == "npm test --silent"
    (tmp_path / "test_x.py").write_text("def test(): pass\n")
    assert call(tmp_path, "detect_tests")["command"].startswith("python3 -m pytest")
    (tmp_path / "verificar.sh").write_text("exit 0\n")
    assert call(tmp_path, "detect_tests")["command"] == "bash verificar.sh"


def test_script_isolado_responde_em_json(tmp_path):
    """Como o hx-run chama: python3 -I fsops.py < pedido.json, com a pasta do projeto como cwd."""
    req = {"op": "write", "args": {"path": "a.txt", "content": "olá"}, "protected": [], "readonly": []}
    out = subprocess.run([sys.executable, "-I", FSOPS_PATH], input=json.dumps(req).encode(), cwd=tmp_path,
                         capture_output=True, check=True).stdout.decode()
    res = json.loads(out[out.rindex(fsops.MARK) + len(fsops.MARK):])
    assert res["ok"] and (tmp_path / "a.txt").read_text() == "olá"


async def test_workspace_no_processo(tmp_path):
    ws = Workspace(tmp_path, None, readonly=("verificar.sh",))
    assert not ws.isolated
    await ws.write("x/y.txt", "1")
    assert await ws.cat("x/y.txt") == "1"
    assert (await ws.stat("x", "x/y.txt", "nada")) == {"x": "dir", "x/y.txt": "file", "nada": None}
    assert (await ws.text("read", path="../fora")).startswith("negado:")


def test_verificar_pode_ser_criado_mas_nao_trocado(tmp_path):
    prot = list(fsops.DEFAULT_PROTECTED)
    r = call(tmp_path, "write", protected=prot, readonly=["verificar.sh"], path="verificar.sh", content="exit 0\n")
    assert r["ok"], r
    r = call(tmp_path, "write", protected=prot, readonly=["verificar.sh"], path="verificar.sh", content="exit 1\n")
    assert r["denied"] and "só leitura" in r["error"]
    assert (tmp_path / "verificar.sh").read_text() == "exit 0\n"
