"""Bounded Python AST triage. Project code is never imported or executed."""
import ast
import hashlib
import os
import stat
from pathlib import Path

RULES = {
    'shell': ('CWE-78', 'high', 'Execucao com shell=True: verificar se ha entrada externa e preferir argv sem shell.'),
    'dynamic': ('CWE-95', 'high', 'Interpretacao dinamica com eval/exec: revisar origem do texto e eliminar interpretacao quando possivel.'),
    'deserialize': ('CWE-502', 'high', 'Desserializacao de dados: confirmar origem confiavel e evitar formatos executaveis.'),
    'sql': ('CWE-89', 'high', 'SQL montado dinamicamente: revisar entrada e usar parametros do driver.'),
    'secret': ('CWE-798', 'medium', 'Constante em nome sensivel: revisar se e credencial real. O valor foi omitido.'),
    'debug': ('CWE-489', 'medium', 'Debug habilitado: verificar ambiente e desabilitar em producao.'),
}

def scan(root):
    root = Path(root).resolve()
    findings, files, skipped, unparsed = [], [], 0, 0
    total = 0
    limited = False
    def add(rule, node, relative):
        if len(findings) >= 200:
            return
        cwe, severity, message = RULES[rule]
        findings.append({'rule': rule, 'cwe': cwe, 'severity': severity, 'file': relative, 'line': node.lineno, 'message': message,
                         'reference': 'https://cwe.mitre.org/data/definitions/' + cwe.split('-')[1] + '.html'})
    for directory, directories, names in os.walk(root, followlinks=False):
        directories[:] = sorted(name for name in directories if name not in ('.git', '.agente', '.venv', 'venv', 'node_modules', '__pycache__') and not (Path(directory) / name).is_symlink())
        for name in sorted(names):
            if not name.endswith('.py'):
                continue
            path = Path(directory) / name
            try:
                with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
                    info = os.fstat(stream.fileno())
                    if not stat.S_ISREG(info.st_mode) or info.st_size > 128 * 1024:
                        skipped += 1
                        continue
                    if len(files) >= 300 or total + info.st_size > 2 * 1024 * 1024:
                        limited = True
                        break
                    source = stream.read(128 * 1024 + 1)
                if len(source) > 128 * 1024:
                    skipped += 1
                    continue
                total += len(source)
                relative = str(path.relative_to(root))
                files.append({'file': relative, 'sha256': hashlib.sha256(source).hexdigest(), 'parsed': False})
                try:
                    tree = ast.parse(source, filename=relative)
                    files[-1]['parsed'] = True
                except (SyntaxError, ValueError):
                    unparsed += 1
                    continue
                for node in ast.walk(tree):
                    if isinstance(node, ast.Call):
                        function = node.func
                        short = function.id if isinstance(function, ast.Name) else function.attr if isinstance(function, ast.Attribute) else ''
                        module = function.value.id if isinstance(function, ast.Attribute) and isinstance(function.value, ast.Name) else ''
                        if short in ('eval', 'exec'):
                            add('dynamic', node, relative)
                        if short in ('run', 'Popen', 'call', 'check_call', 'check_output') and any(k.arg == 'shell' and isinstance(k.value, ast.Constant) and k.value.value is True for k in node.keywords):
                            add('shell', node, relative)
                        if module in ('pickle', 'marshal') and short in ('load', 'loads'):
                            add('deserialize', node, relative)
                        if short in ('execute', 'executemany') and node.args and isinstance(node.args[0], (ast.JoinedStr, ast.BinOp, ast.Call)):
                            add('sql', node, relative)
                        if short == 'run' and any(k.arg == 'debug' and isinstance(k.value, ast.Constant) and k.value.value is True for k in node.keywords):
                            add('debug', node, relative)
                    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str) and node.value.value:
                        if any(isinstance(target, ast.Name) and any(part in target.id.lower() for part in ('password', 'api_key', 'secret', 'access_token')) for target in node.targets):
                            add('secret', node, relative)
            except (OSError, UnicodeError):
                skipped += 1
        if limited:
            break
    return {'engine': 'hx-python-ast-v1', 'findings': sorted(findings, key=lambda f: (f['file'], f['line'], f['rule'])),
            'coverage': {'files': len(files), 'bytes': total, 'skipped': skipped, 'unparsed': unparsed, 'limited': limited, 'findingLimitReached': len(findings) >= 200}, 'evidence': files,
            'limitations': ['Triagem heuristica: indicios exigem revisao; ausencia de achados nao prova seguranca.', 'Somente Python; sem analise de fluxo, dependencias, CVEs, rede ou exploracao.', 'Nenhum codigo do projeto foi executado e nenhum valor de credencial foi incluido.']}
