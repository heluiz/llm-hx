"""Convert a verified vendor image, or build an offline NoCloud seed. No host mounts."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path.home() / '.local/share/hx-cyberlab'
root.mkdir(parents=True, exist_ok=True)
work = Path(tempfile.mkdtemp(prefix='build-', dir=root))
action = sys.argv[1]
if action == 'convert':
    expected = sys.argv[2]
    if len(expected) != 64 or any(c not in '0123456789abcdef' for c in expected):
        raise ValueError('Invalid digest')
    source = work / 'ubuntu.qcow2'
    digest = hashlib.sha256()
    with source.open('xb') as destination:
        while chunk := sys.stdin.buffer.read(1024 * 1024):
            digest.update(chunk)
            destination.write(chunk)
    if digest.hexdigest() != expected:
        raise ValueError('Image integrity mismatch')
    info = json.loads(subprocess.check_output(['/usr/bin/qemu-img', 'info', '--output=json', str(source)], timeout=20))
    if info['format'] != 'qcow2' or info.get('backing-filename') or info['virtual-size'] > 20 * 1024**3:
        raise ValueError('Unexpected image format, backing file or size')
    output = work / 'ubuntu.vhdx'
    subprocess.run(['/usr/bin/qemu-img', 'convert', '-f', 'qcow2', '-O', 'vhdx', '-o', 'subformat=dynamic', str(source), str(output)], check=True, timeout=180)
elif action == 'seed':
    import crypt
    request = json.load(sys.stdin)
    password, instance = request['password'], request['instance']
    if not isinstance(password, str) or not 24 <= len(password) <= 64 or not isinstance(instance, str) or not instance.startswith('hx-lab-') or not instance.replace('-', '').isalnum():
        raise ValueError('Invalid lab seed')
    checks = '''import hashlib,json,pathlib,socket,sqlite3
interfaces=sorted(p.name for p in pathlib.Path('/sys/class/net').iterdir())
assert interfaces==['lo'], interfaces
original=b'LABORATORIO HX: somente dados sinteticos'
changed=original+b' alterado'
db=sqlite3.connect(':memory:')
db.execute('create table usuarios(nome text)')
db.execute('insert into usuarios values (?)',('ana',))
unsafe=len(db.execute("select nome from usuarios where nome='' OR 1=1 --'").fetchall())
safe=len(db.execute('select nome from usuarios where nome=?',("' OR 1=1 --",)).fetchall())
assert unsafe==1 and safe==0
result={'status':'ready','hostname':socket.gethostname(),'interfaces':interfaces,'checks':{'integrity':hashlib.sha256(original).hexdigest()!=hashlib.sha256(changed).hexdigest(),'sqlParameters':True},'scope':'synthetic-data-only; no samples executed'}
pathlib.Path('/var/lib/hx-cyberlab').mkdir(exist_ok=True)
pathlib.Path('/var/lib/hx-cyberlab/ready.json').write_text(json.dumps(result))
with open('/dev/ttyS0','w') as serial: serial.write('HX_LAB_EVIDENCE '+json.dumps(result)+'\\nHX_LAB_READY\\n')
print(json.dumps(result))
'''
    config = {'hostname': 'hx-lab', 'manage_etc_hosts': True, 'ssh_pwauth': False, 'disable_root': True,
              'package_update': False, 'package_upgrade': False,
              'users': [{'name': 'hxlab', 'shell': '/bin/bash', 'groups': ['sudo'], 'sudo': ['ALL=(ALL) NOPASSWD:ALL'], 'lock_passwd': False, 'passwd': crypt.crypt(password, crypt.mksalt(crypt.METHOD_SHA512))}],
              'write_files': [{'path': '/opt/hx-lab/selfcheck.py', 'permissions': '0644', 'content': checks}, {'path': '/etc/motd', 'content': 'HX Cyberlab: VM offline, dados sinteticos. Nenhuma amostra real foi executada.\n'}],
              'runcmd': [['python3', '/opt/hx-lab/selfcheck.py']]}
    seed = work / 'seed'
    seed.mkdir()
    (seed / 'user-data').write_text('#cloud-config\n' + json.dumps(config), encoding='utf-8')
    (seed / 'meta-data').write_text(json.dumps({'instance-id': instance, 'local-hostname': 'hx-lab'}))
    (seed / 'network-config').write_text(json.dumps({'version': 2, 'ethernets': {}}))
    output = work / 'seed.iso'
    subprocess.run(['/usr/bin/xorriso', '-as', 'mkisofs', '-quiet', '-output', str(output), '-volid', 'cidata', '-joliet', '-rock', str(seed)], check=True, timeout=20, stdout=subprocess.DEVNULL)
else:
    raise ValueError('Unsupported image action')
digest = hashlib.sha256()
with output.open('rb') as stream:
    while chunk := stream.read(1024 * 1024):
        digest.update(chunk)
        sys.stdout.buffer.write(chunk)
print(json.dumps({'sha256': digest.hexdigest(), 'bytes': output.stat().st_size, 'workspace': str(work)}), file=sys.stderr)
