import json
import os
import tempfile
import fcntl
from pathlib import Path
from unittest.mock import patch
import subprocess

bridge = {'__name__': 'hx_bridge'}
exec(compile(payload['bridge'], '<bridge>', 'exec'), bridge)
scanner = {'__name__': 'hx_scanner'}
exec(compile(payload['scanner'], '<scanner>', 'exec'), scanner)
with tempfile.TemporaryDirectory(prefix='hx-bridge-test-') as temp:
    temp = Path(temp)
    root, template = temp / 'projects', temp / 'template'
    root.mkdir()
    template.mkdir()
    for name in ('AGENTS.md', 'CLAUDE.md', 'PROGRESS.md', 'verificar.sh', 'gitignore'):
        (template / name).write_text('fixture\n')
    bridge['ROOT'], bridge['TEMPLATE'] = root, template
    with patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)):
        created = bridge['main']({'action': 'create', 'name': 'fixture', 'description': 'Teste', 'tasks': ['Uma tarefa']})
    assert created['counts']['pending'] == 1
    try:
        bridge['main']({'action': 'create', 'name': 'fixture', 'description': 'Teste', 'tasks': ['Outra']})
        raise AssertionError('overwrote project')
    except FileExistsError:
        pass
    try:
        bridge['project']('../escape')
        raise AssertionError('escaped root')
    except ValueError:
        pass
    (root / 'alias').symlink_to(temp, target_is_directory=True)
    try:
        bridge['project']('alias')
        raise AssertionError('followed directory link')
    except ValueError:
        pass
    lock = root / 'fixture' / 'lock'
    with lock.open('w') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert bridge['held'](lock)
    assert not bridge['held'](lock)
    project = root / 'fixture'
    (project / 'issue.py').write_text("import subprocess, pickle\nAPI_KEY='fixture-sensitive-value'\neval(user)\nsubprocess.run(user, shell=True)\ncursor.execute(f'SELECT {user}')\npickle.loads(data)\napp.run(debug=True)\n")
    (project / 'safe.py').write_text("cursor.execute('SELECT * FROM t WHERE id=?', (value,))\n")
    (project / 'broken.py').write_text('def broken(')
    (project / 'big.py').write_bytes(b'x' * (128 * 1024 + 1))
    (temp / 'outside.py').write_text('private_fixture')
    (project / 'link.py').symlink_to(temp / 'outside.py')
    os.mkfifo(project / 'pipe.py')
    report = scanner['scan'](project)
    assert {finding['rule'] for finding in report['findings']} == {'secret', 'dynamic', 'shell', 'sql', 'deserialize', 'debug'}
    assert report['coverage']['unparsed'] == 1
    assert report['coverage']['skipped'] == 3
    assert 'fixture-sensitive-value' not in json.dumps(report)
    assert 'private_fixture' not in json.dumps(report)
    assert (project / 'SPEC.md').read_text().endswith('Teste\n')
    sql = bridge['main']({'action': 'lab', 'id': 'sql-parameters'})
    assert sql['cases'][1]['unsafeRows'] == 2 and sql['cases'][1]['parameterizedRows'] == 0
    assert bridge['main']({'action': 'lab', 'id': 'integrity'})['matches'] is False
syntax = subprocess.run(['/usr/bin/bash', '-n'], input=payload['loop'], text=True, capture_output=True, timeout=10)
assert syntax.returncode == 0, syntax.stderr
print(json.dumps({'bridge': 'passed', 'scannerRules': 6, 'secretRedaction': True, 'linksAndFifoRejected': True, 'labs': 2, 'runnerSyntax': 'passed'}))
