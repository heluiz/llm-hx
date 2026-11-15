import json
import os
import tempfile
import threading
import time
import http.server
from pathlib import Path

terminal = {'__name__': 'hx_terminal_test'}
exec(compile(payload['runner'], '<runner>', 'exec'), terminal)
secret = 'a' * 64
healthy = True


class Health(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if healthy and self.headers.get('Authorization') == 'Bearer ' + secret else 403)
        self.end_headers()

    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Health)
threading.Thread(target=server.serve_forever, daemon=True).start()
endpoint = f'http://127.0.0.1:{server.server_port}/api/terminal/heartbeat'
with tempfile.TemporaryDirectory(prefix='hx-terminal-test-') as temporary:
    root = Path(temporary)
    project = root / 'project'
    project.mkdir()
    (project / 'original.txt').write_text('preserve')
    (root / 'private.txt').write_text('other-project-secret')
    (project / 'escape').symlink_to(root / 'private.txt')
    events = []

    def request(command, seconds=5):
        return {'id': os.urandom(16).hex(), 'command': command, 'seconds': seconds, 'endpoint': endpoint, 'token': secret}

    def run(command, seconds=5):
        return terminal['run'](project, request(command, seconds), events.append)

    result = run('pwd; python3 -m pytest --version; node -e "console.log(2+2)"; python3 -c "import os; print({n:os.readlink(\'/proc/self/fd/\'+n) for n in os.listdir(\'/proc/self/fd\') if n != \'3\'})"')
    assert result['code'] == 0, result
    assert '/work\n' in result['output'] and 'pytest 7.' in result['output'] and '\n4\n' in result['output'], result
    assert str(project) not in result['output'], result
    assert ''.join(event['text'] for event in events) == result['output']
    result = run('python3 -c "import os; os.fstat(3)"')
    assert result['code'] != 0 and 'Bad file descriptor' in result['output'], result
    result = run('echo changed > original.txt; echo bad > /outside; cat escape; test -d /home/agente; test -d /mnt/c')
    assert result['code'] != 0 and (project / 'original.txt').read_text() == 'preserve', result
    assert 'Read-only file system' in result['output'] and not (project / 'outside').exists(), result
    result = run(f'python3 -c "import socket; socket.create_connection((\'127.0.0.1\',{server.server_port}),1)"')
    assert result['code'] != 0 and 'ConnectionRefusedError' in result['output'], result
    result = run('echo ok > /tmp/a; cat /tmp/a; python3 -c "import resource; print(resource.getrlimit(resource.RLIMIT_FSIZE)[0])"')
    assert result['code'] == 0 and 'ok\n8388608' in result['output'], result
    result = run('python3 -c "import os; os.write(1,b\'x\'*100000)"')
    assert result['reason'] == 'output-limit' and result['bytes'] == 65536 and len(result['output']) == 65536
    result = run('sleep 30')
    assert result['reason'] == 'timeout' and result['durationMs'] < 8000, result
    pending = request('echo waiting; sleep 30', 30)
    results = []
    worker = threading.Thread(target=lambda: results.append(terminal['run'](project, pending)))
    worker.start()
    metadata = project / '.agente/terminal' / pending['id'] / 'process.json'
    for _ in range(100):
        if metadata.exists():
            break
        time.sleep(0.03)
    record = json.loads(metadata.read_text())
    bad = {**record, 'ticks': '0'}
    metadata.write_text(json.dumps(bad))
    try:
        terminal['stop'](project, pending['id'])
        raise AssertionError('stopped mismatched process')
    except ValueError:
        pass
    metadata.write_text(json.dumps(record))
    assert terminal['stop'](project, pending['id'])['stopRequested']
    worker.join(8)
    assert not worker.is_alive() and results[0]['code'] != 0, results
    assert not Path(f'/proc/{record["pid"]}').exists()
    marker = 'hx-terminal-descendant-' + os.urandom(8).hex()
    result = run(f'bash -c "exec -a {marker} sleep 30" >/dev/null 2>&1 & echo launched')
    assert result['code'] == 0, result
    for proc in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            assert marker.encode() not in proc.read_bytes(), 'background process escaped namespace cleanup'
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            pass
    pending = request('sleep 30', 30)
    results = []
    worker = threading.Thread(target=lambda: results.append(terminal['run'](project, pending)))
    worker.start()
    metadata = project / '.agente/terminal' / pending['id'] / 'process.json'
    for _ in range(100):
        if metadata.exists():
            break
        time.sleep(0.03)
    healthy = False
    worker.join(8)
    assert not worker.is_alive() and results[0]['reason'] == 'controller-lost', results
    try:
        run('echo must-not-run')
        raise AssertionError('ignored controller failure')
    except ValueError:
        pass
server.shutdown()
print('terminal: runtime, fd closure, original read-only, root read-only, other paths, network, tmp, resources, output, timeout, identity and stop OK')
