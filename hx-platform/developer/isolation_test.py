import json,subprocess,tempfile,threading,os,socket,http.server,http.client,contextlib
from unittest.mock import patch
from pathlib import Path
namespace={'__name__':'hx_isolation_test'}
exec(compile(payload['isolation'],'<isolation>','exec'),namespace)
seen=[]
class Fake(http.server.BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_GET(self):
  seen.append((self.path,self.headers.get('Authorization')));self.send_response(200);self.end_headers();self.wfile.write(b'{"status":"ok"}')
 def do_POST(self):
  body=self.rfile.read(int(self.headers.get('Content-Length',0)));seen.append((self.path,self.headers.get('Authorization')));self.send_response(200);self.end_headers();self.wfile.write(b'{"fixture":true}')
with http.server.ThreadingHTTPServer(('127.0.0.1',0),Fake) as model, http.server.ThreadingHTTPServer(('127.0.0.1',0),Fake) as mcp:
 threading.Thread(target=model.serve_forever,daemon=True).start();threading.Thread(target=mcp.serve_forever,daemon=True).start()
 with tempfile.TemporaryDirectory(prefix='hx-isolation-',dir='/home/agente/projetos') as folder, tempfile.TemporaryDirectory(prefix='hx-outside-') as outside:
  path=Path(folder);(Path(outside)/'private.txt').write_text('outside synthetic sentinel')
  blocked=socket.socket();blocked.bind(('127.0.0.1',0));blocked.listen();blocked_port=blocked.getsockname()[1]
  code='''import json,os,socket,urllib.request,pathlib,subprocess
assert not pathlib.Path(OUTSIDE).exists()
assert not pathlib.Path('/home/agente/.config/opencode/opencode.jsonc').exists()
assert 'HOST_SYNTHETIC_SECRET' not in os.environ
assert os.environ['AGENTE_HX_API_KEY']=='isolated-local-session'
assert os.environ['HX_TOOLS_TOKEN']=='0'*64
assert not pathlib.Path('/proc/HOSTPID/environ').exists()
(pathlib.Path.cwd()/'own.txt').write_text('project write ok')
assert urllib.request.urlopen('http://127.0.0.1:18091/health',timeout=3).status==200
try:urllib.request.urlopen('http://127.0.0.1:18091/api/settings',timeout=3);raise AssertionError('proxy allowed private API')
except urllib.error.HTTPError as error:assert error.code==403
request=urllib.request.Request('http://127.0.0.1:18077/api/agent-tools',data=b'{}')
assert urllib.request.urlopen(request,timeout=3).status==200
for target in [('127.0.0.1',HOSTPORT),('192.0.2.1',443)]:
 try:socket.create_connection(target,timeout=.3);raise AssertionError('network escaped')
 except OSError:pass
assert subprocess.run(['/usr/bin/awk','BEGIN { print 1 }'],capture_output=True,text=True).stdout.strip()=='1'
help=subprocess.run(['/home/agente/.opencode/bin/opencode','run','--help'],capture_output=True,text=True,timeout=20)
assert help.returncode==0,help.stderr
print(json.dumps({'projectWrite':True,'externalFilesHidden':True,'externalNetworkBlocked':True,'privateApiBlocked':True,'modelRelay':True,'scopedMcpRelay':True,'opencodeHelp':True}))
'''.replace('OUTSIDE',repr(outside)).replace('HOSTPID',str(os.getpid())).replace('MCPPORT',str(mcp.server_address[1])).replace('HOSTPORT',str(blocked_port))
  environment={'AGENTE_HX_BIN':'/opt/agente-hx/bin','HX_PLATFORM_RUN_ID':'a'*32,'HX_TOOLS_URL':f'http://127.0.0.1:{mcp.server_address[1]}/api/agent-tools'}
  capability={'endpoint':environment['HX_TOOLS_URL'],'token':'f'*64}
  original_connection=http.client.HTTPConnection
  def connection(host,port,**options):return original_connection(host,model.server_address[1] if port==8091 else port,**options)
  with patch.object(http.client,'HTTPConnection',connection), namespace['isolation'](path,'a'*32,environment,'fixture-model-key',capability,['/usr/bin/python3','-I','-c',code]) as (command,fd):
   result=subprocess.run(command,capture_output=True,text=True,pass_fds=(fd,),timeout=30,env={'PATH':'/usr/bin:/bin'})
   assert result.returncode==0,result.stderr+result.stdout
   print(result.stdout.strip())
  blocked.close()
  assert (path/'own.txt').read_text()=='project write ok'
  assert seen==[('/health','Bearer fixture-model-key'),('/api/agent-tools','Bearer '+'f'*64)],seen
  (path/'hard').write_text('hard link fixture');os.link(path/'hard',path/'hard2')
  try:
   with namespace['isolation'](path,'a'*32,{},'fixture',None,[]) as ignored:raise AssertionError('accepted hard link')
  except ValueError:pass
 model.shutdown();mcp.shutdown()
