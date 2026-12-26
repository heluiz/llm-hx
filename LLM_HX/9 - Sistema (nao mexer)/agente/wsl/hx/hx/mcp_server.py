"""Servidor MCP do LLM-HX: é por aqui que o Claude Code, o Codex e o OpenCode usam os
agentes locais como ferramentas externas.

Transportes:
  - HTTP (Streamable HTTP) em http://127.0.0.1:8077/mcp com token Bearer (padrão)
  - stdio:  `hx mcp`  (útil para `wsl.exe -d AgenteHX -- /opt/agente-hx/hx/bin/hx mcp`)

As ferramentas que esperam (hx_wait) são limitadas a 240 s por chamada para não estourar
o tempo de chamada dos clientes MCP; o fluxo é assíncrono: delegar -> esperar -> revisar.
"""

from __future__ import annotations

import json
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ImageContent, TextContent, ToolAnnotations

from .engine.engine import LimitError
from .tools_api import EXTERNO, ORCHESTRATOR_GUIDE, HxTools

ACTOR = "orquestrador:mcp"
_EXPECTED = (ValueError, PermissionError, LimitError, TimeoutError, ConnectionError, FileNotFoundError, KeyError)


async def _g(coro):
    """Erros esperados voltam ao modelo com a mensagem (para ele corrigir o pedido).
    Tudo que passa aqui veio de fora: vale o bloqueio do que fica só no computador."""
    EXTERNO.set(True)
    try:
        return await coro
    except _EXPECTED as exc:
        raise ToolError(str(exc)) from exc


# Dicas para os clientes (o Codex decide aprovações por elas): leitura, escrita reversível (tudo tem ponto
# de restauração no git) e o patch direto, que pode apagar conteúdo.
_LEITURA = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
_ESCRITA = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
_DESTRUTIVA = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)


def build_mcp(tools: HxTools) -> MCPServer:
    mcp = MCPServer(name="llm-hx", instructions=ORCHESTRATOR_GUIDE)

    @mcp.tool(annotations=_LEITURA, description="Lista os agentes locais, especialidades e estado.")
    async def hx_list_agents() -> dict[str, Any]:
        return await _g(tools.list_agents())

    @mcp.tool(annotations=_LEITURA, description="Lista os projetos.")
    async def hx_list_projects() -> dict[str, Any]:
        return await _g(tools.list_projects())

    @mcp.tool(annotations=_ESCRITA, description="Cria um projeto (pasta + git) na área isolada do agente. "
                          "classification: publico|interno|pessoal|sensivel|secreto (sensivel/secreto nunca saem do local).")
    async def hx_create_project(name: str, description: str = "", classification: str = "interno") -> dict[str, Any]:
        return await _g(tools.create_project(name, description, classification, by=ACTOR))

    @mcp.tool(annotations=_LEITURA, description="Estado compacto de um projeto (tarefas, decisões, uso e arquivos da raiz) para planejar ou retomar.")
    async def hx_resume_project(project: str) -> dict[str, Any]:
        return await _g(tools.resume_project(project))

    @mcp.tool(annotations=_ESCRITA, description="Cria tarefas para os agentes locais. Cada item: title, spec, acceptance, key, "
                          "depends_on (chaves ou ids), specialty, priority (1=urgente..9), complexity (1..5), "
                          "files_scope, agent. Com wait_s (até 240) já espera as tarefas e devolve o resultado "
                          "das que terminarem, na mesma chamada.")
    async def hx_create_tasks(project: str, tasks: list[dict[str, Any]], wait_s: int = 0) -> dict[str, Any]:
        return await _g(tools.create_tasks(project, tasks, by=ACTOR, wait_s=wait_s))

    @mcp.tool(annotations=_LEITURA, description="Status de uma tarefa (task_id) ou de todas as tarefas de um projeto (project).")
    async def hx_task_status(task_id: str = "", project: str = "") -> dict[str, Any]:
        return await _g(tools.task_status(task_id, project))

    @mcp.tool(annotations=_LEITURA, description="Espera tarefas saírem de execução (mode any|all), no máximo 240 s por chamada, e devolve o "
                                                       "resultado compacto das que terminaram (resumo, arquivos, diff --stat, fim dos testes).")
    async def hx_wait(task_ids: list[str], timeout_s: int = 90, mode: str = "any") -> dict[str, Any]:
        return await _g(tools.wait(task_ids, timeout_s, mode))

    @mcp.tool(annotations=_LEITURA, description="Resultado compacto de uma tarefa: resumo, arquivos, diff --stat e fim da saída dos testes.")
    async def hx_task_result(task_id: str) -> dict[str, Any]:
        return await _g(tools.task_result(task_id))

    @mcp.tool(annotations=_LEITURA, description="Diff completo (redigido) da entrega de uma tarefa.")
    async def hx_get_diff(task_id: str, max_chars: int = 20000) -> dict[str, Any]:
        return await _g(tools.get_diff(task_id, max_chars))

    @mcp.tool(annotations=_ESCRITA, description="Aprova a entrega (approve=true) ou pede correção com retorno objetivo. Ao aprovar a "
                                                        "última tarefa aberta, devolve também os testes do projeto.")
    async def hx_review_task(task_id: str, approve: bool, feedback: str = "") -> dict[str, Any]:
        return await _g(tools.review_task(task_id, approve, feedback, by=ACTOR))

    @mcp.tool(annotations=_ESCRITA, description="Cancela uma tarefa.")
    async def hx_cancel_task(task_id: str, reason: str = "") -> dict[str, Any]:
        return await _g(tools.cancel_task(task_id, reason, by=ACTOR))

    @mcp.tool(annotations=_ESCRITA, description="Manda refazer uma tarefa com instruções novas.")
    async def hx_retry_task(task_id: str, feedback: str = "") -> dict[str, Any]:
        return await _g(tools.retry_task(task_id, feedback, by=ACTOR))

    @mcp.tool(annotations=_ESCRITA, description="Roda os testes do projeto na área isolada (comando opcional, sujeito à política).")
    async def hx_run_tests(project: str, command: str = "") -> dict[str, Any]:
        return await _g(tools.run_tests(project, command))

    @mcp.tool(annotations=_LEITURA, description="Modelos carregados, fila de tarefas e uso de hardware (CPU/GPU/RAM/VRAM).")
    async def hx_resources() -> dict[str, Any]:
        return await _g(tools.resources())

    @mcp.tool(annotations=_LEITURA, description="Lista arquivos do projeto.")
    async def hx_list_files(project: str, path: str = ".", depth: int = 2) -> dict[str, Any]:
        return await _g(tools.list_files(project, path, depth))

    @mcp.tool(annotations=_LEITURA, description="Lê um trecho de arquivo do projeto (prefira hx_task_result para economizar tokens).")
    async def hx_read_file(project: str, path: str, start_line: int = 1, max_lines: int = 200) -> dict[str, Any]:
        return await _g(tools.read_file(project, path, start_line, max_lines))

    @mcp.tool(annotations=_DESTRUTIVA, description="Aplica um diff unificado no projeto (último recurso; auditado e com ponto de restauração).")
    async def hx_apply_patch(project: str, patch: str, message: str = "correção do orquestrador",
                             task_id: str = "") -> dict[str, Any]:
        return await _g(tools.apply_patch(project, patch, message, by=ACTOR, task_id=task_id))

    @mcp.tool(annotations=_LEITURA, description="Busca na memória persistente (decisões, erros, soluções).")
    async def hx_memory_search(query: str, project: str = "") -> dict[str, Any]:
        return await _g(tools.memory_search(query, project))

    @mcp.tool(annotations=_ESCRITA, description="Registra uma decisão/nota na memória do projeto (kind: decisao|nota|preferencia|documentacao).")
    async def hx_memory_add(project: str, kind: str, title: str, content: str) -> dict[str, Any]:
        return await _g(tools.memory_add(project, kind, title, content, by=ACTOR))

    @mcp.tool(annotations=_ESCRITA, description="Pede uma segunda revisão da tarefa ao orquestrador revisor configurado.")
    async def hx_request_review(task_id: str, reviewer: str = "") -> dict[str, Any]:
        return await _g(tools.request_review(task_id, reviewer, by=ACTOR))

    @mcp.tool(annotations=_LEITURA, description="Lista os anexos que o usuário mandou para o projeto (fotos, prints, "
                                                "binários, documentos de referência), na pasta anexos/.")
    async def hx_list_attachments(project: str) -> dict[str, Any]:
        return await _g(tools.list_attachments(project))

    @mcp.tool(annotations=_LEITURA, description="Mostra um anexo do usuário: imagem vem como imagem (reduzida); texto "
                                                "vem com a prévia; binário vem com a ficha (tipo, arquitetura, .NET/APK, "
                                                "SHA-256, começo em hexadecimal e strings), sem executar nada.")
    async def hx_read_attachment(project: str, name: str) -> list[TextContent | ImageContent]:
        res = dict(await _g(tools.read_attachment(project, name)))
        img = res.pop("_imagem", None)
        blocks: list[TextContent | ImageContent] = [
            TextContent(type="text", text=json.dumps(res, ensure_ascii=False, indent=1))]
        if img:
            blocks.append(ImageContent(type="image", data=img["b64"], mime_type=img["mime"]))
        return blocks

    return mcp
