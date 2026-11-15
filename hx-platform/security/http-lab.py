"""Fixed synthetic HTTP/SQLite validation; no user-supplied target or sample."""
import json


def run_lab(request):
    import os
    import subprocess
    import tempfile
    from pathlib import Path
    source, sandbox = request.get('labSource'), request.get('sandboxSource')
    if not isinstance(source, str) or len(source) > 15000 or not isinstance(sandbox, str) or len(sandbox) > 20000:
        raise ValueError('Laboratorio invalido')
    namespace = {'__name__': 'hx_http_sandbox'}
    exec(compile(sandbox, '<hx-sandbox>', 'exec'), namespace)
    with tempfile.TemporaryDirectory(prefix='hx-http-lab-') as folder:
        path = Path(folder)
        (path / 'lab.py').write_text(source, encoding='utf-8')
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            result = subprocess.run(namespace['sandbox'](fd, '/usr/bin/python3 -I /work/lab.py', '0' * 32), pass_fds=(fd,), capture_output=True, timeout=12, env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'})
        finally:
            os.close(fd)
        if result.returncode != 0 or len(result.stdout) > 4096:
            raise ValueError('Laboratorio sintetico falhou')
        return json.loads(result.stdout)


def demonstrate():
    import sqlite3
    import threading
    import urllib.parse
    import urllib.request
    from http.server import BaseHTTPRequestHandler, HTTPServer
    database = sqlite3.connect(':memory:', check_same_thread=False)
    database.execute('CREATE TABLE users (name TEXT, password TEXT)')
    database.execute('INSERT INTO users VALUES (?, ?)', ('synthetic', 'lab-only'))

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            target = urllib.parse.urlsplit(self.path)
            if target.path not in ('/vulnerable', '/fixed'):
                self.send_error(404)
                return
            query = urllib.parse.parse_qs(target.query)
            name, password = query['name'][0], query['password'][0]
            if target.path == '/vulnerable':
                # Deliberate flaw only in disposable synthetic data inside the offline namespace.
                rows = database.execute("SELECT name FROM users WHERE name='" + name + "' AND password='" + password + "'").fetchall()
            else:
                rows = database.execute('SELECT name FROM users WHERE name=? AND password=?', (name, password)).fetchall()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'accepted': bool(rows)}).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def attempt(path, name, password):
        url = 'http://127.0.0.1:' + str(server.server_port) + path + '?' + urllib.parse.urlencode({'name': name, 'password': password})
        with opener.open(url, timeout=2) as response:
            return json.load(response)['accepted']
    try:
        proof = {'invalidRejected': not attempt('/vulnerable', 'synthetic', 'invalid'), 'validAccepted': attempt('/fixed', 'synthetic', 'lab-only'), 'bypass': attempt('/vulnerable', "' OR 1=1 --", 'invalid'), 'fixedRejected': not attempt('/fixed', "' OR 1=1 --", 'invalid'), 'environment': 'HTTP/SQLite sintetico; loopback em namespace sem rede externa; nenhum projeto montado'}
        assert all(proof[key] for key in ('invalidRejected', 'validAccepted', 'bypass', 'fixedRejected'))
        print(json.dumps(proof))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)
        database.close()


if __name__ == '__main__':
    demonstrate()
