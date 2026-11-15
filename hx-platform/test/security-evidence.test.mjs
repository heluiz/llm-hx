import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import {once} from 'node:events';
import {mkdtemp,rm,readFile,writeFile,readdir} from 'node:fs/promises';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {completeReport,verifyReport} from '../security/evidence.mjs';
import {WebAuditService} from '../security/web.mjs';
import {NetworkService} from '../security/network.mjs';
import {CveService} from '../security/cve.mjs';
import {reportHtml} from '../security/service.mjs';
const sha='a'.repeat(64),project='fixture',authorization='Own synthetic loopback fixture only';
async function setup(t,handler){const data=await mkdtemp(join(tmpdir(),'hx-evidence-'));t.after(()=>rm(data,{recursive:true,force:true}));const server=http.createServer(handler);server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));return {data,base:`http://127.0.0.1:${server.address().port}`};}
test('HTTP vincula prova e controles; reteste exige conteudo comparavel e conserva original',async t=>{
  let mode='weak';const {data,base}=await setup(t,(req,res)=>{res.setHeader('Content-Type','application/json');if(mode==='weak'&&req.headers.origin){res.setHeader('Access-Control-Allow-Origin',req.headers.origin);res.setHeader('Access-Control-Allow-Credentials','true');}if(mode!=='weak')res.setHeader('X-Content-Type-Options','nosniff');if(mode==='denied')res.statusCode=403;res.end(JSON.stringify({fixture:mode==='changed'?'changed':'same'}));});
  const web=new WebAuditService({data,projects:{detail:async()=>({})}}),input={project,authorization,urls:[base+'/status'],allowWebAudit:true},before=await web.scan(input);assert.equal(before.findings.length,2);assert.equal(before.observations.length,3);assert.equal(before.coverageLedger.gaps,0);assert.equal(verifyReport(before),true);assert.ok(before.evidenceBindings.every(binding=>binding.observationIds.length));const original=await readFile(join(data,before.id+'.json'),'utf8');
  const repeated=await web.scan({...input,previous:before.id});assert.equal(repeated.retest.summary.reproduced,2);
  mode='fixed';const fixed=await web.scan({...input,previous:before.id});assert.equal(fixed.retest.summary.fixed,2);assert.equal(fixed.retest.baseline.sha256,before.integrity.sha256);assert.equal(await readFile(join(data,before.id+'.json'),'utf8'),original);assert.equal(verifyReport(await web.load(fixed.id)),true);
  mode='changed';assert.equal((await web.scan({...input,previous:before.id})).retest.summary.inconclusive,2);
  mode='denied';const denied=await web.scan({...input,previous:before.id});assert.equal(denied.retest.summary.fixed,0);assert.equal(denied.retest.summary.inconclusive,2);assert.equal(denied.coverageLedger.gaps,6);
  const html=reportHtml(fixed);assert.ok(html.includes('Cobertura por verificacao'));assert.ok(html.includes('Vereditos do reteste'));assert.ok(html.includes(before.integrity.sha256));
  const legacy={...before};delete legacy.integrity;await writeFile(join(data,before.id+'.json'),JSON.stringify(legacy));mode='fixed';const retest=await web.scan({...input,previous:before.id});assert.equal(retest.retest.baseline.integrity,'legacy');assert.equal(retest.retest.summary.inconclusive,2);
  await writeFile(join(data,fixed.id+'.json'),JSON.stringify({...fixed,status:'tampered'}));await assert.rejects(web.load(fixed.id),/Integridade/);
});
test('matriz confirma correcao somente com titulares validos e recusas cruzadas',async t=>{
  let mode='weak';const credentials=['1'.repeat(32),'2'.repeat(32)],secrets=['Bearer synthetic-account-a','Bearer synthetic-account-b'];const {data,base}=await setup(t,(req,res)=>{const account=secrets.indexOf(req.headers.authorization),resource=req.url.endsWith('/a')?0:1;res.setHeader('Content-Type','application/json');if(mode==='invalid'||account<0){res.writeHead(401).end('{}');return;}if(mode==='fixed'&&account!==resource){res.writeHead(403).end('{}');return;}res.end(JSON.stringify({id:resource===0?'object-a':'object-b',data:mode==='variable'&&account!==resource?'different':'synthetic'}));});
  const vault={resolve:async id=>({authorization:secrets[credentials.indexOf(id)],context:{id,project,baseUrl:base+'/'}})},web=new WebAuditService({data,projects:{detail:async()=>({})},vault}),input={project,authorization,urls:[base+'/a',base+'/b'],credentialIds:credentials,idKey:'id',expectedIds:['object-a','object-b'],allowAccessCheck:true},before=await web.access(input);assert.equal(before.findings.length,2);assert.ok(before.findings.every(finding=>finding.evidenceRefs.length===3));
  mode='fixed';const fixed=await web.access({...input,previous:before.id});assert.equal(fixed.retest.summary.fixed,2);assert.equal(fixed.coverageLedger.gaps,0);assert.equal(verifyReport(fixed),true);for(const secret of secrets)assert.ok(!JSON.stringify(fixed).includes(secret));
  mode='variable';assert.equal((await web.access({...input,previous:before.id})).retest.summary.inconclusive,2);mode='invalid';const invalid=await web.access({...input,previous:before.id});assert.equal(invalid.retest.summary.inconclusive,2);assert.equal(invalid.coverage.requests,2);
});
test('AST registra seis regras com hashes; cobertura parcial e mudancas estaticas sao inconclusivas',()=>{
  const make=()=>({id:'a'.repeat(32),project,engine:'hx-python-ast-v1',status:'completed',createdAt:'2026-11-15',evidence:[{file:'sample.py',sha256:sha,parsed:true}],coverage:{files:1,skipped:0,unparsed:0,limited:false,findingLimitReached:false},findings:[{file:'sample.py',line:1,rule:'dynamic',cwe:'CWE-95'}],limitations:[]});
  const before=completeReport(make());assert.equal(before.coverageLedger.entries.length,6);assert.equal(before.coverageLedger.gaps,0);assert.deepEqual(before.findings[0].evidenceRefs,['file-1']);const fixed=make();fixed.findings=[];completeReport(fixed,{previous:before});assert.equal(fixed.retest.summary.inconclusive,1);assert.equal(fixed.retest.summary.fixed,0);
  const partial=make();partial.coverage.unparsed=1;assert.equal(completeReport(partial).coverageLedger.gaps,6);
  assert.equal(verifyReport(JSON.parse(JSON.stringify(before))),true);const changed=structuredClone(before);changed.integrity.revision++;assert.throws(()=>verifyReport(changed),/Integridade/);
});
test('inventario registra portas sem evidencia como lacuna; CVE cria revisao com hash anterior',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-network-evidence-'));t.after(()=>rm(data,{recursive:true,force:true}));const cpe='cpe:/a:apache:http_server:2.4.49',network=new NetworkService({data,projects:{detail:async()=>({})},scanner:async()=>({xmlSha256:sha,assets:[{address:'127.0.0.1',ports:[{port:8080,state:'open',product:'fixture',version:'1',cpe:[cpe]}]}]})}),before=await network.scan({project,authorization,targets:['127.0.0.1'],ports:[8080,8081],allowScan:true});assert.equal(before.coverageLedger.gaps,1);const original=before.integrity.sha256;
  const cve=new CveService({network,data:join(data,'cache'),read:async()=>({status:200,body:Buffer.from('{"totalResults":0,"vulnerabilities":[]}'),sha256:sha})}),updated=await cve.lookup({id:before.id,cpe,allowCveLookup:true});assert.equal(updated.integrity.revision,2);assert.equal(updated.integrity.previousSha256,original);assert.equal(verifyReport(await network.load(updated.id)),true);const saved=(await readdir(data)).find(name=>name.includes('before-cve'));assert.equal(JSON.parse(await readFile(join(data,saved),'utf8')).integrity.sha256,original);
});
