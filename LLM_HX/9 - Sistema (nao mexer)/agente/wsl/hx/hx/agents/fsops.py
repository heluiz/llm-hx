#!/usr/bin/env python3
"""Operações de arquivo nos projetos, feitas COMO O USUÁRIO DO AGENTE.

Por que existe: a pasta do projeto pode ser alterada pelos comandos do agente a qualquer
momento (inclusive por um processo que ficou rodando em segundo plano). Se a plataforma
(usuário "hx") abrisse esses arquivos ela mesma, um link simbólico trocado na hora certa
faria a plataforma ler ou escrever fora do projeto (o token da API, o banco...). Por isso,
no modo sudo-user, a plataforma nunca toca na pasta do projeto: ela roda este script via
hx-run, como o usuário "agente", e só recebe o resultado em JSON. A barreira passa a ser a
permissão do sistema operacional; a "jaula" daqui só dá mensagens claras ao modelo e
protege .git/.hx de edições diretas.

Uso (feito pela plataforma):  python3 -I fsops.py  < pedido.json   (diretório atual = projeto)
Só usa a biblioteca padrão (roda com o python3 do sistema, sem o venv da plataforma).
"""

from __future__ import annotations

import base64
import fnmatch
import hashlib
import io
import json
import os
import re
import struct
import sys
import zipfile
from pathlib import Path

MARK = "@@HXFS@@"
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", "dist",
             "build", ".hx", ".agente", ".next", "target", ".idea", ".vscode"}
DEFAULT_PROTECTED = (".git/", ".hx/", ".agente/")


class Denied(Exception):
    """Pedido fora da jaula (vira 'negado: ...' para o modelo)."""


class Jail:
    def __init__(self, root: str | Path, protected=DEFAULT_PROTECTED, readonly=()):
        self.root = Path(root).resolve()
        self.protected = tuple(protected)
        self.readonly = tuple(readonly)

    def resolve(self, rel: str, for_write: bool = False, allow_protected: bool = False) -> Path:
        if rel is None or str(rel).strip() == "":
            raise Denied("caminho vazio")
        raw = str(rel).replace("\\", "/").strip()
        if "\x00" in raw:
            raise Denied("caminho inválido")
        p = Path(raw)
        cand = p if p.is_absolute() else self.root / p
        try:
            resolved = cand.resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise Denied(f"caminho inválido: {exc}") from exc
        if resolved != self.root and self.root not in resolved.parents:
            raise Denied(f"fora da pasta do projeto: {rel}")
        relpath = resolved.relative_to(self.root).as_posix() if resolved != self.root else ""
        if not allow_protected:
            for prot in self.protected:
                if relpath == prot.rstrip("/") or relpath.startswith(prot):
                    raise Denied(f"pasta protegida: {prot}")
        if for_write:
            for ro in self.readonly:
                # criar o arquivo (projeto ainda sem verificação) pode; trocar o que já existe, não
                exact = relpath == ro and (resolved.exists() or resolved.is_symlink())
                if exact or relpath.startswith(ro.rstrip("/") + "/"):
                    raise Denied(f"arquivo protegido (só leitura para o agente): {ro}")
        return resolved

    def rel(self, path: Path) -> str:
        try:
            return Path(path).resolve().relative_to(self.root).as_posix()
        except ValueError:
            return str(path)


# ------------------------------------------------------------------ operações
def op_list(j: Jail, path: str = ".", depth: int = 2) -> dict:
    base = j.resolve(path or ".")
    if not base.is_dir():
        return {"text": f"erro: '{path}' não é uma pasta"}
    depth = max(1, min(int(depth or 2), 3))
    lines: list[str] = []
    for cur, dirs, files in os.walk(base):
        rel_depth = len(Path(cur).relative_to(base).parts)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".hx")
                         and not os.path.islink(os.path.join(cur, d)))
        if rel_depth >= depth:
            dirs[:] = []
        indent = "  " * rel_depth
        if rel_depth > 0:
            lines.append(f"{indent[:-2]}{Path(cur).name}/")
        for f in sorted(files)[:200]:
            fp = os.path.join(cur, f)
            try:
                st = os.lstat(fp)
                size = st.st_size
            except OSError:
                size = 0
            mark = " -> link" if os.path.islink(fp) else ""
            lines.append(f"{indent}{f} ({size} B){mark}")
        if len(lines) > 400:
            lines.append("...[lista cortada]")
            break
    return {"text": "\n".join(lines) or "(pasta vazia)"}


def op_read(j: Jail, path: str, start_line: int = 1, max_lines: int = 300, max_bytes: int = 400_000) -> dict:
    p = j.resolve(path)
    if not p.is_file():
        return {"text": f"erro: arquivo '{path}' não existe. Use list_dir para ver o que há."}
    size = p.stat().st_size
    if size > max_bytes * 4:
        return {"text": f"erro: arquivo grande demais ({size} B). Use search para achar o trecho."}
    data = p.read_bytes()
    if b"\x00" in data[:4096]:
        return {"text": "erro: arquivo binário"}
    text = data.decode("utf-8", errors="replace").splitlines()
    start = max(1, int(start_line or 1))
    n = max(1, min(int(max_lines or 300), 800))
    chunk = text[start - 1:start - 1 + n]
    body = "\n".join(f"{i:>5}| {line}" for i, line in enumerate(chunk, start))
    more = len(text) - (start - 1 + len(chunk))
    if more > 0:
        body += f"\n...[mais {more} linhas; use start_line={start + len(chunk)}]"
    return {"text": body or "(arquivo vazio)"}


def op_cat(j: Jail, path: str, max_bytes: int = 2_000_000, allow_protected: bool = False) -> dict:
    """Conteúdo cru (para a plataforma, não para o modelo)."""
    p = j.resolve(path, allow_protected=allow_protected)
    if not p.is_file():
        return {"exists": False, "content": None}
    size = p.stat().st_size
    if size > max_bytes:
        return {"exists": True, "content": None, "size": size, "too_big": True}
    data = p.read_bytes()
    return {"exists": True, "size": size, "binary": b"\x00" in data[:4096],
            "content": data.decode("utf-8", errors="replace")}


def op_write(j: Jail, path: str, content: str, max_bytes: int = 400_000, allow_protected: bool = False,
             only_if_missing: bool = False) -> dict:
    p = j.resolve(path, for_write=True, allow_protected=allow_protected)
    if not isinstance(content, str):
        content = json.dumps(content, ensure_ascii=False, indent=2)
    if len(content.encode("utf-8")) > max_bytes:
        return {"text": f"erro: conteúdo maior que o limite ({max_bytes} B)", "written": False}
    existed = p.exists()
    if existed and only_if_missing:
        return {"text": "já existe", "written": False, "existed": True, "rel": j.rel(p)}
    if p.is_dir():
        return {"text": f"erro: '{path}' é uma pasta", "written": False}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    rel = j.rel(p)
    return {"text": f"ok: {'substituído' if existed else 'criado'} {rel} ({len(content.splitlines())} linhas)",
            "written": True, "existed": existed, "rel": rel}


def op_edit(j: Jail, path: str, old: str, new: str) -> dict:
    p = j.resolve(path, for_write=True)
    if not p.is_file():
        return {"text": f"erro: '{path}' não existe (use write_file para criar)", "written": False}
    text = p.read_text(encoding="utf-8", errors="replace")
    if not old:
        return {"text": "erro: 'old' vazio", "written": False}
    count = text.count(old)
    if count == 0:
        # dica para modelos pequenos: espaços diferentes são o erro mais comum
        squashed = re.sub(r"\s+", " ", old).strip()
        if squashed and squashed in re.sub(r"\s+", " ", text):
            return {"text": "erro: trecho existe mas com espaços/indentação diferentes. Leia o arquivo e copie exato.",
                    "written": False}
        return {"text": "erro: 'old' não encontrado. Leia o arquivo (read_file) e copie o trecho exato.", "written": False}
    if count > 1:
        return {"text": f"erro: 'old' aparece {count} vezes; inclua mais linhas de contexto para ficar único.",
                "written": False}
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    rel = j.rel(p)
    return {"text": f"ok: editado {rel}", "written": True, "rel": rel}


def op_search(j: Jail, pattern: str, glob: str = "", max_bytes: int = 400_000) -> dict:
    try:
        rx = re.compile(pattern)
    except re.error:
        rx = re.compile(re.escape(pattern))
    hits: list[str] = []
    for cur, dirs, files in os.walk(j.root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not os.path.islink(os.path.join(cur, d))]
        for f in files:
            if glob and not fnmatch.fnmatch(f, glob):
                continue
            fp = Path(cur) / f
            try:
                if fp.is_symlink() or fp.stat().st_size > max_bytes:
                    continue
                for i, line in enumerate(fp.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                    if rx.search(line):
                        hits.append(f"{fp.relative_to(j.root).as_posix()}:{i}: {line.strip()[:200]}")
                        if len(hits) >= 80:
                            return {"text": "\n".join(hits) + "\n...[mais resultados omitidos]"}
            except OSError:
                continue
    return {"text": "\n".join(hits) or "nenhum resultado"}


def op_stat(j: Jail, paths: list[str], allow_protected: bool = True) -> dict:
    out: dict[str, str | None] = {}
    for rel in paths or []:
        try:
            p = j.resolve(rel, allow_protected=allow_protected)
        except Denied:
            out[rel] = None
            continue
        out[rel] = "dir" if p.is_dir() else ("file" if p.is_file() else None)
    return {"items": out}


def op_detect_tests(j: Jail) -> dict:
    """Descobre o comando de testes (mesma ordem de engine/verify.py)."""
    root = j.root
    if (root / "verificar.sh").is_file():
        return {"command": "bash verificar.sh"}
    if any(root.glob("test_*.py")) or any(root.glob("tests/test_*.py")) or any(root.glob("tests/**/test_*.py")) \
            or (root / "pytest.ini").exists():
        return {"command": "python3 -m pytest -q -x --no-header -p no:cacheprovider"}
    pkg = root / "package.json"
    if pkg.is_file() and not pkg.is_symlink():
        try:
            scripts = json.loads(pkg.read_text(encoding="utf-8")).get("scripts", {})
            if "test" in scripts and "no test specified" not in scripts["test"]:
                return {"command": "npm test --silent"}
        except (ValueError, OSError, AttributeError):
            pass
    mk = root / "Makefile"
    if mk.is_file() and not mk.is_symlink() and "\ntest:" in "\n" + mk.read_text(encoding="utf-8", errors="ignore"):
        return {"command": "make test"}
    if (root / "go.mod").is_file():
        return {"command": "go test ./..."}
    if (root / "Cargo.toml").is_file():
        return {"command": "cargo test --quiet"}
    if any(root.glob("*.sln")) or any(root.glob("*.csproj")):
        return {"command": "dotnet test --nologo"}
    return {"command": ""}


# ------------------------------------------------------------------ anexos do usuário
# A plataforma grava os anexos na pasta do projeto COMO O AGENTE (como tudo aqui), mas o agente só lê:
# a jaula das ferramentas dele trata anexos/ como somente leitura. Imagens e binários são abertos
# aqui, como o agente, porque o arquivo pode ser hostil (amostra de malware, imagem malformada):
# um decodificador explorado atinge o usuário do agente, nunca a plataforma.
_PART = ".hxparcial"
_IMAGE_MAGIC = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF87a", "image/gif"),
                (b"GIF89a", "image/gif"), (b"BM", "image/bmp"))


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _under(j: Jail, rel: str, under: str) -> str:
    """Caminho relativo normalizado que precisa ficar dentro de <under>/ (sem seguir links)."""
    raw = str(rel or "").replace("\\", "/").strip().lstrip("/")
    parts = [x for x in raw.split("/") if x not in ("", ".")]
    if not parts or ".." in parts:
        raise Denied(f"caminho inválido: {rel}")
    norm = "/".join(parts)
    base = (under or "").strip("/")
    if base and not norm.startswith(base + "/"):
        raise Denied(f"só dentro de {base}/: {rel}")
    parent = j.resolve("/".join(parts[:-1]) or ".")
    if base and j.rel(parent) != base and not j.rel(parent).startswith(base + "/"):
        raise Denied(f"a pasta {base}/ não pode ser um link para outro lugar")
    return norm


def op_put(j: Jail, path: str, b64: str, part: int = 0, final: bool = True, under: str = "",
           max_bytes: int = 200_000_000) -> dict:
    """Grava bytes (base64) em partes: part=0 cria, as seguintes acrescentam; final=True põe o arquivo no
    lugar de uma vez (os.replace troca um link simbólico em vez de segui-lo). O temporário é aberto com
    O_NOFOLLOW: um link plantado no lugar dele faz a gravação falhar."""
    norm = _under(j, path, under)
    # a pasta é conferida (dentro do projeto, fora de .git/.hx/.agente); o nome final NÃO é seguido:
    # se o agente plantou um link no lugar do anexo, o os.replace troca o link pelo arquivo
    parent = j.resolve(os.path.dirname(norm) or ".")
    target = parent / os.path.basename(norm)
    rel = j.rel(parent)
    rel = f"{rel}/{target.name}" if rel not in ("", ".") else target.name
    for prot in j.protected:
        if rel == prot.rstrip("/") or rel.startswith(prot):
            raise Denied(f"pasta protegida: {prot}")
    data = base64.b64decode(b64 or "", validate=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name("." + target.name + _PART)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if int(part or 0) == 0 else os.O_APPEND)
    fd = os.open(tmp, flags | getattr(os, "O_NOFOLLOW", 0), 0o644)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    size = os.lstat(tmp).st_size
    if size > int(max_bytes):
        os.unlink(tmp)
        return {"text": f"erro: arquivo maior que o limite ({max_bytes} B)", "written": False}
    if not final:
        return {"written": False, "partial": size}
    if target.is_dir() and not target.is_symlink():
        os.unlink(tmp)
        return {"text": f"erro: '{norm}' é uma pasta", "written": False}
    os.chmod(tmp, 0o644)  # referência: nunca executável
    os.replace(tmp, target)
    return {"written": True, "rel": norm, "size": size, "sha256": _sha256_file(target)}


def op_hashes(j: Jail, paths: list[str], under: str = "") -> dict:
    """Tamanho e SHA-256 de cada arquivo (None se faltar, for pasta ou for um link simbólico)."""
    out: dict[str, dict | None] = {}
    for rel in paths or []:
        try:
            norm = _under(j, rel, under)
            p = j.resolve(norm)
        except Denied:
            out[rel] = None
            continue
        raw = j.root / norm
        if os.path.islink(raw) or not p.is_file():
            out[rel] = None
            continue
        out[rel] = {"size": p.stat().st_size, "sha256": _sha256_file(p)}
    return {"items": out}


def op_remove(j: Jail, path: str, under: str) -> dict:
    """Remove um arquivo (ou o link simbólico, sem segui-lo) dentro de <under>/."""
    if not (under or "").strip("/"):
        raise Denied("remover exige a pasta de origem")
    norm = _under(j, path, under)
    raw = j.root / norm
    if os.path.islink(raw):
        os.unlink(raw)
        return {"removed": True}
    p = j.resolve(norm)
    if p.is_file():
        p.unlink()
        return {"removed": True}
    return {"removed": False}


def _sniff_image(head: bytes) -> str:
    for magic, mime in _IMAGE_MAGIC:
        if head.startswith(magic):
            return mime
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return ""


def _image_size(head: bytes, mime: str) -> tuple[int, int] | None:
    try:
        if mime == "image/png" and head[12:16] == b"IHDR":
            return struct.unpack(">II", head[16:24])
        if mime == "image/gif":
            return struct.unpack("<HH", head[6:10])
    except struct.error:
        return None
    return None


def op_image(j: Jail, path: str, max_side: int = 1280, max_bytes: int = 3_800_000) -> dict:
    """Imagem pronta para o modelo: reduzida (lado maior <= max_side), girada pelo EXIF e sem os
    metadados (GPS da foto não sai daqui). Sem o Pillow, manda a original se for pequena."""
    p = j.resolve(path)
    if not p.is_file():
        return {"error": f"arquivo '{path}' não existe"}
    with p.open("rb") as fh:
        head = fh.read(64)
    mime = _sniff_image(head)
    if not mime:
        return {"error": f"'{path}' não é uma imagem (png, jpg, gif, webp ou bmp)"}
    size = p.stat().st_size
    max_side = max(256, min(int(max_side or 1280), 4096))
    try:
        from PIL import Image, ImageOps  # python3-pil (vem com os extras do agente)
    except ImportError:
        Image = None  # noqa: N806
    if Image is None:
        if mime == "image/bmp" or size > int(max_bytes):
            return {"error": f"imagem de {size} B: sem o Pillow (python3-pil) não dá para reduzir/converter"}
        wh = _image_size(head, mime)
        return {"mime": mime, "b64": base64.b64encode(p.read_bytes()).decode("ascii"), "resized": False,
                "width": wh[0] if wh else None, "height": wh[1] if wh else None, "bytes": size}
    Image.MAX_IMAGE_PIXELS = 90_000_000  # acima disso o Pillow recusa (bomba de descompressão)
    try:
        with Image.open(p) as src:
            src.seek(0)  # GIF animado: primeiro quadro
            im = ImageOps.exif_transpose(src)
            w0, h0 = im.size
            alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
            lossless = alpha or mime in ("image/png", "image/gif", "image/bmp")
            side = max_side
            for _ in range(4):
                cur = im.copy()
                if max(cur.size) > side:
                    cur.thumbnail((side, side))
                buf = io.BytesIO()
                if lossless:
                    cur.convert("RGBA" if alpha else "RGB").save(buf, "PNG")
                    out_mime = "image/png"
                    if buf.tell() > int(max_bytes) and not alpha:
                        buf = io.BytesIO()
                        cur.convert("RGB").save(buf, "JPEG", quality=90)
                        out_mime = "image/jpeg"
                else:
                    cur.convert("RGB").save(buf, "JPEG", quality=88)
                    out_mime = "image/jpeg"
                if buf.tell() <= int(max_bytes):
                    return {"mime": out_mime, "b64": base64.b64encode(buf.getvalue()).decode("ascii"),
                            "width": cur.size[0], "height": cur.size[1], "resized": cur.size != (w0, h0),
                            "original": [w0, h0], "bytes": buf.tell()}
                side = int(side * 0.75)
    except Exception as exc:  # noqa: BLE001 - imagem malformada: vira mensagem para o modelo
        return {"error": f"não consegui abrir a imagem: {exc}"[:300]}
    return {"error": "imagem grande demais mesmo reduzida"}


_ELF_MACHINE = {3: "x86", 8: "MIPS", 20: "PowerPC", 21: "PowerPC64", 40: "ARM", 62: "x86-64", 183: "AArch64",
                243: "RISC-V", 258: "LoongArch"}
_PE_MACHINE = {0x14C: "x86", 0x8664: "x86-64", 0xAA64: "ARM64", 0x1C0: "ARM", 0x1C4: "ARMv7 (Thumb-2)"}


def _elf(head: bytes) -> str:
    bits = {1: "32 bits", 2: "64 bits"}.get(head[4], "?")
    order = "<" if head[5] == 1 else ">"
    etype, machine = struct.unpack(order + "HH", head[16:20])
    kind = {1: "objeto relocável", 2: "executável", 3: "biblioteca/PIE (ET_DYN)", 4: "core dump"}.get(etype, f"tipo {etype}")
    return f"ELF {bits}, {'little' if order == '<' else 'big'}-endian, {kind}, {_ELF_MACHINE.get(machine, f'máquina {machine}')}"


def _pe(data: bytes) -> str:
    try:
        off = struct.unpack("<I", data[0x3C:0x40])[0]
        if data[off:off + 4] != b"PE\0\0":
            return "MZ (DOS) sem cabeçalho PE nos primeiros bytes"
        machine, _nsec, _ts, _sym, _nsym, opt_size, chars = struct.unpack("<HHIIIHH", data[off + 4:off + 24])
        opt = off + 24
        magic = struct.unpack("<H", data[opt:opt + 2])[0]
        plus = magic == 0x20B
        sub = struct.unpack("<H", data[opt + 68:opt + 70])[0] if len(data) >= opt + 70 else 0
        dd = opt + (112 if plus else 96)
        clr = struct.unpack("<II", data[dd + 14 * 8:dd + 14 * 8 + 8]) if len(data) >= dd + 15 * 8 else (0, 0)
        parts = ["PE32+" if plus else "PE32", _PE_MACHINE.get(machine, f"máquina 0x{machine:x}"),
                 "DLL" if chars & 0x2000 else "executável",
                 {2: "janela (GUI)", 3: "console", 1: "nativo/driver"}.get(sub, f"subsistema {sub}")]
        if clr[1]:
            parts.append(".NET (código gerenciado: dá para descompilar)")
        return "Windows " + ", ".join(parts)
    except (struct.error, IndexError):
        return "MZ/PE com cabeçalho incompleto"


def _identify(p: Path, head: bytes) -> tuple[str, str]:
    mime = _sniff_image(head)
    if mime:
        return "imagem", mime
    if head.startswith(b"\x7fELF") and len(head) >= 20:
        return "binario", _elf(head)
    if head.startswith(b"MZ"):
        return "binario", _pe(head)
    if head[:4] in (b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe"):
        return "binario", "Mach-O (macOS/iOS)"
    if head.startswith(b"\xca\xfe\xba\xbe") and len(head) >= 8:
        n = struct.unpack(">I", head[4:8])[0]
        return ("binario", f"Mach-O universal ({n} arquiteturas)") if n < 30 else ("binario", "classe Java (.class)")
    if head.startswith(b"dex\n"):
        return "binario", "Android DEX (bytecode Dalvik)"
    if head.startswith(b"\0asm"):
        return "binario", "WebAssembly"
    if head.startswith(b"%PDF-"):
        return "documento", "PDF"
    if head.startswith(b"SQLite format 3\0"):
        return "dados", "banco SQLite"
    if head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06"):
        return "compactado", "ZIP"
    for magic, name in ((b"\x1f\x8b", "gzip"), (b"\xfd7zXZ\0", "xz"), (b"7z\xbc\xaf\x27\x1c", "7-Zip"),
                        (b"Rar!\x1a\x07", "RAR"), (b"BZh", "bzip2")):
        if head.startswith(magic):
            return "compactado", name
    if head[4:8] == b"ftyp":
        return "video", "MP4/MOV"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "video", "Matroska/WebM"
    if head[:4] == b"RIFF" and head[8:12] in (b"WAVE", b"AVI "):
        return ("audio", "WAV") if head[8:12] == b"WAVE" else ("video", "AVI")
    if head.startswith((b"ID3", b"OggS", b"fLaC")) or head[:2] in (b"\xff\xfb", b"\xff\xf3"):
        return "audio", "áudio (MP3/OGG/FLAC)"
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "texto", "texto UTF-16"
    if b"\0" not in head:
        try:
            with p.open("rb") as fh:
                sample = fh.read(65536)
            sample.decode("utf-8")
            return "texto", "texto UTF-8"
        except UnicodeDecodeError as exc:
            if exc.start > len(sample) - 4:  # caractere cortado no fim da amostra
                return "texto", "texto UTF-8"
            return "texto", "texto (não UTF-8)"
    return "binario", "dados binários (formato não reconhecido)"


def _hexdump(data: bytes) -> str:
    lines = []
    for i in range(0, len(data), 16):
        row = data[i:i + 16]
        hexs = " ".join(f"{b:02x}" for b in row)
        txt = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
        lines.append(f"{i:08x}  {hexs:<47}  |{txt}|")
    return "\n".join(lines)


_ASCII = re.compile(rb"[\x20-\x7e]{6,}")
_UTF16 = re.compile(rb"(?:[\x20-\x7e]\x00){6,}")


def _strings(p: Path, max_n: int = 120, max_scan: int = 8_000_000) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    with p.open("rb") as fh:
        data = fh.read(max_scan)
    for rx, enc in ((_ASCII, "ascii"), (_UTF16, "utf-16-le")):
        for m in rx.finditer(data):
            s = m.group(0).decode(enc, errors="replace")[:200]
            if s in seen:
                continue
            seen.add(s)
            out.append(s)
            if len(out) >= max_n:
                return out
    return out


def op_inspect(j: Jail, path: str, max_strings: int = 120, preview_chars: int = 4000) -> dict:
    """Ficha do arquivo para planejar sem executar nada: tipo (arquitetura de ELF/PE, .NET, APK...),
    SHA-256, começo em hexadecimal e textos legíveis (strings), ou a prévia de um arquivo de texto."""
    p = j.resolve(path)
    if not p.is_file():
        return {"error": f"arquivo '{path}' não existe"}
    with p.open("rb") as fh:
        head = fh.read(4096)
    kind, detail = _identify(p, head)
    out: dict = {"tamanho": p.stat().st_size, "sha256": _sha256_file(p), "tipo": kind, "detalhe": detail}
    if kind == "texto":
        enc = "utf-16" if detail == "texto UTF-16" else "utf-8"
        with p.open("rb") as fh:
            raw = fh.read(max(1000, int(preview_chars)) * 4)
        text = raw.decode(enc, errors="replace")
        out["previa"] = text[: int(preview_chars)]
        out["cortado"] = len(text) > int(preview_chars) or p.stat().st_size > len(raw)
        return out
    out["hexdump"] = _hexdump(head[:256])
    if kind == "compactado" and detail == "ZIP":
        try:
            with zipfile.ZipFile(p) as zf:
                infos = zf.infolist()
                names = {i.filename for i in infos}
            if "AndroidManifest.xml" in names and any(n.endswith(".dex") for n in names):
                out["detalhe"] = "APK (app Android)"
            elif "META-INF/MANIFEST.MF" in names:
                out["detalhe"] = "JAR (Java)"
            elif "[Content_Types].xml" in names:
                kinds = {"word/": "DOCX (Word)", "xl/": "XLSX (Excel)", "ppt/": "PPTX (PowerPoint)"}
                out["detalhe"] = next((v for k, v in kinds.items() if any(n.startswith(k) for n in names)), "Office")
            out["conteudo"] = [f"{i.filename} ({i.file_size} B)" for i in infos[:200]]
            if len(infos) > 200:
                out["conteudo"].append(f"...mais {len(infos) - 200} itens")
        except (zipfile.BadZipFile, OSError, ValueError) as exc:
            out["conteudo_erro"] = str(exc)[:200]
    if kind in ("binario", "compactado", "dados", "documento"):
        out["strings"] = _strings(p, max(10, min(int(max_strings), 400)))
    return out


OPS = {"list": op_list, "read": op_read, "cat": op_cat, "write": op_write, "edit": op_edit,
       "search": op_search, "stat": op_stat, "detect_tests": op_detect_tests, "put": op_put, "hashes": op_hashes,
       "remove": op_remove, "image": op_image, "inspect": op_inspect}


def handle(root: str, req: dict) -> dict:
    op = req.get("op")
    fn = OPS.get(op)
    if fn is None:
        return {"ok": False, "error": f"operação desconhecida: {op}"}
    j = Jail(root, tuple(req.get("protected") or DEFAULT_PROTECTED), tuple(req.get("readonly") or ()))
    args = req.get("args") or {}
    try:
        res = fn(j, **{k: v for k, v in args.items() if k in fn.__code__.co_varnames})
        return {"ok": True, **res}
    except (Denied, PermissionError) as exc:
        return {"ok": False, "denied": True, "error": str(exc)}
    except TypeError as exc:
        return {"ok": False, "error": f"argumentos inválidos: {exc}"}
    except (OSError, UnicodeError, ValueError, RuntimeError, struct.error) as exc:
        return {"ok": False, "error": str(exc)}


def main() -> int:
    try:
        req = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except ValueError as exc:
        res = {"ok": False, "error": f"pedido inválido: {exc}"}
    else:
        res = handle(os.getcwd(), req)
    sys.stdout.write(MARK + json.dumps(res, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
