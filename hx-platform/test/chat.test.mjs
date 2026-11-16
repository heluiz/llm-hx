import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readdir,readFile,rm } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { once } from 'node:events';
import { setTimeout as delay } from 'node:timers/promises';
import { ChatService,validateChat } from '../chat/service.mjs';
import { decodeSSE } from '../chat/stream.mjs';
import { createServer } from '../server.mjs';

const input={model:'fixture',messages:[{role:'user',content:'Ola'}]};
test('chat valida papeis, tamanho e modelo sem aceitar ferramentas ou caminhos',()=>{
  assert.deepEqual(validateChat(input),input);
  for(const invalid of [{...input,model:'../escape'},{...input,messages:[{role:'system',content:'x'}]},{...input,messages:[]},{...input,messages:[{role:'user',content:'x'.repeat(16001)}]}])assert.throws(()=>validateChat(invalid));
});

test('parser preserva UTF8 entre chunks, ignora raciocinio e exige fim explicito',async()=>{
  const wire=new TextEncoder().encode('data: {"choices":[{"delta":{"content":"ação"}}]}\n\ndata: {"choices":[{"delta":{"reasoning_content":"hidden"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n');
  const stream=new ReadableStream({start(controller){for(let i=0;i<wire.length;i+=7)controller.enqueue(wire.slice(i,i+7));controller.close();}});
  const chunks=[];for await(const chunk of decodeSSE(stream))chunks.push(chunk);
  assert.deepEqual(chunks,[{text:'ação'},{finishReason:'stop'}]);
  await assert.rejects(async()=>{for await(const chunk of decodeSSE(new Response('data: {}\n').body))void chunk;},/interrompida/);
});

async function serviceFixture(t,overrides={}){
  const root=await mkdtemp(join(tmpdir(),'hx-chat-'));
  const events={active:0,max:0,stopped:0};
  const service=new ChatService({root,data:join(root,'chat'),getModels:async()=>({models:[{id:'fixture'}]}),config:async()=>({}),
    makeSession:()=>({start:async()=>{events.active++;events.max=Math.max(events.max,events.active);},stop:async()=>{events.active--;events.stopped++;}}),
    stream:async function*(){await delay(20);yield{text:'local'};yield{finishReason:'stop'};},...overrides});
  t.after(async()=>{await service.close();await rm(root,{recursive:true,force:true});});return{service,root,events};
}

test('fila executa um modelo por vez, salva conversas e libera trava',async t=>{
  const {service,root,events}=await serviceFixture(t);
  const results=await Promise.all([service.chat(input),service.chat(input),service.chat(input)]);
  await service.end();assert.equal(events.max,1);assert.equal(events.active,0);assert.equal(events.stopped,3);
  assert.equal(service.pending,0);assert.equal(results[0].text,'local');
  for(const directory of await readdir(join(root,'chat'))){const record=JSON.parse(await readFile(join(root,'chat',directory,'conversation.json'),'utf8'));assert.equal(record.status,'completed');}
  await assert.rejects(readFile(join(root,'.hx-supervisor.lock')),{code:'ENOENT'});
});

test('cancelamento e falha de inferencia descarregam apenas a sessao e preservam fila',async t=>{
  const controller=new AbortController();
  const {service,events}=await serviceFixture(t,{stream:async function*(_s,_m,signal){await delay(500,undefined,{signal});yield{text:'unexpected'};}});
  const pending=service.chat(input,{signal:controller.signal,emit:event=>{if(event.status==='running')controller.abort();}});
  await assert.rejects(pending);assert.equal(events.stopped,1);assert.equal(events.active,0);assert.equal(service.pending,0);
  service.stream=async function*(){throw Error('inference failure');};
  await assert.rejects(service.chat(input),/inference failure/);assert.equal(events.stopped,2);
});

test('API de chat exige origem, nonce e JSON e limita tamanho',async t=>{
  let calls=0;
  const chat={close(){},async chat(payload,{emit}){calls++;emit({type:'delta',text:payload.messages[0].content});emit({type:'done'});}};
  const history={list:async()=>({conversations:[]}),load:async id=>({id})};
  const server=createServer({chat,history,windowsControl:{key:'private-fixture'}});server.listen(0,'127.0.0.1');await once(server,'listening');
  t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));
  const base=`http://127.0.0.1:${server.address().port}`;
  const {token}=await(await fetch(`${base}/api/session`)).json();
  const headers={'Content-Type':'application/json',Origin:base,'X-HX-Session':token,'X-HX-Windows':'private-fixture'};
  assert.equal((await fetch(`${base}/api/chat/history`)).status,403);
  assert.equal((await fetch(`${base}/api/chat/history`,{headers:{'X-HX-Session':token,'X-HX-Windows':'private-fixture'}})).status,200);
  assert.equal((await fetch(`${base}/api/chat/history/${'a'.repeat(32)}`,{headers:{'X-HX-Session':token,'X-HX-Windows':'private-fixture'}})).status,200);
  assert.equal((await fetch(`${base}/api/chat/history/not-an-id`,{headers:{'X-HX-Session':token,'X-HX-Windows':'private-fixture'}})).status,404);
  assert.equal((await fetch(`${base}/api/chat`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(input)})).status,403);
  assert.equal((await fetch(`${base}/api/chat`,{method:'POST',headers:{...headers,Origin:'https://evil.example'},body:JSON.stringify(input)})).status,403);
  assert.equal((await fetch(`${base}/api/chat`,{method:'POST',headers,body:'{broken'})).status,400);
  assert.equal((await fetch(`${base}/api/chat`,{method:'POST',headers,body:JSON.stringify({content:'x'.repeat(132000)})})).status,413);
  const response=await fetch(`${base}/api/chat`,{method:'POST',headers,body:JSON.stringify(input)});
  assert.match(await response.text(),/"text":"Ola"/);assert.equal(calls,1);
});
