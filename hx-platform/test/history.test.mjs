import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,readFile,readdir,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {HistoryStore} from '../chat/history.mjs';
import {atomicJson,acquireLease} from '../evaluation/session.mjs';
import {recoverRuntime} from '../runtime/lease.mjs';

const id='a'.repeat(32);
async function fixture(t,inspect=async()=>({alive:false})){
  const root=await mkdtemp(join(tmpdir(),'hx-history-'));t.after(()=>rm(root,{recursive:true,force:true}));
  const data=join(root,'chat');await mkdir(join(data,id),{recursive:true});
  const record={id,model:'fixture',messages:[{role:'user',content:'Teste do historico'}],assistant:'Resposta parcial',status:'running',createdAt:'2026-11-15T03:00:00Z',controller:{pid:12345,startedMs:1000},error:'private path'};
  await atomicJson(join(data,id,'conversation.json'),record);
  return {root,data,record,history:new HistoryStore({data,inspect})};
}

test('historico lista e carrega texto sem exportar metadados privados',async t=>{
  const {history}=await fixture(t);
  const list=await history.list();assert.equal(list.conversations.length,1);assert.equal(list.conversations[0].title,'Teste do historico');
  const loaded=await history.load(id);assert.equal(loaded.assistant,'Resposta parcial');
  assert.ok(!JSON.stringify(loaded).includes('private path'));assert.equal(loaded.controller,undefined);
  await assert.rejects(history.load('../escape'),{code:'ENOENT'});
  await assert.rejects(history.load('b'.repeat(32)),{code:'ENOENT'});
});

test('recuperacao preserva checkpoint e marca somente controlador encerrado',async t=>{
  const {history,data}=await fixture(t);
  assert.deepEqual(await history.reconcile(),{interrupted:1,review:0});
  const loaded=await history.load(id);assert.equal(loaded.status,'interrupted');assert.equal(loaded.assistant,'Resposta parcial');
  const backups=(await readdir(join(data,id))).filter(name=>name.startsWith('before-recovery-'));
  assert.equal(backups.length,1);assert.equal(JSON.parse(await readFile(join(data,id,backups[0]),'utf8')).status,'running');
  assert.deepEqual(await history.reconcile(),{interrupted:0,review:0});
});

test('controlador vivo nao e interrompido; PID reutilizado e detectado por data',async t=>{
  const live=await fixture(t,async()=>({alive:true,startedMs:1500}));
  assert.deepEqual(await live.history.reconcile(),{interrupted:0,review:0});
  const reused=await fixture(t,async()=>({alive:true,startedMs:10000}));
  assert.equal((await reused.history.reconcile()).interrupted,1);
});

test('estado ambiguo ou danificado e preservado sem falsa recuperacao',async t=>{
  const {history,record,data}=await fixture(t);
  delete record.controller;await atomicJson(join(data,id,'conversation.json'),record);
  assert.equal((await history.reconcile()).review,1);assert.equal((await history.load(id)).status,'running');
  await writeFile(join(data,id,'conversation.json'),'{broken');
  assert.deepEqual(await history.list(),{conversations:[],unreadable:1});
});

test('Windows recupera trava de PID reutilizado e recusa alvo sem identidade', {skip:process.platform!=='win32'},async t=>{
  const root=await mkdtemp(join(tmpdir(),'hx-recovery-'));t.after(()=>rm(root,{recursive:true,force:true}));
  const release=await acquireLease(root,{purpose:'test'});
  const path=join(root,'.hx-supervisor.lock');const record=JSON.parse(await readFile(path,'utf8'));
  const ticks=record.owner.ticks;
  record.owner={pid:2147483000,ticks:'old'};
  record.child={pid:process.pid,ticks,executable:join(root,'llama.cpp','llama-server.exe')};
  await atomicJson(path,record);
  await assert.rejects(recoverRuntime(root),{code:'ERECOVERY'});
  assert.equal(JSON.parse(await readFile(path,'utf8')).leaseId,record.leaseId);
  record.child.ticks='old-unrelated-process';await atomicJson(path,record);
  assert.equal((await recoverRuntime(root)).recovered,true);
  await assert.rejects(readFile(path),{code:'ENOENT'});await release();
});

test('historico acima de 2000 registros preserva o mais recente e a reconciliacao considera todos',async t=>{
  const {data,history,record}=await fixture(t);for(let i=0;i<2500;i++){const name=i.toString(16).padStart(32,'0');await mkdir(join(data,name));await writeFile(join(data,name,'conversation.json'),JSON.stringify({...record,id:name,status:'completed',createdAt:'2026-01-01'}));}
  const newest='f'.repeat(32);await mkdir(join(data,newest));await writeFile(join(data,newest,'conversation.json'),JSON.stringify({...record,id:newest,status:'completed',createdAt:'2026-12-01'}));assert.equal((await history.ids()).length,2502);const listed=await history.list();assert.equal(listed.conversations[0].id,newest);assert.equal(listed.unreadable,0);assert.equal((await history.reconcile()).interrupted,1);
});
