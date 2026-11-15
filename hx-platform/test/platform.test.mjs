import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { once } from 'node:events';
import { mkdtemp, mkdir, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from '../server.mjs';
import { createState, inventory } from '../state.mjs';

async function fixture(t) {
  const root=await mkdtemp(join(tmpdir(),'hx-platform-'));
  t.after(() => rm(root,{recursive:true,force:true}));
  await mkdir(join(root,'models','test-model'),{recursive:true});
  await mkdir(join(root,'tuned'));
  await writeFile(join(root,'models','test-model','weights.gguf'),'model');
  await writeFile(join(root,'models','test-model','mmproj.gguf'),'projector');
  await writeFile(join(root,'models','test-model','incomplete.gguf.part'),'incomplete');
  return root;
}

test('inventário distingue pesos, projetores e download incompleto; tuning não revela campos extras',async t => {
  const root=await fixture(t);
  await writeFile(join(root,'tuned','test-model.json'),'\uFEFF'+JSON.stringify({gen_tok_s:0,pp_tok_s:42,data:'2026-11-11',apiKey:'secret'}));
  const state=await inventory(root);
  assert.equal(state.models.length,1);
  assert.equal(state.models[0].file,'weights.gguf');
  assert.equal(state.models[0].totalBytes,14);
  assert.equal(state.models[0].vision,true);
  assert.equal(state.models[0].tuning.generation,0);
  assert.ok(!JSON.stringify(state).includes('secret'));
});

test('tuning inválido e pasta ausente não inventam medições',async t => {
  const root=await fixture(t);
  await writeFile(join(root,'tuned','test-model.json'),'{broken');
  assert.equal((await inventory(root)).models[0].tuning,null);
  assert.equal((await inventory(join(root,'missing'))).models.length,0);
  assert.equal((await inventory(join(root,'missing'))).warnings.length,1);
});

test('requisições concorrentes compartilham coleta; falha é explícita e permite recuperação',async t => {
  const root=await fixture(t); let calls=0;
  const state=createState({root,ttl:0,metrics:async () => {
    calls++; await new Promise(resolve => setTimeout(resolve,15));
    if(calls===1) throw Error('unavailable'); return {cpuPercent:3};
  }});
  const [a,b]=await Promise.all([state(),state()]);
  assert.equal(calls,1); assert.strictEqual(a,b);
  assert.equal(a.metrics.cpuPercent,undefined);
  assert.equal(a.warnings.length,1);
  assert.equal((await state()).metrics.cpuPercent,3);
});

test('cache evita coleta a cada requisição',async t => {
  const root=await fixture(t); let calls=0;
  const state=createState({root,metrics:async () => {calls++;return {};}});
  await state(); await state(); assert.equal(calls,1);
});

test('HTTP limita métodos, origem, host, caminhos e protege o HTML',async t => {
  const server=createServer({state:async () => ({mode:'read-only',models:[]}),windowsControl:{key:'private-fixture'}});
  server.listen(0,'127.0.0.1'); await once(server,'listening');
  t.after(() => new Promise(resolve => {server.closeAllConnections();server.close(resolve);}));
  const port=server.address().port;
  const request=(path,headers={},method='GET') => new Promise((resolve,reject) => {
    const req=http.request({hostname:'127.0.0.1',port,path,headers,method},res => {
      let body=''; res.on('data',data => body+=data); res.on('end',()=>resolve({status:res.statusCode,headers:res.headers,body}));
    }); req.on('error',reject); req.end();
  });
  const page=await request('/');
  assert.equal(page.status,200); assert.match(page.body,/<html lang="pt-BR">/);
  assert.match(page.headers['content-security-policy'],/frame-ancestors 'none'/);
  assert.equal((await request('/app.js')).status,200);
  assert.equal((await request('/style.css')).status,200);
  assert.equal((await request('/api/state')).status,200);
  assert.equal((await request('/api/evaluations')).status,200);
  assert.equal((await request('/api/health')).status,200);
  for(const path of ['/../state.mjs','/%2e%2e/state.mjs','/collect-metrics.ps1','/.env']) assert.equal((await request(path)).status,404);
  assert.equal((await request('/api/state?file=C:\\secret')).status,403);
  const {token}=JSON.parse((await request('/api/session')).body);
  assert.equal((await request('/api/state?file=C:\\secret',{'X-HX-Session':token,'X-HX-Windows':'private-fixture'})).status,404);
  assert.equal((await request('/api/state',{Host:'evil.example'})).status,403);
  assert.equal((await request('/api/state',{Origin:'https://evil.example'})).status,403);
  assert.equal((await request('/api/state',{'Sec-Fetch-Site':'cross-site'})).status,403);
  assert.equal((await request('/api/state',{},'POST')).status,405);
});

test('falha interna retorna erro genérico sem detalhes locais',async t => {
  const server=createServer({state:async () => {throw Error('private path');}});
  server.listen(0,'127.0.0.1'); await once(server,'listening');
  t.after(() => new Promise(resolve => {server.closeAllConnections();server.close(resolve);}));
  const response=await fetch(`http://127.0.0.1:${server.address().port}/api/state`);
  assert.equal(response.status,503); assert.ok(!(await response.text()).includes('private path'));
});
