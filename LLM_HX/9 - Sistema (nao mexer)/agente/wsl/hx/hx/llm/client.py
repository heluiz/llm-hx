"""Cliente de chat compatível com a API da OpenAI (llama.cpp, Ollama, LM Studio, vLLM,
gateways). Inclui leitura tolerante de chamadas de ferramenta para modelos pequenos."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx


class ModelError(Exception):
    """Falha ao falar com o servidor de modelos."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    raw_arguments: str = ""
    parse_error: str = ""

    def history_json(self) -> str:
        """Argumentos para o histórico da conversa: sempre JSON válido. O llama-server relê as chamadas
        antigas a cada pedido e recusa a conversa inteira (erro 500 em todos os pedidos seguintes) se uma
        delas tiver JSON quebrado — por exemplo uma chamada cortada no limite de tokens no meio de uma
        repetição. O texto cru fica só no aviso de erro devolvido ao modelo."""
        return "{}" if self.parse_error else json.dumps(self.arguments, ensure_ascii=False)


@dataclass
class ChatResult:
    content: str
    tool_calls: list[ToolCall]
    finish_reason: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    model: str = ""
    timings: dict[str, Any] = field(default_factory=dict)
    reasoning: str = ""


# erro 500 que se repete igual a cada tentativa (pedido inválido, molde): repetir só atrasa
_DETERMINISTIC_500 = re.compile(r"Failed to parse|parse error|chat template|jinja|raise_exception|"
                                r"Conflicting thinking|Unexpected reasoning", re.I)

_TOOL_TAG = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
_FENCED = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def _loads_lenient(raw: str) -> tuple[dict[str, Any], str]:
    raw = (raw or "").strip()
    if not raw:
        return {}, ""
    try:
        v = json.loads(raw)
        return (v if isinstance(v, dict) else {"valor": v}), ""
    except json.JSONDecodeError as exc:
        # tentativas comuns: aspas simples, vírgula sobrando
        fixed = re.sub(r",\s*([}\]])", r"\1", raw)
        try:
            v = json.loads(fixed)
            return (v if isinstance(v, dict) else {"valor": v}), ""
        except json.JSONDecodeError:
            return {}, f"argumentos não são JSON válido: {exc}"


def parse_text_tool_calls(content: str, known: set[str]) -> list[ToolCall]:
    """Alguns modelos devolvem a chamada no texto (<tool_call>{...}</tool_call> ou bloco json)."""
    calls: list[ToolCall] = []
    for rx in (_TOOL_TAG, _FENCED):
        for m in rx.finditer(content or ""):
            obj, err = _loads_lenient(m.group(1))
            name = obj.get("name") or obj.get("tool") or obj.get("function")
            args = obj.get("arguments", obj.get("parameters", obj.get("args", {})))
            if isinstance(args, str):
                args, err = _loads_lenient(args)
            if isinstance(name, str) and name in known and isinstance(args, dict):
                calls.append(ToolCall(id=f"txt_{uuid.uuid4().hex[:8]}", name=name, arguments=args,
                                      raw_arguments=json.dumps(args, ensure_ascii=False), parse_error=err))
        if calls:
            break
    return calls


class ChatClient:
    def __init__(self, base_url: str, api_key: str = "local", timeout: float = 900.0, retries: int = 2):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or "local"
        self.timeout = timeout
        self.retries = retries
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10.0),
                                         headers={"Authorization": f"Bearer {self.api_key}"}, trust_env=False)

    async def aclose(self) -> None:
        await self._client.aclose()

    @property
    def root_url(self) -> str:
        """URL sem o /v1 (endpoints próprios do llama.cpp: /health, /props, /models...)."""
        return re.sub(r"/v1/?$", "", self.base_url)

    async def health(self) -> bool:
        for url in (self.root_url + "/health", self.base_url + "/models"):
            try:
                r = await self._client.get(url, timeout=5.0)
                if r.status_code == 200:
                    return True
            except httpx.HTTPError:
                continue
        return False

    async def list_models(self) -> list[str]:
        try:
            r = await self._client.get(self.base_url + "/models", timeout=10.0)
            r.raise_for_status()
            data = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ModelError(f"não consegui listar modelos em {self.base_url}: {exc}") from exc
        items = data.get("data") or data.get("models") or []
        out = []
        for it in items:
            mid = it.get("id") or it.get("name") or it.get("model")
            if mid and mid not in out:
                out.append(mid)
        return out

    async def get_json(self, path: str) -> Any:
        r = await self._client.get(self.root_url + path, timeout=10.0)
        r.raise_for_status()
        return r.json()

    async def post_json(self, path: str, payload: dict[str, Any], timeout: float = 600.0) -> Any:
        r = await self._client.post(self.root_url + path, json=payload, timeout=timeout)
        r.raise_for_status()
        return r.json() if r.content else {}

    async def chat(self, model: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None,
                   temperature: float | None = None, max_tokens: int | None = None,
                   extra: dict[str, Any] | None = None, tool_choice: str | None = None) -> ChatResult:
        payload: dict[str, Any] = {"model": model, "messages": messages, "stream": False}
        if tools:
            payload["tools"] = tools
            if tool_choice:
                payload["tool_choice"] = tool_choice
        if temperature is not None:
            payload["temperature"] = temperature
        if max_tokens:
            payload["max_tokens"] = max_tokens
        if extra:
            payload.update(extra)
        last_exc: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                r = await self._client.post(self.base_url + "/chat/completions", json=payload)
                if r.status_code >= 500 and attempt < self.retries and not _DETERMINISTIC_500.search(r.text[:2000]):
                    last_exc = ModelError(f"HTTP {r.status_code}: {r.text[:300]}")
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                if r.status_code >= 400:
                    raise ModelError(f"HTTP {r.status_code}: {r.text[:500]}")
                return self._parse(r.json(), {t["function"]["name"] for t in tools or []})
            except httpx.TransportError as exc:  # inclui ReadError: servidor morto no meio da resposta
                last_exc = exc
                if attempt < self.retries:
                    await asyncio.sleep(3 * (attempt + 1))
                    continue
        raise ModelError(f"servidor de modelos não respondeu ({self.base_url}): {last_exc or type(last_exc).__name__}")

    @staticmethod
    def _parse(data: dict[str, Any], known_tools: set[str]) -> ChatResult:
        try:
            choice = data["choices"][0]
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelError(f"resposta inesperada do servidor: {str(data)[:300]}") from exc
        msg = choice.get("message") or {}
        content = msg.get("content") or ""
        if isinstance(content, list):  # alguns servidores mandam partes
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        calls: list[ToolCall] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            raw = fn.get("arguments") or ""
            if isinstance(raw, dict):
                args, err, raw_s = raw, "", json.dumps(raw, ensure_ascii=False)
            else:
                args, err = _loads_lenient(raw)
                raw_s = raw
            calls.append(ToolCall(id=tc.get("id") or f"call_{uuid.uuid4().hex[:8]}", name=fn.get("name", ""),
                                  arguments=args, raw_arguments=raw_s, parse_error=err))
        if not calls and known_tools:
            calls = parse_text_tool_calls(content, known_tools)
        usage = data.get("usage") or {}
        details = usage.get("prompt_tokens_details") or {}
        return ChatResult(
            content=content,
            tool_calls=calls,
            finish_reason=choice.get("finish_reason") or "",
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            cached_tokens=int(details.get("cached_tokens") or 0),
            model=data.get("model", ""),
            timings=data.get("timings") or {},
            reasoning=msg.get("reasoning_content") or "",
        )
