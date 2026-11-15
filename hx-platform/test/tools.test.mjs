import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,rm,readFile,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {once} from 'node:events';
import {ToolPolicies} from '../tools/catalog.mjs';
import {ToolGrants} from '../tools/grants.mjs';
import {createServer} from '../server.mjs';
const projects={detail:async name=>({name,documents:{'PLAN.md':{text:'Plano do projeto',truncated:false}}})};
test('revogacao aguarda admissao pendente e cancela Developer e Terminal antes de concluir',async t=>{
  for(const tool of ['developer','terminal']){
    const data=await mkdtemp(join(tmpdir(),'hx-revoke-'));t.after(()=>rm(data,{recursive:true,force:true}));const policies=new ToolPolicies({data,projects});let entered,release,cancelled=0,starts=0;
    const ready=new Promise(resolve=>entered=resolve),gate=new Promise(resolve=>release=resolve),id='a'.repeat(32),record={project:'p'};
    const service={queue:[],active:null,close:async()=>{},start:async()=>{starts++;entered();await gate;service.queue=[{id,record}];service.active={id,record};return {id};},cancel:async()=>{cancelled++;service.queue=[];service.active=null;return {cancelled:true};}};
    const server=createServer({policies,projects,[tool]:service,windowsControl:{key:'fixture'}});server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));const base=`http://127.0.0.1:${server.address().port}`,{token}=await(await fetch(base+'/api/session')).json(),headers={Origin:base,'X-HX-Session':token,'X-HX-Windows':'fixture','Content-Type':'application/json'};
    const submit=()=>fetch(base+`/api/${tool}/jobs`,{method:'POST',headers,body:JSON.stringify({project:'p'})});
    const pending=submit();await ready;let finished=false;const revoking=fetch(base+'/api/tools/policy',{method:'POST',headers,body:JSON.stringify({project:'p',disabled:[tool],allowPolicyChange:true})}).then(response=>{finished=true;return response;});
    await new Promise(resolve=>setImmediate(resolve));assert.equal(finished,false);release();assert.equal((await pending).status,202);assert.equal((await revoking).status,200);assert.equal(cancelled,1);assert.equal(service.active,null);assert.equal((await submit()).status,400);assert.equal(starts,1);
  }
});
test('politicas persistem somente IDs conhecidos e falham fechadas se o registro esta danificado',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-policy-'));t.after(()=>rm(data,{recursive:true,force:true}));const policies=new ToolPolicies({data,projects});await policies.require('terminal','p');await assert.rejects(policies.set({project:'p',disabled:['terminal']}));await policies.set({project:'p',disabled:['terminal'],allowPolicyChange:true});await assert.rejects(policies.require('terminal','p'),/desativada/);await policies.require('research','p');await assert.rejects(policies.set({project:'p',disabled:['powershell'],allowPolicyChange:true}));await writeFile(join(data,'p.json'),'{broken');await assert.rejects(policies.require('research','p'));await assert.rejects(policies.set({project:'p',disabled:[],allowPolicyChange:true}));assert.equal(await readFile(join(data,'p.json'),'utf8'),'{broken');
});
test('MCP local limita documentos, resume auditoria e reserva orcamento sob chamadas concorrentes',async()=>{
  const grants=new ToolGrants({projects,authorize:async()=>new Promise(resolve=>setImmediate(resolve)),security:{audit:async()=>({id:'r',coverage:{files:1},findings:Array.from({length:25},()=>({file:'x'.repeat(1000),line:1,cwe:'CWE-95',message:'review'}))})},endpoint:()=> 'http://127.0.0.1:8077/api/agent-tools'});
  const grant=grants.issue({project:'p',jobId:'a'.repeat(32),documents:true,audit:true,minutes:1});
  try{
    await assert.rejects(grants.call(grant.token,{tool:'hx_read_project_document',arguments:{name:'../outside'}}));await assert.rejects(grants.call(grant.token,{tool:'hx_audit_project',arguments:[]}));
    const audit=await grants.call(grant.token,{tool:'hx_audit_project',arguments:{}});assert.equal(audit.findings.length,20);assert.equal(audit.findings[0].file.length,240);assert.equal(audit.truncated,true);
    const outcomes=await Promise.allSettled(Array.from({length:6},()=>grants.call(grant.token,{tool:'hx_read_project_document',arguments:{name:'PLAN.md'}})));assert.equal(outcomes.filter(r=>r.status==='fulfilled').length,3);assert.ok(outcomes.filter(r=>r.status==='fulfilled').every(r=>r.value.text==='Plano do projeto'));
    grants.revokeProject('p');await assert.rejects(grants.call(grant.token,{tool:'hx_audit_project',arguments:{}}),{status:403});
  }finally{grants.close();}
});
test('API privada recusa sessao comum e salvar politica revoga o MCP do projeto',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-policy-api-'));t.after(()=>rm(data,{recursive:true,force:true}));const policies=new ToolPolicies({data,projects}),tools=new ToolGrants({projects,authorize:(id,project)=>policies.require(id,project)});let reads=0;
  const server=createServer({projects,policies,tools,history:{list:async()=>{reads++;return {conversations:[]};}},windowsControl:{key:'private-fixture'}});server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));const base=`http://127.0.0.1:${server.address().port}`,{token}=await(await fetch(base+'/api/session')).json(),headers={Origin:base,'X-HX-Session':token,'X-HX-Windows':'private-fixture','Content-Type':'application/json'};
  assert.equal((await fetch(base+'/api/chat/history',{headers:{'X-HX-Session':token}})).status,403);assert.equal(reads,0);assert.equal((await fetch(base+'/api/chat/history',{headers})).status,200);assert.equal(reads,1);
  const grant=tools.issue({project:'p',jobId:'a'.repeat(32),documents:true,minutes:1});assert.equal((await tools.call(grant.token,{tool:'hx_read_project_document',arguments:{name:'PLAN.md'}})).name,'PLAN.md');
  assert.equal((await fetch(base+'/api/tools/policy',{method:'POST',headers,body:JSON.stringify({project:'p',disabled:['mcp-documents'],allowPolicyChange:true})})).status,200);await assert.rejects(tools.call(grant.token,{tool:'hx_read_project_document',arguments:{name:'PLAN.md'}}),{status:403});
  assert.equal((await fetch(base+'/api/tools/catalog',{headers})).status,200);
});
