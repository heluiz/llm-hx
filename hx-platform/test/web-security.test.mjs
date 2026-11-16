import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import {once} from 'node:events';
import {mkdtemp,mkdir,writeFile,readFile,rm,readdir} from 'node:fs/promises';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {webScope,auditWeb,WebAuditService} from '../security/web.mjs';
import {readHttp} from '../security/http-read.mjs';
import {cpe23,nvdSummary,CveService} from '../security/cve.mjs';
import {networkScope,scanArguments,parseNmap} from '../security/network.mjs';
import {reportHtml} from '../security/service.mjs';
import {createServer} from '../server.mjs';
const input={project:'fixture',authorization:'Laboratorio proprio; somente fixture sintetica',allowWebAudit:true,urls:['http://127.0.0.1:48781/api']};
async function listen(t,handler){const server=http.createServer(handler);server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));return `http://127.0.0.1:${server.address().port}`;}
test('auditoria web limita URLs exatas publicas ou privadas sem credenciais, consultas, painel ou outras origens',()=>{
  assert.equal(webScope(input).urls.length,1);assert.deepEqual(webScope({...input,urls:['https://example.com/api']}).urls,['https://example.com/api']);
  for(const change of [{allowWebAudit:false},{authorization:'x'},{urls:['http://127.0.0.1:8077/']},{urls:['file:///C:/x']},{urls:['http://user:pass@127.0.0.1/']},{urls:['http://127.0.0.1/api?token=secret']},{urls:['http://127.0.0.1/#x']},{urls:['http://127.0.0.1/','http://10.0.0.1/']},{urls:Array(3).fill(input.urls[0])}])assert.throws(()=>webScope({...input,...change}));
});
test('HTTP observa CORS em duas origens sem credenciais e sem guardar corpo ou cookies',async t=>{
  let calls=0;const base=await listen(t,(req,res)=>{calls++;assert.equal(req.method,'GET');assert.equal(req.headers.cookie,undefined);assert.equal(req.headers.authorization,undefined);res.setHeader('Content-Type','text/html');res.setHeader('Set-Cookie','session=DO_NOT_PERSIST_COOKIE; SameSite=None');if(req.headers.origin){res.setHeader('Access-Control-Allow-Origin',req.headers.origin);res.setHeader('Access-Control-Allow-Credentials','true');}res.end('DO_NOT_PERSIST_BODY');});
  const result=await auditWeb(webScope({...input,urls:[base+'/api']}),{delay:async()=>{}});assert.equal(calls,3);assert.equal(result.coverage.requests,3);assert.ok(result.findings.some(f=>f.rule==='cors-reflection'&&f.verified));assert.ok(!JSON.stringify(result).includes('DO_NOT_PERSIST'));assert.equal(result.responses[0].bodySha256.length,64);
});
test('HTTP nunca segue redirects e limita bytes, tempo e cancelamento',async t=>{
  let destinationCalls=0;const destination=await listen(t,(req,res)=>{destinationCalls++;res.end('forbidden');});
  const base=await listen(t,(req,res)=>{if(req.url==='/redirect'){res.writeHead(302,{Location:destination+'/private'}).end();}else if(req.url==='/huge')res.end('x'.repeat(100));});
  const report=await auditWeb(webScope({...input,urls:[base+'/redirect']}),{delay:async()=>{}});assert.equal(destinationCalls,0);assert.equal(report.responses[0].redirectBlocked,true);
  await assert.rejects(readHttp(new URL(base+'/huge'),{maxBytes:10}),/excessiva/);await assert.rejects(readHttp(new URL(base+'/slow'),{timeout:30}));const controller=new AbortController();controller.abort();await assert.rejects(readHttp(new URL(base),{signal:controller.signal}));
});
test('servicos Nmap exigem aprovacao adicional e limites menores; XML preserva produto, versao e CPE',{skip:process.platform!=='win32'},async()=>{
  const base={project:'fixture',authorization:input.authorization,targets:['127.0.0.1'],ports:[80],allowScan:true,mode:'services',allowServiceProbes:true};assert.ok(scanArguments(networkScope(base)).includes('-sV'));assert.ok(scanArguments(networkScope(base)).includes('--version-light'));assert.throws(()=>networkScope({...base,allowServiceProbes:false}));assert.throws(()=>networkScope({...base,ports:[1,2,3,4,5]}));assert.throws(()=>networkScope({...base,targets:['127.0.0.1','127.0.0.2']}));
  const xml='<nmaprun version="fixture"><host><status state="up"/><address addr="127.0.0.1" addrtype="ipv4"/><ports><port protocol="tcp" portid="80"><state state="open"/><service name="http" method="probed" product="Apache httpd" version="2.4.49"><cpe>cpe:/a:apache:http_server:2.4.49</cpe></service></port></ports></host></nmaprun>';
  const port=(await parseNmap(xml)).assets[0].ports[0];assert.equal(port.product,'Apache httpd');assert.equal(port.version,'2.4.49');assert.deepEqual(port.cpe,['cpe:/a:apache:http_server:2.4.49']);
});
test('CPE exige versao exata e resultados NVD permanecem candidatos com truncamento explicito',()=>{
  assert.equal(cpe23('cpe:/a:apache:http_server:2.4.49'),'cpe:2.3:a:apache:http_server:2.4.49:*:*:*:*:*:*:*');for(const bad of ['cpe:/a:apache:http_server:*','cpe:/a:apache:http_server','http://evil/','cpe:2.3:a:*:x:1:*:*:*:*:*:*:*'])assert.throws(()=>cpe23(bad));
  const result=nvdSummary({totalResults:50,vulnerabilities:[{cve:{id:'CVE-2021-41773',descriptions:[{lang:'en',value:'fixture'}],metrics:{cvssMetricV31:[{cvssData:{baseScore:7.5,baseSeverity:'HIGH'}}]}}}]},'fixture');assert.equal(result.truncated,true);assert.equal(result.candidates[0].score,7.5);assert.ok(result.notice.includes('Nao confirma'));
});
test('NVD usa somente CPE observado, origem fixa, cache, limite e copia anterior do inventario',async t=>{
  const root=await mkdtemp(join(tmpdir(),'hx-cve-'));t.after(()=>rm(root,{recursive:true,force:true}));const data=join(root,'network');await mkdir(data);const id='a'.repeat(32),cpe='cpe:/a:apache:http_server:2.4.49';const report={id,project:'fixture',status:'completed',assets:[{address:'127.0.0.1',ports:[{cpe:[cpe,'cpe:/a:apache:http_server:2.4.50']}]}]};await writeFile(join(data,id+'.json'),JSON.stringify(report));let calls=0;
  const network={data,load:async id=>JSON.parse(await readFile(join(data,id+'.json'),'utf8'))},service=new CveService({data:join(root,'cache'),network,read:async url=>{calls++;assert.equal(url.origin,'https://services.nvd.nist.gov');assert.equal(url.searchParams.has('isVulnerable'),true);assert.ok(!url.href.includes('127.0.0.1'));return {status:200,body:Buffer.from(JSON.stringify({totalResults:0,vulnerabilities:[]})),sha256:'f'.repeat(64)};}});
  await assert.rejects(service.lookup({id,cpe,allowCveLookup:false}));await assert.rejects(service.lookup({id,cpe:'cpe:/a:other:product:1',allowCveLookup:true}));assert.equal(calls,0);
  assert.equal((await service.lookup({id,cpe,allowCveLookup:true})).cveLookups[0].total,0);assert.equal(calls,1);assert.ok((await readdir(data)).some(name=>name.includes('before-cve')));
  await service.lookup({id,cpe,allowCveLookup:true});assert.equal(calls,1);await assert.rejects(service.lookup({id,cpe:'cpe:/a:apache:http_server:2.4.50',allowCveLookup:true}),/sete segundos/);
  const other='b'.repeat(32);await writeFile(join(data,other+'.json'),JSON.stringify({...report,id:other}));assert.equal((await service.lookup({id:other,cpe,allowCveLookup:true})).cveLookups[0].cached,true);assert.equal(calls,1);
});
test('web persiste reteste do mesmo escopo, recusa outro alvo e preserva evidencia HTML',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-web-'));t.after(()=>rm(data,{recursive:true,force:true}));let findings=[{rule:'fixture',file:input.urls[0],evidence:'<script>',message:'review',verified:true}];const service=new WebAuditService({data,projects:{detail:async()=>({})},scanner:async()=>({findings,coverage:{requests:3}})});
  const first=await service.scan(input);findings=[];const next=await service.scan({...input,previous:first.id});assert.equal(next.comparison.notObserved,1);await assert.rejects(service.scan({...input,urls:['http://127.0.0.1:48782/'],previous:first.id}),/mesmo projeto/);const html=reportHtml(first);assert.ok(html.includes('&lt;script&gt;'));assert.ok(html.includes('auditoria web/API'));assert.equal(first.findings.length,1);
});
test('cancelar CVE interrompe consulta pendente antes de acrescentar dados ao inventario',async t=>{
  const root=await mkdtemp(join(tmpdir(),'hx-cve-cancel-'));t.after(()=>rm(root,{recursive:true,force:true}));const id='c'.repeat(32),cpe='cpe:/a:apache:http_server:2.4.49',original={id,status:'completed',assets:[{ports:[{cpe:[cpe]}]}]};await writeFile(join(root,id+'.json'),JSON.stringify(original));let ready;const started=new Promise(resolve=>ready=resolve),network={data:root,load:async()=>structuredClone(original)};
  const service=new CveService({data:join(root,'cache'),network,read:async(url,{signal})=>{ready();return new Promise((resolve,reject)=>signal.addEventListener('abort',()=>reject(Error('aborted')),{once:true}));}});const pending=service.lookup({id,cpe,project:'fixture',allowCveLookup:true});await started;assert.equal(service.active.project,'fixture');await service.close();await assert.rejects(pending);assert.equal(service.active,null);assert.equal(JSON.parse(await readFile(join(root,id+'.json'),'utf8')).cveLookups,undefined);
});
test('web cancela operacao registrada e nao repete trabalho ao recuperar',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-web-cancel-'));t.after(()=>rm(data,{recursive:true,force:true}));let started;const ready=new Promise(resolve=>started=resolve);const service=new WebAuditService({data,projects:{detail:async()=>({})},scanner:async(scope,{signal})=>{started();await new Promise((resolve,reject)=>signal.addEventListener('abort',()=>reject(Error('stop')),{once:true}));}});
  const pending=service.scan(input);await ready;await service.close();await assert.rejects(pending);assert.equal((await service.list()).reports[0].status,'cancelled');assert.equal((await service.reconcile()).interrupted,0);
});
test('API web e CVE exigem chave privada, sessao, origem e politica antes de executar',async t=>{
  let calls=0;const web={close:async()=>{},list:async()=>({reports:[]}),scan:async()=>{calls++;return {status:'completed'};},lab:async()=>{calls++;return {status:'completed'};}},network={close:async()=>{},load:async()=>({project:'fixture'})},cve={close:async()=>{},lookup:async()=>{calls++;return {};}};
  const server=createServer({web,network,cve,windowsControl:{key:'private'}});server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));const base=`http://127.0.0.1:${server.address().port}`,{token}=await(await fetch(base+'/api/session')).json(),headers={Origin:base,'X-HX-Session':token,'X-HX-Windows':'private','Content-Type':'application/json'};
  for(const path of ['/api/web/scan','/api/web/lab','/api/network/cves']){assert.equal((await fetch(base+path,{method:'POST',headers:{...headers,'X-HX-Windows':'bad'},body:'{}'})).status,403);assert.equal((await fetch(base+path,{method:'POST',headers:{...headers,Origin:'https://evil.invalid'},body:'{}'})).status,403);}
  assert.equal((await fetch(base+'/api/web/reports')).status,403);assert.equal(calls,0);assert.equal((await fetch(base+'/api/web/scan',{method:'POST',headers,body:JSON.stringify(input)})).status,200);assert.equal(calls,1);
});
