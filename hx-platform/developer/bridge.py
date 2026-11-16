"""Fixed WSL bridge. Terminal commands run only inside the offline sandbox."""
import fcntl
import json
import os
import re
import stat
import subprocess
import sys
import signal
import threading
import urllib.request
from pathlib import Path

ROOT = Path('/home/agente/projetos')
TEMPLATE = Path('/opt/agente-hx/modelo-projeto')
NAME = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')
DOCUMENTS = ('SPEC.md', 'PLAN.md', 'PROGRESS.md', 'RELATORIO.md')

def project(name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError('Nome de projeto invalido')
    path = ROOT / name
    if path.is_symlink() or path.resolve().parent != ROOT.resolve():
        raise ValueError('Projeto fora da pasta permitida')
    return path

def read(path, limit=65536, tail=False):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('Documento invalido')
            if tail:
                stream.seek(max(0, info.st_size - limit))
            value = stream.read(limit + 1)
            return {'text': value[:limit].decode('utf-8', errors='replace'), 'truncated': info.st_size > limit}
    except FileNotFoundError:
        return {'text': '', 'missing': True, 'truncated': False}

def held(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return False
    with os.fdopen(fd) as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('Trava invalida')
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(stream, fcntl.LOCK_UN)
            return False
        except BlockingIOError:
            return True

def overview(path):
    for directory in (path / '.agente', path / '.agente/logs', path / '.agente/platform'):
        if directory.is_symlink():
            raise ValueError('Atalho de diretorio nao permitido')
    plan = read(path / 'PLAN.md')
    tasks = []
    for line in plan['text'].splitlines():
        match = re.match(r'^\s*[-*]\s+\[([ xX!])\]\s+(.+)$', line)
        if match:
            tasks.append({'status': {' ': 'pending', 'x': 'done', 'X': 'done', '!': 'blocked'}[match[1]], 'text': match[2][:500]})
    return {'name': path.name, 'tasks': tasks[:500], 'truncated': plan['truncated'] or len(tasks) > 500,
            'loopRunning': held(path / '.agente/loop.lock'), 'chatRunning': held(path / '.agente/conversa.lock'),
            'counts': {status: sum(t['status'] == status for t in tasks) for status in ('pending', 'done', 'blocked')}}

def main(request):
    action = request.get('action')
    if action == 'security-lab':
        source = request.get('labSource')
        if not isinstance(source, str) or len(source) > 15000:
            raise ValueError('Laboratorio invalido')
        namespace = {'__name__': 'hx_security_lab'}
        exec(compile(source, '<hx-security-lab>', 'exec'), namespace)
        return namespace['run_lab'](request)
    if action == 'code-check':
        source = request.get('checkerSource')
        if not isinstance(source, str) or len(source) > 10000:
            raise ValueError('Verificador invalido')
        namespace = {'__name__': 'hx_code_check'}
        exec(compile(source, '<hx-code-check>', 'exec'), namespace)
        return namespace['check'](request)
    if action == 'lab':
        if request.get('id') == 'sql-parameters':
            import sqlite3
            database = sqlite3.connect(':memory:')
            database.execute('CREATE TABLE usuarios (nome TEXT, senha TEXT)')
            database.executemany('INSERT INTO usuarios VALUES (?, ?)', [('ana', 'senha-sintetica-a'), ('bruno', 'senha-sintetica-b')])
            cases = []
            for name, password in [('ana', 'senha-sintetica-a'), ("' OR 1=1 --", 'errada')]:
                # Deliberately unsafe query, confined to this disposable in-memory lab.
                unsafe = database.execute("SELECT nome FROM usuarios WHERE nome='" + name + "' AND senha='" + password + "'").fetchall()
                safe = database.execute('SELECT nome FROM usuarios WHERE nome=? AND senha=?', (name, password)).fetchall()
                cases.append({'input': name, 'unsafeRows': len(unsafe), 'parameterizedRows': len(safe)})
            database.close()
            return {'id': 'sql-parameters', 'environment': 'SQLite descartavel em memoria; dados sinteticos', 'cases': cases, 'conclusion': 'Parametros mantem entrada como dado e impedem que a entrada altere a estrutura da consulta.'}
        if request.get('id') == 'integrity':
            import hashlib
            original = b'artefato sintetico aprovado'
            changed = b'artefato sintetico alterado'
            return {'id': 'integrity', 'environment': 'Bytes sinteticos; nenhum arquivo foi modificado', 'original': hashlib.sha256(original).hexdigest(), 'changed': hashlib.sha256(changed).hexdigest(), 'matches': False, 'conclusion': 'Hash detecta alteracao; nao demonstra sozinho que um arquivo e seguro.'}
        raise ValueError('Laboratorio nao permitido')
    if action == 'list':
        result = []
        unreadable = 0
        if ROOT.exists():
            for path in sorted(ROOT.iterdir()):
                if NAME.fullmatch(path.name) and path.is_dir() and not path.is_symlink() and (path / 'PLAN.md').is_file():
                    try:
                        result.append(overview(project(path.name)))
                    except (OSError, ValueError):
                        unreadable += 1
                    if len(result) >= 200:
                        break
        return {'projects': result, 'unreadable': unreadable}
    path = project(request.get('name'))
    if action in ('terminal-run', 'terminal-stop'):
        overview(path)
        source = request.get('source')
        if not path.is_dir() or not isinstance(source, str) or len(source) > 20000:
            raise ValueError('Terminal indisponivel')
        namespace = {'__name__': 'hx_terminal'}
        exec(compile(source, '<hx-terminal>', 'exec'), namespace)
        if action == 'terminal-stop':
            return namespace['stop'](path, request.get('id', ''))
        return namespace['run'](path, request, lambda event: print(json.dumps(event, ensure_ascii=True), flush=True))
    if action == 'audit':
        if request.get('allowRead') is not True or not path.is_dir():
            raise ValueError('Escopo local nao autorizado')
        source = request.get('scannerSource')
        if not isinstance(source, str) or len(source) > 20000:
            raise ValueError('Analisador invalido')
        namespace = {'__name__': 'hx_scanner'}
        exec(compile(source, '<hx-scanner>', 'exec'), namespace)
        return namespace['scan'](path)
    if action in ('run', 'stop'):
        overview(path)
        run_id = request.get('id', '')
        if not re.fullmatch(r'[a-f0-9]{32}', run_id):
            raise ValueError('Execucao invalida')
        run_dir = path / '.agente/platform' / run_id
        if run_dir.is_symlink():
            raise ValueError('Execucao invalida')
        def ticks(pid):
            return Path('/proc/' + str(pid) + '/stat').read_text().split(') ', 1)[1].split()[19]
        if action == 'stop':
            metadata = json.loads(read(run_dir / 'process.json')['text'])
            pid = metadata['pid']
            try:
                command = Path('/proc/' + str(pid) + '/cmdline').read_bytes().split(b'\0')
                marker = [b'--setenv', b'HX_PLATFORM_RUN_ID', run_id.encode()]
                isolated = metadata.get('kind') == 'hx-developer-isolated' and command[0] == b'/usr/bin/bwrap' and any(command[i:i+3] == marker for i in range(len(command)))
                legacy = metadata.get('kind') is None and command[0] == b'/usr/bin/bash' and command[1:4] == [b'-s', b'--', path.name.encode()]
                if ticks(pid) != metadata['ticks'] or os.getpgid(pid) != pid or not (isolated or legacy):
                    raise ValueError('Identidade da execucao nao confere')
                os.killpg(pid, signal.SIGTERM)
                return {'stopRequested': True}
            except ProcessLookupError:
                return {'stopRequested': False}
            except FileNotFoundError:
                return {'stopRequested': False}
        if not path.is_dir() or held(path / '.agente/loop.lock') or held(path / '.agente/conversa.lock'):
            raise ValueError('Projeto ocupado ou ausente')
        source = request.get('source')
        key = request.get('key')
        minutes = request.get('minutes', 3)
        rounds = request.get('rounds', 1)
        if not isinstance(source, str) or len(source) > 30000 or not isinstance(key, str) or not 1 <= len(key) <= 100 or type(minutes) is not int or not 1 <= minutes <= 10 or type(rounds) is not int or not 1 <= rounds <= 3 or minutes * rounds > 10:
            raise ValueError('Configuracao de execucao invalida')
        run_dir.mkdir(parents=True, exist_ok=False)
        environment = {key: value for key, value in os.environ.items() if key in ('PATH', 'HOME', 'USER', 'LOGNAME', 'LANG', 'LC_ALL', 'TMPDIR', 'TZ', 'SHELL', 'TERM', 'XDG_CACHE_HOME', 'XDG_CONFIG_HOME')}
        environment.update(AGENTE_HX_BIN='/opt/agente-hx/bin', AGENTE_HX_API_KEY=key, AGENTE_HX_OUTPUT_TOKENS='2048', HX_PLATFORM_RUN_ID=run_id)
        mcp = request.get('mcp')
        if mcp is not None:
            if not isinstance(mcp, dict) or not isinstance(mcp.get('source'), str) or len(mcp['source']) > 12000 or not re.fullmatch(r'http://127\.0\.0\.1:[0-9]{4,5}/api/agent-tools', mcp.get('endpoint', '')) or not re.fullmatch('[a-f0-9]{64}', mcp.get('token', '')) or not isinstance(mcp.get('urls'), list) or len(mcp['urls']) > 4 or type(mcp.get('documents', False)) is not bool or type(mcp.get('audit', False)) is not bool or not (mcp['urls'] or mcp.get('documents') or mcp.get('audit')) or any(not isinstance(url, str) or not url.startswith('https://') or len(url) > 2048 for url in mcp['urls']):
                raise ValueError('Concessao MCP invalida')
            helper = run_dir / 'hx-tools.py'
            helper.write_text(mcp['source'], encoding='utf-8')
            environment.update(AGENTE_HX_MCP_FILE=str(helper), HX_TOOLS_URL=mcp['endpoint'], HX_TOOLS_TOKEN=mcp['token'], HX_TOOLS_URLS=json.dumps(mcp['urls']), HX_TOOLS_DOCS='1' if mcp.get('documents') else '0', HX_TOOLS_AUDIT='1' if mcp.get('audit') else '0')
        isolation_source = request.get('isolationSource')
        if not isinstance(isolation_source, str) or len(isolation_source) > 20000:
            raise ValueError('Isolamento do Developer obrigatorio')
        isolated = {'__name__': 'hx_developer_isolation'}
        exec(compile(isolation_source, '<hx-developer-isolation>', 'exec'), isolated)
        stop = threading.Event()
        with (run_dir / 'runner.log').open('wb') as log:
            loop_command = ['/usr/bin/bash', '-s', '--', path.name, '--agente', 'opencode', '--tentativas', '4', '--minutos', str(minutes), '--rodadas', str(rounds), '--porta', '18091', '--verificacao', '1']
            with isolated['isolation'](path, run_id, environment, key, mcp, loop_command) as (command, directory_fd):
                child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=log, stderr=log, env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}, start_new_session=True, pass_fds=(directory_fd,))
                (run_dir / 'process.json').write_text(json.dumps({'kind': 'hx-developer-isolated', 'pid': child.pid, 'ticks': ticks(child.pid), 'id': run_id}), encoding='utf-8')
                def watchdog():
                    while not stop.wait(1):
                        try:
                            health = urllib.request.Request('http://127.0.0.1:8091/health', headers={'Authorization': 'Bearer ' + key})
                            with urllib.request.urlopen(health, timeout=2) as response:
                                if response.status != 200:
                                    raise ValueError('Modelo indisponivel')
                        except Exception:
                            if child.poll() is None:
                                try:
                                    os.killpg(child.pid, signal.SIGTERM)
                                except ProcessLookupError:
                                    pass
                            return
                monitor = threading.Thread(target=watchdog, daemon=True)
                monitor.start()
                try:
                    child.communicate(source.encode(), timeout=(minutes * 60 + 90) * rounds)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGTERM)
                    try:
                        child.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        os.killpg(child.pid, signal.SIGKILL)
                        child.wait(timeout=5)
                finally:
                    stop.set()
                    monitor.join(timeout=3)
                    configuration = path / '.agente/opencode.json'
                    try:
                        settings = json.loads(read(configuration)['text'])
                        options = settings.get('provider', {}).get('llamacpp', {}).get('options', {})
                        if options.get('apiKey') in (key, 'isolated-local-session'):
                            options['apiKey'] = 'expired-local-session'
                        if mcp and isinstance(settings.get('mcp', {}).get('hx_browser'), dict):
                            settings['mcp']['hx_browser']['enabled'] = False
                            settings['mcp']['hx_browser']['environment']['HX_TOOLS_TOKEN'] = 'expired-capability'
                        configuration.write_text(json.dumps(settings), encoding='utf-8')
                    except Exception:
                        pass
        return {'code': child.returncode, 'project': overview(path), 'log': read(run_dir / 'runner.log', 16384, True)}
    if action == 'detail':
        if not path.is_dir():
            raise ValueError('Projeto nao encontrado')
        return {**overview(path), 'documents': {name: read(path / name) for name in DOCUMENTS},
                'loopLog': read(path / '.agente/logs/loop.log', 16384, True)}
    if action == 'create':
        description = request.get('description')
        tasks = request.get('tasks')
        if not isinstance(description, str) or not 1 <= len(description) <= 8000:
            raise ValueError('Descricao invalida')
        if not isinstance(tasks, list) or not 1 <= len(tasks) <= 20 or any(not isinstance(t, str) or not t.strip() or len(t) > 300 or '\n' in t or '\r' in t for t in tasks):
            raise ValueError('Tarefas invalidas')
        ROOT.mkdir(exist_ok=True)
        path.mkdir()  # atomic: never overwrites an existing project
        for name in ('AGENTS.md', 'CLAUDE.md', 'PROGRESS.md', 'verificar.sh', 'gitignore'):
            destination = '.gitignore' if name == 'gitignore' else name
            content = read(TEMPLATE / name)
            if content.get('missing') or content['truncated']:
                raise ValueError('Modelo de projeto incompleto')
            (path / destination).write_text(content['text'], encoding='utf-8')
        (path / 'SPEC.md').write_text('# ' + path.name + '\n\n' + description + '\n', encoding='utf-8')
        (path / 'PLAN.md').write_text('# Plano\n\n' + ''.join('- [ ] ' + task.strip() + '\n' for task in tasks), encoding='utf-8')
        os.chmod(path / 'verificar.sh', 0o755)
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(path)], check=True, timeout=10, capture_output=True)
        subprocess.run(['git', '-C', str(path), 'add', '-A'], check=True, timeout=10, capture_output=True)
        subprocess.run(['git', '-c', 'user.name=Agente HX', '-c', 'user.email=agente@local', '-c', 'commit.gpgsign=false', '-C', str(path), 'commit', '-qm', 'projeto criado pelo painel HX'], check=True, timeout=15, capture_output=True)
        return overview(path)
    raise ValueError('Acao nao permitida')

if __name__ == '__main__':
    try:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise ValueError('Pedido excessivo')
        print(json.dumps({'ok': True, 'result': main(json.loads(raw))}, ensure_ascii=True))
    except Exception as error:
        print(json.dumps({'ok': False, 'error': str(error) if isinstance(error, (ValueError, FileExistsError)) else 'Operacao WSL falhou'}, ensure_ascii=True))
        sys.exit(1)
