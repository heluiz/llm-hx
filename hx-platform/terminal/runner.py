"""One offline, read-only project command. Executed only by the trusted bridge."""
import codecs
import contextlib
import fcntl
import json
import os
import re
import selectors
import signal
import stat
import subprocess
import time
import urllib.request
from pathlib import Path

LIMIT = 65536
ID = re.compile(r'^[a-f0-9]{32}$')


def ticks(pid):
    return Path(f'/proc/{pid}/stat').read_text().split(') ', 1)[1].split()[19]


def workspace(path, run_id, create=False):
    if not ID.fullmatch(run_id):
        raise ValueError('Execucao invalida')
    for directory in (path / '.agente', path / '.agente/terminal', path / '.agente/terminal' / run_id):
        if create:
            directory.mkdir(exist_ok=True)
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError('Diretorio de execucao invalido')
    return path / '.agente/terminal' / run_id


def stop(path, run_id):
    try:
        directory = workspace(path, run_id)
        fd = os.open(directory / 'process.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd) as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError('Registro de processo invalido')
            record = json.loads(stream.read(4096))
        pid = record['pid']
        if type(pid) is not int or pid < 2:
            raise ValueError('Processo invalido')
        command = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
        marker = [b'--setenv', b'HX_TERMINAL_RUN', run_id.encode()]
        if record.get('id') != run_id or record.get('kind') != 'hx-terminal' or ticks(pid) != record['ticks'] or os.getpgid(pid) != pid or command[0] != b'/usr/bin/bwrap' or not any(command[i:i+3] == marker for i in range(len(command))):
            raise ValueError('Identidade da execucao nao confere')
        os.killpg(pid, signal.SIGTERM)
        return {'stopRequested': True}
    except (FileNotFoundError, ProcessLookupError):
        return {'stopRequested': False}


# Close the pinned host directory before untrusted code can use openat on it.
ENTER = '''import os,resource,sys
for name in os.listdir('/proc/self/fd'):
 if int(name)>2:
  try: os.close(int(name))
  except OSError: pass
# shortcut: per-process limits; add delegated cgroups before accepting untrusted workloads.
for kind,limit in [(resource.RLIMIT_CORE,0),(resource.RLIMIT_CPU,60),(resource.RLIMIT_NPROC,32),(resource.RLIMIT_NOFILE,256),(resource.RLIMIT_FSIZE,8388608),(resource.RLIMIT_AS,8589934592)]:
 resource.setrlimit(kind,(limit,limit))
os.umask(0o077)
os.execv('/usr/bin/bash',['bash','--noprofile','--norc','-c',sys.argv[1],'hx-terminal'])
'''


def sandbox(fd, command, run_id):
    args = ['/usr/bin/bwrap', '--unshare-user', '--unshare-pid', '--unshare-net', '--unshare-ipc', '--unshare-uts', '--unshare-cgroup-try', '--die-with-parent', '--new-session', '--disable-userns', '--clearenv', '--cap-drop', 'ALL']
    for path in ('/usr', '/bin', '/lib', '/lib64'):
        args += ['--ro-bind', path, path]
    node = Path('/usr/local/bin/node').resolve()
    if re.fullmatch(r'/opt/node-v[0-9.]+-linux-x64/bin/node', str(node)) and node.is_file():
        args += ['--ro-bind', str(node.parent.parent), '/opt/hx-node']
    args += ['--ro-bind', f'/proc/self/fd/{fd}', '/work', '--proc', '/proc', '--dev', '/dev', '--size', str(64 * 1024 * 1024), '--tmpfs', '/tmp', '--dir', '/tmp/home']
    environment = {'HOME': '/tmp/home', 'PATH': '/opt/hx-node/bin:/usr/local/bin:/usr/bin:/bin', 'LANG': 'C.UTF-8', 'TERM': 'dumb', 'PYTHONDONTWRITEBYTECODE': '1', 'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1', 'PYTEST_ADDOPTS': '-p no:cacheprovider', 'GIT_OPTIONAL_LOCKS': '0', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null', 'HX_TERMINAL_RUN': run_id}
    for key, value in environment.items():
        args += ['--setenv', key, value]
    return args + ['--chdir', '/work', '--remount-ro', '/', '--remount-ro', '/dev', '--remount-ro', '/proc', '--', '/usr/bin/python3', '-I', '-c', ENTER, command]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def run(path, request, emit=lambda event: None):
    command, seconds, run_id = request.get('command'), request.get('seconds'), request.get('id', '')
    endpoint, token = request.get('endpoint', ''), request.get('token', '')
    if not isinstance(command, str) or not command.strip() or len(command) > 4096 or '\0' in command or type(seconds) is not int or not 5 <= seconds <= 120 or not re.fullmatch(r'http://127\.0\.0\.1:[0-9]{4,5}/api/terminal/heartbeat', endpoint) or not re.fullmatch('[a-f0-9]{64}', token):
        raise ValueError('Comando ou limite invalido')
    directory = workspace(path, run_id, True)
    if not Path('/usr/bin/bwrap').is_file():
        raise ValueError('Bubblewrap indisponivel; execucao recusada')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def alive():
        try:
            with opener.open(urllib.request.Request(endpoint, headers={'Authorization': 'Bearer ' + token}), timeout=2) as response:
                return response.status == 200
        except Exception:
            return False

    with contextlib.ExitStack() as stack:
        for name in ('loop.lock', 'conversa.lock'):
            lock_fd = os.open(path / '.agente' / name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            lock = stack.enter_context(os.fdopen(lock_fd, 'r+'))
            if not stat.S_ISREG(os.fstat(lock_fd).st_mode):
                raise ValueError('Trava de projeto invalida')
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('Projeto ocupado')
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, fd)
        if not alive():
            raise ValueError('Controle do terminal indisponivel')
        child = subprocess.Popen(sandbox(fd, command, run_id), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True, pass_fds=(fd,), env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'})
        output, size, reason = '', 0, 'exit'
        decoder = codecs.getincrementaldecoder('utf-8')('replace')
        start = time.monotonic()
        heartbeat = start + 1
        selector = selectors.DefaultSelector()
        selector.register(child.stdout, selectors.EVENT_READ)
        try:
            (directory / 'process.json').write_text(json.dumps({'kind': 'hx-terminal', 'id': run_id, 'pid': child.pid, 'ticks': ticks(child.pid)}), encoding='utf-8')
            os.set_blocking(child.stdout.fileno(), False)
            while selector.get_map():
                now = time.monotonic()
                if now - start >= seconds:
                    reason = 'timeout'
                    break
                if now >= heartbeat:
                    if not alive():
                        reason = 'controller-lost'
                        break
                    heartbeat = now + 1
                for key, _ in selector.select(0.1):
                    chunk = os.read(key.fd, 4096)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    available = LIMIT - size
                    size += len(chunk)
                    text = decoder.decode(chunk[:available])
                    output += text
                    if text:
                        emit({'event': 'terminal-output', 'text': text})
                    if size >= LIMIT:
                        reason = 'output-limit'
                        break
                if reason != 'exit':
                    break
            output += decoder.decode(b'', final=True)
            if reason == 'exit':
                child.wait(timeout=max(0.1, seconds - (time.monotonic() - start)))
        except subprocess.TimeoutExpired:
            reason = 'timeout'
        finally:
            selector.close()
            # Killing the namespace supervisor also removes background descendants.
            if child.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=5)
            child.stdout.close()
        return {'code': child.returncode, 'reason': reason, 'output': output, 'bytes': min(size, LIMIT), 'durationMs': round((time.monotonic() - start) * 1000)}
