import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,rm,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {validateProject,ProjectService} from '../developer/projects.mjs';
import {DeveloperService} from '../developer/service.mjs';
import {createServer} from '../server.mjs';
import {once} from 'node:events';

test('projetos aceitam nomes limitados e tarefas sem injecao de novas linhas',()=>{
  const valid={name:'meu-projeto',description:'Uma descricao',tasks:['Criar codigo e testes']};assert.deepEqual(validateProject(valid),valid);
  for(const invalid of [{...valid,name:'../escape'},{...valid,name:'a;whoami'},{...valid,tasks:['uma\noutra']},{...valid,tasks:[]}])assert.throws(()=>validateProject(invalid));
});
test('consultas compartilham cache e invalidam depois da criacao',async()=>{
  let calls=0;const projects=new ProjectService({invoke:async request=>{calls++;return request.action==='list'?{projects:[]}:{name:request.name};}});
  await Promise.all([projects.list(),projects.list()]);assert.equal(calls,1);
  await projects.create({name:'novo',description:'Descricao',tasks:['Tarefa']});await projects.list();assert.equal(calls,3);
  assert.throws(()=>projects.detail('../escape'));
});
test('developer exige autorizacao e preserva checkpoints sem registrar a chave do modelo',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-developer-'));t.after(()=>rm(data,{recursive:true,force:true}));let stopped=0,released=0;
  const projects={detail:async()=>({loopRunning:false,chatRunning:false}),call:async()=>({code:4,project:{counts:{pending:1}},log:{text:'token=local-secret'}})};
  const service=new DeveloperService({data,projects,models:async()=>({models:[{id:'fixture'}]}),config:async()=>({}),source:async()=> 'trusted runner',
    lease:async()=>async()=>{released++;},session:()=>({key:'local-secret',start:async()=>{},stop:async()=>{stopped++;}})});
  await assert.rejects(service.start({project:'p',model:'fixture'}),/Autorize/);
  const job=await service.start({project:'p',model:'fixture',allowExecution:true});const done=service.active.done;await done;
  const saved=JSON.parse(await readFile(join(data,job.id,'job.json'),'utf8'));
  assert.equal(saved.status,'checkpoint');assert.ok(!JSON.stringify(saved).includes('local-secret'));assert.equal(stopped,1);assert.equal(released,1);assert.equal(service.active,null);
});
test('modelo com falha e descarregado e a reserva liberada',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-developer-'));t.after(()=>rm(data,{recursive:true,force:true}));let released=0,stopped=0;
  const service=new DeveloperService({data,projects:{detail:async()=>({})},models:async()=>({models:[{id:'fixture'}]}),config:async()=>({}),source:async()=> 'runner',lease:async()=>async()=>{released++;},session:()=>({start:async()=>{throw Error('load failed');},stop:async()=>{stopped++;}})});
  const job=await service.start({project:'p',model:'fixture',allowExecution:true});await service.active.done;
  assert.equal((await service.jobs()).jobs.find(r=>r.id===job.id).status,'error');assert.equal(stopped,1);assert.equal(released,1);
});
test('pesquisa MCP e limitada a concessao da rodada e sua chave nao entra no historico',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-developer-mcp-'));t.after(()=>rm(data,{recursive:true,force:true}));let issued=0,revoked=0;
  const token='f'.repeat(64),url='https://playwright.dev/docs/intro';
  const service=new DeveloperService({data,projects:{detail:async()=>({}),call:async input=>{assert.equal(input.mcp.token,token);assert.ok(input.mcp.source.includes('class Relay'));return {code:0,project:{counts:{pending:0,done:1}},log:{text:'grant='+token}};}},
    tools:{issue:input=>{issued++;assert.deepEqual(input.urls,[url]);return {token,endpoint:'http://127.0.0.1:8077/api/agent-tools',urls:[url]};},revoke:value=>{assert.equal(value,token);revoked++;}},
    models:async()=>({models:[{id:'fixture'}]}),config:async()=>({}),source:async()=> 'runner',lease:async()=>async()=>{},session:()=>({key:'model-key',start:async()=>{},stop:async()=>{}})});
  const job=await service.start({project:'p',model:'fixture',allowExecution:true,research:{allowRead:true,urls:[url]}});await service.active.done;
  const record=JSON.parse(await readFile(join(data,job.id,'job.json'),'utf8'));
  assert.equal(issued,1);assert.equal(revoked,1);assert.ok(!JSON.stringify(record).includes(token));assert.equal(record.research.relayHash.length,64);assert.equal(record.status,'completed');
});
test('cancelamento repete a parada quando chega antes dos metadados WSL',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-developer-'));t.after(()=>rm(data,{recursive:true,force:true}));
  let started,finish,stops=0;const running=new Promise(resolve=>{started=resolve;});
  const service=new DeveloperService({data,projects:{detail:async()=>({}),call:async request=>{
    if(request.action==='run'){started();return new Promise(resolve=>{finish=()=>resolve({code:-15,project:{counts:{pending:1}},log:{text:''}});});}
    if(++stops===1)throw Error('Metadados ainda ausentes');finish();return {stopRequested:true};
  }},models:async()=>({models:[{id:'fixture'}]}),config:async()=>({}),source:async()=> 'runner',lease:async()=>async()=>{},session:()=>({key:'local-secret',start:async()=>{},stop:async()=>{}})});
  const job=await service.start({project:'p',model:'fixture',allowExecution:true});const done=service.active.done;
  await running;await service.cancel(job.id);await done;
  assert.ok(stops>=2);assert.equal((await service.jobs()).jobs[0].status,'cancelled');assert.equal(service.active,null);
});
test('API Developer protege leituras, criacao e execucao com sessao e origem',async t=>{
  let runs=0;const projects={list:async()=>({projects:[]}),detail:async name=>({name}),create:async value=>({name:value.name})};
  const developer={close:async()=>{},jobs:async()=>({jobs:[]}),start:async()=>{runs++;return {id:'a'.repeat(32)};},cancel:async()=>({cancelled:true})};
  const server=createServer({projects,developer,windowsControl:{key:'private-fixture'}});server.listen(0,'127.0.0.1');await once(server,'listening');
  t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));
  const base=`http://127.0.0.1:${server.address().port}`;const {token}=await(await fetch(base+'/api/session')).json();
  const headers={'X-HX-Session':token,'X-HX-Windows':'private-fixture',Origin:base,'Content-Type':'application/json'};
  assert.equal((await fetch(base+'/api/developer/projects')).status,403);
  assert.equal((await fetch(base+'/api/developer/projects',{headers})).status,200);
  assert.equal((await fetch(base+'/api/developer/jobs',{method:'POST',headers:{...headers,Origin:'https://evil.example'},body:'{}'})).status,403);
  assert.equal((await fetch(base+'/api/developer/jobs',{method:'POST',headers,body:'{"project":"p"}'})).status,202);
  assert.equal((await fetch(base+'/api/developer/projects/../not-a-project',{headers})).status,404);assert.equal(runs,1);
});

test('fila Developer limita quatro pedidos, serializa projetos e cancela espera sem carregar modelo',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-developer-queue-'));t.after(()=>rm(data,{recursive:true,force:true}));
  let finish,loaded=0;const gate=new Promise(resolve=>finish=resolve),calls=[];
  const service=new DeveloperService({data,projects:{detail:async()=>({}),call:async request=>{assert.equal(request.action,'run');calls.push(request.name);if(request.name==='p1')await gate;assert.equal(request.rounds,2);return {code:0,project:{counts:{pending:0}},log:{text:''}};}},models:async()=>({models:[{id:'fixture'}]}),config:async()=>({}),source:async()=> 'runner',lease:async()=>async()=>{},session:()=>({key:'local',start:async()=>{loaded++;},stop:async()=>{}})});
  const request={model:'fixture',allowExecution:true,minutes:2,rounds:2};
  const jobs=await Promise.all(['p1','p2','p3','p4'].map(project=>service.start({...request,project})));
  assert.equal(service.queue.length,4);assert.equal((await service.jobs()).pending,4);
  await assert.rejects(service.start({...request,project:'p5'}),/cheia/);
  await service.cancel(jobs[1].id);assert.equal(loaded,1);assert.equal(JSON.parse(await readFile(join(data,jobs[1].id,'job.json'),'utf8')).status,'cancelled');
  finish();await service.tail;assert.deepEqual(calls,['p1','p3','p4']);assert.equal(loaded,3);assert.equal(service.active,null);assert.equal(service.queue.length,0);
  await service.close();await assert.rejects(service.start({...request,project:'p5'}),/encerrada/);
});
test('rodadas exigem limites e projetos duplicados nao entram na fila',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-developer-rounds-'));t.after(()=>rm(data,{recursive:true,force:true}));
  let finish;const gate=new Promise(resolve=>finish=resolve);
  const service=new DeveloperService({data,projects:{detail:async()=>({}),call:async()=>{await gate;return {code:0,project:{counts:{}},log:{text:''}};}},models:async()=>({models:[{id:'fixture'}]}),config:async()=>({}),source:async()=> 'runner',lease:async()=>async()=>{},session:()=>({key:'local',start:async()=>{},stop:async()=>{}})});
  const request={project:'p1',model:'fixture',allowExecution:true};
  for(const extra of [{rounds:4},{rounds:0},{rounds:2,minutes:6},{rounds:1.5}])await assert.rejects(service.start({...request,...extra}),/rodadas/);
  await service.start(request);await assert.rejects(service.start(request),/ja esta/);finish();await service.tail;
});
