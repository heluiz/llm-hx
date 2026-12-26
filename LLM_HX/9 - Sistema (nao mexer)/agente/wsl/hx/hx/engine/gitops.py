"""Git como rede de segurança: ponto de restauração antes de cada tentativa, commit
quando passa, e a tentativa que falha vira um .patch guardado (nada se perde).

Segurança: no modo sudo-user o git roda COMO O USUÁRIO DO AGENTE (via hx-run). O .git do
projeto pode ser alterado pelos comandos do agente; se a plataforma rodasse o git ela
mesma, um hook (.git/hooks) ou uma opção como core.fsmonitor colocada ali executaria
código com os privilégios da plataforma. Rodando como o agente, o pior caso fica restrito
ao próprio agente. Além disso, hooks e fsmonitor ficam sempre desligados nas operações
da plataforma, e os patches das tentativas ficam na pasta de dados da plataforma.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from ..agents.sandbox import Sandbox
from ..agents.workspace import Workspace

# anexos/: arquivos de referência do usuário (binários, fotos) ficam fora do histórico; por estarem
# ignorados, o "git clean" que desfaz uma tentativa também não os apaga
GITIGNORE_LINES = [".hx/", ".agente/", "__pycache__/", "*.pyc", ".pytest_cache/", "node_modules/", ".venv/", "anexos/"]
_SANDBOX: Sandbox | None = None
_FLAGS = ["-c", "core.quotepath=off", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false",
          "-c", "user.name=LLM-HX", "-c", "user.email=hx@local", "-c", "core.hooksPath=/dev/null",
          "-c", "core.fsmonitor=false", "-c", "core.pager=cat",
          "-c", "diff.ignoreSubmodules=all", "-c", "init.defaultBranch=main"]


def configure(sandbox: Sandbox | None) -> None:
    """Define como o git roda (chamado pelo motor ao iniciar)."""
    global _SANDBOX
    _SANDBOX = sandbox


def _isolated() -> bool:
    return bool(_SANDBOX and _SANDBOX.mode == "sudo-user")


async def git(root: Path, *args: str, timeout: int = 120, check: bool = False,
              stdin: bytes | None = None, cap_bytes: int = 24_000_000) -> tuple[int, str]:
    if _isolated():
        assert _SANDBOX is not None
        # como o agente: o dono das pastas pode variar (projetos antigos), daí o safe.directory
        r = await _SANDBOX.run(["git", "-c", "safe.directory=*", *_FLAGS, *args], root, timeout=timeout,
                               label="git", stdin_data=stdin, cap_bytes=cap_bytes)
        code, text = r.exit_code, r.output
    else:
        env = dict(os.environ)
        env.update({"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C.UTF-8"})
        for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL",
                  "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
            env.pop(k, None)
        proc = await asyncio.create_subprocess_exec(
            "git", *_FLAGS, *args, cwd=str(root), env=env,
            stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(stdin), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return 124, "git: tempo esgotado"
        code, text = proc.returncode or 0, out.decode("utf-8", errors="replace")
    if check and code != 0:
        raise RuntimeError(f"git {' '.join(args)}: {text.strip()[:500]}")
    return code, text


async def is_repo(root: Path) -> bool:
    code, out = await git(root, "rev-parse", "--is-inside-work-tree", timeout=30)
    return code == 0 and out.strip().endswith("true")


async def ensure_repo(root: Path, projects_dir: Path | None = None) -> None:
    ws = Workspace(root, _SANDBOX)
    await ws.ensure_root(projects_dir or root.parent)
    existing_txt = await ws.cat(".gitignore") or ""
    existing = existing_txt.splitlines()
    missing = [ln for ln in GITIGNORE_LINES if ln not in existing]
    if missing:
        await ws.write(".gitignore", "\n".join(existing + missing).strip() + "\n")
    st = await ws.stat(".git")
    if not st.get(".git"):
        await git(root, "init", "-q", "-b", "main", check=True)
        await git(root, "add", "-A")
        await git(root, "commit", "-q", "--allow-empty", "-m", "hx: início do projeto")


async def head(root: Path) -> str:
    code, out = await git(root, "rev-parse", "HEAD")
    return out.strip() if code == 0 else ""


async def has_changes(root: Path) -> bool:
    code, out = await git(root, "status", "--porcelain", "--ignore-submodules=all")
    return code == 0 and bool(out.strip())


async def checkpoint(root: Path, message: str) -> str:
    """Commita o que houver (estado antes da tentativa ou entrega aprovada). Devolve o HEAD."""
    if await has_changes(root):
        # sem este commit o rollback apagaria trabalho não commitado: falhou, a tarefa nem começa
        await git(root, "add", "-A", check=True)
        await git(root, "commit", "-q", "-m", message[:200], check=True)
    return await head(root)


async def restore_if_changed(root: Path, base: str, paths: tuple[str, ...]) -> list[str]:
    """Arquivos só-leitura que já existiam no ponto de restauração e mudaram por qualquer caminho (pelo
    terminal, por exemplo) voltam ao conteúdo de antes. Devolve os restaurados."""
    restored: list[str] = []
    if not base:
        return restored
    for p in paths:
        code, _ = await git(root, "cat-file", "-e", f"{base}:{p}", timeout=30)
        if code != 0:
            continue  # não existia: o agente pode criá-lo
        code, _ = await git(root, "diff", "--no-ext-diff", "--quiet", base, "--", p, timeout=30)
        if code == 0:
            continue
        await git(root, "checkout", base, "--", p, timeout=30)
        restored.append(p)
    return restored


async def changed_files(root: Path, base: str) -> list[str]:
    files: set[str] = set()
    if base:
        _, out = await git(root, "diff", "--no-ext-diff", "--name-only", base)
        files.update(x for x in out.splitlines() if x.strip())
    _, out = await git(root, "ls-files", "--others", "--exclude-standard")
    files.update(x for x in out.splitlines() if x.strip())
    return sorted(files)


async def changes(root: Path, base: str) -> list[tuple[str, str]]:
    """(situação, caminho) de tudo que mudou desde a base; renomear conta como apagar e criar."""
    await git(root, "add", "-A", "--intent-to-add")
    _, out = await git(root, "diff", "--no-ext-diff", "--no-renames", "--name-status", base)
    return [(ln[0], ln.split("\t", 1)[1]) for ln in out.splitlines() if "\t" in ln]


async def diff(root: Path, base: str, max_chars: int = 60000, binary: bool = False) -> str:
    await git(root, "add", "-A", "--intent-to-add")
    opts = ["--no-ext-diff", "--no-textconv", *(["--binary"] if binary else [])]
    _, out = await git(root, "diff", *opts, *([base] if base else []))
    if len(out) > max_chars:
        out = out[:max_chars] + f"\n...[diff cortado: {len(out) - max_chars} caracteres]"
    return out


async def diff_stat(root: Path, base: str) -> str:
    await git(root, "add", "-A", "--intent-to-add")
    _, out = (await git(root, "diff", "--no-ext-diff", "--stat", base) if base
              else await git(root, "diff", "--no-ext-diff", "--stat"))
    return out.strip()[-4000:]


async def deleted_count(root: Path, base: str) -> int:
    _, out = await git(root, "diff", "--no-ext-diff", "--name-status", base)
    return sum(1 for ln in out.splitlines() if ln.startswith("D"))


async def save_and_rollback(root: Path, base: str, patch_path: Path) -> str:
    """Guarda a tentativa como patch (na pasta de dados da plataforma) e volta o projeto
    ao ponto de restauração."""
    patch = await diff(root, base, max_chars=24_000_000, binary=True)
    if patch.strip():
        patch_path.parent.mkdir(parents=True, exist_ok=True)
        patch_path.write_text(patch, encoding="utf-8")
    if base:
        await git(root, "reset", "-q", "--hard", base)
        await git(root, "clean", "-q", "-fd", "-e", ".hx", "-e", ".agente")
    return str(patch_path) if patch.strip() else ""
