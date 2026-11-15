"""Generated code runs only in the existing offline sandbox with stricter limits."""
import json
import tempfile
from pathlib import Path

DRIVER = '''import copy,importlib.util,json,resource
for kind,limit in [(resource.RLIMIT_CPU,2),(resource.RLIMIT_AS,268435456),(resource.RLIMIT_NPROC,0),(resource.RLIMIT_NOFILE,64),(resource.RLIMIT_FSIZE,1048576)]:
 resource.setrlimit(kind,(limit,limit))
data=json.loads(open('/work/inputs.json').read())
spec=importlib.util.spec_from_file_location('solution','/work/solution.py')
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
function=getattr(module,data['function'])
result=[]
for arguments in data['inputs']:
 before=copy.deepcopy(arguments)
 value=function(*arguments)
 result.append({'value':value,'unchanged':arguments==before})
print(json.dumps(result,allow_nan=False))
'''


def check(request):
    code, name, inputs = request.get('code'), request.get('function'), request.get('inputs')
    if not isinstance(code, str) or len(code.encode('utf-8')) > 8192 or name not in ('lower_bound', 'merge_intervals') or not isinstance(inputs, list) or len(inputs) > 100:
        raise ValueError('Caso de codigo invalido')
    source = request.get('sandboxSource')
    if not isinstance(source, str) or len(source) > 20000:
        raise ValueError('Sandbox indisponivel')
    namespace = {'__name__': 'hx_code_sandbox'}
    exec(compile(source, '<hx-code-sandbox>', 'exec'), namespace)
    with tempfile.TemporaryDirectory(prefix='hx-code-check-') as folder:
        root = Path(folder)
        (root / 'solution.py').write_text(code, encoding='utf-8')
        (root / 'driver.py').write_text(DRIVER, encoding='utf-8')
        (root / 'inputs.json').write_text(json.dumps({'function': name, 'inputs': inputs}), encoding='utf-8')
        return namespace['run'](root, {**request, 'command': '/usr/bin/python3 -I /work/driver.py', 'seconds': 5})
