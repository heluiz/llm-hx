import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, writeFile, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import http from 'node:http';
import { once } from 'node:events';
import { tradingPause, serverArguments, requiredFreeRamMiB } from '../evaluation/policy.mjs';
import { acquireLease, atomicJson, requestJson, childEnvironment, ModelSession } from '../evaluation/session.mjs';
import { cases, grade } from '../evaluation/cases.mjs';
import { evaluateSession } from '../evaluation/run.mjs';
import { evaluationView } from '../evaluation/view.mjs';
import { loadConfig } from '../evaluation/config.mjs';

test('pausa usa Sao Paulo, fronteiras e janela atravessando meia-noite',()=>{
  const config={pausaPregao:{ativa:true,dias:'seg,ter,qua,qui,sex',inicio:'09:00',fim:'13:30'}};
  assert.equal(tradingPause(config,new Date('2026-11-16T11:59:00Z')),false);
  assert.equal(tradingPause(config,new Date('2026-11-16T12:00:00Z')),true);
  assert.equal(tradingPause(config,new Date('2026-11-16T16:30:00Z')),false);
  assert.equal(tradingPause(config,new Date('2026-11-14T13:00:00Z')),false);
  config.pausaPregao={ativa:true,dias:'sex',inicio:'22:00',fim:'02:00'};
  assert.equal(tradingPause(config,new Date('2026-11-14T04:00:00Z')),true);
  assert.equal(tradingPause(config,new Date('2026-11-14T05:00:00Z')),false);
  assert.throws(()=>tradingPause({pausaPregao:{ativa:true,dias:'seg',inicio:'25:00',fim:'13:00'}}));
  assert.equal(tradingPause({}),false);
});

test('configuracao usa o primeiro kit existente e nao ignora uma configuracao danificada',async t=>{
  const root=await mkdtemp(join(tmpdir(),'hx-config-'));t.after(()=>rm(root,{recursive:true,force:true}));
  await writeFile(join(root,'config.json'),'\uFEFF'+JSON.stringify({pausaPregao:{ativa:false}}));
  assert.equal((await loadConfig([join(root,'missing'),root])).pausaPregao.ativa,false);
  await writeFile(join(root,'config.json'),'{broken');
  await assert.rejects(loadConfig([root]));
  await assert.rejects(loadConfig([join(root,'missing')]),/nao encontrado/);
});

test('argumentos sao locais, limitados e rejeitam caminhos fora do catalogo',()=>{
  const args=serverArguments('C:\\LLM',{id:'model',file:'model.gguf'},8091,'test-key');
  assert.ok(args.includes('--offline'));assert.ok(args.includes('--no-webui'));
  assert.equal(args[args.indexOf('--host')+1],'127.0.0.1');
  assert.equal(args[args.indexOf('-c')+1],'4096');
  assert.equal(args[args.indexOf('--load-mode')+1],'none');
  assert.throws(()=>serverArguments('C:\\LLM',{id:'../escape',file:'model.gguf'},8091,'key'));
  assert.throws(()=>serverArguments('C:\\LLM',{id:'model',file:'../escape.gguf'},8091,'key'));
  assert.throws(()=>serverArguments('C:\\LLM',{id:'model',file:'model.gguf'},80,'key'));
});

test('estimativa reserva RAM conforme pesos e VRAM, sem reduzir o minimo',()=>{
  assert.equal(requiredFreeRamMiB(1024*2**20,8188),6144);
  assert.equal(requiredFreeRamMiB(22000*2**20,8188),17652);
  assert.throws(()=>requiredFreeRamMiB(0,8188));
});

test('processos recebem caminhos Windows/NVML sem herdar tokens ou configuracoes de modelos',()=>{
  const env=childEnvironment({Path:'system',ProgramFiles:'programs',ProgramData:'data',OPENAI_API_KEY:'secret',HF_TOKEN:'secret',LLAMA_ARG_HOST:'external'});
  assert.deepEqual(env,{Path:'system',ProgramFiles:'programs',ProgramData:'data'});
});

test('trava e persistencia atomicas preservam dados e liberam somente a propria sessao',async t=>{
  const root=await mkdtemp(join(tmpdir(),'hx-lease-'));t.after(()=>rm(root,{recursive:true,force:true}));
  const release=await acquireLease(root,{purpose:'test'});
  await assert.rejects(acquireLease(root,{purpose:'second'}),error=>['EEXIST','EBUSY'].includes(error.code));
  await atomicJson(join(root,'state.json'),{status:'running'});
  await atomicJson(join(root,'state.json'),{status:'idle'});
  assert.equal(JSON.parse(await readFile(join(root,'state.json'),'utf8')).status,'idle');
  await release();await release();const next=await acquireLease(root,{});await next();
});

test('corretor tolera ordem JSON e espacos, mas rejeita ferramenta errada e campos extras',()=>{
  assert.equal(grade(cases[0],{content:'```json\n{"answer":427}\n```'}),true);
  assert.equal(grade(cases[0],{content:'{"answer":428}'}),false);
  assert.equal(grade(cases[3],{content:'{"patch":"hi = mid"}'}),true);
  const tool=name=>({tool_calls:[{type:'function',function:{name,arguments:'{"b":25,"a":17}'}}]});
  assert.equal(grade(cases[4],tool('sum_numbers')),true);
  assert.equal(grade(cases[4],tool('execute_shell')),false);
  assert.equal(grade(cases[0],{content:'{"answer":427,"extra":true}'}),false);
  assert.equal(grade(cases[0],{content:'process.exit(0)'}),false);
});

test('suite continua apos erro de API e respeita cancelamento',async()=>{
  let calls=0;
  const session={request:async()=>{calls++;if(calls===1)throw Error('HTTP 500');return {choices:[{message:{content:'{}'}}]};}};
  const results=await evaluateSession(session,{id:'fixture'});
  assert.equal(results.length,6);assert.match(results[0].error,/500/);
  assert.equal(results[1].passed,false);
  const controller=new AbortController();controller.abort();
  await assert.rejects(evaluateSession(session,{id:'fixture'},controller.signal));
  assert.equal(calls,6);
});

test('falha ao salvar estado nao impede encerrar os processos da propria sessao',async()=>{
  let killed=0;
  const session=new ModelSession({model:{id:'fixture'}});
  session.event=async()=>{throw Error('disk full');};
  session.child={kill:()=>{killed++;}};
  session.monitor={kill:()=>{killed++;}};
  session.exited=Promise.resolve();
  await assert.rejects(session.stop(),/disk full/);
  assert.equal(killed,2);
});

test('cliente local rejeita destinos externos, redirecionamentos, erros e timeout',async t=>{
  const server=http.createServer((req,res)=>{
    if(req.url==='/slow')return;
    if(req.url==='/redirect'){res.writeHead(302,{Location:'https://example.com'}).end();return;}
    if(req.url==='/error'){res.writeHead(500).end();return;}
    res.end(JSON.stringify({auth:req.headers.authorization}));
  });
  server.listen(0,'127.0.0.1');await once(server,'listening');
  t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));
  const url=`http://127.0.0.1:${server.address().port}`;
  assert.equal((await requestJson(url,'fixture',null)).auth,'Bearer fixture');
  await assert.rejects(requestJson('https://example.com','key',null),/loopback/);
  await assert.rejects(requestJson(`${url}/redirect`,'key',null));
  await assert.rejects(requestJson(`${url}/error`,'key',null),/500/);
  await assert.rejects(requestJson(`${url}/slow`,'key',null,undefined,25));
});

test('painel expoe apenas resultados resumidos, sem respostas, logs ou caminhos',async t=>{
  const root=await mkdtemp(join(tmpdir(),'hx-report-'));t.after(()=>rm(root,{recursive:true,force:true}));
  await atomicJson(join(root,'latest.json'),{runId:'fixture',suite:'hx-smoke-v1',status:'completed',models:[{id:'fixture',status:'completed',passed:1,total:6,
    resources:{processPeakRamMiB:100,gpuPeakUsedMiB:0},apiKey:'secret',file:'private-path',cases:[{category:'tool-calling',passed:true,message:{content:'private response'},decodeTokensPerSecond:12}]}]});
  const view=await evaluationView({root,data:root});
  const json=JSON.stringify(view);
  for(const sensitive of ['secret','private response','private-path'])assert.ok(!json.includes(sensitive));
  assert.equal(view.models[0].resources.gpuPeakUsedMiB,0);
  assert.equal(view.models[0].medianDecodeTokensPerSecond,12);
  assert.deepEqual(view.models[0].categories['tool-calling'],{passed:1,total:1});
});

test('relatorio ausente ou danificado nao vira pontuacao zero',async t=>{
  const root=await mkdtemp(join(tmpdir(),'hx-report-'));t.after(()=>rm(root,{recursive:true,force:true}));
  assert.equal((await evaluationView({root,data:root})).available,false);
  await atomicJson(join(root,'latest.json'),{models:'invalid'});
  assert.equal((await evaluationView({root,data:root})).unavailable,true);
  await atomicJson(join(root,'latest.json'),{models:[{id:'not-loaded',passed:0,total:6,cases:[]}]});
  const missing=(await evaluationView({root,data:root})).models[0];
  assert.equal(missing.passed,null);assert.equal(missing.assessed,0);
});
