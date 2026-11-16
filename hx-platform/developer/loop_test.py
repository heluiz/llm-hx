import tempfile,subprocess,threading,http.server,json,os
from pathlib import Path
class Health(http.server.BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_GET(self):
  self.send_response(200);self.end_headers();self.wfile.write(json.dumps({'data':[{'id':'fixture'}],'default_generation_settings':{'n_ctx':16384}}).encode())
with http.server.ThreadingHTTPServer(('127.0.0.1',0),Health) as server:
 threading.Thread(target=server.serve_forever,daemon=True).start()
 for failing in (False,True):
  with tempfile.TemporaryDirectory(prefix='hx-loop-regression-') as folder:
   home=Path(folder);project=home/'projetos/fixture';project.mkdir(parents=True);binary=home/'.opencode/bin';binary.mkdir(parents=True)
   for name in ('SPEC.md','AGENTS.md','CLAUDE.md','PROGRESS.md'):(project/name).write_text('synthetic fixture\n')
   (project/'PLAN.md').write_text('# Plano\n\n- [ ] tarefa sintetica\n')
   (project/'verificar.sh').write_text('test -f resultado.txt\n')
   (binary/'opencode').write_text('#!/bin/bash\nif [ "$1" = run ] && [ "${2:-}" = --help ]; then exit 0; fi\nprintf "ok\\n" > resultado.txt\ntouch .agente/CONCLUIDA\n')
   (binary/'opencode').chmod(0o755)
   if failing:
    (binary/'awk').write_text('#!/bin/bash\nexit 3\n');(binary/'awk').chmod(0o755)
   environment={'HOME':str(home),'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','AGENTE_HX_BIN':'/opt/agente-hx/bin','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null'}
   result=subprocess.run(['/usr/bin/bash','-s','--','fixture','--rodadas','1','--porta',str(server.server_address[1]),'--minutos','1'],input=payload['loop'],capture_output=True,text=True,env=environment,timeout=20)
   plan=(project/'PLAN.md').read_text()
   if failing:
    assert result.returncode==2,result.stdout+result.stderr
    assert '- [ ] tarefa sintetica' in plan
    assert 'OK em' not in result.stdout
    assert (project/'resultado.txt').read_text().strip()=='ok'
   else:
    assert result.returncode==0,result.stdout+result.stderr
    assert '- [x] tarefa sintetica' in plan
    git=subprocess.run(['/usr/bin/git','-C',str(project),'log','-5','--format=%s'],capture_output=True,text=True,check=True,env=environment)
    assert 'concluida' in git.stdout,git.stdout
 server.shutdown()
print(json.dumps({'loopCommitAndPlan':True,'failedPlanPreserved':True,'noFalseCompletion':True}))
