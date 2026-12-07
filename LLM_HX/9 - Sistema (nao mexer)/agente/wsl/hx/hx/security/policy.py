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


# ---------------------------------------------------------------- leitura do comando (gravações)
# Onde um texto entre aspas pode virar comando de novo, um ">" entre aspas pode ser uma gravação de
# verdade: substituição de comando, subshell de processo, eval, shell com -c, awk e código inline.
_OPAQUE = re.compile(
    r"\$\(|`|<\(|>\(|\beval\b|"
    r"\b(?:ba|z|da|k|c|tc|fi)?sh\b[^;&|\n]*\s-[a-zA-Z]*c|"
    r"\b(?:g|m|n)?awk\b|"
    r"\b(?:perl|ruby|php|node|nodejs|deno|bun|python[0-9.]*|py|pwsh|lua)\b[^;&|\n]*\s-[a-zA-Z]*[ceE]")

_REDIR_OPS = (">>", ">|", ">&", "&>>", "&>", "<<<", "<<-", "<<", "<>", "<&", ">", "<")
_CTRL_OPS = ("||", "&&", ";;", "|&", ";", "|", "&", "(", ")")
_CTRL_SET = set(_CTRL_OPS)
_WRITE_REDIRS = {">", ">>", ">|", "&>", "&>>", "<>"}


def _shell_tokens(cmd: str) -> list[tuple[str, str]]:
    """Palavras ("word") e operadores ("op") de um comando, como o bash leria: aspas e escapes resolvidos,
    comentários e corpo de heredoc fora (são dado, não comando). Não trata substituição de comando — esses
    comandos vão para a busca bruta antes. Levanta ValueError se houver aspas abertas."""
    toks: list[tuple[str, str]] = []
    heredocs: list[tuple[str, bool]] = []
    buf: list[str] = []
    state = {"word": False, "quoted": False}
    i, n = 0, len(cmd)

    def flush() -> None:
        if state["word"]:
            word = "".join(buf)
            if toks and toks[-1] in (("op", "<<"), ("op", "<<-")):
                heredocs.append((word, toks[-1][1] == "<<-"))
            toks.append(("word", word))
        buf.clear()
        state["word"] = state["quoted"] = False

    def quoted(text: str) -> None:
        buf.append(text)
        state["word"] = state["quoted"] = True

    while i < n:
        ch = cmd[i]
        if ch == "\\":
            if i + 1 < n and cmd[i + 1] != "\n":
                buf.append(cmd[i + 1])
                state["word"] = True
            i += 2  # "\" + quebra de linha = continuação
            continue
        if ch == "'":
            j = cmd.find("'", i + 1)
            if j < 0:
                raise ValueError("aspas simples abertas")
            quoted(cmd[i + 1:j])
            i = j + 1
            continue
        if ch == "$" and cmd.startswith("$'", i):  # $'...' (ANSI-C)
            j, part = i + 2, []
            while j < n and cmd[j] != "'":
                step = 2 if cmd[j] == "\\" and j + 1 < n else 1
                part.append(cmd[j + step - 1])
                j += step
            if j >= n:
                raise ValueError("aspas $'...' abertas")
            quoted("".join(part))
            i = j + 1
            continue
        if ch == '"':
            j, part = i + 1, []
            while j < n and cmd[j] != '"':
                if cmd[j] == "\\" and j + 1 < n and cmd[j + 1] in '$`"\\\n':
                    if cmd[j + 1] != "\n":
                        part.append(cmd[j + 1])
                    j += 2
                    continue
                part.append(cmd[j])
                j += 1
            if j >= n:
                raise ValueError("aspas duplas abertas")
            quoted("".join(part))
            i = j + 1
            continue
        if ch == "#" and not state["word"]:  # comentário até o fim da linha
            j = cmd.find("\n", i)
            i = n if j < 0 else j
            continue
        if ch == "\n":
            flush()
            toks.append(("op", ";"))
            i += 1
            for delim, strip_tabs in heredocs:  # pula o corpo de cada heredoc pendente
                while i < n:
                    j = cmd.find("\n", i)
                    line = cmd[i:] if j < 0 else cmd[i:j]
                    i = n if j < 0 else j + 1
                    if (line.lstrip("\t") if strip_tabs else line) == delim:
                        break
            heredocs.clear()
            continue
        if ch in " \t\r":
            flush()
            i += 1
            continue
        op = next((o for o in _REDIR_OPS + _CTRL_OPS if cmd.startswith(o, i)), None)
        if op:
            # descritor colado no operador (2>arq, 1>>log) não é palavra do comando
            if op[0] in "<>" and state["word"] and not state["quoted"] and "".join(buf).isdigit():
                buf.clear()
                state["word"] = False
            flush()
            toks.append(("op", op))
            i += len(op)
            continue
        buf.append(ch)
        state["word"] = True
        i += 1
    flush()
    return toks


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
        """Escrita (>, >>, tee, cp/mv destino) e rm fora do projeto (ou de /tmp), lendo o comando como o
        bash lê: um ">" dentro de um texto entre aspas (uma tag HTML num sed, por exemplo) não é gravação.
        Onde um texto entre aspas pode virar comando de novo (subshell, -c, eval, awk, código inline), ou se
        o comando não puder ser lido, vale a busca bruta, mais rígida."""
        if _OPAQUE.search(cmd):
            return self._check_paths_raw(cmd)
        try:
            toks = _shell_tokens(cmd)
        except ValueError:
            return self._check_paths_raw(cmd)
        commands: list[list[str]] = [[]]
        i = 0
        while i < len(toks):
            kind, text = toks[i]
            if kind == "op" and text in _CTRL_SET:
                commands.append([])
                i += 1
                continue
            if kind == "op":
                target = toks[i + 1][1] if i + 1 < len(toks) and toks[i + 1][0] == "word" else None
                writes = text in _WRITE_REDIRS or (text == ">&" and target is not None
                                                   and not target.isdigit() and target != "-")
                if writes and target is not None and not self._target_ok(target):
                    return Decision.deny(f"escrita fora do projeto: {target}", "alto")
                i += 2 if target is not None else 1
                continue
            commands[-1].append(text)
            i += 1
        for words in commands:
            for k, w in enumerate(words):
                name = os.path.basename(w)
                if name not in ("cp", "mv", "ln", "rsync", "install", "rm", "tee"):
                    continue
                after = words[k + 1:]
                rest = [a for a in after if not a.startswith("-")]
                if name in ("rm", "tee"):
                    for a in rest:
                        if not self._target_ok(a):
                            return Decision.deny(f"{'apagar' if name == 'rm' else 'escrita'} fora do projeto: {a}", "alto")
                    continue
                dests = [rest[-1]] if rest else []
                for j, a in enumerate(after):  # cp -t DESTINO / --target-directory=DESTINO
                    if a == "-t" and j + 1 < len(after):
                        dests.append(after[j + 1])
                    elif a.startswith("--target-directory="):
                        dests.append(a.split("=", 1)[1])
                for d in dests:
                    if not self._target_ok(d):
                        return Decision.deny(f"destino fora do projeto: {d}", "alto")
        return None

    def _target_ok(self, path: str) -> bool:
        p = path.strip()
        if p.startswith(("~", "$HOME", "${HOME}")):
            return False  # casa do agente: fora do projeto (inclusive os outros projetos)
        if p.startswith("/"):
            return self._inside_allowed(p)
        return True

    def _check_paths_raw(self, cmd: str) -> Decision | None:
        """Busca bruta (sem considerar aspas): escrita em caminho absoluto fora do projeto ou /tmp."""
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
        if path in ("/dev/stdout", "/dev/stderr") or re.fullmatch(r"/dev/fd/[0-9]+", path):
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
