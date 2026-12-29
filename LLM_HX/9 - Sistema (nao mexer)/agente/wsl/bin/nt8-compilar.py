#!/usr/bin/env python3
"""nt8-compilar - confere se o NinjaScript do projeto compila, como no NinjaTrader 8.

Uso: nt8-compilar [pasta] [--avisos] [--detalhes] [--langversion 12.0]
     nt8-compilar --preparar      (so baixa o pacote de referencia do .NET Framework 4.8; usado na instalacao)

Junta os .cs do projeto com a copia do seu Custom do NinjaTrader (/opt/agente-hx-extras/nt8): um arquivo
do projeto substitui o de mesmo caminho (ou de mesmo nome) na copia; os outros entram como novos. Compila
tudo junto como o NinjaTrader faz (.NET Framework 4.8, x64, C# 12) e mostra primeiro os erros do projeto.
Nao mexe na pasta do projeto: a compilacao acontece em ~/.cache/agente-hx/nt8.
Codigo de saida: 0 = compilou; 1 = erro de compilacao; 2 = faltou algo (SDK do .NET, copia do NinjaTrader).
"""
import argparse
import fcntl
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

EXTRAS = Path(os.environ.get("AGENTE_HX_EXTRAS_DIR", "/opt/agente-hx-extras"))
NT8 = EXTRAS / "nt8"
CUSTOM = NT8 / "custom"
REF = NT8 / "ref"
DOTNET = EXTRAS / "dotnet" / "dotnet"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "agente-hx" / "nt8"
LANG_PADRAO = os.environ.get("NT8_LANGVERSION", "12.0")   # o proprio NinjaTrader usa recursos do C# 12
PACOTE_REF = ("Microsoft.NETFramework.ReferenceAssemblies.net48", "1.0.3")
PULAR = {"bin", "obj", "node_modules"}                  # pastas ignoradas (alem das ocultas)
FRAMEWORK = ["System", "System.ComponentModel.DataAnnotations", "System.Core", "System.Net.Http",
             "System.Web.Extensions", "System.Windows.Forms", "System.Xaml", "System.Xml", "System.Xml.Linq",
             "Microsoft.CSharp", "System.Management", "WindowsBase", "PresentationCore",
             "PresentationFramework", "UIAutomationProvider", "System.Drawing", "System.Data",
             "System.Runtime.Serialization", "System.ServiceModel"]
# avisos comuns no codigo gerado pelo NinjaTrader e nos arquivos de terceiros (nao bloqueiam no NinjaTrader)
SEM_AVISO = ("CS0108;CS0436;CS0067;CS0105;CS0109;CS0612;CS0659;CS0661;CS0660;CS1998;CS4014;CS8321;CS0114;"
             "CS0162;CS0168;CS0169;CS0219;CS0414;CS0618;CS0649;CS1591;MSB3270;MSB3277;NU1603;NU1701")
RE_DIAG = re.compile(r"^(?P<arq>.*?)\((?P<lin>\d+),(?P<col>\d+)(?:,\d+,\d+)?\): (?P<tipo>error|warning) "
                     r"(?P<cod>[A-Za-z]+\d+): (?P<msg>.*?)(?: \[[^\]]*\])?\s*$")
RE_DIAG_SEM_LINHA = re.compile(r"^(?P<arq>.*?)\s*: (?P<tipo>error|warning) (?P<cod>[A-Za-z]+\d+): "
                               r"(?P<msg>.*?)(?: \[[^\]]*\])?\s*$")


def msbuild_item(caminho):
    """Caminho seguro para Include/HintPath do MSBuild (escapa caracteres especiais e o XML)."""
    s = str(caminho)
    for c, troca in (("%", "%25"), ("$", "%24"), ("@", "%40"), ("'", "%27"), (";", "%3B"),
                     ("?", "%3F"), ("*", "%2A")):
        s = s.replace(c, troca)
    return escape(s, {'"': "&quot;"})


def listar_cs(raiz):
    saida = []
    for pasta, subpastas, arquivos in os.walk(raiz):
        subpastas[:] = sorted(d for d in subpastas if not d.startswith(".") and d.lower() not in PULAR)
        for nome in sorted(arquivos):
            if nome.lower().endswith(".cs"):
                saida.append(Path(pasta) / nome)
    return saida


def ordem_trocada(texto):
    """Indicador cuja regiao gerada nao segue a ordem em que os parametros sao declarados: compila aqui, mas o
    NinjaTrader refaz a regiao na ordem da declaracao e as chamadas quebram. Devolve (declarada, gerada) ou None."""
    corpo, _, gerado = texto.partition("NinjaScript generated code")
    if len(re.findall(r"class \w+\s*:\s*Indicator\b", corpo)) != 1:
        return None   # shortcut: so arquivo com um indicador; separar por classe se alguem juntar varios
    declarada, atributos = [], ""
    for linha in map(str.strip, corpo.splitlines()):
        if linha.startswith("["):
            atributos += linha
        m = re.search(r"\bpublic\s+(?:override\s+)?[\w.<>\[\]?]+\s+(\w+)\s*(?:$|\{|//)", linha)
        if m and "NinjaScriptProperty" in atributos:
            declarada.append(m.group(1))
        if m or (linha and not linha.startswith(("[", "//"))):
            atributos = ""
    g = re.search(r"public (\w+) \1\(([^)]*)\)", gerado)
    gerada = [x.split()[-1] for x in g.group(2).split(",") if x.strip()] if g else []
    a, b = [x.lower() for x in declarada], [x.lower() for x in gerada]
    return (declarada, gerada) if a != b and sorted(a) == sorted(b) else None


def montar_csproj(lang, arquivos, refs):
    linhas = ['<Project Sdk="Microsoft.NET.Sdk">', "  <PropertyGroup>",
              "    <TargetFramework>net48</TargetFramework>", "    <OutputType>Library</OutputType>",
              "    <AssemblyName>NinjaTrader.Custom</AssemblyName>",
              "    <LangVersion>%s</LangVersion>" % escape(lang),
              "    <PlatformTarget>x64</PlatformTarget>", "    <EnableDefaultItems>false</EnableDefaultItems>",
              "    <GenerateAssemblyInfo>false</GenerateAssemblyInfo>", "    <AllowUnsafeBlocks>true</AllowUnsafeBlocks>",
              "    <ProduceReferenceAssembly>false</ProduceReferenceAssembly>",
              "    <AutoGenerateBindingRedirects>false</AutoGenerateBindingRedirects>",
              "    <ResolveAssemblyReferenceIgnoreTargetFrameworkAttributeVersionMismatch>true"
              "</ResolveAssemblyReferenceIgnoreTargetFrameworkAttributeVersionMismatch>",
              "    <Nullable>disable</Nullable>", "    <ImplicitUsings>disable</ImplicitUsings>",
              "    <DebugType>none</DebugType>", "    <UseSharedCompilation>false</UseSharedCompilation>",
              "    <SatelliteResourceLanguages>en</SatelliteResourceLanguages>",
              "    <NoWarn>$(NoWarn);%s</NoWarn>" % SEM_AVISO, "  </PropertyGroup>",
              "  <ItemGroup>",
              '    <PackageReference Include="%s" Version="%s" PrivateAssets="all" />' % PACOTE_REF,
              "  </ItemGroup>"]
    if arquivos is not None:
        linhas.append("  <ItemGroup>")
        linhas += ['    <Reference Include="%s" />' % r for r in FRAMEWORK]
        for dll in refs:
            linhas.append('    <Reference Include="%s"><HintPath>%s</HintPath><Private>false</Private></Reference>'
                          % (msbuild_item(dll.stem), msbuild_item(dll)))
        linhas.append("  </ItemGroup>")
        linhas.append("  <ItemGroup>")
        linhas += ['    <Compile Include="%s" />' % msbuild_item(a) for a in arquivos]
        linhas.append("  </ItemGroup>")
    linhas.append("</Project>")
    return "\n".join(linhas) + "\n"


def rodar_dotnet(argumentos, pasta, limite=900):
    env = dict(os.environ)
    env.update({"DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1", "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1",
                "DOTNET_CLI_UI_LANGUAGE": "en-US", "MSBUILDDISABLENODEREUSE": "1",
                "DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE": "1", "DOTNET_GENERATE_ASPNET_CERTIFICATE": "false",
                "NUGET_XMLDOC_MODE": "skip", "DOTNET_ROOT": str(DOTNET.parent)})
    try:
        r = subprocess.run([str(DOTNET)] + argumentos, cwd=pasta, env=env, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=limite)
    except subprocess.TimeoutExpired:
        return 124, "a compilacao passou de %d s e foi interrompida" % limite
    return r.returncode, r.stdout.decode("utf-8", "replace")


def checar_ambiente():
    if not DOTNET.exists():
        print("nt8-compilar: falta o SDK do .NET em %s (rode o ATUALIZAR-SCRIPTS no Windows)." % DOTNET.parent)
        return False
    if not CUSTOM.is_dir() or not REF.is_dir():
        print("nt8-compilar: falta a copia do NinjaTrader em %s. Ela vem do Windows: com o NinjaTrader 8"
              " instalado, rode o ATUALIZAR-SCRIPTS (ou abra o agente por um atalho)." % NT8)
        return False
    return True


def preparar():
    if not DOTNET.exists():
        print("nt8-compilar: falta o SDK do .NET em %s" % DOTNET.parent)
        return 2
    pasta = CACHE / "_preparo"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "preparo.csproj").write_text(montar_csproj(LANG_PADRAO, None, []), encoding="utf-8")
    cod, saida = rodar_dotnet(["restore", "preparo.csproj", "-nologo", "-v:q", "--disable-build-servers"], pasta, 600)
    if cod != 0:
        print(saida[-3000:])
        print("nt8-compilar: nao consegui baixar %s %s (internet?)" % PACOTE_REF)
        return 2
    print("nt8-compilar: pronto (pacote de referencia do .NET Framework 4.8 no cache do NuGet).")
    return 0


def compilar(raiz, lang, avisos, detalhes):
    if not checar_ambiente():
        return 2
    projeto = listar_cs(raiz)
    if not projeto:
        print("nt8-compilar: nenhum arquivo .cs em %s - nada para compilar." % raiz)
        return 0
    copia = listar_cs(CUSTOM)
    por_caminho = {a.relative_to(CUSTOM).as_posix().lower(): a for a in copia}
    por_nome = {}
    for a in copia:
        por_nome.setdefault(a.name.lower(), []).append(a)
    substituidos, mapa = set(), []
    for arq in projeto:
        rel = arq.relative_to(raiz).as_posix()
        alvo = por_caminho.get(rel.lower())
        if alvo is None:
            candidatos = [c for c in por_nome.get(arq.name.lower(), []) if c not in substituidos]
            if len(candidatos) > 1:   # mesmo nome em pastas diferentes: fica o de caminho mais parecido
                candidatos = [c for c in candidatos
                              if c.relative_to(CUSTOM).as_posix().lower().endswith(rel.lower())] or []
            alvo = candidatos[0] if len(candidatos) == 1 else None
        if alvo is not None:
            substituidos.add(alvo)
        mapa.append((rel, alvo.relative_to(CUSTOM).as_posix() if alvo is not None else None))
    arquivos = [a for a in copia if a not in substituidos] + projeto
    refs = sorted(REF.glob("*.dll"), key=lambda p: p.name.lower())

    pasta = CACHE / hashlib.sha1(str(raiz).encode("utf-8")).hexdigest()[:12]
    pasta.mkdir(parents=True, exist_ok=True)
    with open(pasta / "compilando.lock", "w") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        (pasta / "NinjaTrader.Custom.csproj").write_text(montar_csproj(lang, arquivos, refs), encoding="utf-8")
        cod, saida = rodar_dotnet(["build", "NinjaTrader.Custom.csproj", "-c", "Release", "-nologo", "-v:q",
                                   "-clp:NoSummary;ForceNoAlign", "--disable-build-servers", "-nodeReuse:false",
                                   "-p:UseSharedCompilation=false", "-p:LangVersion=%s" % lang], pasta)

    raiz_txt, custom_txt = str(raiz) + "/", str(CUSTOM) + "/"
    vistos, erros_proj, erros_copia, erros_outros, avisos_proj = set(), [], [], [], []
    for linha in saida.splitlines():
        m = RE_DIAG.match(linha.strip()) or RE_DIAG_SEM_LINHA.match(linha.strip())
        if not m:
            continue
        d = m.groupdict()
        chave = (d["arq"], d.get("lin"), d.get("col"), d["cod"], d["msg"])
        if chave in vistos:
            continue
        vistos.add(chave)
        onde = d["arq"]
        pos = "(%s,%s)" % (d["lin"], d["col"]) if d.get("lin") else ""
        if onde.startswith(raiz_txt):
            texto = "%s%s: %s %s: %s" % (onde[len(raiz_txt):], pos, d["tipo"], d["cod"], d["msg"])
            (erros_proj if d["tipo"] == "error" else avisos_proj).append(texto)
        elif d["tipo"] != "error":
            continue
        elif onde.startswith(custom_txt):
            erros_copia.append("NinjaTrader/%s%s: error %s: %s" % (onde[len(custom_txt):], pos, d["cod"], d["msg"]))
        else:
            erros_outros.append("%s%s: error %s: %s" % (os.path.basename(onde) or onde, pos, d["cod"], d["msg"]))

    for arq in projeto:
        if arq.parent == raiz and arq.name.startswith("@"):
            erros_proj.append("%s: error HX0002: copia solta de um arquivo do NinjaTrader. Apague: levada junto para o"
                              " NinjaTrader, fica duplicada e nada mais compila." % arq.name)
        troca = ordem_trocada(arq.read_text(encoding="utf-8-sig", errors="replace"))
        if troca:
            erros_proj.append("%s: error HX0001: a regiao gerada recebe (%s), mas os parametros sao declarados na ordem (%s)."
                              " O NinjaTrader refaz a regiao na ordem da declaracao: use essa ordem na regiao e em quem chama."
                              % (arq.relative_to(raiz).as_posix(), ", ".join(troca[1]), ", ".join(troca[0])))

    novos = sum(1 for _, alvo in mapa if alvo is None)
    resumo = "%d arquivo(s) do projeto: %d substitui(em) arquivo(s) do NinjaTrader, %d novo(s); C# %s" % (
        len(projeto), len(projeto) - novos, novos, lang)
    if detalhes:
        for rel, alvo in mapa:
            print("  %s -> %s" % (rel, ("substitui NinjaTrader/" + alvo) if alvo else "novo"))
    total = len(erros_proj) + len(erros_copia) + len(erros_outros)
    if cod == 0 and total == 0:
        print("nt8-compilar: OK - compilou sem erros (%s)." % resumo)
    else:
        if total == 0:   # falhou sem erro reconhecivel: mostra o fim da saida
            erros_outros = [l for l in saida.splitlines() if l.strip()][-25:] or ["(sem saida)"]
        print("nt8-compilar: FALHOU - %d erro(s) no projeto, %d em arquivos do NinjaTrader/Custom (%s)."
              % (len(erros_proj), len(erros_copia), resumo))
        for e in erros_proj[:40]:
            print(e)
        if len(erros_proj) > 40:
            print("... mais %d erro(s) no projeto" % (len(erros_proj) - 40))
        if erros_copia:
            print("Erros em arquivos do NinjaTrader/Custom que dependem do seu codigo (ou ja existiam la):")
            for e in erros_copia[:15]:
                print("  " + e)
            if len(erros_copia) > 15:
                print("  ... mais %d" % (len(erros_copia) - 15))
        for e in erros_outros[:25]:
            print(e)
        if any((" CS0101:" in e or " CS0111:" in e) for e in erros_proj + erros_copia):
            print("Dica: CS0101/CS0111 = o mesmo tipo ou metodo aparece duas vezes. Se o arquivo ja existe no"
                  " NinjaTrader com outro nome, use o MESMO nome (e a mesma pasta) para substituir a versao de la."
                  " A copia fica em %s (rode com --detalhes para ver o que cada arquivo substitui)." % CUSTOM)
    if avisos_proj:
        if avisos:
            print("Avisos nos seus arquivos:")
            for a in avisos_proj[:40]:
                print("  " + a)
        else:
            print("(%d aviso(s) nos seus arquivos: nt8-compilar --avisos para ver)" % len(avisos_proj))
    return 0 if (cod == 0 and total == 0) else 1


def main():
    p = argparse.ArgumentParser(prog="nt8-compilar", description=__doc__.split("\n\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pasta", nargs="?", default=".", help="pasta do projeto (padrao: a atual)")
    p.add_argument("--avisos", action="store_true", help="mostra tambem os avisos dos arquivos do projeto")
    p.add_argument("--detalhes", action="store_true", help="mostra o que cada arquivo do projeto substitui")
    p.add_argument("--langversion", default=LANG_PADRAO, help="versao do C# (padrao: %(default)s)")
    p.add_argument("--preparar", action="store_true", help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.preparar:
        return preparar()
    if not re.fullmatch(r"\d+(\.\d+)?|latest|preview", a.langversion):
        print("nt8-compilar: --langversion invalido: %s" % a.langversion)
        return 2
    raiz = Path(a.pasta).resolve()
    if not raiz.is_dir():
        print("nt8-compilar: pasta nao encontrada: %s" % raiz)
        return 2
    return compilar(raiz, a.langversion, a.avisos, a.detalhes)


if __name__ == "__main__":
    sys.exit(main())
