"""Servidor OpenAI-compatível ROTEIRIZADO para testar o motor sem depender de um modelo.

Cada tarefa leva no título uma marca [cenario:nome]; o cenário recebe o prompt e quantas
respostas do assistente já existem na conversa e devolve a próxima ação:
    ("tool", nome, {args})   chamada de ferramenta
    ("text", "conteúdo")     resposta em texto
Os tokens informados em "usage" são contados de forma determinística (tamanho/4).
"""

from __future__ import annotations

import asyncio
import json
import re
import socket
import threading
import time
import uuid
from typing import Any, Callable

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

Action = tuple
Scenario = Callable[[str, int, list[dict[str, Any]]], Action]
MODEL_ID = "fake-coder"


class FakeModel:
    def __init__(self, scenarios: dict[str, Scenario], model_id: str = MODEL_ID, vision: bool = False,
                 reasoning: str = "", revisor: bool = True):
        self.revisor = revisor  # aprova a revisão do código citando uma linha real da entrega
        self.scenarios = scenarios
        self.requests: list[dict[str, Any]] = []
        self.server: uvicorn.Server | None = None
        self.port = 0
        self.reject_response_format = False  # simula servidor sem saída estruturada
        self.model_id = model_id
        self.vision = vision  # simula o llama-server com o leitor de imagens (mmproj)
        self.reasoning = reasoning  # devolve este raciocínio (reasoning_content) em cada resposta

    # ------------------------------------------------------------------ respostas
    def _answer(self, body: dict[str, Any]) -> dict[str, Any]:
        self.requests.append(body)
        msgs = body.get("messages") or []
        prompt = next((m.get("content") or "" for m in msgs if m.get("role") == "user"), "")
        if isinstance(prompt, list):  # pedido com imagem: o texto vem numa das partes
            prompt = " ".join(p.get("text", "") for p in prompt if isinstance(p, dict))
        m = re.search(r"\[cenario:([\w-]+)\]", prompt)
        name = m.group(1) if m else "padrao"
        step = sum(1 for x in msgs if x.get("role") == "assistant")
        review = re.search(r"### arquivo: ((?!test_).+)\n\s*(.+)", prompt.partition("## Entrega")[2])
        if self.revisor and review and "revisor" in str(msgs[0].get("content")):
            action: Action = ("text", json.dumps({"analise": "ok", "criterios": [
                {"criterio": "pedido", "trecho": review[2], "arquivo": review[1], "atende": True}]}))
        else:
            action = self.scenarios[name](prompt, step, msgs)
        delay = 0
        if action[0] == "devagar":  # ("devagar", segundos, ação)
            delay, action = action[1], action[2]
        if action[0] == "tool":
            message = {"role": "assistant", "content": None, "tool_calls": [{
                "id": f"call_{uuid.uuid4().hex[:8]}", "type": "function",
                "function": {"name": action[1], "arguments": json.dumps(action[2], ensure_ascii=False)}}]}
            finish = "tool_calls"
        elif action[0] in ("tool_raw", "tool_cortada"):
            # argumentos crus (JSON quebrado); "tool_cortada" = cortada no limite de tokens
            message = {"role": "assistant", "content": None, "tool_calls": [{
                "id": f"call_{uuid.uuid4().hex[:8]}", "type": "function",
                "function": {"name": action[1], "arguments": action[2]}}]}
            finish = "length" if action[0] == "tool_cortada" else "tool_calls"
        elif action[0] == "cortada":  # resposta cortada no limite de tokens (pensou demais)
            message = {"role": "assistant", "content": ""}
            finish = "length"
        else:
            message = {"role": "assistant", "content": action[1]}
            finish = "stop"
        if self.reasoning and action[0] != "cortada":
            message["reasoning_content"] = f"{self.reasoning} (passo {step})"
        prompt_tokens = len(json.dumps(msgs, ensure_ascii=False)) // 4
        return {"id": f"chatcmpl-{uuid.uuid4().hex[:8]}", "object": "chat.completion", "created": int(time.time()),
                "model": self.model_id, "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": 25,
                          "total_tokens": prompt_tokens + 25}, "_delay": delay}

    def app(self) -> Starlette:
        async def health(_: Request) -> JSONResponse:
            return JSONResponse({"status": "ok"})

        async def models(_: Request) -> JSONResponse:
            return JSONResponse({"object": "list", "data": [{"id": self.model_id, "object": "model"}]})

        async def props(_: Request) -> JSONResponse:
            return JSONResponse({"default_generation_settings": {"n_ctx": 32768}, "build_info": "fake",
                                 "modalities": {"vision": self.vision, "audio": False}})

        async def chat(request: Request) -> JSONResponse:
            body = await request.json()
            # como o llama-server: relê as chamadas antigas e recusa a conversa se uma tiver JSON quebrado
            for m in body.get("messages") or []:
                for tc in m.get("tool_calls") or []:
                    try:
                        json.loads((tc.get("function") or {}).get("arguments") or "{}")
                    except ValueError as exc:
                        self.requests.append(body)
                        return JSONResponse({"error": {"code": 500, "message": f"Failed to parse tool call arguments "
                                                                                f"as JSON: {exc}"}}, status_code=500)
            if self.reject_response_format and "response_format" in body:
                self.requests.append(body)
                return JSONResponse({"error": {"message": "response_format não suportado", "code": 400}}, status_code=400)
            answer = self._answer(body)
            delay = answer.pop("_delay", 0)
            if delay:
                await asyncio.sleep(delay)  # modelo "pensando" por muito tempo
            return JSONResponse(answer)

        return Starlette(routes=[Route("/health", health), Route("/v1/models", models), Route("/models", models),
                                 Route("/props", props), Route("/v1/chat/completions", chat, methods=["POST"])])

    # ------------------------------------------------------------------ servidor
    def start(self, port: int = 0) -> str:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))
        self.port = sock.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(self.app(), log_level="warning", lifespan="off"))
        threading.Thread(target=self.server.run, kwargs={"sockets": [sock]}, daemon=True).start()
        for _ in range(200):
            if self.server.started:
                break
            time.sleep(0.02)
        return f"http://127.0.0.1:{self.port}/v1"

    def stop(self) -> None:
        if self.server:
            self.server.should_exit = True


# ------------------------------------------------------------------ cenários prontos
def script(*steps: Action) -> Scenario:
    """Cenário linear: devolve os passos em ordem (o último se repete)."""
    def run(_prompt: str, step: int, _msgs: list) -> Action:
        return steps[min(step, len(steps) - 1)]
    return run


def by_attempt(first: Scenario, retry: Scenario, marker: str = "A verificação") -> Scenario:
    """Primeira tentativa usa `first`; quando o prompt traz o retorno da falha, usa `retry`."""
    def run(prompt: str, step: int, msgs: list) -> Action:
        return (retry if marker in prompt else first)(prompt, step, msgs)
    return run
