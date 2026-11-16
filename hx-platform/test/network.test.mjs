import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,rm,writeFile,readFile} from 'node:fs/promises';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {once} from 'node:events';
import {networkScope,scanArguments,parseNmap,NetworkService} from '../security/network.mjs';
import {SecurityService,reportHtml} from '../security/service.mjs';
import {reportPdf} from '../security/pdf.mjs';
import {createServer} from '../server.mjs';
const input={project:'fixture',targets:['127.0.0.1'],ports:[8080],authorization:'Laboratorio proprio; fixture descartavel',allowScan:true};
test('escopo de rede exige autorizacao, IPv4 publico ou privado exato e lista pequena de portas',()=>{
  assert.deepEqual(networkScope({...input,ports:[8080,8080,22]}).ports,[22,8080]);assert.deepEqual(networkScope({...input,targets:['203.0.113.10']}).targets,['203.0.113.10']);
  for(const bad of [null,{...input,allowScan:false},{...input,authorization:'x'},{...input,project:'../escape'},{...input,targets:['10.0.0.0/24']},{...input,targets:['localhost']},{...input,targets:['10.0.0.1 --script all']},{...input,targets:Array(9).fill('127.0.0.1')},{...input,ports:[0]},{...input,ports:['80']},{...input,ports:Array(17).fill(80)}])assert.throws(()=>networkScope(bad));
  const args=scanArguments(networkScope(input));for(const forbidden of ['-sV','-sC','--script','-A','-O','-sU'])assert.ok(!args.includes(forbidden));assert.ok(args.includes('-sT'));assert.equal(args.at(-1),'127.0.0.1');
});
test('parser XML bloqueia entidades, DTD e escopo excessivo',{skip:process.platform!=='win32'},async()=>{
  const xml='<?xml version="1.0"?><!DOCTYPE nmaprun><nmaprun version="fixture"><host><status state="up"/><address addr="127.0.0.1" addrtype="ipv4"/><ports><port protocol="tcp" portid="8080"><state state="open"/><service name="http-proxy" method="table"/></port></ports></host><runstats><finished exit="success"/></runstats></nmaprun>';
  const parsed=await parseNmap(xml);assert.equal(parsed.assets[0].address,'127.0.0.1');assert.equal(parsed.assets[0].ports[0].port,8080);
  await assert.rejects(parseNmap('<!DOCTYPE nmaprun SYSTEM "file:///C:/Windows/win.ini"><nmaprun/>'));
  await assert.rejects(parseNmap('<!DOCTYPE nmaprun [<!ENTITY e SYSTEM "file:///C:/Windows/win.ini">]><nmaprun>&e;</nmaprun>'));
});
test('rede registra escopo, cancela scanner e recupera sem repetir conexoes',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-network-'));t.after(()=>rm(data,{recursive:true,force:true}));let calls=0;
  const service=new NetworkService({data,projects:{detail:async()=>({})},inspect:async()=>({alive:false}),scanner:async(scope,{signal})=>{calls++;assert.equal(scope.project,'fixture');await new Promise((resolve,reject)=>signal.addEventListener('abort',()=>reject(Error('cancelled')),{once:true}));}});
  const pending=service.scan(input);while(!calls)await new Promise(resolve=>setTimeout(resolve,5));await service.close();await assert.rejects(pending);assert.equal((await service.list()).reports[0].status,'cancelled');
  const id='a'.repeat(32);await writeFile(join(data,id+'.json'),JSON.stringify({id,status:'running',createdAt:'2026',controller:{pid:123,startedMs:0}}));assert.equal((await service.reconcile()).interrupted,1);assert.equal(calls,1);assert.equal((await service.load(id)).status,'interrupted');
});
test('reteste exige mesmo projeto e distingue nao observado de corrigido',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-retest-'));t.after(()=>rm(data,{recursive:true,force:true}));let findings=[{file:'a.py',line:1,rule:'dynamic',cwe:'CWE-95'}];
  const service=new SecurityService({data,projects:{call:async()=>({findings,coverage:{files:1},limitations:[]})}});const first=await service.audit({project:'p',allowRead:true});findings=[];
  await assert.rejects(service.audit({project:'other',allowRead:true,previous:first.id}),/mesmo projeto/);const second=await service.audit({project:'p',allowRead:true,previous:first.id});assert.equal(second.comparison.notObserved,1);assert.ok(second.comparison.notice.includes('nao significa corrigido'));assert.equal((await service.list()).reports.length,2);
});
test('PDF usa contexto sem JavaScript ou rede e encerra navegador em falhas',async()=>{
  let closed=0,blocked=0;const chromium={launch:async options=>{assert.equal(options.chromiumSandbox,true);return {close:async()=>{closed++;},newContext:async options=>{assert.equal(options.javaScriptEnabled,false);return {route:async(pattern,handler)=>handler({abort:()=>{blocked++;}}),newPage:async()=>({setContent:async()=>{},pdf:async()=>Buffer.from('%PDF-fixture')})};}};}};
  const data=await reportPdf(reportHtml({project:'<script>',findings:[],coverage:{},limitations:[]}),{chromium});assert.equal(data.toString(),'%PDF-fixture');assert.equal(closed,1);assert.equal(blocked,1);
  await assert.rejects(reportPdf('html',{chromium:{launch:async()=>{throw Error('failed');}}}));assert.equal((await reportPdf('html',{chromium})).toString(),'%PDF-fixture');
});
test('API de rede exige chave privada e origem antes de executar scanner',async t=>{
  let calls=0;const network={close:async()=>{},list:async()=>({reports:[]}),scan:async()=>{calls++;return {status:'completed'};}};const server=createServer({network,windowsControl:{key:'private'}});server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));const base=`http://127.0.0.1:${server.address().port}`,{token}=await(await fetch(base+'/api/session')).json(),headers={Origin:base,'X-HX-Session':token,'X-HX-Windows':'private','Content-Type':'application/json'};
  assert.equal((await fetch(base+'/api/network/reports')).status,403);assert.equal((await fetch(base+'/api/network/scan',{method:'POST',headers:{...headers,'X-HX-Windows':'bad'},body:'{}'})).status,403);assert.equal((await fetch(base+'/api/network/scan',{method:'POST',headers:{...headers,Origin:'https://evil.example'},body:'{}'})).status,403);assert.equal((await fetch(base+'/api/network/scan',{method:'POST',headers,body:JSON.stringify(input)})).status,200);assert.equal(calls,1);
});
