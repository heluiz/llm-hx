import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,rm,readFile,mkdir,symlink,writeFile,readdir} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {once} from 'node:events';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {WindowsService,prepareWindowsControl,controlDirectory,launchDesktop} from '../windows/service.mjs';
import {createServer} from '../server.mjs';

async function fixture(t){
  const root=await mkdtemp(join(tmpdir(),'hx-windows-'));t.after(()=>rm(root,{recursive:true,force:true}));
  const launches=[];const projects={detail:async()=>({documents:{'PLAN.md':{text:'# Plano\n- [ ] Testar',truncated:false},'SPEC.md':{text:'<script>nao executar</script>'}}})};
  return {root,launches,projects,service:new WindowsService({root,projects,platform:'win32',launcher:async(tool,target)=>{launches.push({tool,target});}})};
}
test('ponte exporta documentos fixos sem sobrescrever e abre apenas destinos permitidos',async t=>{
  const {root,service,launches}=await fixture(t);
  await assert.rejects(service.run({tool:'export-documents',project:'p'}),/Autorize/);
  for(const input of [{tool:'powershell',project:'p',allow:true},{tool:'export-documents',project:'../escape',allow:true}])await assert.rejects(service.run(input));
  const first=await service.run({tool:'export-documents',project:'p',allow:true});
  const second=await service.run({tool:'export-documents',project:'p',allow:true});assert.notEqual(first.id,second.id);
  const folder=join(root,'HX-workspaces','p',first.id);
  assert.equal(await readFile(join(folder,'PLAN.md'),'utf8'),'# Plano\n- [ ] Testar');
  assert.equal(first.files[0].sha256.length,64);assert.equal((await service.list('p')).exports.length,2);
  await service.run({tool:'open-plan',project:'p',id:first.id,path:'C:\\Users\\secrets',allow:true});
  await service.run({tool:'open-folder',project:'p',id:first.id,allow:true});
  assert.deepEqual(launches[0],{tool:'open-plan',target:join(folder,'PLAN.md')});
  assert.deepEqual(launches[1],{tool:'open-folder',target:folder});
  await assert.rejects(service.run({tool:'open-folder',project:'outro',id:first.id,allow:true}));
  const events=(await readFile(join(root,'HX-state','windows','events.jsonl'),'utf8')).trim().split('\n').map(JSON.parse);
  assert.equal(events.length,8);assert.ok(events.every(event=>event.project==='p'));assert.ok(!JSON.stringify(events).includes('secrets'));
});
test('ponte recusa links de diretorio e nao publica exportacoes incompletas',async t=>{
  const {root,service,projects}=await fixture(t);const outside=join(root,'outside');await mkdir(outside);
  await symlink(outside,join(root,'HX-workspaces'),process.platform==='win32'?'junction':'dir');
  await assert.rejects(service.run({tool:'export-documents',project:'p',allow:true}),/escopo/);assert.deepEqual(await readdir(outside),[]);
  await rm(join(root,'HX-workspaces'));
  projects.detail=async()=>({documents:{'PLAN.md':{text:'parcial',truncated:true}}});
  await assert.rejects(service.run({tool:'export-documents',project:'p',allow:true}),/incompleto/);assert.deepEqual((await service.list('p')).exports,[]);
});
test('falha ao abrir aplicativo fica registrada e nao aceita exportacao de outro projeto',async t=>{
  const {root,service}=await fixture(t);const record=await service.run({tool:'export-documents',project:'p',allow:true});
  const metadata=join(root,'HX-workspaces','p',record.id,'export.json');
  await writeFile(metadata,JSON.stringify({...record,project:'outro'}));
  await assert.rejects(service.run({tool:'open-plan',project:'p',id:record.id,allow:true}),/corresponde/);
  await writeFile(metadata,JSON.stringify(record));service.launcher=async()=>{throw Error('Aplicativo indisponivel');};
  await assert.rejects(service.run({tool:'open-plan',project:'p',id:record.id,allow:true}),/indisponivel/);
  const events=await readFile(join(root,'HX-state','windows','events.jsonl'),'utf8');assert.ok(events.trim().endsWith('"result":"error"}'));
});
test('API Windows exige sessao, origem, JSON e escopo antes de acionar ferramentas',async t=>{
  let runs=0;const server=createServer({windowsControl:{key:'private-fixture'},windows:{list:async()=>({exports:[]}),run:async()=>{runs++;return {requested:true};}}});
  server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));
  const base=`http://127.0.0.1:${server.address().port}`,{token}=await(await fetch(base+'/api/session')).json();
  assert.deepEqual(Object.keys(await(await fetch(base+'/api/session')).json()),['token']);
  const headers={'X-HX-Session':token,'X-HX-Windows':'private-fixture',Origin:base,'Content-Type':'application/json'};
  assert.equal((await fetch(base+'/api/windows/exports/p')).status,403);
  assert.equal((await fetch(base+'/api/windows/exports/p',{headers:{'X-HX-Session':token}})).status,403);
  assert.equal((await fetch(base+'/api/windows/run',{method:'POST',headers:{...headers,'X-HX-Windows':'wrong'},body:'{}'})).status,403);
  assert.equal((await fetch(base+'/api/windows/exports/p',{headers})).status,200);
  assert.equal((await fetch(base+'/api/windows/run',{method:'POST',headers:{...headers,Origin:'https://evil.example'},body:'{}'})).status,403);
  assert.equal((await fetch(base+'/api/windows/run',{method:'POST',headers:{...headers,'Content-Type':'text/plain'},body:'{}'})).status,415);
  assert.equal((await fetch(base+'/api/windows/run',{method:'POST',headers,body:'x'.repeat(33000)})).status,413);
  assert.equal((await fetch(base+'/api/windows/run',{method:'POST',headers,body:'{"project":"p"}'})).status,200);assert.equal(runs,1);
});
test('atalho de controles rejeita porta invalida sem abrir aplicativo ou revelar chave',async t=>{
  const {root}=await fixture(t);const script=fileURLToPath(new URL('../windows/open.mjs',import.meta.url));
  await assert.rejects(promisify(execFile)(process.execPath,[script],{env:{...process.env,LLMHX_ROOT:root,LLMHX_PORT:'80'},windowsHide:true,timeout:5000}),error=>error.code===1&&error.stdout===''&&error.stderr.includes('Inicie ABRIR-PAINEL.bat'));
});
test('abertura nativa recusa executavel arbitrario e destino web externo', {skip:process.platform!=='win32'},async()=>{
  await assert.rejects(launchDesktop('powershell','C:\\outside'),/escopo/);
  await assert.rejects(launchDesktop('open-plan','C:\\bad"argument'),/escopo/);
  await assert.rejects(launchDesktop('open-panel','https://external.example'),error=>error.stderr.includes('Invalid panel target'));
});
test('chave de controle e privada por ACL, nao nasce na API e muda a cada inicializacao', {skip:process.platform!=='win32'},async t=>{
  const {root}=await fixture(t);const control=controlDirectory(root);t.after(()=>rm(control,{recursive:true,force:true}));const key=await prepareWindowsControl(root);
  assert.match(key,/^[a-f0-9]{64}$/);assert.equal(await readFile(join(control,'control-key.txt'),'utf8'),key);
  const command="$ErrorActionPreference='Stop'; $sid=[Security.Principal.WindowsIdentity]::GetCurrent().User; $folder=[IO.Directory]::GetAccessControl($env:HX_ACL_DIRECTORY); $file=[IO.File]::GetAccessControl((Join-Path $env:HX_ACL_DIRECTORY 'control-key.txt')); @{protected=($folder.AreAccessRulesProtected -and $file.AreAccessRulesProtected); others=@($file.Access | Where-Object {$_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value}).Count} | ConvertTo-Json -Compress";
  const {stdout}=await promisify(execFile)('powershell.exe',['-NoProfile','-NonInteractive','-Command',command],{env:{...process.env,HX_ACL_DIRECTORY:control},windowsHide:true});
  const acl=JSON.parse(stdout);assert.equal(acl.protected,true,stdout);assert.equal(acl.others,0);
  assert.notEqual(await prepareWindowsControl(root),key);
});
