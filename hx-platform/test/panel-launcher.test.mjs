import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import {once} from 'node:events';
import {mkdtemp,rm} from 'node:fs/promises';
import {join,dirname,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import {startOrOpenPanel,probePanel,spawnPanel} from '../windows/start.mjs';
import {openPanel,isPanelHealth} from '../windows/open.mjs';
import {controlDirectory,prepareWindowsControl} from '../windows/service.mjs';
test('atalho inicia somente quando necessario e trata abertura concorrente sem iniciar novamente',async()=>{
  let starts=0,opens=0;const open=async()=>opens++,start=()=>{starts++;return {ready:Promise.resolve('started'),done:Promise.resolve(0)};};
  await startOrOpenPanel({probe:async()=>true,start,open});assert.equal(starts,0);assert.equal(opens,1);
  await startOrOpenPanel({probe:async()=>false,start,open});assert.equal(starts,1);assert.equal(opens,2);
  await startOrOpenPanel({probe:async()=>false,start:()=>({ready:Promise.resolve('in-use'),done:Promise.resolve(1)}),open});assert.equal(opens,3);
  await assert.rejects(startOrOpenPanel({port:80,probe:async()=>{throw Error('should not probe');},start,open}),/Porta/);
});
test('porta de outro servico nunca e tratada como painel nem inicia um novo processo',async t=>{
  assert.equal(isPanelHealth({status:'ok'}),false);const server=http.createServer((req,res)=>res.end('{"status":"ok"}'));server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));let starts=0;await assert.rejects(startOrOpenPanel({port:server.address().port,start:()=>starts++,open:async()=>{throw Error('should not open');}}),/outro servico/);assert.equal(starts,0);
});
test('inicializacao real por IPC e reabertura usam a mesma instancia e validam acesso sem abrir GUI',{skip:process.platform!=='win32',timeout:30000},async t=>{
  const root=await mkdtemp(join(tmpdir(),'hx-panel-start-'));assert.equal(dirname(resolve(root)),resolve(tmpdir()));const free=http.createServer();free.listen(0,'127.0.0.1');await once(free,'listening');const port=free.address().port;await new Promise(resolve=>free.close(resolve));assert.equal(await probePanel(port),false);const child=spawnPanel({root,port});t.after(async()=>{child.stop();await child.done;await rm(root,{recursive:true,force:true});const control=controlDirectory(root);assert.equal(dirname(control),dirname(controlDirectory(root+'-other')));await rm(control,{recursive:true,force:true});});
  assert.equal(await child.ready,'started');assert.equal(await probePanel(port),true);let opens=0,starts=0;const open=()=>openPanel({root,port,launch:async(action,url)=>{assert.equal(action,'open-panel');assert.ok(url.startsWith(`http://127.0.0.1:${port}/#windows-key=`));opens++;}});
  await startOrOpenPanel({root,port,start:()=>starts++,open});await startOrOpenPanel({root,port,start:()=>starts++,open});assert.equal(starts,0);assert.equal(opens,2);
});

test('servico que imita health sem identidade nativa nao recebe chave privada',{skip:process.platform!=='win32'},async t=>{
  const root=await mkdtemp(join(tmpdir(),'hx-panel-impostor-'));await prepareWindowsControl(root);t.after(async()=>{assert.equal(dirname(resolve(root)),resolve(tmpdir()));await rm(root,{recursive:true,force:true});const directory=controlDirectory(root);assert.equal(dirname(directory),dirname(controlDirectory(root+'-other')));await rm(directory,{recursive:true,force:true});});let exposed=false,opens=0;
  const server=http.createServer((req,res)=>{exposed ||= !!req.headers['x-hx-windows'];res.setHeader('Content-Type','application/json');res.end(JSON.stringify({status:'ok',mode:'local-chat',version:'0.16.0',controlsReady:true}));});server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));await assert.rejects(openPanel({root,port:server.address().port,launch:async()=>opens++}));assert.equal(exposed,false);assert.equal(opens,0);
});
