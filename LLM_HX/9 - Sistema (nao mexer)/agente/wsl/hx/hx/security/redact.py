"""Classificação de dados e redação de segredos antes de qualquer envio à nuvem.

Níveis (do menos ao mais restrito): publico < interno < pessoal < sensivel < secreto.
- Projetos "sensivel" ou "secreto" ficam só no local: o orquestrador na nuvem recebe
  apenas metadados e resumos já redigidos.
- Tudo o que sai para a nuvem passa por `redact()`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

LEVELS = ["publico", "interno", "pessoal", "sensivel", "secreto"]
_RANK = {lvl: i for i, lvl in enumerate(LEVELS)}


def level_rank(level: str) -> int:
    return _RANK.get(level, _RANK["interno"])


def max_level(*levels: str) -> str:
    return max(levels, key=level_rank) if levels else "interno"


@dataclass(frozen=True)
class Finding:
    kind: str
    level: str
    start: int
    end: int


def _cpf_ok(digits: str) -> bool:
    if len(digits) != 11 or digits == digits[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(digits[i]) * ((n + 1) - i) for i in range(n))
        d = (s * 10) % 11 % 10
        if d != int(digits[n]):
            return False
    return True


def _cnpj_ok(digits: str) -> bool:
    if len(digits) != 14 or digits == digits[0] * 14:
        return False
    w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    w2 = [6] + w1
    for w, n in ((w1, 12), (w2, 13)):
        s = sum(int(digits[i]) * w[i] for i in range(n))
        d = 11 - s % 11
        d = 0 if d >= 10 else d
        if d != int(digits[n]):
            return False
    return True


def _luhn_ok(digits: str) -> bool:
    if not 13 <= len(digits) <= 19:
        return False
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


# (nome, regex, nível, validador opcional sobre os dígitos)
_PATTERNS: list[tuple[str, re.Pattern[str], str, object]] = [
    ("chave_privada", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z0-9 ]*PRIVATE KEY-----"), "secreto", None),
    ("chave_anthropic", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}"), "secreto", None),
    ("chave_openai", re.compile(r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{20,}"), "secreto", None),
    ("token_github", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}"), "secreto", None),
    ("chave_aws", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "secreto", None),
    ("chave_google", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"), "secreto", None),
    ("token_slack", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), "secreto", None),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "secreto", None),
    ("bearer", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/\-]{20,}=*"), "secreto", None),
    ("senha_no_texto", re.compile(
        r"(?i)\b(?:password|passwd|senha|secret|segredo|api[_-]?key|access[_-]?token|auth[_-]?token)\b\s*[:=]\s*['\"]?[^\s'\"]{6,}"),
     "secreto", None),
    ("url_com_credencial", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s/:@]+:[^\s/@]+@[^\s]+"), "secreto", None),
    ("cpf", re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b|\b\d{11}\b"), "sensivel", _cpf_ok),
    ("cnpj", re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b|\b\d{14}\b"), "sensivel", _cnpj_ok),
    ("cartao", re.compile(r"\b(?:\d[ -]?){12,18}\d\b"), "sensivel", _luhn_ok),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "pessoal", None),
]


def scan(text: str) -> list[Finding]:
    """Encontra dados sensíveis. Nunca devolve o valor encontrado, só o tipo e a posição."""
    if not text:
        return []
    found: list[Finding] = []
    taken: list[tuple[int, int]] = []
    for kind, rx, level, validator in _PATTERNS:
        for m in rx.finditer(text):
            s, e = m.span()
            if any(s < te and e > ts for ts, te in taken):
                continue
            if validator is not None:
                digits = re.sub(r"\D", "", m.group(0))
                if not validator(digits):  # type: ignore[operator]
                    continue
            found.append(Finding(kind, level, s, e))
            taken.append((s, e))
    return sorted(found, key=lambda f: f.start)


def classify(text: str, default: str = "interno") -> str:
    lvl = default
    for f in scan(text):
        lvl = max_level(lvl, f.level)
    return lvl


def redact(text: str, min_level: str = "sensivel") -> tuple[str, list[Finding]]:
    """Troca por [REDIGIDO:tipo] tudo que for do nível `min_level` para cima."""
    findings = [f for f in scan(text) if level_rank(f.level) >= level_rank(min_level)]
    if not findings:
        return text, []
    out, pos = [], 0
    for f in findings:
        out.append(text[pos:f.start])
        out.append(f"[REDIGIDO:{f.kind}]")
        pos = f.end
    out.append(text[pos:])
    return "".join(out), findings


def safe_for_cloud(text: str, project_level: str = "interno", limit: int = 20000) -> str:
    """Texto pronto para ir a um orquestrador na nuvem: redigido e com tamanho limitado.
    Projetos sensíveis/secretos não mandam conteúdo, só um aviso."""
    if level_rank(project_level) >= level_rank("sensivel"):
        return "[conteúdo retido localmente: projeto classificado como " + project_level + "]"
    red, _ = redact(text, "sensivel")
    if len(red) > limit:
        red = red[:limit] + f"\n...[cortado: {len(red) - limit} caracteres a mais ficaram no local]"
    return red


def redact_tree(value):
    """Redação em todo texto de uma resposta de ferramenta que vai para fora (MCP e API de nuvem)."""
    if isinstance(value, str):
        return redact(value, "sensivel")[0]
    if isinstance(value, dict):
        return {k: v if k == "_imagem" else redact_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_tree(v) for v in value]
    return value


_SECRET_ENV = re.compile(r"(TOKEN|SECRET|PASSW|API_?KEY|ACCESS_?KEY|PRIVATE|CREDENTIAL|SESSION|COOKIE)", re.I)
_SECRET_ENV_PREFIX = ("ANTHROPIC_", "OPENAI_", "CODEX_", "CLAUDE_CODE_OAUTH", "GH_", "GITHUB_", "AWS_", "AZURE_",
                      "GOOGLE_", "HF_", "HX_")


def sanitize_env(env: dict[str, str], keep: tuple[str, ...] = ()) -> dict[str, str]:
    """Ambiente para processos dos executores: sem tokens, chaves ou credenciais."""
    out = {}
    for k, v in env.items():
        if k in keep:
            out[k] = v
            continue
        if _SECRET_ENV.search(k) or k.startswith(_SECRET_ENV_PREFIX):
            continue
        out[k] = v
    return out
