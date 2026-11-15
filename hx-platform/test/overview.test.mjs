import test from 'node:test';
import assert from 'node:assert/strict';
import {once} from 'node:events';
import {activityView,settingsView} from '../maintenance/overview.mjs';
import {panelPreferences,readPreferences} from '../public/preferences.js';
import {createServer} from '../server.mjs';

const id=n=>n.toString(16).padStart(32,'0'),at='2026-11-15T13:00:00.000Z';
const sources=()=>({history:{list:async()=>({conversations:[]})},developer:{jobs:async()=>({jobs:[]}),close:async()=>{}},terminal:{jobs:async()=>({jobs:[]}),close:async()=>{}},web:{list:async()=>({reports:[]}),close:async()=>{}},network:{list:async()=>({reports:[]}),close:async()=>{}}});
test('notificacoes publicam somente metadados limitados, ordenados e com falha parcial explicita',async()=>{
  const input=sources();input.history.list=async()=>({conversations:[null,{id:id(1),status:'completed',createdAt:at,title:'secret-prompt',messages:['secret-message']},{id:'bad',status:'completed',createdAt:at},{id:id(2),status:'invented',createdAt:at},{id:id(3),status:'error',createdAt:'invalid'}]});
  input.developer.jobs=async()=>({jobs:Array.from({length:45},(_,index)=>({id:id(index+10),project:'fixture',status:'checkpoint',createdAt:at,finishedAt:'2026-11-15T14:00:00.000Z',log:'secret-log'}))});
  input.network.list=async()=>{throw Error('secret-path');};
  const report=await activityView(input);assert.equal(report.events.length,40);assert.deepEqual(report.unavailable,['network']);assert.equal(report.events[0].kind,'developer');assert.equal(report.events[0].at,'2026-11-15T14:00:00.000Z');assert.ok(!JSON.stringify(report).includes('secret'));
  input.developer.jobs=async()=>({jobs:[]});const chat=(await activityView(input)).events;assert.equal(chat.length,1);assert.deepEqual(Object.keys(chat[0]).sort(),['at','id','kind','project','status']);
  input.terminal.jobs=async()=>({jobs:[{id:id(60),status:'timeout',createdAt:at},{id:id(61),status:'output-limit',createdAt:at}]});assert.deepEqual((await activityView(input)).events.filter(event=>event.kind==='terminal').map(event=>event.status),['timeout','output-limit']);
});
test('consulta operacional usa o config existente sem publicar tokens ou alterar valores',async()=>{
  const config={modeloPadrao:'fixture',apiKey:'secret',contexto:65536,pausaPregao:{ativa:true,dias:'seg,ter,qua,qui,sex',inicio:'09:00',fim:'13:30',token:'secret'}};
  const before=JSON.stringify(config),report=await settingsView(async()=>config,new Date('2026-11-16T13:00:00Z'));
  assert.equal(report.pause.pausedNow,true);assert.equal(report.pause.timeZone,'America/Sao_Paulo');assert.equal(report.preferredModel,'fixture');assert.equal(JSON.stringify(config),before);assert.ok(!JSON.stringify(report).includes('secret'));assert.ok(!JSON.stringify(report).includes('65536'));
  await assert.rejects(settingsView(async()=>({...config,pausaPregao:{...config.pausaPregao,ativa:false,inicio:'25:00'}})),/Horario/);
  await assert.rejects(settingsView(async()=>({...config,modeloPadrao:'../invalid'})),/Configuracao/);
});
test('preferencias aceitam somente intervalos conhecidos e movimento reduzido, com recuperacao de storage',()=>{
  assert.deepEqual(panelPreferences({refreshSeconds:1,motion:'script'}),{refreshSeconds:20,motion:'system'});assert.deepEqual(panelPreferences({refreshSeconds:60,motion:'off'}),{refreshSeconds:60,motion:'off'});
  assert.deepEqual(readPreferences({getItem(){throw Error('disabled');}}),panelPreferences());assert.deepEqual(readPreferences({getItem:()=>'{broken'}),panelPreferences());
});
test('notificacoes e configuracoes exigem chave Windows e nao oferecem escrita na configuracao',async t=>{
  let reads=0,broken=false;const input=sources();input.history.list=async()=>{reads++;return {conversations:[{id:id(1),status:'error',createdAt:at,title:'private-prompt'}]};};
  const server=createServer({...input,settings:async()=>{if(broken)throw Error('secret-key');return {preferredModel:'fixture'};},windowsControl:{key:'private-fixture'}});
  server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));
  const base=`http://127.0.0.1:${server.address().port}`,{token}=await(await fetch(base+'/api/session')).json(),headers={'X-HX-Session':token,'X-HX-Windows':'private-fixture',Origin:base};
  for(const path of ['/api/activity','/api/settings']){assert.equal((await fetch(base+path)).status,403);assert.equal((await fetch(base+path,{headers:{'X-HX-Session':token}})).status,403);}
  assert.equal(reads,0);const report=await(await fetch(base+'/api/activity',{headers})).json();assert.equal(report.events.length,1);assert.ok(!JSON.stringify(report).includes('private-prompt'));assert.equal(reads,1);
  assert.equal((await fetch(base+'/api/settings',{headers})).status,200);assert.equal((await fetch(base+'/api/settings',{method:'POST',headers})).status,405);
  broken=true;const failure=await fetch(base+'/api/settings',{headers});assert.equal(failure.status,503);assert.ok(!(await failure.text()).includes('secret-key'));
});
