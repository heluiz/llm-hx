"""hx bench — roda os cenários C e D pela plataforma (que precisa estar aberta) e mostra o relatório.

    hx bench                                   C e D (D com Claude Code), as 3 tarefas pequenas
    hx bench --tarefas grandes --timeout 3600  as 3 tarefas grandes (o trabalho local pesa mais)
    hx bench --cenarios C --tarefas t1-texto   só o cenário local, uma tarefa
    hx bench --cenarios D --orquestrador codex
    hx bench --relatorio                       só imprime o relatório do que já foi medido

Os cenários A (Codex sozinho) e B (Claude Code sozinho) rodam no Windows, pelo atalho
"5-BENCHMARK..." (hx-bench.ps1), porque usam as assinaturas já logadas lá.
"""

from __future__ import annotations

import argparse
import json
import sys
import time

import httpx

from ..config import load_config


def _client(cfg) -> httpx.Client:
    return httpx.Client(base_url=f"http://127.0.0.1:{cfg.port}", trust_env=False, timeout=60,
                        headers={"Authorization": f"Bearer {cfg.api_token()}"})


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="hx bench", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cenarios", default="C,D", help="C, D ou C,D")
    p.add_argument("--orquestrador", default="claude", help="orquestrador do cenário D: claude | codex | opencode")
    p.add_argument("--tarefas", default="",
                   help="pequenas (padrão), grandes, todas ou ids separados por vírgula")
    p.add_argument("--timeout", type=float, default=2400, help="segundos por tarefa (padrão 2400)")
    p.add_argument("--relatorio", action="store_true", help="só mostra o relatório")
    p.add_argument("--json", action="store_true", help="relatório completo em JSON")
    a = p.parse_args(argv)
    cfg = load_config()
    try:
        with _client(cfg) as c:
            if not a.relatorio:
                payload = {"cenarios": [x.strip().upper() for x in a.cenarios.split(",") if x.strip()],
                           "orquestrador": a.orquestrador, "timeout_s": a.timeout,
                           "tarefas": [x.strip() for x in a.tarefas.split(",") if x.strip()] or None}
                r = c.post("/api/bench/run", json=payload)
                if r.status_code != 200:
                    print("erro:", r.json().get("erro", r.text), file=sys.stderr)
                    return 2
                job = r.json()
                print(f"benchmark {job['id']}: cenários {', '.join(job['cenarios'])} × {len(job['tarefas'])} tarefa(s)")
                last = None
                while True:
                    st = c.get("/api/bench/status").json()["job"]
                    if st.get("atual") != last and st.get("atual"):
                        last = st["atual"]
                        print(f"  executando {last} ...", flush=True)
                    if st.get("estado") != "executando":
                        print(f"  fim: {st.get('estado')} {st.get('erro') or ''}")
                        break
                    time.sleep(10)
            rep = c.get("/api/bench/report").json()
    except httpx.HTTPError as exc:
        print(f"a plataforma não respondeu em 127.0.0.1:{cfg.port} ({exc}). Abra o LLM-HX primeiro.", file=sys.stderr)
        return 3
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2, default=str))
    else:
        print(rep["markdown"])
        print("\nTokens e tempos são medidos; custos marcados como 'estimado' vêm da tabela de preços da configuração.")
    return 0
