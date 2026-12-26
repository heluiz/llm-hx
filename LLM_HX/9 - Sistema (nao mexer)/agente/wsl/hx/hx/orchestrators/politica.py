"""Uso da nuvem por política (ADR-008): quem começa, se a nuvem entra e quanto ela pode gastar.
Todos os caminhos que levam à nuvem perguntam aqui."""

from __future__ import annotations

import time

from ..security.redact import level_rank

# cadeia = a nuvem entra na cadeia do pedido (e pode revisar e receber escalada);
# resgate = a nuvem pode destravar tarefa parada; fator = fatia do orçamento de tokens do projeto
MODOS: dict[str, dict] = {
    "so_local": {"nome": "Só no computador", "cadeia": False, "resgate": False, "fator": 0.0,
                 "frase": "Nada vai para a nuvem e o projeto não aparece para o Claude nem o Codex."},
    "economico": {"nome": "Econômico", "cadeia": False, "resgate": True, "fator": 0.1,
                  "frase": "Trabalha no computador; a nuvem só destrava tarefa que falhou."},
    "local_contingencia": {"nome": "Computador, nuvem de reserva", "cadeia": True, "resgate": True, "fator": 1.0,
                           "frase": "Começa no computador; a nuvem ajuda se ele falhar."},
    "hibrido": {"nome": "Híbrido", "cadeia": True, "resgate": True, "fator": 1.0,
                "frase": "Pedido difícil começa na nuvem; o resto, no computador."},
    "nuvem_primeiro": {"nome": "Nuvem primeiro", "cadeia": True, "resgate": True, "fator": 1.0,
                       "frase": "A nuvem planeja e revisa; o computador executa."},
}
AUTOMATICO = "automatico"
# falam com a plataforma pelo MCP: não servem a um pedido que precisa ficar só no computador
VIA_MCP = ("claude", "codex", "opencode")
TETO_DIA = 3_000_000


def privado(projeto: dict | None) -> bool:
    return level_rank((projeto or {}).get("classification", "interno")) >= level_rank("sensivel")


def escolhido(store, projeto: dict | None) -> str:
    """O modo que o usuário escolheu (no projeto ou no geral). Vazio = automático."""
    for chave in ([f"nuvem.modo:{projeto['id']}"] if projeto else []) + ["nuvem.modo"]:
        v = store.get_setting(chave, "")
        if v in MODOS:
            return v
    return ""


def so_local(store, projeto: dict | None) -> bool:
    return privado(projeto) or escolhido(store, projeto) == "so_local"


def modo(store, projeto: dict | None, roles: dict[str, str], fontes: dict[str, str]) -> str:
    if so_local(store, projeto):
        return "so_local"
    v = escolhido(store, projeto)
    if v:
        return v
    return "local_contingencia" if fontes.get(roles.get("primary", ""), "cloud") == "local" else "nuvem_primeiro"


def resgate(store, projeto: dict, m: str) -> bool:
    """Tarefa parada pode ir à nuvem? Com o principal local, só se o usuário escolheu um modo."""
    return MODOS[m]["resgate"] and bool(escolhido(store, projeto) or m == "nuvem_primeiro")


def cadeia(m: str, primeiro: str, roles: dict[str, str], fontes: dict[str, str], complexidade: int,
           pedido_local: bool) -> list[str]:
    base: list[str] = []
    for s in (primeiro, roles.get("primary"), roles.get("secondary"), roles.get("fallback")):
        if s in fontes and s not in base:
            base.append(s)
    if pedido_local or m == "so_local":
        return [x for x in base if fontes[x] == "local" and x not in VIA_MCP] or ["local"]
    if not MODOS[m]["cadeia"]:
        return [x for x in base if fontes[x] == "local"] or ["local"]
    if primeiro in fontes:  # escolha do pedido continua na frente
        return base
    if m == "hibrido":
        m = "nuvem_primeiro" if complexidade >= 4 else "local_contingencia"
    quer = "cloud" if m == "nuvem_primeiro" else "local"
    if base and fontes[base[0]] == quer:
        return base
    i = next((x for x in base if fontes[x] == quer), "claude" if quer == "cloud" else "local")
    return [i] + [x for x in base if x != i] if i in fontes else base


def orcamento(store, limites, projeto_id: str, m: str) -> str:
    """Vazio se ainda há orçamento; senão, o motivo."""
    if store.cloud_tokens_used(projeto_id) >= limites.cloud_token_budget * MODOS[m]["fator"]:
        return "orçamento de tokens da nuvem do projeto esgotado"
    meia_noite = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    hoje = store.one("SELECT COALESCE(SUM(input_tokens+output_tokens),0) t FROM usage WHERE source='cloud' AND ts>=?",
                     (meia_noite,))["t"]
    if hoje >= int(store.get_setting("cloud_token_budget_day", TETO_DIA)):
        return "teto diário de tokens da nuvem atingido"
    return ""
