"""Per-run project mounts and network namespace, with fixed local HTTP relays."""
import contextlib
import http.client
import http.server
import json
import os
import re
import socketserver
import stat
import tempfile
import threading
from pathlib import Path

# TCP listeners exist only inside the new network namespace. They reach one Unix socket.
ENTER = r'''import json,os,resource,socket,socketserver,subprocess,sys,threading
for name in os.listdir('/proc/self/fd'):
 if int(name)>2:
  try: os.close(int(name))
  except OSError: pass
for kind,limit in [(resource.RLIMIT_CORE,0),(resource.RLIMIT_CPU,900),(resource.RLIMIT_NPROC,256),(resource.RLIMIT_NOFILE,512),(resource.RLIMIT_FSIZE,67108864)]:
 resource.setrlimit(kind,(limit,limit))
os.umask(0o077)
class Relay(socketserver.BaseRequestHandler):
 def handle(self):
  peer=socket.socket(socket.AF_UNIX);peer.settimeout(180)
  try:
   peer.connect('/run/hx-relay.sock')
   def pump(source,target):
    try:
     while True:
      data=source.recv(65536)
      if not data: break
      target.sendall(data)
    except OSError: pass
    finally:
     try: target.shutdown(socket.SHUT_WR)
     except OSError: pass
   sender=threading.Thread(target=pump,args=(self.request,peer),daemon=True);sender.start();pump(peer,self.request);sender.join(timeout=1)
  finally: peer.close()
class Server(socketserver.ThreadingTCPServer):
 allow_reuse_address=True
 daemon_threads=True
for port in json.loads(sys.argv[1]):
 server=Server(('127.0.0.1',port),Relay)
 threading.Thread(target=server.serve_forever,daemon=True).start()
sys.exit(subprocess.call(json.loads(sys.argv[2])))
'''


def arguments(fd, path, run_id, socket_path, environment, command, ports):
    args = ['/usr/bin/bwrap', '--unshare-user', '--unshare-pid', '--unshare-net', '--unshare-ipc', '--unshare-uts', '--unshare-cgroup-try', '--die-with-parent', '--new-session', '--disable-userns', '--clearenv', '--cap-drop', 'ALL']
    for item in ('/usr', '/bin', '/lib', '/lib64', '/opt/agente-hx', '/opt/agente-hx-extras'):
        if Path(item).exists():
            args += ['--ro-bind', item, item]
    node = Path('/usr/local/bin/node').resolve()
    if re.fullmatch(r'/opt/node-v[0-9.]+-linux-x64/bin/node', str(node)) and node.is_file():
        args += ['--ro-bind', str(node.parent.parent), str(node.parent.parent)]
    args += ['--dir', '/home', '--size', str(256 * 1024 * 1024), '--tmpfs', '/home/agente', '--dir', '/home/agente/projetos']
    binary = Path('/home/agente/.opencode/bin/opencode')
    if not binary.is_file() or binary.is_symlink():
        raise ValueError('OpenCode local indisponivel')
    args += ['--ro-bind', str(binary), str(binary), '--bind', f'/proc/self/fd/{fd}', str(path), '--proc', '/proc', '--dev', '/dev', '--size', str(256 * 1024 * 1024), '--tmpfs', '/tmp', '--dir', '/run', '--ro-bind', str(socket_path), '/run/hx-relay.sock']
    for item in ('/etc/passwd', '/etc/group', '/etc/nsswitch.conf', '/etc/ssl/certs', '/etc/alternatives'):
        if Path(item).exists():
            args += ['--ro-bind', item, item]
    for key, value in environment.items():
        args += ['--setenv', key, value]
    return args + ['--chdir', str(path), '--remount-ro', '/', '--remount-ro', '/dev', '--remount-ro', '/proc', '--', '/usr/bin/python3', '-I', '-c', ENTER, json.dumps(ports), json.dumps(command)]


@contextlib.contextmanager
def isolation(path, run_id, environment, model_key, mcp, command):
    if not re.fullmatch(r'[a-f0-9]{32}', run_id) or not Path('/usr/bin/bwrap').is_file():
        raise ValueError('Isolamento do Developer indisponivel')
    # A writable hard link could modify an inode outside the mounted project.
    for base, directories, files in os.walk(path, followlinks=False):
        for name in directories + files:
            info = os.lstat(Path(base) / name)
            if stat.S_ISSOCK(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
                raise ValueError('Projeto contem socket ou hard link; revise antes de executar')
    environment.update(HOME='/home/agente', TMPDIR='/tmp', PATH='/home/agente/.opencode/bin:/usr/local/bin:/usr/bin:/bin', LANG='C.UTF-8', GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null', AGENTE_HX_API_KEY='isolated-local-session')
    # Mirrored WSL can reserve Windows ports: keep namespace listeners distinct.
    ports = [18091]
    if mcp:
        environment['HX_TOOLS_TOKEN'] = '0' * 64
        mcp_port = int(mcp['endpoint'].split(':')[2].split('/')[0])
        ports.append(18077)
        environment['HX_TOOLS_URL'] = 'http://127.0.0.1:18077/api/agent-tools'
        if mcp_port == 8091:
            raise ValueError('Portas locais sobrepostas')
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_GET(self):
            self.forward()
        def do_POST(self):
            self.forward()
        def forward(self):
            model = self.path in ('/health', '/props', '/v1/models') and self.command == 'GET' or self.path in ('/apply-template', '/tokenize', '/v1/chat/completions') and self.command == 'POST'
            tools = bool(mcp) and self.path == '/api/agent-tools' and self.command == 'POST'
            if not (model or tools) or self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) > 1:
                self.send_error(403);return
            length = self.headers.get('Content-Length', '0')
            if not length.isdecimal() or int(length) > (32768 if tools else 1048576) or self.command == 'GET' and int(length):
                self.send_error(413);return
            body = self.rfile.read(int(length))
            if len(body) != int(length):
                self.send_error(400);return
            connection = http.client.HTTPConnection('127.0.0.1', mcp_port if tools else 8091, timeout=120)
            try:
                connection.request(self.command, self.path, body=body if self.command == 'POST' else None, headers={'Authorization': 'Bearer ' + (mcp['token'] if tools else model_key), 'Content-Type': 'application/json'})
                response = connection.getresponse()
                self.send_response(response.status)
                self.send_header('Content-Type', response.getheader('Content-Type', 'application/json'))
                self.send_header('Connection', 'close');self.end_headers()
                size = 0
                while True:
                    chunk = response.read1(65536)
                    if not chunk:break
                    size += len(chunk)
                    if size > 16 * 1024 * 1024:break
                    self.wfile.write(chunk);self.wfile.flush()
            except OSError:
                self.close_connection = True
            finally:
                connection.close()
    class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True
        block_on_close = False
        slots = threading.BoundedSemaphore(16)
        def process_request(self, request, client_address):
            if not self.slots.acquire(blocking=False):
                self.shutdown_request(request);return
            super().process_request(request, client_address)
        def process_request_thread(self, request, client_address):
            try:super().process_request_thread(request, client_address)
            finally:self.slots.release()
    with tempfile.TemporaryDirectory(prefix='hx-developer-relay-') as temporary:
        socket_path = Path(temporary) / 'relay.sock'
        with Server(str(socket_path), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                yield arguments(fd, path, run_id, socket_path, environment, command, ports), fd
            finally:
                os.close(fd)
                server.shutdown()
