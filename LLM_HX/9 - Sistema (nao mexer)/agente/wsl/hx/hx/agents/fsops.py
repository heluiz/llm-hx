#!/usr/bin/env python3
"""Operações de arquivo nos projetos, feitas COMO O USUÁRIO DO AGENTE.

Por que existe: a pasta do projeto pode ser alterada pelos comandos do agente a qualquer
momento (inclusive por um processo que ficou rodando em segundo plano). Se a plataforma
(usuário "hx") abrisse esses arquivos ela mesma, um link simbólico trocado na hora certa
faria a plataforma ler ou escrever fora do projeto (o token da API, o banco...). Por isso,
no modo sudo-user, a plataforma nunca toca na pasta do projeto: ela roda este script via
hx-run, como o usuário "agente", e só recebe o resultado em JSON. A barreira passa a ser a
permissão do sistema operacional; a "jaula" daqui só dá mensagens claras ao modelo e
protege .git/.hx de edições diretas.

Uso (feito pela plataforma):  python3 -I fsops.py  < pedido.json   (diretório atual = projeto)
Só usa a biblioteca padrão (roda com o python3 do sistema, sem o venv da plataforma).
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import sys
from pathlib import Path

MARK = "@@HXFS@@"
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", "dist",
             "build", ".hx", ".agente", ".next", "target", ".idea", ".vscode"}
DEFAULT_PROTECTED = (".git/", ".hx/", ".agente/")


class Denied(Exception):
    """Pedido fora da jaula (vira 'negado: ...' para o modelo)."""


class Jail:
    def __init__(self, root: str | Path, protected=DEFAULT_PROTECTED, readonly=()):
        self.root = Path(root).resolve()
        self.protected = tuple(protected)
        self.readonly = tuple(readonly)

    def resolve(self, rel: str, for_write: bool = False, allow_protected: bool = False) -> Path:
        if rel is None or str(rel).strip() == "":
            raise Denied("caminho vazio")
        raw = str(rel).replace("\\", "/").strip()
        if "\x00" in raw:
            raise Denied("caminho inválido")
        p = Path(raw)
        cand = p if p.is_absolute() else self.root / p
        try:
            resolved = cand.resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise Denied(f"caminho inválido: {exc}") from exc
        if resolved != self.root and self.root not in resolved.parents:
            raise Denied(f"fora da pasta do projeto: {rel}")
        relpath = resolved.relative_to(self.root).as_posix() if resolved != self.root else ""
        if not allow_protected:
            for prot in self.protected:
                if relpath == prot.rstrip("/") or relpath.startswith(prot):
                    raise Denied(f"pasta protegida: {prot}")
        if for_write:
            for ro in self.readonly:
                # criar o arquivo (projeto ainda sem verificação) pode; trocar o que já existe, não
                exact = relpath == ro and (resolved.exists() or resolved.is_symlink())
                if exact or relpath.startswith(ro.rstrip("/") + "/"):
                    raise Denied(f"arquivo protegido (só leitura para o agente): {ro}")
        return resolved

    def rel(self, path: Path) -> str:
        try:
            return Path(path).resolve().relative_to(self.root).as_posix()
        except ValueError:
            return str(path)


# ------------------------------------------------------------------ operações
def op_list(j: Jail, path: str = ".", depth: int = 2) -> dict:
    base = j.resolve(path or ".")
    if not base.is_dir():
        return {"text": f"erro: '{path}' não é uma pasta"}
    depth = max(1, min(int(depth or 2), 3))
    lines: list[str] = []
    for cur, dirs, files in os.walk(base):
        rel_depth = len(Path(cur).relative_to(base).parts)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".hx")
                         and not os.path.islink(os.path.join(cur, d)))
        if rel_depth >= depth:
            dirs[:] = []
        indent = "  " * rel_depth
        if rel_depth > 0:
            lines.append(f"{indent[:-2]}{Path(cur).name}/")
        for f in sorted(files)[:200]:
            fp = os.path.join(cur, f)
            try:
                st = os.lstat(fp)
                size = st.st_size
            except OSError:
                size = 0
            mark = " -> link" if os.path.islink(fp) else ""
            lines.append(f"{indent}{f} ({size} B){mark}")
        if len(lines) > 400:
            lines.append("...[lista cortada]")
            break
    return {"text": "\n".join(lines) or "(pasta vazia)"}


def op_read(j: Jail, path: str, start_line: int = 1, max_lines: int = 300, max_bytes: int = 400_000) -> dict:
    p = j.resolve(path)
    if not p.is_file():
        return {"text": f"erro: arquivo '{path}' não existe. Use list_dir para ver o que há."}
    size = p.stat().st_size
    if size > max_bytes * 4:
        return {"text": f"erro: arquivo grande demais ({size} B). Use search para achar o trecho."}
    data = p.read_bytes()
    if b"\x00" in data[:4096]:
        return {"text": "erro: arquivo binário"}
    text = data.decode("utf-8", errors="replace").splitlines()
    start = max(1, int(start_line or 1))
    n = max(1, min(int(max_lines or 300), 800))
    chunk = text[start - 1:start - 1 + n]
    body = "\n".join(f"{i:>5}| {line}" for i, line in enumerate(chunk, start))
    more = len(text) - (start - 1 + len(chunk))
    if more > 0:
        body += f"\n...[mais {more} linhas; use start_line={start + len(chunk)}]"
    return {"text": body or "(arquivo vazio)"}


def op_cat(j: Jail, path: str, max_bytes: int = 2_000_000, allow_protected: bool = False) -> dict:
    """Conteúdo cru (para a plataforma, não para o modelo)."""
    p = j.resolve(path, allow_protected=allow_protected)
    if not p.is_file():
        return {"exists": False, "content": None}
    size = p.stat().st_size
    if size > max_bytes:
        return {"exists": True, "content": None, "size": size, "too_big": True}
    data = p.read_bytes()
    return {"exists": True, "size": size, "binary": b"\x00" in data[:4096],
            "content": data.decode("utf-8", errors="replace")}


def op_write(j: Jail, path: str, content: str, max_bytes: int = 400_000, allow_protected: bool = False,
             only_if_missing: bool = False) -> dict:
    p = j.resolve(path, for_write=True, allow_protected=allow_protected)
    if not isinstance(content, str):
        content = json.dumps(content, ensure_ascii=False, indent=2)
    if len(content.encode("utf-8")) > max_bytes:
        return {"text": f"erro: conteúdo maior que o limite ({max_bytes} B)", "written": False}
    existed = p.exists()
    if existed and only_if_missing:
        return {"text": "já existe", "written": False, "existed": True, "rel": j.rel(p)}
    if p.is_dir():
        return {"text": f"erro: '{path}' é uma pasta", "written": False}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    rel = j.rel(p)
    return {"text": f"ok: {'substituído' if existed else 'criado'} {rel} ({len(content.splitlines())} linhas)",
            "written": True, "existed": existed, "rel": rel}


def op_edit(j: Jail, path: str, old: str, new: str) -> dict:
    p = j.resolve(path, for_write=True)
    if not p.is_file():
        return {"text": f"erro: '{path}' não existe (use write_file para criar)", "written": False}
    text = p.read_text(encoding="utf-8", errors="replace")
    if not old:
        return {"text": "erro: 'old' vazio", "written": False}
    count = text.count(old)
    if count == 0:
        # dica para modelos pequenos: espaços diferentes são o erro mais comum
        squashed = re.sub(r"\s+", " ", old).strip()
        if squashed and squashed in re.sub(r"\s+", " ", text):
            return {"text": "erro: trecho existe mas com espaços/indentação diferentes. Leia o arquivo e copie exato.",
                    "written": False}
        return {"text": "erro: 'old' não encontrado. Leia o arquivo (read_file) e copie o trecho exato.", "written": False}
    if count > 1:
        return {"text": f"erro: 'old' aparece {count} vezes; inclua mais linhas de contexto para ficar único.",
                "written": False}
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    rel = j.rel(p)
    return {"text": f"ok: editado {rel}", "written": True, "rel": rel}


def op_search(j: Jail, pattern: str, glob: str = "", max_bytes: int = 400_000) -> dict:
    try:
        rx = re.compile(pattern)
    except re.error:
        rx = re.compile(re.escape(pattern))
    hits: list[str] = []
    for cur, dirs, files in os.walk(j.root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not os.path.islink(os.path.join(cur, d))]
        for f in files:
            if glob and not fnmatch.fnmatch(f, glob):
                continue
            fp = Path(cur) / f
            try:
                if fp.is_symlink() or fp.stat().st_size > max_bytes:
                    continue
                for i, line in enumerate(fp.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                    if rx.search(line):
                        hits.append(f"{fp.relative_to(j.root).as_posix()}:{i}: {line.strip()[:200]}")
                        if len(hits) >= 80:
                            return {"text": "\n".join(hits) + "\n...[mais resultados omitidos]"}
            except OSError:
                continue
    return {"text": "\n".join(hits) or "nenhum resultado"}


def op_stat(j: Jail, paths: list[str], allow_protected: bool = True) -> dict:
    out: dict[str, str | None] = {}
    for rel in paths or []:
        try:
            p = j.resolve(rel, allow_protected=allow_protected)
        except Denied:
            out[rel] = None
            continue
        out[rel] = "dir" if p.is_dir() else ("file" if p.is_file() else None)
    return {"items": out}


def op_detect_tests(j: Jail) -> dict:
    """Descobre o comando de testes (mesma ordem de engine/verify.py)."""
    root = j.root
    if (root / "verificar.sh").is_file():
        return {"command": "bash verificar.sh"}
    if any(root.glob("test_*.py")) or any(root.glob("tests/test_*.py")) or any(root.glob("tests/**/test_*.py")) \
            or (root / "pytest.ini").exists():
        return {"command": "python3 -m pytest -q -x --no-header -p no:cacheprovider"}
    pkg = root / "package.json"
    if pkg.is_file() and not pkg.is_symlink():
        try:
            scripts = json.loads(pkg.read_text(encoding="utf-8")).get("scripts", {})
            if "test" in scripts and "no test specified" not in scripts["test"]:
                return {"command": "npm test --silent"}
        except (ValueError, OSError, AttributeError):
            pass
    mk = root / "Makefile"
    if mk.is_file() and not mk.is_symlink() and "\ntest:" in "\n" + mk.read_text(encoding="utf-8", errors="ignore"):
        return {"command": "make test"}
    if (root / "go.mod").is_file():
        return {"command": "go test ./..."}
    if (root / "Cargo.toml").is_file():
        return {"command": "cargo test --quiet"}
    if any(root.glob("*.sln")) or any(root.glob("*.csproj")):
        return {"command": "dotnet test --nologo"}
    return {"command": ""}


OPS = {"list": op_list, "read": op_read, "cat": op_cat, "write": op_write, "edit": op_edit,
       "search": op_search, "stat": op_stat, "detect_tests": op_detect_tests}


def handle(root: str, req: dict) -> dict:
    op = req.get("op")
    fn = OPS.get(op)
    if fn is None:
        return {"ok": False, "error": f"operação desconhecida: {op}"}
    j = Jail(root, tuple(req.get("protected") or DEFAULT_PROTECTED), tuple(req.get("readonly") or ()))
    args = req.get("args") or {}
    try:
        res = fn(j, **{k: v for k, v in args.items() if k in fn.__code__.co_varnames})
        return {"ok": True, **res}
    except (Denied, PermissionError) as exc:
        return {"ok": False, "denied": True, "error": str(exc)}
    except TypeError as exc:
        return {"ok": False, "error": f"argumentos inválidos: {exc}"}
    except (OSError, UnicodeError, ValueError, RuntimeError) as exc:
        return {"ok": False, "error": str(exc)}


def main() -> int:
    try:
        req = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except ValueError as exc:
        res = {"ok": False, "error": f"pedido inválido: {exc}"}
    else:
        res = handle(os.getcwd(), req)
    sys.stdout.write(MARK + json.dumps(res, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
