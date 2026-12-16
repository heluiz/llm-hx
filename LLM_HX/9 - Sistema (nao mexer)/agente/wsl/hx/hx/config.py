"""Configuração da plataforma: padrões seguros + config.toml + variáveis de ambiente.

Ordem de precedência (a última vence):
  1. padrões deste arquivo
  2. $HX_HOME/config.toml
  3. variáveis de ambiente HX_*
  4. ajustes feitos pela interface (tabela `settings` do banco; ver engine/store)
"""

from __future__ import annotations

import os
import secrets
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_PORT = 8077  # a mesma porta do antigo painel do LLM-HX

# Preço de referência por milhão de tokens (US$) — usado SOMENTE para estimar o
# custo equivalente em API. Assinaturas (Claude Pro/Max, ChatGPT) não cobram por
# token; a interface sempre rotula estes números como "estimativa".
DEFAULT_PRICING: dict[str, dict[str, float]] = {
    "claude": {"input": 3.00, "output": 15.00, "cached": 0.30},
    "codex": {"input": 1.25, "output": 10.00, "cached": 0.125},
    "local": {"input": 0.0, "output": 0.0, "cached": 0.0},
}


@dataclass
class Endpoint:
    """Um servidor de modelos (llama.cpp, Ollama, LM Studio, vLLM, gateway...)."""

    name: str
    base_url: str  # inclui /v1 para servidores compatíveis com OpenAI
    kind: str = "openai"  # openai | llamacpp | ollama | lmstudio
    api_key: str = "local"
    default_model: str = ""
    max_concurrency: int = 1  # placa de 8 GB: um pedido por vez
    location: str = "local"  # local | lan (nó secundário)
    enabled: bool = True


@dataclass
class Limits:
    max_attempts: int = 3
    task_timeout_s: int = 3600
    native_max_steps: int = 40
    max_parallel_tasks: int = 1
    max_delegation_depth: int = 2  # orquestrador -> tarefa -> subtarefa; nunca mais fundo
    max_subtasks_per_task: int = 12
    max_tasks_per_project: int = 200
    cloud_token_budget: int = 3_000_000  # por projeto (entrada+saída), soma de todos os orquestradores
    local_token_budget_per_task: int = 600_000
    max_command_seconds: int = 900
    max_output_chars: int = 12_000
    max_file_bytes: int = 400_000
    max_deleted_files_per_task: int = 20
    max_attachment_bytes: int = 100 * 1024 * 1024  # anexo do usuário (foto, binário, documento)
    max_attachments_per_project: int = 40


@dataclass
class Orchestration:
    primary: str = "claude"
    secondary: str = "codex"
    fallback: str = "local"
    reviewer: str = "codex"
    autonomy: str = "supervisionado"  # manual | supervisionado | autonomo
    max_orchestrator_turns: int = 60


@dataclass
class Config:
    home: Path
    host: str = "127.0.0.1"
    port: int = DEFAULT_PORT
    projects_dir: Path = Path("~/projetos")
    endpoints: list[Endpoint] = field(default_factory=list)
    sandbox_mode: str = "same-user"  # same-user | sudo-user
    run_as: str = "agente"
    exec_wrapper: str = ""  # caminho do hx-run (modo sudo-user)
    command_policy: str = "padrao"  # restrito | padrao | livre
    limits: Limits = field(default_factory=Limits)
    orchestration: Orchestration = field(default_factory=Orchestration)
    pricing: dict[str, dict[str, float]] = field(default_factory=lambda: dict(DEFAULT_PRICING))
    allow_lan: bool = False  # nunca expõe a API fora do 127.0.0.1 sem pedido explícito
    nodes_enabled: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    # ---------------------------------------------------------------- caminhos
    @property
    def db_path(self) -> Path:
        return self.home / "hx.db"

    @property
    def logs_dir(self) -> Path:
        return self.home / "logs"

    @property
    def audit_jsonl(self) -> Path:
        return self.home / "logs" / "auditoria.jsonl"

    @property
    def token_path(self) -> Path:
        return self.home / "api-token"

    @property
    def scratch_dir(self) -> Path:
        return self.home / "rascunho"

    def ensure_dirs(self) -> None:
        dirs = [self.home, self.logs_dir, self.scratch_dir]
        if self.sandbox_mode != "sudo-user":  # no modo isolado a pasta de projetos é do agente
            dirs.append(self.projects_dir)
        for p in dirs:
            p.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.home, 0o700)
        except OSError:
            pass

    def api_token(self) -> str:
        """Token do painel/API/MCP. Criado na primeira execução, legível só pelo dono."""
        self.ensure_dirs()
        if self.token_path.exists():
            tok = self.token_path.read_text(encoding="utf-8").strip()
            if len(tok) >= 32:
                return tok
        tok = secrets.token_urlsafe(32)
        fd = os.open(self.token_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(tok + "\n")
        return tok


def _default_home() -> Path:
    env = os.environ.get("HX_HOME")
    if env:
        return Path(env).expanduser()
    return Path("~/.hx").expanduser()


def _endpoint_from(d: dict[str, Any]) -> Endpoint:
    known = {k: d[k] for k in Endpoint.__dataclass_fields__ if k in d}
    return Endpoint(**known)


def load_config(home: Path | None = None) -> Config:
    home = (home or _default_home()).expanduser()
    cfg = Config(home=home)
    cfg.projects_dir = Path(os.environ.get("HX_PROJECTS_DIR", "~/projetos")).expanduser()
    cfg.endpoints = [
        Endpoint(
            name="llamacpp",
            kind="llamacpp",
            base_url=os.environ.get("HX_MODEL_URL", "http://127.0.0.1:8090/v1"),
        )
    ]

    toml_path = home / "config.toml"
    if toml_path.exists():
        data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        srv = data.get("server", {})
        cfg.host = str(srv.get("host", cfg.host))
        cfg.port = int(srv.get("port", cfg.port))
        cfg.allow_lan = bool(srv.get("allow_lan", cfg.allow_lan))
        paths = data.get("paths", {})
        if "projects_dir" in paths:
            cfg.projects_dir = Path(paths["projects_dir"]).expanduser()
        if data.get("endpoints"):
            cfg.endpoints = [_endpoint_from(e) for e in data["endpoints"]]
        sb = data.get("sandbox", {})
        cfg.sandbox_mode = str(sb.get("mode", cfg.sandbox_mode))
        cfg.run_as = str(sb.get("run_as", cfg.run_as))
        cfg.exec_wrapper = str(sb.get("exec_wrapper", cfg.exec_wrapper))
        cfg.command_policy = str(sb.get("command_policy", cfg.command_policy))
        for k, v in data.get("limits", {}).items():
            if hasattr(cfg.limits, k):
                setattr(cfg.limits, k, type(getattr(cfg.limits, k))(v))
        for k, v in data.get("orchestration", {}).items():
            if hasattr(cfg.orchestration, k):
                setattr(cfg.orchestration, k, type(getattr(cfg.orchestration, k))(v))
        if data.get("pricing"):
            cfg.pricing.update(data["pricing"])
        cfg.nodes_enabled = bool(data.get("nodes", {}).get("enabled", False))
        cfg.extra = {k: v for k, v in data.items() if k not in {
            "server", "paths", "endpoints", "sandbox", "limits", "orchestration", "pricing", "nodes"}}

    # Variáveis de ambiente (testes, lançadores)
    if os.environ.get("HX_PORT"):
        cfg.port = int(os.environ["HX_PORT"])
    if os.environ.get("HX_SANDBOX_MODE"):
        cfg.sandbox_mode = os.environ["HX_SANDBOX_MODE"]

    # Segurança: só 127.0.0.1, a não ser que o config peça LAN explicitamente.
    if not cfg.allow_lan and cfg.host not in ("127.0.0.1", "localhost", "::1"):
        cfg.host = "127.0.0.1"
    return cfg
