"""Linha de comando do LLM-HX.

  hx serve                 inicia a plataforma (interface + API + MCP + motor)
  hx mcp-config            mostra como ligar Claude Code / Codex / OpenCode ao MCP
  hx doctor                verifica o ambiente (Linux) e o servidor de modelos
  hx status                estado da plataforma em execução
  hx parar                 PARADA DE EMERGÊNCIA (derruba agentes e orquestradores)
  hx retomar               sai da pausa/parada
  hx token                 mostra o token da interface/MCP
  hx bench ...             benchmarks (ver hx bench --help)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys

import httpx

from . import __version__
from .config import load_config


def _api(cfg, method: str, path: str, payload: dict | None = None) -> dict:
    url = f"http://127.0.0.1:{cfg.port}{path}"
    r = httpx.request(method, url, json=payload, timeout=30, trust_env=False,
                      headers={"Authorization": f"Bearer {cfg.api_token()}"})
    try:
        return r.json()
    except ValueError:
        return {"status": r.status_code, "texto": r.text[:500]}


def cmd_serve(args) -> int:
    import logging

    import uvicorn

    from .server.app import create_app
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpx2", "mcp", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    cfg = load_config()
    if args.port:
        cfg.port = args.port
    app, plat = create_app(cfg)
    print(f"LLM-HX {__version__} em http://127.0.0.1:{cfg.port}  (dados: {cfg.home})", flush=True)
    print(f"Abra: http://127.0.0.1:{cfg.port}/#t={plat.token}", flush=True)
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="warning", proxy_headers=False,
                server_header=False, date_header=False)
    return 0


def cmd_mcp_config(args) -> int:
    cfg = load_config()
    tok = cfg.api_token()
    url = f"http://127.0.0.1:{cfg.port}/mcp"
    print("# Claude Code (Windows ou Linux) — registra o servidor para o seu usuário:")
    print(f'claude mcp add --scope user --transport http hx {url} --header "Authorization: Bearer {tok}"\n')
    print("# Codex — acrescente ao ~/.codex/config.toml (Windows: %USERPROFILE%\\.codex\\config.toml):")
    print(f'[mcp_servers.hx]\nurl = "{url}"\nbearer_token_env_var = "HX_MCP_TOKEN"\ntool_timeout_sec = 300\n')
    print(f"# e defina a variável de ambiente HX_MCP_TOKEN={tok}\n")
    print("# OpenCode — dentro de opencode.json:")
    print(json.dumps({"mcp": {"hx": {"type": "remote", "url": url, "enabled": True,
                                     "headers": {"Authorization": f"Bearer {tok}"}}}}, indent=2))
    return 0


def cmd_doctor(args) -> int:
    cfg = load_config()
    from .llm.client import ChatClient
    out = {"versao": __version__, "python": sys.version.split()[0], "home": str(cfg.home),
           "projetos": str(cfg.projects_dir), "sandbox": cfg.sandbox_mode, "programas": {}}
    for b in ("git", "opencode", "claude", "codex", "node", "nvidia-smi", "sudo"):
        out["programas"][b] = shutil.which(b) or "(não encontrado)"

    async def models():
        res = {}
        for ep in cfg.endpoints:
            c = ChatClient(ep.base_url, ep.api_key)
            try:
                res[ep.name] = {"url": ep.base_url, "ok": await c.health(),
                                "modelos": await c.list_models() if await c.health() else []}
            except Exception as exc:  # noqa: BLE001
                res[ep.name] = {"url": ep.base_url, "ok": False, "erro": str(exc)}
            finally:
                await c.aclose()
        return res
    out["servidores_de_modelo"] = asyncio.run(models())
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["bench"]:  # as opções do bench são dele (o argparse principal não as conhece)
        from .bench.cli import main as bench_main
        return bench_main(argv[1:])
    p = argparse.ArgumentParser(prog="hx", description="LLM-HX — orquestração híbrida (nuvem planeja, local executa)")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("serve", help="inicia a plataforma")
    s.add_argument("--port", type=int, default=0)
    sub.add_parser("mcp-config", help="instruções para ligar os orquestradores ao MCP")
    sub.add_parser("doctor", help="verifica o ambiente")
    sub.add_parser("status", help="estado da plataforma")
    sub.add_parser("parar", help="parada de emergência")
    sub.add_parser("retomar", help="retomar execução")
    sub.add_parser("token", help="mostra o token de acesso")
    b = sub.add_parser("bench", help="benchmarks")
    b.add_argument("rest", nargs=argparse.REMAINDER)
    args = p.parse_args(argv)
    cfg = load_config()
    if args.cmd == "serve":
        return cmd_serve(args)
    if args.cmd == "mcp-config":
        return cmd_mcp_config(args)
    if args.cmd == "doctor":
        return cmd_doctor(args)
    if args.cmd == "status":
        print(json.dumps(_api(cfg, "GET", "/api/status"), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "parar":
        print(json.dumps(_api(cfg, "POST", "/api/control/emergency"), ensure_ascii=False))
        return 0
    if args.cmd == "retomar":
        print(json.dumps(_api(cfg, "POST", "/api/control/resume"), ensure_ascii=False))
        return 0
    if args.cmd == "token":
        print(cfg.api_token())
        return 0
    if args.cmd == "bench":
        from .bench.cli import main as bench_main
        return bench_main(args.rest)
    p.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
