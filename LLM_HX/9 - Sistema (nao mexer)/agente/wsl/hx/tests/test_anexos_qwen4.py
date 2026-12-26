"""Anexos do usuário (fotos, prints, binários de referência) e o Qwen4 na plataforma híbrida:
variáveis de raciocínio que o molde do Qwen4 aceita, amostragem, raciocínio devolvido ao modelo,
resposta cortada, imagens para modelo com visão, view_image, upload pela API e o MCP."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import socket
import struct
import subprocess
import threading
import time
import zipfile
import zlib
from pathlib import Path

import httpx
import httpx2
import pytest
import uvicorn
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from fakemodel import FakeModel, script
from hx.agents import fsops
from hx.agents.native import _approx_tokens, compact
from hx.attachments import AttachmentError, safe_name
from hx.config import Endpoint
from hx.engine.engine import Engine
from hx.events import EventBus
from hx.llm.profiles import model_profile, qwen4_effort
from hx.llm.registry import ModelRegistry
from hx.orchestrators.local import LocalToolLoopOrchestrator
from hx.security.audit import AuditLog
from hx.server.app import create_app
from hx.store import REVIEW, Store
from hx.tools_api import HxTools, call_tool


def make_png(w: int = 64, h: int = 48) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes([200, 30, 30]) * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def make_pe(dotnet: bool = True) -> bytes:
    data = bytearray(1024)
    data[0:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", data, 0x84, 0x8664, 3, 0, 0, 0, 240, 0x0022)
    opt = 0x98
    struct.pack_into("<H", data, opt, 0x20B)
    struct.pack_into("<H", data, opt + 68, 3)
    if dotnet:
        struct.pack_into("<II", data, opt + 112 + 14 * 8, 0x2008, 72)
    data[600:620] = b"http://exemplo.local"
    return bytes(data)


ELF = b"\x7fELF" + bytes([2, 1, 1, 0]) + bytes(8) + struct.pack("<HH", 2, 62) + bytes(200) + b"/bin/segredo-teste\0"


# ---------------------------------------------------------------------- perfis
def test_profiles_qwen4_kwargs_validos():
    q = model_profile("qwen4-35b-a3b")
    h = model_profile("qwen4-35b-a3b-heretic")
    assert q.is_qwen4 and not q.modified and h.is_qwen4 and h.modified
    # o molde do Qwen4 só aceita xhigh|high|low|off e exige coerência com enable_thinking
    assert q.thinking_kwargs(True, "high") == {"enable_thinking": True, "reasoning_effort": "high"}
    assert q.thinking_kwargs(True, "medium") == {"enable_thinking": True, "reasoning_effort": "high"}
    assert q.thinking_kwargs(True, "off") == {"enable_thinking": True, "reasoning_effort": "high"}
    assert q.thinking_kwargs(False, "high") == {"enable_thinking": False, "reasoning_effort": "off"}
    assert q.sampling(True) == {"temperature": 0.6, "top_p": 0.95, "top_k": 20, "min_p": 0.0}
    assert q.sampling(True, "geral")["temperature"] == 1.0
    assert q.sampling(False) == {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0}
    assert h.sampling(True) == h.sampling(False) == {"temperature": 0.7, "top_p": 0.85, "top_k": 20, "min_p": 0.05}
    assert q.max_tokens(True, 65536) == 16384 and q.max_tokens(True, 32768) == 8192 and q.max_tokens(False, 65536) == 4096
    # os outros modelos continuam como antes (Qwen 3.x e GPT-OSS leem cada um a sua variável)
    o = model_profile("qwen36-35b-a3b")
    assert o.family == "qwen3" and o.thinking_kwargs(False) == {"enable_thinking": False, "reasoning_effort": "low"}
    assert o.sampling(True) == {} and model_profile("gpt-oss-20b").reasoning_roundtrip is False
    assert model_profile("fake-coder").family == "outro"
    assert qwen4_effort("nunca", 5, True, 3) == (False, "off")
    assert qwen4_effort("auto", 1, False, 1) == (True, "low")
    assert qwen4_effort("auto", 3, False, 1) == (True, "high") == qwen4_effort("auto", 1, False, 2)
    assert qwen4_effort("sempre", 1, False, 1) == (True, "high")


def test_compact_conta_imagem_e_resume_raciocinio():
    img = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 400_000}}
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": [{"type": "text", "text": "t"}, img]}]
    assert _approx_tokens(msgs) < 5000  # a imagem conta como imagem, não como 400 mil caracteres
    for i in range(12):
        msgs.append({"role": "assistant", "content": "", "reasoning_content": "pensando " * 400,
                     "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": "x", "arguments": "{}"}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": "r" * 300})
    msgs.append({"role": "user", "content": [{"type": "text", "text": "vista"}, img]})
    msgs.append({"role": "user", "content": "fim"})
    before = _approx_tokens(msgs)
    assert compact(msgs, 3000, keep_last=2)
    assert _approx_tokens(msgs) < before
    assert "raciocínio antigo resumido" in msgs[2]["reasoning_content"]
    assert msgs[1]["content"][1]["type"] == "image_url"  # a imagem da tarefa fica


def test_compact_nao_mexe_no_comeco_em_todo_passo():
    """Cada mudança no começo da conversa custa uma releitura do contexto: tem de ser rara."""
    msgs = [{"role": "system", "content": "s" * 3000}, {"role": "user", "content": "t" * 6000}]
    changes = 0
    for i in range(60):
        msgs.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": f"c{i}", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": "d" * 6000})
        changes += compact(msgs, 45000)
        assert _approx_tokens(msgs) <= 45000
    assert 1 <= changes <= 8


async def test_registro_rele_quando_o_modelo_troca(cfg):
    """Trocar de modelo pelo 1-LIGAR-SERVIDOR: o motor não pode seguir com o nome (e o perfil) do anterior."""
    fake = FakeModel({}, model_id="qwen36-35b-a3b")
    url = fake.start()
    cfg.endpoints = [Endpoint(name="fake", kind="llamacpp", base_url=url)]
    store = Store(cfg.db_path)
    reg = ModelRegistry(cfg, store, EventBus(store))
    try:
        assert await reg.ready(max_age=0) and list(reg.models) == ["qwen36-35b-a3b"]
        assert reg.models["qwen36-35b-a3b"].vision is False
        fake.model_id, fake.vision = "qwen4-35b-a3b", True
        await reg.ready(max_age=0)
        assert list(reg.models) == ["qwen36-35b-a3b"]  # menos de um minuto: ainda não releu
        reg._refreshed -= 120  # noqa: SLF001 - passou um minuto
        await reg.ready(max_age=0)
        assert list(reg.models) == ["qwen4-35b-a3b"] and reg.models["qwen4-35b-a3b"].vision is True
        reg._ready = (False, 0.0)  # noqa: SLF001 - servidor estava fora do ar e voltou
        fake.model_id = "qwen4-35b-a3b-heretic"
        await reg.ready(max_age=0)
        assert list(reg.models) == ["qwen4-35b-a3b-heretic"]
    finally:
        await reg.aclose()
        fake.stop()


# ---------------------------------------------------------------------- fsops (como o agente)
def _fs(root: Path, op: str, **args):
    return fsops.handle(str(root), {"op": op, "args": args, "protected": list(fsops.DEFAULT_PROTECTED),
                                    "readonly": ["verificar.sh", "anexos"]})


def test_fsops_put_em_partes_hash_e_somente_leitura(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    data = os.urandom(70_000)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    r1 = _fs(root, "put", path="anexos/alvo.bin", b64=b64(data[:30_000]), part=0, final=False, under="anexos")
    assert r1["ok"] and r1["partial"] == 30_000 and not (root / "anexos" / "alvo.bin").exists()
    r2 = _fs(root, "put", path="anexos/alvo.bin", b64=b64(data[30_000:]), part=1, final=True, under="anexos")
    assert r2["ok"] and r2["written"] and (root / "anexos" / "alvo.bin").read_bytes() == data
    assert oct((root / "anexos" / "alvo.bin").stat().st_mode & 0o777) == "0o644"
    h = _fs(root, "hashes", paths=["anexos/alvo.bin", "anexos/falta.bin"], under="anexos")["items"]
    assert h["anexos/alvo.bin"]["size"] == 70_000 and h["anexos/falta.bin"] is None
    # o agente não escreve em anexos/ pelas ferramentas
    w = _fs(root, "write", path="anexos/alvo.bin", content="x")
    assert not w["ok"] and w["denied"] and "só leitura" in w["error"]
    # put só dentro da pasta pedida e nunca fora do projeto
    assert not _fs(root, "put", path="src/x.bin", b64="", under="anexos")["ok"]
    assert not _fs(root, "put", path="anexos/../../fora.bin", b64="", under="anexos")["ok"]
    # link simbólico plantado no lugar do anexo é trocado pelo arquivo (não seguido)
    alvo_fora = tmp_path / "fora.txt"
    alvo_fora.write_text("original")
    (root / "anexos" / "alvo.bin").unlink()
    os.symlink(alvo_fora, root / "anexos" / "alvo.bin")
    assert _fs(root, "hashes", paths=["anexos/alvo.bin"], under="anexos")["items"]["anexos/alvo.bin"] is None
    r3 = _fs(root, "put", path="anexos/alvo.bin", b64=b64(b"novo"), under="anexos")
    assert r3["ok"] and alvo_fora.read_text() == "original" and not (root / "anexos" / "alvo.bin").is_symlink()
    # temporário plantado como link: a gravação falha em vez de seguir o link
    os.symlink(alvo_fora, root / "anexos" / ".foto.png.hxparcial")
    r4 = _fs(root, "put", path="anexos/foto.png", b64=b64(b"x"), under="anexos")
    assert not r4["ok"] and alvo_fora.read_text() == "original"
    # remover: só dentro de anexos/ e sem seguir link
    assert _fs(root, "remove", path="anexos/alvo.bin", under="anexos")["removed"] is True
    assert not _fs(root, "remove", path="README.md", under="anexos")["ok"]


def test_fsops_inspect_binarios_e_texto(tmp_path):
    root = tmp_path / "proj"
    (root / "anexos").mkdir(parents=True)
    (root / "anexos" / "a.exe").write_bytes(make_pe())
    (root / "anexos" / "b.elf").write_bytes(ELF)
    (root / "anexos" / "n.txt").write_text("linha um\nlinha dois com acentuação\n", encoding="utf-8")
    with zipfile.ZipFile(root / "anexos" / "app.apk", "w") as zf:
        zf.writestr("AndroidManifest.xml", "x")
        zf.writestr("classes.dex", "dex\n035")
    pe = _fs(root, "inspect", path="anexos/a.exe")
    assert pe["ok"] and pe["tipo"] == "binario" and "PE32+" in pe["detalhe"] and "x86-64" in pe["detalhe"]
    assert ".NET" in pe["detalhe"] and "console" in pe["detalhe"]
    assert pe["hexdump"].startswith("00000000  4d 5a") and "http://exemplo.local" in pe["strings"]
    elf = _fs(root, "inspect", path="anexos/b.elf")
    assert elf["detalhe"].startswith("ELF 64 bits, little-endian, executável, x86-64")
    assert "/bin/segredo-teste" in elf["strings"]
    txt = _fs(root, "inspect", path="anexos/n.txt")
    assert txt["tipo"] == "texto" and "acentuação" in txt["previa"] and "hexdump" not in txt
    apk = _fs(root, "inspect", path="anexos/app.apk")
    assert apk["detalhe"] == "APK (app Android)" and any("classes.dex" in c for c in apk["conteudo"])


def test_fsops_image_sem_pillow_e_com_pillow(tmp_path, monkeypatch):
    root = tmp_path / "proj"
    (root / "anexos").mkdir(parents=True)
    (root / "anexos" / "tela.png").write_bytes(make_png(64, 48))
    (root / "anexos" / "n.txt").write_text("nao sou imagem")
    import builtins
    real_import = builtins.__import__

    def no_pil(name, *a, **k):
        if name == "PIL" or name.startswith("PIL."):
            raise ImportError("sem Pillow")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_pil)
    r = _fs(root, "image", path="anexos/tela.png")
    assert r["ok"] and r["mime"] == "image/png" and (r["width"], r["height"]) == (64, 48) and not r["resized"]
    assert base64.b64decode(r["b64"]).startswith(b"\x89PNG")
    big = _fs(root, "image", path="anexos/tela.png", max_bytes=10)
    assert big["ok"] and "Pillow" in big["error"]
    monkeypatch.setattr(builtins, "__import__", real_import)
    assert "não é uma imagem" in _fs(root, "image", path="anexos/n.txt")["error"]
    import importlib.util
    if importlib.util.find_spec("PIL") is None:  # sem Pillow: a parte de reduzir fica para o agente com extras
        return
    (root / "anexos" / "grande.png").write_bytes(make_png(3000, 1500))
    r = _fs(root, "image", path="anexos/grande.png", max_side=1280)
    assert r["resized"] and max(r["width"], r["height"]) == 1280 and r["original"] == [3000, 1500]


# ---------------------------------------------------------------------- motor com Qwen4 de mentira
def _qwen4_scenarios():
    return {
        "olha": script(
            ("tool", "view_image", {"path": "anexos/tela.png"}),
            ("tool", "write_file", {"path": "tela.css", "content": "body{color:#c81e1e}\n"}),
            ("tool", "finish", {"summary": "css igual à tela", "status": "ok"})),
        "corta": script(
            ("cortada",),
            # tarefa de código que termina sem mudar arquivo agora falha (ADR-009)
            ("tool", "write_file", {"path": "nota.txt", "content": "ok\n"}),
            ("tool", "finish", {"summary": "agora sim", "status": "ok"})),
        "orq": script(
            ("tool", "hx_list_attachments", {"project": "anexos-orq"}),
            ("tool", "hx_read_attachment", {"project": "anexos-orq", "name": "tela.png"}),
            ("text", "Vi a tela; nada a delegar neste teste.")),
        "jsonquebrado": script(
            ("tool_raw", "write_file", '{"path": "a.txt", "content": "abc'),
            ("tool", "write_file", {"path": "a.txt", "content": "abc\n"}),
            ("tool", "finish", {"summary": "ok", "status": "ok"})),
        "cortadatool": script(
            ("tool_cortada", "write_file", '{"path": "lixo.txt", "content": "repete; repete; repete; repete'),
            ("tool", "write_file", {"path": "b.txt", "content": "curto\n"}),
            ("tool", "finish", {"summary": "ok", "status": "ok"})),
        "espera": script(("text", "Pronto: nada a delegar neste teste.")),
    }


@pytest.fixture
async def qenv(cfg):
    fake = FakeModel(_qwen4_scenarios(), model_id="qwen4-35b-a3b", vision=True, reasoning="pensei no próximo passo")
    url = fake.start()
    cfg.endpoints = [Endpoint(name="fake", kind="llamacpp", base_url=url)]
    cfg.limits.max_attempts = 1
    store = Store(cfg.db_path)
    bus = EventBus(store)
    reg = ModelRegistry(cfg, store, bus)
    await reg.refresh()
    eng = Engine(cfg, store, bus, reg, AuditLog(store, cfg.audit_jsonl))
    await eng.start()
    try:
        yield eng, store, fake
    finally:
        await eng.stop()
        await reg.aclose()
        fake.stop()


async def _wait_status(store, tid, statuses, timeout=60.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        t = store.get_task(tid)
        if t and t["status"] in statuses:
            return t
        await asyncio.sleep(0.2)
    raise AssertionError(f"tarefa não chegou a {statuses}: {store.get_task(tid)}")


async def test_qwen4_tarefa_com_imagem_view_image_e_raciocinio(qenv):
    eng, store, fake = qenv
    assert eng.registry.models["qwen4-35b-a3b"].vision is True
    p = await eng.create_project("anexos-qwen4", "teste")
    att = await eng.attachments.add(p, "tela.png", make_png(), "usuario")
    assert att["kind"] == "imagem" and att["mime"] == "image/png"
    root = Path(p["path"])
    assert "anexos/" in (root / ".gitignore").read_text()
    status = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True).stdout
    assert "anexos" not in status  # binário de referência fora do histórico
    t = eng.submit(p["id"], "[cenario:olha] Faça o tela.css igual à tela.png", "use a cor da imagem", complexity=1)
    t = await _wait_status(store, t["id"], (REVIEW, "concluida", "falhou", "bloqueada"))
    assert t["status"] in (REVIEW, "concluida"), t
    reqs = [r for r in fake.requests if "[cenario:olha]" in json.dumps(r["messages"][1], ensure_ascii=False)]
    first = reqs[0]
    # molde do Qwen4: valores válidos e coerentes; amostragem da Qwen para código com raciocínio
    assert first["chat_template_kwargs"] == {"enable_thinking": True, "reasoning_effort": "low"}
    assert first["temperature"] == 0.6 and first["top_k"] == 20 and first["top_p"] == 0.95
    assert first["max_tokens"] == 8192  # contexto 32768 do servidor de mentira -> 25%
    content = first["messages"][1]["content"]
    assert isinstance(content, list) and content[1]["type"] == "image_url"  # a tela citada vai junto
    assert "## Anexos do usuário" in content[0]["text"] and "anexos/tela.png" in content[0]["text"]
    assert any(s["function"]["name"] == "view_image" for s in first["tools"])
    second = reqs[1]
    asst = [m for m in second["messages"] if m["role"] == "assistant"]
    assert asst[0]["reasoning_content"].startswith("pensei no próximo passo")  # volta ao modelo
    third = reqs[2]
    vistos = [m for m in third["messages"] if m["role"] == "user" and isinstance(m["content"], list)
              and "view_image" in m["content"][0]["text"]]
    assert vistos and vistos[0]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
    # cópia de trabalho apagada pelo agente volta antes da próxima tarefa
    (root / "anexos" / "tela.png").write_bytes(b"estragado")
    assert await eng.attachments.sync(p) == ["tela.png"]
    assert (root / "anexos" / "tela.png").read_bytes() == make_png()


async def test_qwen4_resposta_cortada_pede_para_pensar_menos(qenv):
    eng, store, fake = qenv
    p = await eng.create_project("corta-qwen4", "teste")
    t = eng.submit(p["id"], "[cenario:corta] tarefa simples", "x", complexity=1)
    t = await _wait_status(store, t["id"], (REVIEW, "concluida", "falhou", "bloqueada"))
    assert t["status"] in (REVIEW, "concluida"), t
    reqs = [r for r in fake.requests if "[cenario:corta]" in json.dumps(r["messages"][1], ensure_ascii=False)]
    assert any("passou do limite de tokens" in str(m.get("content")) for m in reqs[1]["messages"])


async def test_anexos_limites_nomes_envio_e_remocao(qenv):
    eng, store, _fake = qenv
    p = await eng.create_project("anexos-limites", "teste")
    mgr = eng.attachments
    assert safe_name("../../etc/pa:ss?wd") == "pa_ss_wd" and safe_name("  .oculto.txt ") == "oculto.txt"
    assert safe_name("C:\\Users\\x\\foto tela.PNG") == "foto tela.PNG"
    eng.cfg.limits.max_attachment_bytes = 1000
    with pytest.raises(AttachmentError):
        await mgr.add(p, "grande.bin", b"x" * 1001)
    eng.cfg.limits.max_attachment_bytes = 100 * 1024 * 1024
    up = mgr.stage("notas.txt", "olá".encode())
    rec = await mgr.attach_upload(p, up["id"])
    assert rec["name"] == "notas.txt" and rec["kind"] == "texto"
    with pytest.raises(AttachmentError):
        await mgr.attach_upload(p, up["id"])  # já usado
    with pytest.raises(AttachmentError):
        await mgr.attach_upload(p, "../../etc/passwd")
    v2 = await mgr.add(p, "notas.txt", "versão 2".encode())  # mesmo nome = nova versão
    assert [a["id"] for a in mgr.list(p["id"])] == [v2["id"]]
    await mgr.remove(p, "notas.txt")
    assert mgr.list(p["id"]) == [] and not (Path(p["path"]) / "anexos" / "notas.txt").exists()


async def test_orquestrador_local_com_ferramentas_ve_anexo(qenv):
    eng, store, fake = qenv
    p = await eng.create_project("anexos-orq", "teste")
    await eng.attachments.add(p, "tela.png", make_png())
    tools = HxTools(eng)
    orch = LocalToolLoopOrchestrator(tools)
    ok, why = await orch.available()
    assert ok, why
    res = await orch.run("[cenario:orq] olhe o anexo", project=p, timeout=60, max_turns=6)
    assert res.status == "ok" and "Vi a tela" in res.text
    reqs = [r for r in fake.requests if "[cenario:orq]" in json.dumps(r["messages"][1], ensure_ascii=False)]
    assert reqs[0]["chat_template_kwargs"] == {"enable_thinking": True, "reasoning_effort": "high"}
    assert reqs[0]["temperature"] == 1.0
    last = reqs[-1]["messages"]
    img_msgs = [m for m in last if m["role"] == "user" and isinstance(m["content"], list)]
    assert img_msgs and img_msgs[0]["content"][1]["type"] == "image_url"
    tool_txt = [m["content"] for m in last if m["role"] == "tool"]
    assert all("base64" not in t and '"_imagem"' not in t for t in tool_txt)
    # sem visão a imagem não vai na conversa (e o texto explica)
    out = await call_tool(tools, "hx_read_attachment", {"project": p["id"], "name": "tela.png"}, "orquestrador:api")
    assert "_imagem" not in out and "imagem" in out
    # outro modelo: o orquestrador local com ferramentas fica indisponível
    eng.registry.models.clear()
    fake.model_id = "qwen36-35b-a3b"
    await eng.registry.refresh()
    ok, why = await orch.available()
    assert not ok and "Qwen4" in why


async def test_chamada_com_json_quebrado_nao_envenena_a_conversa(qenv):
    """O llama-server relê as chamadas antigas: JSON quebrado no histórico derrubava todos os pedidos seguintes
    (erro 500 três vezes e a tarefa falhava). No histórico vai "{}" e o erro volta ao modelo."""
    eng, store, fake = qenv
    p = await eng.create_project("json-quebrado", "teste")
    t = eng.submit(p["id"], "[cenario:jsonquebrado] escreva a.txt", "x", complexity=1)
    t = await _wait_status(store, t["id"], (REVIEW, "concluida", "falhou", "bloqueada"))
    assert t["status"] in (REVIEW, "concluida"), t
    reqs = [r for r in fake.requests if "[cenario:jsonquebrado]" in json.dumps(r["messages"][1], ensure_ascii=False)]
    second = reqs[1]["messages"]
    call = next(m for m in second if m["role"] == "assistant" and m.get("tool_calls"))
    assert call["tool_calls"][0]["function"]["arguments"] == "{}"
    tool = next(m for m in second if m["role"] == "tool")
    assert "Nada foi executado" in tool["content"] and "abc" in tool["content"]


async def test_chamada_cortada_no_limite_nao_executa(qenv):
    eng, store, fake = qenv
    p = await eng.create_project("cortada-tool", "teste")
    t = eng.submit(p["id"], "[cenario:cortadatool] escreva b.txt", "x", complexity=1)
    t = await _wait_status(store, t["id"], (REVIEW, "concluida", "falhou", "bloqueada"))
    assert t["status"] in (REVIEW, "concluida"), t
    root = Path(p["path"])
    assert not (root / "lixo.txt").exists() and (root / "b.txt").read_text() == "curto\n"
    reqs = [r for r in fake.requests if "[cenario:cortadatool]" in json.dumps(r["messages"][1], ensure_ascii=False)]
    assert any("NÃO foi executada" in str(m.get("content")) for m in reqs[1]["messages"])
    assert not any(m.get("tool_calls") for m in reqs[1]["messages"] if m["role"] == "assistant")


def test_pedido_ao_orquestrador_local_espera_o_servidor_voltar(cfg):
    """Pausa do pregão: o servidor do modelo desliga às 9h. O pedido ao orquestrador local espera (com o motivo
    que a ponte do Windows informa) e começa sozinho quando o servidor volta, sem passar para o próximo."""
    fake = FakeModel(_qwen4_scenarios(), model_id="qwen4-35b-a3b")
    url = fake.start()
    port = fake.port
    cfg.endpoints = [Endpoint(name="fake", kind="llamacpp", base_url=url)]
    cfg.extra["orchestrator_wait_poll_s"] = 0.5
    cfg.port = _free_port()
    app, plat = create_app(cfg)
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=cfg.port, log_level="warning", lifespan="on"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{cfg.port}"
    c = httpx.Client(trust_env=False, timeout=60, headers={"Authorization": f"Bearer {plat.token}"})
    try:
        for _ in range(100):
            try:
                if c.get(base + "/api/health").status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.1)
        assert c.get(base + "/api/models").status_code == 200  # o registro conhece o qwen4 antes da pausa
        fake.stop()  # 9h: pausa do pregão
        time.sleep(1.0)
        plat.orch.bridge.update_metrics({"llama_running": False, "llama_pausa": "pausa do pregao (volta as 13:30)"})
        r = c.post(base + "/api/chat", json={"message": "[cenario:espera] faça o projeto", "project_name": "pregao-orq",
                                             "orchestrator": "local-ferramentas"})
        assert r.status_code == 202, r.text
        pid = r.json()["project_id"]

        def run_status():
            runs = c.get(base + f"/api/projects/{pid}").json()["orchestrator_runs"]
            return runs[0] if runs else {}

        for _ in range(60):
            if run_status().get("status") == "aguardando_modelo":
                break
            time.sleep(0.2)
        run = run_status()
        assert run["status"] == "aguardando_modelo" and "pausa do pregao" in run["result"]
        fake.start(port)  # 13:30: o servidor volta
        for _ in range(150):
            if run_status().get("status") == "concluida":
                break
            time.sleep(0.2)
        run = run_status()
        assert run["status"] == "concluida" and run["orchestrator"] == "local-ferramentas", run
        msgs = [e["message"] for e in plat.store.list_events(limit=200)]
        assert not any("passando o projeto para o próximo" in m for m in msgs)
        assert any("de volta" in m for m in msgs)
    finally:
        srv.should_exit = True
        th.join(timeout=10)
        fake.stop()


# ---------------------------------------------------------------------- API + MCP
def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
def api(cfg):
    cfg.port = _free_port()
    app, plat = create_app(cfg)
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=cfg.port, log_level="warning", lifespan="on"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    for _ in range(100):
        try:
            if httpx.get(f"http://127.0.0.1:{cfg.port}/api/health", timeout=1, trust_env=False).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    yield cfg, plat
    srv.should_exit = True
    th.join(timeout=10)


def test_api_upload_chat_e_mcp(api):
    cfg, plat = api
    base = f"http://127.0.0.1:{cfg.port}"
    h = {"Authorization": f"Bearer {plat.token}"}
    c = httpx.Client(trust_env=False, timeout=60, headers=h)
    oct_h = {"Content-Type": "application/octet-stream"}
    assert c.post(base + "/api/uploads", content=b"x", headers=oct_h).status_code == 400  # sem nome
    assert httpx.post(base + "/api/uploads?name=a.png", content=b"x", trust_env=False).status_code == 401
    up = c.post(base + "/api/uploads", params={"name": "tela.png"}, content=make_png(), headers=oct_h)
    assert up.status_code == 201 and up.json()["id"].startswith("upl_")
    up2 = c.post(base + "/api/uploads", params={"name": "alvo.exe"}, content=make_pe(), headers=oct_h).json()
    plat.orch.set_roles(primary="local", secondary="nenhum", fallback="nenhum")
    r = c.post(base + "/api/chat", json={"message": "analise o alvo.exe e refaça a tela.png", "project_name": "com-anexos",
                                        "attachments": [up.json()["id"], up2["id"]]})
    assert r.status_code == 202, r.text
    assert sorted(r.json()["anexos"]) == ["alvo.exe", "tela.png"]
    pid = r.json()["project_id"]
    det = c.get(base + f"/api/projects/{pid}").json()
    assert {a["name"] for a in det["anexos"]} == {"alvo.exe", "tela.png"}
    # anexo em pedido local num projeto aberto: o projeto inteiro passa a ficar só no computador
    assert not r.json()["ficou_so_local"] and not plat.store.get_setting(f"nuvem.modo:{pid}", "")
    up3 = c.post(base + "/api/uploads", params={"name": "tela.png"}, content=make_png(), headers=oct_h).json()
    r = c.post(base + "/api/chat", json={"message": "confira a tela", "project_id": pid, "orchestrator": "local",
                                        "attachments": [up3["id"]]})
    assert r.json()["ficou_so_local"] and plat.store.get_setting(f"nuvem.modo:{pid}", "") == "so_local"
    plat.store.set_setting(f"nuvem.modo:{pid}", "")  # o usuário liberou de novo
    # anexar direto no projeto (sem mensagem) e remover
    r = c.post(base + f"/api/projects/{pid}/attachments", params={"name": "notas.txt"}, content="ver isto".encode(),
               headers=oct_h)
    assert r.status_code == 201 and r.json()["kind"] == "texto"
    lst = c.get(base + f"/api/projects/{pid}/attachments").json()
    assert len(lst) == 3
    assert c.delete(base + f"/api/projects/{pid}/attachments/{r.json()['id']}").json()["removido"] == "notas.txt"
    plat.cfg.limits.max_attachment_bytes = 10
    big = c.post(base + f"/api/projects/{pid}/attachments", params={"name": "g.bin"}, content=b"y" * 50, headers=oct_h)
    assert big.status_code == 413
    plat.cfg.limits.max_attachment_bytes = 100 * 1024 * 1024

    async def flow(session):
        names = {t.name for t in (await session.list_tools()).tools}
        assert {"hx_list_attachments", "hx_read_attachment"} <= names
        lst = await session.call_tool("hx_list_attachments", {"project": pid})
        assert "tela.png" in lst.content[0].text
        img = await session.call_tool("hx_read_attachment", {"project": pid, "name": "tela.png"})
        assert not img.is_error and [b.type for b in img.content] == ["text", "image"]
        assert img.content[1].mime_type.startswith("image/")
        exe = await session.call_tool("hx_read_attachment", {"project": pid, "name": "alvo.exe"})
        ficha = json.loads(exe.content[0].text)
        assert ".NET" in ficha["detalhe"] and "4d 5a" in ficha["hexdump"]
        plat.store.update_project(pid, classification="sensivel")
        ret = await session.call_tool("hx_read_attachment", {"project": pid, "name": "tela.png"})
        assert ret.is_error and "só no computador" in ret.content[0].text  # ADR-008: nada sai pelo MCP
        return True

    async def session_run():
        http = httpx2.AsyncClient(headers=h, timeout=httpx2.Timeout(120))
        async with streamable_http_client(f"http://127.0.0.1:{cfg.port}/mcp", http_client=http) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                return await flow(session)

    assert asyncio.run(session_run())
