import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,rm,readFile,mkdir,writeFile,symlink} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {once} from 'node:events';
import {TerminalService,validateCommand} from '../terminal/service.mjs';
import {createServer} from '../server.mjs';

async function fixture(t,call){
  const data=await mkdtemp(join(tmpdir(),'hx-terminal-'));t.after(()=>rm(data,{recursive:true,force:true}));
  const projects={detail:async()=>({loopRunning:false,chatRunning:false}),call};
  const service=new TerminalService({data,projects,source:async()=> 'trusted runner',inspect:async()=>({alive:false})});service.endpoint=()=> 'http://127.0.0.1:8077/api/terminal/heartbeat';
  return {data,projects,service};
}
const input={project:'fixture',command:'python3 -m pytest -q',seconds:5,allowExecution:true};

test('terminal validates approval, scope, command and deadline',()=>{
  assert.equal(validateCommand({...input,command:'pwd\r\nls'}).command,'pwd\nls');
  for(const bad of [null,{...input,allowExecution:false},{...input,project:'../other'},{...input,command:'a\0b'},{...input,command:'x'.repeat(4097)},{...input,seconds:4},{...input,seconds:121},{...input,seconds:5.5}])assert.throws(()=>validateCommand(bad));
});
test('terminal checkpoints progressive output, stores approval and expires heartbeat',async t=>{
  let release;const ready=new Promise(resolve=>release=resolve);let request;
  const {data,service}=await fixture(t,async(r,{onEvent}={})=>{request=r;onEvent({event:'terminal-output',text:'progress\n'});await ready;return {code:0,reason:'exit',output:'progress\nOK',bytes:11};});
  const {id}=await service.start(input);assert.equal((await service.load(id)).command,input.command);
  while(!request)await new Promise(resolve=>setTimeout(resolve,10));
  assert.ok(service.heartbeat(request.token));assert.equal(service.heartbeat('b'.repeat(64)),false);
  await new Promise(resolve=>setTimeout(resolve,550));
  const checkpoint=JSON.parse(await readFile(join(data,id,'job.json'),'utf8'));assert.equal(checkpoint.output,'progress\n');assert.equal(checkpoint.status,'running');assert.equal(checkpoint.approval.policy,'project-readonly-no-network-v1');
  assert.ok(!JSON.stringify(checkpoint).includes(request.token));await assert.rejects(service.start(input),/ocupado/);
  const done=service.active.done;release();await done;
  const record=await service.load(id);assert.equal(record.status,'completed');assert.equal(record.output,'progress\nOK');assert.ok(!service.heartbeat(request.token));assert.equal((await service.jobs()).jobs.length,1);
});
test('terminal cancellation retries before process registration and invalidates heartbeat',async t=>{
  let finish,request,stops=0;const waiting=new Promise(resolve=>finish=resolve);
  const {service}=await fixture(t,async(r)=>{if(r.action==='terminal-stop'){if(++stops===2)finish();return {stopRequested:stops===2};}request=r;await waiting;return {code:-15,reason:'exit',output:'',bytes:0};});
  const {id}=await service.start(input);const done=service.active.done;while(!request)await new Promise(resolve=>setTimeout(resolve,10));
  assert.equal((await service.cancel('f'.repeat(32))).cancelled,false);await service.cancel(id);assert.equal(service.heartbeat(request.token),false);
  await done;assert.equal(stops,2);assert.equal((await service.load(id)).status,'cancelled');
});
test('terminal refuses busy projects and records bounded runner failures',async t=>{
  const {service,projects}=await fixture(t,async()=>{throw Error('private detail');});
  projects.detail=async()=>({loopRunning:true});await assert.rejects(service.start(input),/ocupado/);projects.detail=async()=>({});
  const {id}=await service.start(input);await service.active.done;const record=await service.load(id);assert.equal(record.status,'error');assert.ok(!record.error.includes('private detail'));assert.equal(service.active,null);
});
test('terminal recovery preserves prior record, stops only by bridge identity and never reruns',async t=>{
  const calls=[];const {data,service}=await fixture(t,async request=>{calls.push(request);return {stopRequested:false};});
  const id='a'.repeat(32),record={id,project:'fixture',status:'running',createdAt:'2026-11-15',controller:{pid:123,startedMs:0},output:'checkpoint'};
  await mkdir(join(data,id));await writeFile(join(data,id,'job.json'),JSON.stringify(record));
  assert.equal((await service.reconcile()).interrupted,1);assert.equal((await service.load(id)).status,'interrupted');assert.deepEqual(JSON.parse(await readFile(join(data,id,'before-recovery.json'),'utf8')),record);assert.equal(calls.length,1);assert.equal(calls[0].action,'terminal-stop');
  const outside=join(data,'outside');await mkdir(outside);await symlink(outside,join(data,'b'.repeat(32)),process.platform==='win32'?'junction':'dir');await assert.rejects(service.load('b'.repeat(32)),/Historico/);
});
test('terminal API requires private key, nonce and local origin; heartbeat is separately scoped',async t=>{
  let starts=0;const terminal={start:async()=>{starts++;return {id:'a'.repeat(32)};},jobs:async()=>({jobs:[]}),load:async()=>({output:'fixture'}),cancel:async()=>({cancelled:true}),close:async()=>{},heartbeat:token=>token==='c'.repeat(64)};
  const server=createServer({terminal,windowsControl:{key:'private'}});server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));
  const base=`http://127.0.0.1:${server.address().port}`,{token}=await(await fetch(base+'/api/session')).json();
  const headers={Origin:base,'X-HX-Session':token,'X-HX-Windows':'private','Content-Type':'application/json'};
  assert.equal((await fetch(base+'/api/terminal/jobs')).status,403);
  for(const bad of [{'X-HX-Windows':'wrong'},{'X-HX-Session':'wrong'},{Origin:'https://evil.example'}])assert.equal((await fetch(base+'/api/terminal/jobs',{method:'POST',headers:{...headers,...bad},body:JSON.stringify(input)})).status,403);
  assert.equal((await fetch(base+'/api/terminal/jobs',{method:'POST',headers:{...headers,'Content-Type':'text/plain'},body:'{}'})).status,415);
  assert.equal((await fetch(base+'/api/terminal/jobs',{method:'POST',headers,body:JSON.stringify(input)})).status,202);assert.equal(starts,1);
  assert.equal((await fetch(base+'/api/terminal/jobs',{headers})).status,200);
  assert.equal((await fetch(base+'/api/terminal/heartbeat')).status,403);
  assert.equal((await fetch(base+'/api/terminal/heartbeat',{headers:{Authorization:'Bearer '+'c'.repeat(64)}})).status,200);
});
