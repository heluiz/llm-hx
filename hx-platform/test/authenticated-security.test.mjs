import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import {once} from 'node:events';
import {mkdtemp,rm,readFile,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {createHash} from 'node:crypto';
import {CredentialVault,credentialTarget} from '../security/credentials.mjs';
import {readHttp} from '../security/http-read.mjs';
import {accessFields,auditAccess} from '../security/access.mjs';
import {auditWeb,WebAuditService,webScope} from '../security/web.mjs';
import {reportHtml} from '../security/service.mjs';
import {ToolPolicies} from '../tools/catalog.mjs';
import {createServer} from '../server.mjs';
const token='hx-synthetic-only-bearer-token-123456',id='a'.repeat(32),id2='b'.repeat(32);
test('escopo de Bearer exige projeto, HTTPS fora do loopback e prefixo sem escapes',()=>{
  assert.equal(credentialTarget('fixture','http://127.0.0.1:18081/api/'),'http://127.0.0.1:18081/api');
  assert.equal(credentialTarget('fixture','https://example.com/api'),'https://example.com/api');
  for(const value of ['http://10.0.0.1/api','http://127.0.0.1:8077/','http://user:pass@127.0.0.1/','http://127.0.0.1/api?token=x','http://127.0.0.1/api%2fadmin'])assert.throws(()=>credentialTarget('fixture',value));
  const input={project:'fixture',urls:['http://127.0.0.1:18081/api'],authorization:'Fixture propria autorizada',allowWebAudit:true,credentialId:id};assert.throws(()=>webScope(input));assert.deepEqual(webScope({...input,allowAuthenticatedAudit:true}).credentialIds,[id]);
});
test('DPAPI preserva token sem publicar valor; destino, contexto e revogacao falham fechados',{skip:process.platform!=='win32'},async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-credential-'));t.after(()=>rm(data,{recursive:true,force:true}));const vault=new CredentialVault({data,projects:{detail:async()=>({})}});
  const saved=await vault.save({project:'fixture',label:'Fixture only',baseUrl:'http://127.0.0.1:18081/api',token,allowCredentialStore:true});assert.ok(!JSON.stringify(saved).includes(token));assert.ok(!JSON.stringify(await vault.list()).includes('sealed'));assert.ok(!(await readFile(join(data,saved.id+'.json'),'utf8')).includes(token));
  assert.equal((await vault.resolve(saved.id,'fixture',['http://127.0.0.1:18081/api/'])).authorization, 'Bearer '+token);
  for(const [project,url] of [['other','http://127.0.0.1:18081/api/x'],['fixture','http://127.0.0.1:18082/api/x'],['fixture','http://127.0.0.1:18081/api-other/x'],['fixture','http://127.0.0.1:18081/api/%2e%2e/admin']])await assert.rejects(vault.resolve(saved.id,project,[url]));
  const path=join(data,saved.id+'.json'),original=await readFile(path,'utf8');await writeFile(path,JSON.stringify({...JSON.parse(original),baseUrl:'http://127.0.0.1:18081/other'}));await assert.rejects(vault.resolve(saved.id,'fixture',['http://127.0.0.1:18081/other/x']));await writeFile(path,original);
  await vault.revoke({id:saved.id,allowCredentialRevoke:true});await assert.rejects(vault.resolve(saved.id,'fixture',['http://127.0.0.1:18081/api/x']));assert.equal((await vault.list()).credentials[0].enabled,false);assert.ok((await vault.list()).credentials[0].revokedAt);
  await assert.rejects(vault.resolve(saved.id,'fixture',['http://127.0.0.1:18081/api/x'],{signal:AbortSignal.abort()}),{name:'AbortError'});
});
test('auditoria autenticada omite valores de cabecalhos mesmo se servidor ecoa Bearer',async t=>{
  const server=http.createServer((req,res)=>{assert.equal(req.headers.authorization,'Bearer '+token);res.setHeader('Server',req.headers.authorization);res.setHeader('Content-Type','application/json');res.end(JSON.stringify({echo:req.headers.authorization}));});server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));
  const scope={urls:[`http://127.0.0.1:${server.address().port}/api`]},report=await auditWeb(scope,{authorization:'Bearer '+token,delay:async()=>{}});assert.equal(report.coverage.authenticated,true);assert.equal(report.coverage.requests,3);assert.ok(!JSON.stringify(report).includes(token));assert.equal(report.responses[0].headers,undefined);assert.equal(report.responses[0].headerPresence.server,true);
});
const fields={credentialIds:[id,id2],idKey:'id',expectedIds:['object-a','object-b'],allowAccessCheck:true};
function response(status,value){const body=Buffer.from(JSON.stringify(value));return {status,headers:{'content-type':'application/json'},body,sha256:createHash('sha256').update(body).digest('hex')};}
test('matriz exige dois objetos e contas distintas e diferencia negacao, acesso indevido e incerteza',async()=>{
  assert.deepEqual(accessFields(fields).expectedIds,['object-a','object-b']);assert.throws(()=>accessFields({...fields,credentialIds:[id,id]}));assert.throws(()=>accessFields({...fields,expectedIds:['a','a']}));
  const scope={...accessFields(fields),urls:['http://127.0.0.1:18081/api/a','http://127.0.0.1:18081/api/b']};
  async function run(mode){let calls=0;const result=await auditAccess(scope,{authorizations:['Bearer account-a','Bearer account-b'],delay:async()=>{},read:async(url,{authorization})=>{calls++;const resource=url.pathname.endsWith('/a')?'a':'b',owner=authorization.endsWith('account-'+resource),value={id:'object-'+resource,synthetic:'private-'+resource};return owner||mode==='vulnerable'?response(200,value):mode==='leaky403'?response(403,value):mode==='variable'?response(200,{...value,filtered:true}):response(403,{error:'denied'});}});assert.equal(calls,4);return result;}
  assert.equal((await run('vulnerable')).findings.length,2);assert.equal((await run('leaky403')).findings.length,2);const fixed=await run('fixed');assert.equal(fixed.findings.length,0);assert.equal(fixed.access.outcome,'declared-denials-observed');const html=reportHtml({project:'fixture',engine:'http-access-check',...fixed});assert.ok(html.includes('403'));assert.ok(html.includes(fixed.responses[0].bodySha256));assert.equal((await run('variable')).access.outcome,'inconclusive');
  await assert.rejects(auditAccess(scope,{authorizations:['same','same']}),/distintas/);
  let calls=0;const invalid=await auditAccess(scope,{authorizations:['a','b'],delay:async()=>{},read:async()=>{calls++;return response(401,{error:'denied'});}});assert.equal(calls,2);assert.equal(invalid.access.outcome,'inconclusive');
});
test('auditoria registra credenciais por ID e nunca grava valor resolvido em relatorio',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-auth-report-'));t.after(()=>rm(data,{recursive:true,force:true}));const service=new WebAuditService({data,projects:{detail:async()=>({})},vault:{resolve:async()=>({authorization:'Bearer '+token,context:{id,project:'fixture',baseUrl:'http://127.0.0.1:18081/api'}})},scanner:async(scope,{authorization})=>{assert.equal(authorization,'Bearer '+token);return {findings:[],coverage:{authenticated:true}};}});
  const report=await service.scan({project:'fixture',urls:['http://127.0.0.1:18081/api'],authorization:'Fixture propria autorizada',allowWebAudit:true,credentialId:id,allowAuthenticatedAudit:true});assert.deepEqual(report.credentialIds,[id]);assert.ok(!(await readFile(join(data,report.id+'.json'),'utf8')).includes(token));
});
test('API de credenciais publica somente metadados e nao oferece rota para abrir segredo',async t=>{
  let saves=0;const vault={list:async()=>({credentials:[{id,label:'fixture'}]}),save:async()=>{saves++;return {id};},revoke:async()=>({id,enabled:false})},server=createServer({vault,windowsControl:{key:'private'}});server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));const base=`http://127.0.0.1:${server.address().port}`,{token:nonce}=await(await fetch(base+'/api/session')).json(),headers={Origin:base,'X-HX-Session':nonce,'X-HX-Windows':'private','Content-Type':'application/json'};
  assert.equal((await fetch(base+'/api/credentials/list')).status,403);assert.equal((await fetch(base+'/api/credentials/save',{method:'POST',headers:{...headers,'X-HX-Windows':'bad'},body:'{}'})).status,403);assert.equal(saves,0);assert.equal((await fetch(base+'/api/credentials/open',{method:'POST',headers,body:'{}'})).status,405);assert.equal((await fetch(base+'/api/credentials/list',{headers})).status,200);
});
test('revogar credencial solicita parada da auditoria que a registrou antes de responder',async t=>{
  let revoked=0,closed=0;const web={active:{project:'fixture',credentialIds:[id]},close:async()=>{closed++;}},vault={revoke:async()=>{revoked++;return {id,enabled:false};}},server=createServer({web,vault,windowsControl:{key:'private'}});server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));const base=`http://127.0.0.1:${server.address().port}`,{token:nonce}=await(await fetch(base+'/api/session')).json(),headers={Origin:base,'X-HX-Session':nonce,'X-HX-Windows':'private','Content-Type':'application/json'};
  assert.equal((await fetch(base+'/api/credentials/revoke',{method:'POST',headers,body:JSON.stringify({id,allowCredentialRevoke:true})})).status,200);assert.equal(revoked,1);assert.equal(closed,1);
});

test('Bearer nao segue redirecionamento para outra origem',async t=>{
  let destinationCalls=0;const destination=http.createServer((req,res)=>{destinationCalls++;res.end('unexpected');});destination.listen(0,'127.0.0.1');await once(destination,'listening');
  const source=http.createServer((req,res)=>{assert.equal(req.headers.authorization,'Bearer '+token);res.writeHead(302,{Location:`http://127.0.0.1:${destination.address().port}/outside`}).end();});source.listen(0,'127.0.0.1');await once(source,'listening');
  t.after(async()=>{for(const server of [source,destination]){server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}});
  const result=await readHttp(new URL(`http://127.0.0.1:${source.address().port}/api`),{authorization:'Bearer '+token});assert.equal(result.status,302);assert.equal(destinationCalls,0);
});

test('politicas web e autenticada sao verificadas na mesma admissao e revogacao interrompe matriz',async t=>{
  for(const disabled of ['web-audit','authenticated-audit']){
    const data=await mkdtemp(join(tmpdir(),'hx-auth-policy-'));t.after(()=>rm(data,{recursive:true,force:true}));const projects={detail:async()=>({})},policies=new ToolPolicies({data,projects});let started,finish,starts=0,closed=0;
    const ready=new Promise(resolve=>started=resolve),web={active:null,access:()=>{starts++;web.active={project:'fixture',credentialIds:[id,id2]};started();return new Promise(resolve=>finish=resolve);},close:async()=>{closed++;web.active=null;finish?.({cancelled:true});}};
    const server=createServer({projects,policies,web,windowsControl:{key:'private'}});server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));const base=`http://127.0.0.1:${server.address().port}`,{token:nonce}=await(await fetch(base+'/api/session')).json(),headers={Origin:base,'X-HX-Session':nonce,'X-HX-Windows':'private','Content-Type':'application/json'};
    const submit=()=>fetch(base+'/api/web/access',{method:'POST',headers,body:JSON.stringify({project:'fixture'})});
    const pending=submit();await ready;assert.equal((await fetch(base+'/api/tools/policy',{method:'POST',headers,body:JSON.stringify({project:'fixture',disabled:[disabled],allowPolicyChange:true})})).status,200);await pending;assert.equal(closed,1);assert.equal((await submit()).status,400);assert.equal(starts,1);
  }
});
