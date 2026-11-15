import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,rm,writeFile,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {SecurityService,reportHtml} from '../security/service.mjs';
import {CyberlabService} from '../cyberlab/service.mjs';
import {createServer} from '../server.mjs';
import {once} from 'node:events';

test('analise exige escopo e persiste somente o relatorio retornado',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-audit-'));t.after(()=>rm(data,{recursive:true,force:true}));let called=0;
  const security=new SecurityService({data,projects:{call:async request=>{called++;assert.equal(request.action,'audit');assert.equal(request.allowRead,true);assert.match(request.scannerSource,/ast.parse/);return {findings:[],coverage:{files:2},limitations:['Somente Python']};}}});
  await assert.rejects(security.audit({project:'p'}),/Autorize/);await assert.rejects(security.audit({project:'../escape',allowRead:true}));
  const report=await security.audit({project:'p',allowRead:true});assert.equal(called,1);assert.equal((await security.load(report.id)).project,'p');await assert.rejects(security.load('../escape'));
});
test('relatorio HTML escapa conteudo de arquivos e mensagens',()=>{
  const report={project:'<script>alert(1)</script>',createdAt:'date',findings:[{file:'<img>',line:1,cwe:'CWE-89',severity:'high',message:'<svg onload=alert(1)>'}],coverage:{files:1},limitations:['<iframe>']};
  const html=reportHtml(report);assert.ok(!html.includes('<script>'));assert.ok(!html.includes('<img>'));assert.ok(html.includes('&lt;script&gt;'));assert.ok(html.includes('CWE-89'));
});
test('professor nao publica gabarito, registra progresso e preserva conclusao',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-learning-'));t.after(()=>rm(data,{recursive:true,force:true}));
  const learning=new CyberlabService({data,projects:{call:async request=>({id:request.id})}});
  const catalog=await learning.catalog();assert.equal(catalog.lessons.length,4);assert.ok(catalog.lessons.every(l=>!Object.hasOwn(l,'correct')));
  const results=await Promise.all([learning.answer({lesson:'scope',choice:0}),learning.answer({lesson:'sql',choice:1})]);assert.ok(results.every(r=>r.correct));
  assert.equal((await learning.answer({lesson:'scope',choice:2})).completed,true);
  assert.ok((await learning.catalog()).lessons.find(l=>l.id==='sql').completed);
  await assert.rejects(learning.answer({lesson:'unknown',choice:0}));await assert.rejects(learning.lab({id:'sql-parameters'}));
  assert.equal((await learning.lab({id:'sql-parameters',allowSimulation:true})).id,'sql-parameters');
  await assert.rejects(learning.lab({id:'execute-malware',allowSimulation:true}));
});
test('progresso danificado e preservado em vez de sobrescrito',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-learning-'));t.after(()=>rm(data,{recursive:true,force:true}));
  await writeFile(join(data,'progress.json'),'{broken');const learning=new CyberlabService({data});
  await assert.rejects(learning.answer({lesson:'scope',choice:0}));assert.equal(await readFile(join(data,'progress.json'),'utf8'),'{broken');
});
test('Security e Professor exigem sessao e origem antes de acionar operacoes',async t=>{
  const security={audit:async()=>({id:'a'.repeat(32)}),load:async()=>({project:'p',createdAt:'date',findings:[],coverage:{},limitations:[]})};
  const cyberlab={catalog:async()=>({lessons:[]}),answer:async()=>({correct:true}),lab:async()=>({id:'integrity'})};
  const server=createServer({security,cyberlab,windowsControl:{key:'private-fixture'}});server.listen(0,'127.0.0.1');await once(server,'listening');
  t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));
  const base=`http://127.0.0.1:${server.address().port}`;const {token}=await(await fetch(base+'/api/session')).json();
  const headers={'X-HX-Session':token,'X-HX-Windows':'private-fixture',Origin:base,'Content-Type':'application/json'};
  assert.equal((await fetch(base+'/api/cyberlab/catalog')).status,403);
  assert.equal((await fetch(base+'/api/cyberlab/catalog',{headers})).status,200);
  assert.equal((await fetch(base+'/api/security/audit',{method:'POST',headers:{...headers,Origin:'https://evil.example'},body:'{}'})).status,403);
  assert.equal((await fetch(base+'/api/security/audit',{method:'POST',headers,body:'{"project":"p","allowRead":true}'})).status,200);
  assert.equal((await fetch(base+'/api/cyberlab/lab',{method:'POST',headers,body:'{}'})).status,200);
  assert.equal((await fetch(base+'/api/security/reports/'+ 'a'.repeat(32) +'/html',{headers})).status,200);
});
