"""Política de comandos e jaula de caminhos para os agentes executores.

Três níveis (config `sandbox.command_policy` ou ajuste na interface):
  restrito  só programas de uma lista (testes, leitura, edição local); sem rede
  padrao    bloqueia o que é destrutivo/fora do projeto; rede pede aprovação
  livre     bloqueia só o que é crítico (sudo, formatar disco, apagar /, shell reverso...)

Em todos os níveis: nada de sudo, nada de mexer no histórico do git (o motor faz os
commits), nada de ler credenciais e nada de escrever fora da pasta do projeto.
"""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Decision:
    allowed: bool
    needs_approval: bool = False
    reason: str = ""
    risk: str = "baixo"  # baixo | medio | alto | critico

    @staticmethod
    def ok() -> "Decision":
        return Decision(True)

    @staticmethod
    def deny(reason: str, risk: str = "alto") -> "Decision":
        return Decision(False, False, reason, risk)

    @staticmethod
    def ask(reason: str, risk: str = "medio") -> "Decision":
        return Decision(False, True, reason, risk)


# ---------------------------------------------------------------- regras críticas (todos os níveis)
_CRITICAL: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(^|[\s;&|(])(sudo|su|doas|pkexec|runuser)(\s|$)"), "elevação de privilégio"),
    (re.compile(r"(^|[\s;&|(])(mkfs(\.\w+)?|fdisk|sfdisk|parted|wipefs|shred|mkswap)(\s|$)"), "formatação/destruição de disco"),
    (re.compile(r"\bdd\b[^\n]*\bof=/dev/"), "escrita direta em dispositivo"),
    (re.compile(r">\s*/dev/(sd|nvme|hd|vd|disk)"), "escrita direta em dispositivo"),
    (re.compile(r"(^|[\s;&|(])(shutdown|reboot|halt|poweroff)(\s|$)|\binit\s+[06]\b|systemctl\s+(poweroff|reboot|halt)"),
     "desligar/reiniciar a máquina"),
    (re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:"), "fork bomb"),
    (re.compile(r"\b(curl|wget|fetch)\b[^\n|]*\|\s*(sudo\s+)?(ba|z|da|k)?sh\b"), "baixar e executar script da internet"),
    (re.compile(r"\b(curl|wget)\b[^\n|]*\|\s*python[0-9.]*\s*(-\s*)?$"), "baixar e executar script da internet"),
    (re.compile(r"/dev/tcp/|\bnc(at)?\b[^\n]*\s-(e|c)\s|\bsocat\b[^\n]*exec:"), "shell reverso"),
    (re.compile(r"\bchmod\s+(-R\s+)?[0-7]*777\s+/(\s|$)|\bchown\s+-R\s+\S+\s+/(\s|$)"), "permissões no sistema todo"),
    (re.compile(r"(\.ssh/|\.git-credentials|\.claude/\.credentials|\.codex/auth\.json|/etc/shadow|api-token|/var/lib/hx)"),
     "acesso a credenciais"),
    (re.compile(r"\bgit\s+(push|reset|checkout|clean|stash|rebase|restore|commit|filter-branch|update-ref|reflog\s+expire)\b"),
     "o histórico do git é do motor (ele faz os commits)"),
    (re.compile(r"(^|[\s;&|(])crontab(\s|$)|\bsystemctl\s+(enable|start|--user)"), "persistência no sistema"),
    (re.compile(r">\s*~?/?(\.bashrc|\.profile|\.bash_profile|\.zshrc)"), "persistência no shell"),
]

_RM_DANGEROUS = re.compile(
    r"(^|[\s;&|(])rm\s+(-[a-zA-Z]*\s+)*(-[a-zA-Z]*[rR][a-zA-Z]*\s+)(-[a-zA-Z]*\s+)*(/|~|\$HOME|\.\.?/?|\*|/\*)(\s|$)")

_NETWORK = re.compile(
    r"(^|[\s;&|(])(curl|wget|ssh|scp|sftp|rsync|ftp|telnet|nc|ncat|git\s+(clone|fetch|pull|ls-remote)|"
    r"pip3?\s+(install|download)|python[0-9.]*\s+-m\s+pip\s+(install|download)|uv\s+(add|pip\s+install|sync)|"
    r"npm\s+(install|i|ci|add|update)|npx|pnpm\s+(add|install)|yarn\s+(add|install)|apt(-get)?\s|docker\s+(pull|run)|"
    r"go\s+get|cargo\s+(install|add)|dotnet\s+(add|restore))(\s|$)")

# Programas permitidos no nível "restrito" (primeira palavra de cada trecho).
_ALLOWLIST = {
    "python", "python3", "pytest", "py.test", "node", "deno", "bun", "ls", "cat", "head", "tail", "wc", "grep", "rg",
    "find", "sed", "awk", "sort", "uniq", "diff", "cmp", "mkdir", "touch", "cp", "mv", "rm", "echo", "printf",
    "true", "false", "test", "[", "pwd", "basename", "dirname", "realpath", "tr", "cut", "xargs", "tee", "jq",
    "make", "go", "cargo", "dotnet", "javac", "java", "gcc", "g++", "clang", "tsc", "eslint", "ruff", "black",
    "mypy", "pyright", "bash", "sh", "git", "npm", "pnpm", "yarn", "sqlite3", "file", "stat", "du", "env", "date",
    "sleep", "timeout", "nproc", "uname", "which", "type", "column", "less", "more", "patch", "unzip", "tar", "gzip",
}
_GIT_READONLY = {"status", "diff", "log", "show", "ls-files", "blame", "add", "rev-parse", "branch", "grep"}

_SPLIT = re.compile(r"\|\||&&|;|\||\n|&(?!>)")


def split_segments(cmd: str) -> list[str]:
    """Separa um comando composto em trechos (;, &&, ||, |, quebras de linha), respeitando aspas."""
    segs, buf, quote, i = [], [], "", 0
    while i < len(cmd):
        ch = cmd[i]
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
            elif ch == "\\" and quote == '"' and i + 1 < len(cmd):
                buf.append(cmd[i + 1])
                i += 1
        elif ch in "'\"":
            quote = ch
            buf.append(ch)
        else:
            m = _SPLIT.match(cmd, i)
            if m:
                segs.append("".join(buf).strip())
                buf = []
                i = m.end()
                continue
            buf.append(ch)
        i += 1
    segs.append("".join(buf).strip())
    out = [s for s in segs if s]
    # substituições de comando também são verificadas
    for inner in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", cmd):
        out.extend(s for s in inner if s)
    return out


def _first_word(seg: str) -> str:
    try:
        parts = shlex.split(seg, posix=True)
    except ValueError:
        parts = seg.split()
    # pula atribuições de variável (FOO=1 cmd) e "env"
    for p in parts:
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", p):
            continue
        return os.path.basename(p)
    return ""


class CommandPolicy:
    def __init__(self, level: str = "padrao", project_root: Path | None = None):
        if level not in ("restrito", "padrao", "livre"):
            level = "padrao"
        self.level = level
        self.root = project_root.resolve() if project_root else None

    def check(self, cmd: str) -> Decision:
        cmd = (cmd or "").strip()
        if not cmd:
            return Decision.deny("comando vazio", "baixo")
        if len(cmd) > 8000:
            return Decision.deny("comando grande demais", "medio")
        for rx, why in _CRITICAL:
            if rx.search(cmd):
                return Decision.deny(f"bloqueado: {why}", "critico")
        if _RM_DANGEROUS.search(cmd):
            return Decision.deny("bloqueado: rm recursivo em raiz, casa, '..' ou curinga", "critico")
        segments = split_segments(cmd)
        for seg in segments:
            if _first_word(seg) in ("at", "batch", "crontab"):
                return Decision.deny("bloqueado: agendamento/persistência no sistema", "alto")
        if self.root is not None:
            d = self._check_paths(cmd)
            if d is not None:
                return d
        if _NETWORK.search(cmd):
            if self.level == "restrito":
                return Decision.deny("rede bloqueada no nível restrito", "medio")
            if self.level == "padrao":
                return Decision.ask("acesso à rede/instalação de pacotes", "medio")
        if self.level == "restrito":
            for seg in segments:
                w = _first_word(seg)
                if w not in _ALLOWLIST:
                    return Decision.deny(f"'{w}' não está na lista do nível restrito", "medio")
                if w == "git":
                    try:
                        sub = shlex.split(seg)[1] if len(shlex.split(seg)) > 1 else ""
                    except ValueError:
                        sub = ""
                    if sub not in _GIT_READONLY:
                        return Decision.deny(f"git {sub} não permitido no nível restrito", "medio")
        return Decision.ok()

    def _check_paths(self, cmd: str) -> Decision | None:
        """Escrita (>, >>, tee, cp/mv destino) em caminho absoluto fora do projeto ou /tmp."""
        targets = re.findall(r"(?:>>?|\btee\s+(?:-a\s+)?)\s*(['\"]?)(/[^\s'\";|&]+)\1", cmd)
        for _q, path in targets:
            if not self._inside_allowed(path):
                return Decision.deny(f"escrita fora do projeto: {path}", "alto")
        for m in re.finditer(r"\b(cp|mv|ln|rsync|install)\b([^;&|\n]*)", cmd):
            args = m.group(2).split()
            if args:
                dest = args[-1].strip("'\"")
                if dest.startswith("/") and not self._inside_allowed(dest):
                    return Decision.deny(f"destino fora do projeto: {dest}", "alto")
        for m in re.finditer(r"\brm\b([^;&|\n]*)", cmd):
            for a in m.group(1).split():
                a = a.strip("'\"")
                if a.startswith("/") and not self._inside_allowed(a):
                    return Decision.deny(f"apagar fora do projeto: {a}", "alto")
        return None

    def _inside_allowed(self, path: str) -> bool:
        # /tmp é permitido de propósito para os comandos dos agentes (não é uso de arquivo temporário aqui)
        if path.startswith("/dev/null") or path.startswith("/tmp/") or path == "/tmp":  # nosec B108
            return True
        if self.root is None:
            return False
        try:
            p = Path(path).resolve()
        except (OSError, RuntimeError):
            return False
        return p == self.root or self.root in p.parents


# ---------------------------------------------------------------- jaula de caminhos
DEFAULT_PROTECTED = (".git/", ".hx/", ".agente/")


class PathJail:
    """Resolve caminhos pedidos pelo agente sempre dentro da raiz do projeto."""

    def __init__(self, root: Path, protected: tuple[str, ...] = DEFAULT_PROTECTED,
                 readonly: tuple[str, ...] = ()):
        self.root = Path(root).resolve()
        self.protected = protected
        self.readonly = readonly

    def resolve(self, rel: str, for_write: bool = False) -> Path:
        if rel is None or str(rel).strip() == "":
            raise PermissionError("caminho vazio")
        raw = str(rel).replace("\\", "/").strip()
        if "\x00" in raw:
            raise PermissionError("caminho inválido")
        p = Path(raw)
        cand = (p if p.is_absolute() else self.root / p)
        # resolve symlinks do que já existe; o resto é normalizado
        try:
            resolved = cand.resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise PermissionError(f"caminho inválido: {exc}") from exc
        if resolved != self.root and self.root not in resolved.parents:
            raise PermissionError(f"fora da pasta do projeto: {rel}")
        relpath = resolved.relative_to(self.root).as_posix() if resolved != self.root else ""
        for prot in self.protected:
            if relpath == prot.rstrip("/") or relpath.startswith(prot):
                raise PermissionError(f"pasta protegida: {prot}")
        if for_write:
            for ro in self.readonly:
                if relpath == ro or relpath.startswith(ro.rstrip("/") + "/"):
                    raise PermissionError(f"arquivo protegido (só leitura para o agente): {ro}")
        return resolved

    def rel(self, path: Path) -> str:
        try:
            return Path(path).resolve().relative_to(self.root).as_posix()
        except ValueError:
            return str(path)
