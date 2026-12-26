"""Orquestradores sem CLI:
  - LocalOrchestrator: o próprio modelo local planeja (JSON) e o ciclo é conduzido por
    código (planejar -> delegar -> esperar -> revisar pelos testes -> corrigir -> consolidar).
    Robusto mesmo com modelos pequenos; é a contingência quando a nuvem acaba.
  - ToolLoopOrchestrator: qualquer API compatível com OpenAI (inclusive gateways) com
    chamada de ferramentas sobre as mesmas ferramentas hx_* do MCP.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

from ..agents.native import NUDGE_CUT, NUDGE_CUT_TOOL, compact
from ..agents.tools import image_part
from ..engine.verify import run_verification
from ..llm.client import ChatClient, ModelError
from ..llm.profiles import model_profile
from ..store import DONE, FINAL_STATES, PENDING, REVIEW
from ..tools_api import ORCHESTRATOR_GUIDE, HxTools, call_tool, openai_tool_schemas
from .base import OrchResult, Orchestrator

PLAN = """Você planeja trabalho para agentes de programação que rodam num modelo local pequeno.
Responda SOMENTE com JSON, sem texto fora dele, no formato:
{{"tarefas": [{{"key": "t1", "title": "...", "spec": "...", "acceptance": "...", "depends_on": [], "specialty": "programacao"}}]}}
Regras:
- use o MENOR número de tarefas que resolve o pedido (no máximo {max_tasks}); um pedido simples é UMA tarefa;
- nunca crie tarefas que o pedido não pediu (README, requirements, "verificar se está pronto"...);
- cada tarefa já escreve e roda os testes do que ela faz: não crie tarefa só para rodar testes;
- "spec" diz exatamente quais arquivos criar/alterar e o comportamento esperado;
- só para pedidos grandes, num projeto ainda sem testes, a primeira tarefa cria os testes e um verificar.sh;
- se o estado traz "anexos" (arquivos de referência do usuário), cite na spec o anexos/... que a tarefa deve usar;
- specialty ∈ programacao, testes, frontend, backend, banco_de_dados, documentacao, devops, ciberseguranca.

Pedido do usuário:
{request}

Estado atual do projeto (JSON):
{snapshot}
"""


SPECIALTIES = ["programacao", "testes", "frontend", "backend", "banco_de_dados", "documentacao", "devops",
               "ciberseguranca"]


def plan_schema(max_tasks: int) -> dict[str, Any]:
    """Esquema do plano: o llama.cpp transforma em gramática e o modelo só consegue gerar JSON válido."""
    item = {"type": "object", "properties": {
        "key": {"type": "string"}, "title": {"type": "string"}, "spec": {"type": "string"},
        "acceptance": {"type": "string"}, "depends_on": {"type": "array", "items": {"type": "string"}},
        "specialty": {"type": "string", "enum": SPECIALTIES}}, "required": ["key", "title", "spec", "specialty"]}
    return {"type": "object", "properties": {"tarefas": {"type": "array", "minItems": 1, "maxItems": max_tasks,
                                                        "items": item}}, "required": ["tarefas"]}


def plan_extra(max_tasks: int) -> dict[str, Any]:
    # sem "pensar em voz alta" (o plano é só JSON) e com a saída presa ao esquema
    return {"chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "plano", "schema": plan_schema(max_tasks)}}}


_ONLY_CHECK = re.compile(r"^\s*(executar|rodar|run|roda|execute|verificar|verifique|conferir|validar)\b"
                         r"(?!.*\b(cri|implement|corrig|adicion|escrev|alter)\w*)", re.I)


def prune_plan(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tira tarefas que só rodam testes/verificam (o motor já testa depois de CADA tarefa) — modelos
    pequenos costumam encher o plano delas. Ajusta as dependências que apontavam para elas."""
    keep = [t for t in tasks if not _ONLY_CHECK.search(str(t.get("title", "")))]
    if not keep:
        return tasks
    removed = {t.get("key") for t in tasks} - {t.get("key") for t in keep}
    for t in keep:
        t["depends_on"] = [d for d in (t.get("depends_on") or []) if d not in removed]
    return keep


def parse_plan(text: str) -> list[dict[str, Any]]:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return []
    raw = m.group(0)
    for candidate in (raw, re.sub(r",\s*([}\]])", r"\1", raw)):
        try:
            data = json.loads(candidate)
            tasks = data.get("tarefas") or data.get("tasks") or []
            out = []
            for i, t in enumerate(tasks):
                if isinstance(t, dict) and t.get("title"):
                    t.setdefault("key", f"t{i + 1}")
                    t["depends_on"] = [d for d in (t.get("depends_on") or []) if isinstance(d, str)]
                    out.append(t)
            return out
        except ValueError:
            continue
    return []


PROOF_WORDS = {"testes": "testes do projeto passaram", "testes_independentes": "testes criados pelo pedido passaram",
               "revisada": "revisada, sem testes", "nenhuma": "sem prova ainda"}


def _proof(task: dict[str, Any]) -> str:
    try:
        level = (json.loads(task.get("result") or "{}").get("evidencia") or {}).get("nivel", "")
    except ValueError:
        level = ""
    return PROOF_WORDS.get(level, "sem prova ainda")


WAITING_MSG = ("o servidor do modelo local saiu do ar (pausa do pregão, PAUSADO ou janela fechada): "
               "esperando ele voltar para continuar de onde parou")


async def local_available(reg: Any, check: Any = None) -> tuple[bool, str]:
    """Disponibilidade de um orquestrador que roda no modelo local. Com o servidor desligado de propósito
    (pausa do pregão, PAUSADO) ele continua "disponível": o pedido espera o servidor voltar, como as tarefas."""
    up = await reg.ready()
    try:
        ep, model = reg.resolve(None)
    except ModelError as exc:
        if not up:
            return True, "servidor do modelo local desligado agora: o pedido espera ele voltar"
        return False, str(exc)
    bad = check(model) if check else ""
    if bad:
        return False, bad
    if not up:
        return True, f"{model}: servidor desligado agora (o pedido espera ele voltar)"
    return True, f"{model} @ {ep}"


class LocalOrchestrator(Orchestrator):
    id = "local"
    name = "Modelo local"
    source = "local"

    def __init__(self, tools: HxTools, max_tasks: int = 6):
        self.tools = tools
        self.max_tasks = max_tasks

    async def available(self) -> tuple[bool, str]:
        return await local_available(self.tools.engine.registry)

    async def run(self, prompt, *, project, session_id="", cancel=None, on_line=None, timeout=3600, max_turns=60):
        emit = on_line or (lambda s: None)
        if project is None:
            return OrchResult(status="erro", error="o orquestrador local precisa de um projeto")
        engine = self.tools.engine
        reg = engine.registry
        ep, model = reg.resolve(None)
        client = reg.client(ep)
        snap = json.dumps(engine.snapshot(project["id"], 6000), ensure_ascii=False)
        r = OrchResult(status="ok")
        emit(f"planejando com {model}…")
        tasks: list[dict[str, Any]] = []
        constrained = True
        attempt = 0
        while attempt < 3:
            msgs = [{"role": "user", "content": PLAN.format(max_tasks=self.max_tasks, request=prompt, snapshot=snap)}]
            try:
                async with reg.slot(ep):
                    # 4096: planos com 6 tarefas e specs detalhadas passavam de 2000 tokens (JSON cortado)
                    out = await client.chat(model, msgs, temperature=0.2, max_tokens=4096,
                                            extra=plan_extra(self.max_tasks) if constrained else None)
            except ModelError as exc:
                if not await reg.ready(max_age=0):
                    # o servidor sumiu (pausa do pregão às 9h, PAUSADO): não é falta de saída estruturada
                    emit(WAITING_MSG)
                    if await reg.wait_ready(cancel):
                        emit("servidor de volta: planejando")
                        continue
                    if cancel is not None and cancel.is_set():
                        return OrchResult(status="cancelado")
                    return OrchResult(status="indisponivel", error=str(exc))
                if constrained and attempt == 0:
                    constrained = False  # servidor sem suporte a esquema/gramática: tenta do jeito simples
                    emit("servidor sem saída estruturada; planejando sem esquema")
                    attempt += 1
                    continue
                return OrchResult(status="indisponivel", error=str(exc))
            attempt += 1
            r.input_tokens += out.prompt_tokens
            r.output_tokens += out.completion_tokens
            tasks = prune_plan(parse_plan(out.content))
            if tasks:
                break
            emit("plano inválido; pedindo de novo")
        if not tasks:
            tasks = [{"key": "t1", "title": prompt[:120], "spec": prompt, "specialty": "auto"}]
            emit("sem plano estruturado: uma tarefa única com o pedido inteiro")
        created = await self.tools.create_tasks(project["id"], tasks[: self.max_tasks], by="orquestrador:local")
        ids = [c["id"] for c in created["criadas"]]
        emit(f"{len(ids)} tarefa(s) delegada(s) aos agentes locais")
        deadline = time.monotonic() + timeout
        retried: set[str] = set()
        last = time.monotonic()
        while time.monotonic() < deadline:
            if cancel is not None and cancel.is_set():
                r.status = "cancelado"
                return r
            now = time.monotonic()
            if not await reg.ready():
                deadline += now - last  # servidor desligado (pausa do pregão): o tempo parado não conta
            last = now
            def stuck(tid: str) -> bool:
                """Nada mais a fazer neste ciclo: terminou, ficou sem prova ou espera quem ficou."""
                t = engine.store.get_task(tid) or {}
                if t.get("status") in FINAL_STATES or t.get("review_status") in ("sem_evidencia", "precisa_humano"):
                    return True
                return t.get("status") == PENDING and any(
                    (engine.store.get_task(d) or {}).get("status") != DONE and stuck(d) for d in t["depends_on"])

            open_ids = [i for i in ids if not stuck(i)
                        and (engine.store.get_task(i) or {}).get("status") != REVIEW]
            if open_ids:
                await self.tools.wait(open_ids, 60, "any")
            await asyncio.sleep(0.5)
            pending = False
            for tid in ids:
                t = engine.store.get_task(tid)
                if not t or stuck(tid):
                    continue
                if t["status"] == REVIEW and not t.get("result"):
                    # nenhum agente executou (por exemplo, uma tarefa escalada): aprovar daria por feito o que
                    # ninguém fez. Ela volta para os agentes locais; se insistir, a revisão bloqueia depois de 3
                    # recusas e a pendência fica visível no Kanban
                    engine.review(tid, False, "Nenhum agente executou esta tarefa e não há orquestrador na nuvem "
                                  "neste ciclo: faça-a com os agentes locais.", by="orquestrador:local")
                    emit(f"devolvida aos agentes locais (ninguém tinha executado): {t['title']}")
                    pending = True
                elif t["status"] == REVIEW:
                    res = await self.tools.task_result(tid)
                    v = res.get("verificacao") or {}
                    if v.get("passou") is False and tid not in retried:
                        retried.add(tid)
                        engine.review(tid, False, "Os testes falharam:\n" + str(v.get("fim_da_saida", ""))[-2000:],
                                      by="orquestrador:local")
                        emit(f"correção pedida: {t['title']}")
                        pending = True
                    else:
                        engine.review(tid, True, "", by="orquestrador:local")
                        emit(f"aprovada: {t['title']}")
                else:
                    pending = True
            if not pending:
                break
        check = await run_verification(Path(project["path"]), engine.sandbox, engine.cfg.limits.max_command_seconds)
        final = [engine.store.get_task(i) for i in ids]
        lines = [f"- {t['title']}: {t['status']} ({_proof(t)})" for t in final if t]
        tests = (f"\nTestes do projeto: {'passaram' if check.passed else 'falharam'} ({check.command})"
                 if check.ran else "\nO projeto não tem testes para rodar.")
        ok = all(t and t["status"] == DONE for t in final)
        r.text = ("Concluído." if ok else "Terminado com pendências.") + "\n" + "\n".join(lines) + tests
        if not ok:
            r.status = "ok"  # o ciclo terminou; as pendências ficam visíveis no Kanban
        return r


class ToolLoopOrchestrator(Orchestrator):
    id = "api"
    name = "API compatível com OpenAI"

    def __init__(self, tools: HxTools, base_url: str, api_key: str, model: str, source: str = "cloud",
                 orch_id: str = "api", name: str = ""):
        self.tools = tools
        self.client = ChatClient(base_url, api_key, timeout=600)
        self.model = model
        self.source = source
        self.id = orch_id
        self.name = name or f"API ({model})"

    async def available(self) -> tuple[bool, str]:
        if not self.model:
            return False, "modelo não configurado"
        ok = await self.client.health()
        return (True, self.client.base_url) if ok else (False, f"API não responde em {self.client.base_url}")

    async def run(self, prompt, *, project, session_id="", cancel=None, on_line=None, timeout=3600, max_turns=60):
        emit = on_line or (lambda s: None)
        msgs: list[dict[str, Any]] = [{"role": "system", "content": ORCHESTRATOR_GUIDE},
                                      {"role": "user", "content": prompt}]
        schemas = openai_tool_schemas()
        r = OrchResult(status="ok")
        t_end = time.monotonic() + timeout
        for turn in range(max_turns):
            if cancel is not None and cancel.is_set():
                r.status = "cancelado"
                return r
            if time.monotonic() > t_end:
                r.status, r.error = "erro", "tempo esgotado"
                return r
            try:
                out = await self.client.chat(self.model, msgs, tools=schemas, temperature=0.2, max_tokens=4096)
            except ModelError as exc:
                r.status = "limite" if "429" in str(exc) else "indisponivel"
                r.error = str(exc)
                return r
            r.turns += 1
            r.input_tokens += out.prompt_tokens
            r.output_tokens += out.completion_tokens
            r.cached_tokens += out.cached_tokens
            if not out.tool_calls:
                r.text = out.content
                return r
            msgs.append({"role": "assistant", "content": out.content or "",
                         "tool_calls": [{"id": tc.id, "type": "function",
                                         "function": {"name": tc.name, "arguments": tc.history_json()}}
                                        for tc in out.tool_calls]})
            for tc in out.tool_calls:
                emit(f"→ {tc.name} {json.dumps(tc.arguments, ensure_ascii=False)[:120]}")
                res = ({"erro": f"{tc.parse_error}: nada executado; mande os argumentos como JSON válido"}
                       if tc.parse_error else await call_tool(self.tools, tc.name, tc.arguments, f"orquestrador:{self.id}"))
                msgs.append({"role": "tool", "tool_call_id": tc.id,
                             "content": json.dumps(res, ensure_ascii=False, default=str)[:20000]})
            await asyncio.sleep(0)
        r.status, r.error = "erro", f"limite de {max_turns} turnos"
        return r


class LocalToolLoopOrchestrator(Orchestrator):
    """O modelo LOCAL orquestra com as mesmas ferramentas hx_* do Claude Code e do Codex (laço de chamadas
    de ferramenta), em vez do plano fixo em JSON do "Modelo local". Feito para o Qwen4, que chama
    ferramentas bem: ele revisa as entregas, pede correções e replaneja como um orquestrador da nuvem,
    sem gastar nada de nuvem. Usa a mesma vaga do servidor que os agentes (um pedido por vez)."""

    id = "local-ferramentas"
    name = "Modelo local com ferramentas (Qwen4)"
    source = "local"

    def __init__(self, tools: HxTools):
        self.tools = tools

    async def available(self) -> tuple[bool, str]:
        return await local_available(
            self.tools.engine.registry,
            lambda m: "" if model_profile(m).is_qwen4 else
            f"feito para o Qwen4 (carregado agora: {m}); com outro modelo use o 'Modelo local'")

    async def run(self, prompt, *, project, session_id="", cancel=None, on_line=None, timeout=3600, max_turns=60):
        emit = on_line or (lambda s: None)
        reg = self.tools.engine.registry
        try:
            ep, model = reg.resolve(None)
        except ModelError as exc:
            return OrchResult(status="indisponivel", error=str(exc))
        client = reg.client(ep)
        prof = model_profile(model)
        info = reg.models.get(model)
        context = info.context if info and info.context else 32768
        vision = bool(info and info.vision)
        samp = prof.sampling(True, "geral")
        temperature = float(samp.pop("temperature", 0.6))
        extra = {"chat_template_kwargs": prof.thinking_kwargs(True, "high"), **samp}
        max_tokens = prof.max_tokens(True, context)
        msgs: list[dict[str, Any]] = [
            {"role": "system", "content": "Você é o ORQUESTRADOR do LLM-HX e roda no modelo local. Siga o guia da "
                                          "mensagem do usuário; trabalhe só com as ferramentas hx_*."},
            {"role": "user", "content": prompt}]
        schemas = openai_tool_schemas()
        r = OrchResult(status="ok")
        t_end = time.monotonic() + timeout
        cuts = 0
        emit(f"orquestrando com {model} (raciocínio alto, contexto {context})")
        for _turn in range(max_turns):
            if cancel is not None and cancel.is_set():
                r.status = "cancelado"
                return r
            if time.monotonic() > t_end:
                r.status, r.error = "erro", "tempo esgotado"
                return r
            compact(msgs, int(context * 0.7), keep_last=6)
            try:
                async with reg.slot(ep):
                    out = await client.chat(model, msgs, tools=schemas, temperature=temperature,
                                            max_tokens=max_tokens, extra=extra)
            except ModelError as exc:
                if not await reg.ready(max_age=0):
                    # o servidor saiu do ar no meio (pausa do pregão às 9h, PAUSADO): espera e repete o passo
                    emit(WAITING_MSG)
                    t_wait = time.monotonic()
                    if await reg.wait_ready(cancel):
                        t_end += time.monotonic() - t_wait  # a espera não conta no tempo do orquestrador
                        emit("servidor de volta: continuando")
                        continue
                    r.status = "cancelado" if cancel is not None and cancel.is_set() else "indisponivel"
                    r.error = str(exc)
                    return r
                r.status, r.error = "indisponivel", str(exc)
                return r
            r.turns += 1
            r.input_tokens += out.prompt_tokens
            r.output_tokens += out.completion_tokens
            if out.tool_calls and out.finish_reason == "length" and cuts < 2:
                # chamada cortada no limite (argumento grande ou repetição): nada roda, pede de novo
                cuts += 1
                msgs.append({"role": "assistant", "content": out.content or "(chamada de ferramenta cortada)"})
                msgs.append({"role": "user", "content": NUDGE_CUT_TOOL})
                emit("chamada de ferramenta cortada no limite de tokens: nada executado, pedindo de novo")
                continue
            if not out.tool_calls:
                if out.finish_reason == "length" and cuts < 2:
                    cuts += 1
                    msgs.append({"role": "assistant", "content": out.content or "(resposta cortada)"})
                    msgs.append({"role": "user", "content": NUDGE_CUT})
                    emit("resposta cortada no limite de tokens: pedindo para pensar menos")
                    continue
                r.text = out.content or ""
                return r
            cuts = 0
            asst: dict[str, Any] = {"role": "assistant", "content": out.content or "", "tool_calls": [
                {"id": tc.id, "type": "function", "function": {"name": tc.name, "arguments": tc.history_json()}}
                for tc in out.tool_calls]}
            if prof.reasoning_roundtrip and out.reasoning:
                asst["reasoning_content"] = out.reasoning  # o Qwen4 mantém o raciocínio entre os passos
            msgs.append(asst)
            seen: list[tuple[str, dict[str, Any]]] = []
            for tc in out.tool_calls:
                emit(f"→ {tc.name} {json.dumps(tc.arguments, ensure_ascii=False)[:120]}")
                res = ({"erro": f"{tc.parse_error}: nada executado; mande os argumentos como JSON válido"}
                       if tc.parse_error else
                       await call_tool(self.tools, tc.name, tc.arguments, f"orquestrador:{self.id}", keep_image=vision))
                img = res.pop("_imagem", None) if isinstance(res, dict) else None
                if img:
                    seen.append((str(res.get("nome") or "anexo"), image_part(str(img["mime"]), str(img["b64"]))))
                msgs.append({"role": "tool", "tool_call_id": tc.id,
                             "content": json.dumps(res, ensure_ascii=False, default=str)[:20000]})
            if seen:
                msgs.append({"role": "user", "content": [
                    {"type": "text", "text": "Imagem(ns) do anexo: " + ", ".join(n for n, _ in seen)},
                    *[part for _, part in seen]]})
            await asyncio.sleep(0)
        r.status, r.error = "erro", f"limite de {max_turns} turnos"
        return r
