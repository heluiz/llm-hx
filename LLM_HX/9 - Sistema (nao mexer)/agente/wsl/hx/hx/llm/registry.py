"""Catálogo de modelos: descobre o que cada servidor oferece, mede saúde, controla
concorrência (uma GPU de 8 GB atende um pedido por vez) e guarda o histórico de
desempenho que o roteador usa para escolher modelos."""

from __future__ import annotations

import asyncio
import re
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable

from ..config import Config, Endpoint
from ..events import EventBus
from ..store import Store
from .client import ChatClient, ModelError

# Conhecimento prévio (antes de qualquer medição). Notas de 0 a 1 são só ponto de
# partida: o histórico real de sucesso/falha substitui estes valores com o uso.
_PRIORS: list[tuple[re.Pattern[str], dict[str, Any]]] = [
    (re.compile(r"qwen4[-_.]?35b.*(heretic|abliterat|uncensored)", re.I),
     {"family": "Qwen4 35B-A3B Heretic (sem censura)", "tools": 0.75, "code": 0.8, "reason": 0.75}),
    (re.compile(r"qwen4[-_.]?35b", re.I), {"family": "Qwen4 35B-A3B (MoE)", "tools": 0.85, "code": 0.85, "reason": 0.8}),
    (re.compile(r"qwen4[-_.]?27b", re.I), {"family": "Qwen4 27B", "tools": 0.85, "code": 0.85, "reason": 0.8}),
    (re.compile(r"qwen3\.[5-9][-_.]?35b|qwen36|qwen38", re.I), {"family": "Qwen3.x 35B-A3B (MoE)", "tools": 0.8, "code": 0.8, "reason": 0.75}),
    (re.compile(r"qwen3[-_.]?coder", re.I), {"family": "Qwen3-Coder", "tools": 0.75, "code": 0.8, "reason": 0.6}),
    (re.compile(r"gpt[-_.]?oss", re.I), {"family": "GPT-OSS", "tools": 0.75, "code": 0.7, "reason": 0.75}),
    (re.compile(r"gemma[-_.]?4", re.I), {"family": "Gemma 4", "tools": 0.7, "code": 0.65, "reason": 0.65}),
    (re.compile(r"devstral", re.I), {"family": "Devstral", "tools": 0.75, "code": 0.75, "reason": 0.6}),
    (re.compile(r"glm", re.I), {"family": "GLM", "tools": 0.75, "code": 0.75, "reason": 0.7}),
    (re.compile(r"(0\.[5-9]|1\.?[5-7]?|2|3|4)b\b", re.I), {"family": "pequeno (<=4B)", "tools": 0.45, "code": 0.35, "reason": 0.3}),
]
_DEFAULT_PRIOR = {"family": "desconhecido", "tools": 0.6, "code": 0.6, "reason": 0.55}


def prior_for(model_id: str) -> dict[str, Any]:
    for rx, prof in _PRIORS:
        if rx.search(model_id):
            return dict(prof)
    return dict(_DEFAULT_PRIOR)


@dataclass
class ModelInfo:
    id: str
    endpoint: str
    status: str = "desconhecido"  # carregado | disponivel | descarregado | offline
    context: int = 0
    prior: dict[str, Any] = field(default_factory=dict)
    perf: dict[str, Any] = field(default_factory=dict)
    vision: bool = False  # o servidor carregou o leitor de imagens (mmproj): aceita imagens

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "endpoint": self.endpoint, "status": self.status, "context": self.context,
                "prior": self.prior, "perf": self.perf, "vision": self.vision}


HostAction = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


class ModelRegistry:
    def __init__(self, cfg: Config, store: Store, bus: EventBus):
        self.cfg = cfg
        self.store = store
        self.bus = bus
        self.clients: dict[str, ChatClient] = {}
        self.slots: dict[str, asyncio.Semaphore] = {}
        self.models: dict[str, ModelInfo] = {}
        self.health: dict[str, dict[str, Any]] = {}
        self.host_action: HostAction | None = None  # ligado pela ponte com o Windows
        self._ready = (False, 0.0)
        self._refreshed = 0.0
        for ep in cfg.endpoints:
            self._add_endpoint(ep)

    async def ready(self, max_age: float = 10.0) -> bool:
        """Algum servidor de modelo responde agora? (cache curto; usado pelo agendador para não
        gastar tentativas quando o servidor está desligado — ex.: pausa do pregão ou PAUSADO)"""
        prev_ok, ts = self._ready
        if time.monotonic() - ts < max_age:
            return prev_ok
        ok = False
        for ep in self.cfg.endpoints:
            if not ep.enabled or ep.name not in self.clients:
                continue
            try:
                if await self.clients[ep.name].health():
                    ok = True
                    break
            except Exception:  # noqa: BLE001
                continue
        self._ready = (ok, time.monotonic())
        # o servidor voltou (ou subiu depois da plataforma, ou trocou de modelo pelo 1-LIGAR-SERVIDOR): relê a
        # lista. Sem isso o motor seguia com o nome e o perfil do modelo anterior — e as variáveis de raciocínio
        # de um Qwen 3.x derrubam o molde do Qwen4. Com o servidor no ar, relê também a cada minuto.
        if ok and (not self.models or not prev_ok or time.monotonic() - self._refreshed > 60):
            try:
                await self.refresh()
            except Exception:  # noqa: BLE001
                pass
        return ok

    def _add_endpoint(self, ep: Endpoint) -> None:
        self.clients[ep.name] = ChatClient(ep.base_url, ep.api_key)
        self.slots[ep.name] = asyncio.Semaphore(max(1, ep.max_concurrency))

    def endpoint(self, name: str) -> Endpoint | None:
        return next((e for e in self.cfg.endpoints if e.name == name), None)

    async def aclose(self) -> None:
        for c in self.clients.values():
            await c.aclose()

    # ------------------------------------------------------------------ descoberta
    async def refresh(self) -> list[dict[str, Any]]:
        found: dict[str, ModelInfo] = {}
        for ep in self.cfg.endpoints:
            if not ep.enabled:
                continue
            cli = self.clients[ep.name]
            t0 = time.monotonic()
            ok = await cli.health()
            info: dict[str, Any] = {"ok": ok, "latency_ms": round((time.monotonic() - t0) * 1000), "kind": ep.kind,
                                    "base_url": ep.base_url, "checked_at": time.time()}
            if ok:
                ctx = 0
                vision = False
                vision_by_model: dict[str, bool] = {}
                router_status: dict[str, str] = {}
                if ep.kind == "llamacpp":
                    try:
                        props = await cli.get_json("/props")
                        ctx = int((props.get("default_generation_settings") or {}).get("n_ctx") or props.get("n_ctx") or 0)
                        info["build"] = props.get("build_info", "")
                        vision = bool((props.get("modalities") or {}).get("vision"))
                    except Exception:  # noqa: BLE001 — /props não existe em modo roteador
                        pass
                    try:
                        data = await cli.get_json("/models")
                        for m in data.get("data", []):
                            st = m.get("status")
                            if isinstance(st, dict):
                                st = st.get("value")
                            if st:
                                router_status[m.get("id", "")] = str(st)
                            mods = (m.get("architecture") or {}).get("input_modalities")
                            if isinstance(mods, list):
                                vision_by_model[m.get("id", "")] = "image" in mods
                        info["router_mode"] = bool(router_status)
                    except Exception:  # noqa: BLE001
                        pass
                try:
                    ids = await cli.list_models()
                except ModelError as exc:
                    ids = []
                    info["error"] = str(exc)
                for mid in ids:
                    st = router_status.get(mid, "carregado" if not router_status else "descarregado")
                    st = {"loaded": "carregado", "unloaded": "descarregado", "loading": "carregando"}.get(st, st)
                    found[mid] = ModelInfo(mid, ep.name, st, ctx, prior_for(mid), self.perf(mid),
                                           vision=vision_by_model.get(mid, vision))
            self.health[ep.name] = info
        self.models = found
        self._refreshed = time.monotonic()
        return [m.as_dict() for m in found.values()]

    def list(self) -> list[dict[str, Any]]:
        return [m.as_dict() for m in self.models.values()]

    async def wait_ready(self, cancel: asyncio.Event | None = None, max_wait_s: float = 12 * 3600,
                         poll_s: float = 20.0) -> bool:
        """Espera o servidor do modelo voltar (pausa do pregão, PAUSADO, janela fechada, troca de modelo).
        True quando ele responde; False se cancelaram ou passou de max_wait_s."""
        end = time.monotonic() + max_wait_s
        while True:
            if await self.ready(max_age=0):
                return True
            if time.monotonic() >= end or (cancel is not None and cancel.is_set()):
                return False
            if cancel is None:
                await asyncio.sleep(poll_s)
                continue
            try:
                await asyncio.wait_for(cancel.wait(), timeout=poll_s)
            except asyncio.TimeoutError:
                pass

    def resolve(self, model: str | None) -> tuple[str, str]:
        """(endpoint, modelo) para um pedido. Sem modelo: o padrão do primeiro servidor saudável."""
        if model and model in self.models:
            return self.models[model].endpoint, model
        if model and ":" in model:  # "endpoint:modelo"
            ep, mid = model.split(":", 1)
            if ep in self.clients:
                return ep, mid
        for ep in self.cfg.endpoints:
            if not ep.enabled or not self.health.get(ep.name, {}).get("ok", True):
                continue
            if ep.default_model:
                return ep.name, ep.default_model
            loaded = [m for m in self.models.values() if m.endpoint == ep.name and m.status == "carregado"]
            if loaded:
                return ep.name, loaded[0].id
            any_m = [m for m in self.models.values() if m.endpoint == ep.name]
            if any_m:
                return ep.name, any_m[0].id
        if model:
            return self.cfg.endpoints[0].name, model
        raise ModelError("nenhum modelo local disponível — o servidor de modelos está ligado?")

    def client(self, endpoint: str) -> ChatClient:
        return self.clients[endpoint]

    @asynccontextmanager
    async def slot(self, endpoint: str) -> AsyncIterator[None]:
        sem = self.slots.setdefault(endpoint, asyncio.Semaphore(1))
        async with sem:
            yield

    # ------------------------------------------------------------------ carga/descarga
    def _target(self, model: str) -> tuple[str, str]:
        """Servidor + nome exato pedido (sem trocar por um modelo padrão)."""
        if model in self.models:
            return self.models[model].endpoint, model
        if ":" in model and model.split(":", 1)[0] in self.clients:
            ep, mid = model.split(":", 1)
            return ep, mid
        return self.cfg.endpoints[0].name, model

    async def load(self, model: str) -> dict[str, Any]:
        ep_name, mid = self._target(model)
        ep = self.endpoint(ep_name)
        cli = self.clients[ep_name]
        if ep and ep.kind == "llamacpp" and self.health.get(ep_name, {}).get("router_mode"):
            res = await cli.post_json("/models/load", {"model": mid})
        elif ep and ep.kind == "ollama":
            res = await cli.post_json("/api/generate", {"model": mid, "prompt": "", "keep_alive": "30m"})
        elif self.host_action is not None:
            res = await self.host_action("model.start", {"model": mid})
        else:
            raise ModelError("este servidor não troca modelo sozinho; use a ponte do Windows ou o modo roteador do llama.cpp")
        self.bus.publish("modelo", f"carregar {mid}", data={"endpoint": ep_name, "resposta": res})
        await self.refresh()
        return {"ok": True, "model": mid, "endpoint": ep_name}

    async def unload(self, model: str) -> dict[str, Any]:
        ep_name, mid = self._target(model)
        ep = self.endpoint(ep_name)
        cli = self.clients[ep_name]
        if ep and ep.kind == "llamacpp" and self.health.get(ep_name, {}).get("router_mode"):
            res = await cli.post_json("/models/unload", {"model": mid})
        elif ep and ep.kind == "ollama":
            res = await cli.post_json("/api/generate", {"model": mid, "prompt": "", "keep_alive": 0})
        elif self.host_action is not None:
            res = await self.host_action("model.stop", {"model": mid})
        else:
            raise ModelError("este servidor não descarrega modelo sozinho")
        self.bus.publish("modelo", f"descarregar {mid}", data={"endpoint": ep_name, "resposta": res})
        await self.refresh()
        return {"ok": True, "model": mid, "endpoint": ep_name}

    # ------------------------------------------------------------------ desempenho
    def perf(self, model: str) -> dict[str, Any]:
        return self.store.get_setting(f"perf:{model}", {}) or {}

    def record(self, model: str, specialty: str, ok: bool, seconds: float, out_tokens: int) -> None:
        """Média móvel por modelo e por especialidade (o roteador usa isto)."""
        p = self.perf(model)
        alpha = 0.3
        def ema(key: str, val: float) -> None:
            p[key] = round(val if key not in p else (1 - alpha) * p[key] + alpha * val, 4)
        ema("success", 1.0 if ok else 0.0)
        if seconds > 0 and out_tokens > 0:
            ema("tok_s", out_tokens / seconds)
        ema("seconds", seconds)
        p["runs"] = int(p.get("runs", 0)) + 1
        spec = p.setdefault("by_specialty", {}).setdefault(specialty, {})
        spec["success"] = round(1.0 if ok else 0.0 if "success" not in spec else (1 - alpha) * spec["success"] + alpha * (1.0 if ok else 0.0), 4)
        spec["runs"] = int(spec.get("runs", 0)) + 1
        self.store.set_setting(f"perf:{model}", p)
        if model in self.models:
            self.models[model].perf = p
