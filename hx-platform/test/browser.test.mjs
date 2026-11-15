import test from 'node:test';
import assert from 'node:assert/strict';
import net from 'node:net';
import {once} from 'node:events';
import {mkdtemp,rm,writeFile,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {documentUrl,researchScope,publicIPv4,publicTargets} from '../browser/policy.mjs';
import {publicProxy} from '../browser/proxy.mjs';
import {BrowserService,readPublicPage} from '../browser/service.mjs';
import {ToolGrants} from '../tools/grants.mjs';
import {createServer} from '../server.mjs';
const url='https://docs.example.com/guide';

test('pesquisa exige paginas HTTPS exatas sem credenciais, parametros ou IPs especiais',async()=>{
  assert.equal(documentUrl(url+'/#secao'),url);assert.deepEqual(researchScope({allowRead:true,urls:[url,url]}).urls,[url]);
  for(const bad of ['file:///C:/secret','http://docs.example.com','https://127.0.0.1','https://2130706433','https://[::1]','https://user:secret@docs.example.com','https://docs.example.com:8077','https://docs.example.com/?token=secret','https://machine.local/'])assert.throws(()=>documentUrl(bad));
  for(const address of ['0.1.2.3','10.1.2.3','100.64.0.1','127.0.0.2','169.254.169.254','172.31.0.1','192.168.0.1','192.0.2.1','198.19.0.1','198.51.100.2','203.0.113.1','224.1.2.3','255.255.255.255','::ffff:127.0.0.1'])assert.equal(publicIPv4(address),false,address);
  assert.equal(publicIPv4('1.1.1.1'),true);
  assert.equal((await publicTargets([url],async()=>['1.1.1.1'])).get('docs.example.com'),'1.1.1.1');
  await assert.rejects(publicTargets([url],async()=>['1.1.1.1','10.0.0.1']),/DNS privado/);
  assert.throws(()=>researchScope({allowRead:false,urls:[url]}));
});
test('proxy autentica CONNECT e fixa IPv4 publico sem resolver o destino outra vez',async t=>{
  const echo=net.createServer(socket=>{socket.on('error',()=>{});socket.pipe(socket);});echo.listen(0,'127.0.0.1');await once(echo,'listening');t.after(()=>new Promise(resolve=>echo.close(resolve)));
  const calls=[];const proxy=await publicProxy(new Map([['docs.example.com','1.1.1.1']]),{dial:options=>{calls.push(options);return net.connect({host:'127.0.0.1',port:echo.address().port});}});t.after(()=>proxy.close());
  async function connect(target,auth){const socket=net.connect(new URL(proxy.settings.server).port,'127.0.0.1');socket.on('error',()=>{});await once(socket,'connect');const data=once(socket,'data');socket.write(`CONNECT ${target} HTTP/1.1\r\nHost: ${target}\r\nProxy-Authorization: ${auth}\r\n\r\n`);return {socket,header:(await data)[0].toString()};}
  const auth='Basic '+Buffer.from(proxy.settings.username+':'+proxy.settings.password).toString('base64');
  const denied=await connect('docs.example.com:443','wrong');assert.match(denied.header,/407/);denied.socket.destroy();
  const privateTarget=await connect('127.0.0.1:443',auth);assert.match(privateTarget.header,/403/);privateTarget.socket.destroy();assert.equal(calls.length,0);
  const accepted=await connect('docs.example.com:443',auth);assert.match(accepted.header,/200/);
  const data=once(accepted.socket,'data');accepted.socket.write('fixture');assert.equal((await data)[0].toString(),'fixture');accepted.socket.destroy();
  assert.deepEqual(calls,[{host:'1.1.1.1',port:443}]);assert.equal(proxy.metrics().bytes,14);
});
test('proxy encerra os tuneis quando o limite de trafego e excedido',{timeout:5000},async t=>{
  const echo=net.createServer(socket=>{socket.on('error',()=>{});socket.pipe(socket);});echo.listen(0,'127.0.0.1');await once(echo,'listening');t.after(()=>new Promise(resolve=>echo.close(resolve)));
  const proxy=await publicProxy(new Map([['docs.example.com','1.1.1.1']]),{maxBytes:8,dial:()=>net.connect({host:'127.0.0.1',port:echo.address().port})});t.after(()=>proxy.close());
  const socket=net.connect(new URL(proxy.settings.server).port,'127.0.0.1');socket.on('error',()=>{});await once(socket,'connect');const header=once(socket,'data');
  const auth=Buffer.from(proxy.settings.username+':'+proxy.settings.password).toString('base64');socket.write(`CONNECT docs.example.com:443 HTTP/1.1\r\nHost: docs.example.com\r\nProxy-Authorization: Basic ${auth}\r\n\r\n`);assert.match((await header)[0].toString(),/200/);
  const closed=new Promise(resolve=>socket.once('close',resolve));socket.write('123456789');await closed;assert.ok(proxy.metrics().bytes>8);
});
test('navegador descarta perfil, desliga JS/downloads e bloqueia scripts e redirecionamento fora da lista',async()=>{
  let launch,options,routeHandler,action,closed=0;const result={title:'Documentacao',text:'Conteudo publico',links:[]};
  const page={on:()=>{},url:()=>url,evaluate:async()=>result,goto:async()=>{
    for(const [target,type,method,expected] of [[url,'document','GET','continue'],['https://private.local/','document','GET','abort'],[url,'script','GET','abort'],[url,'document','POST','abort'],[url+'?secret=x','document','GET','abort']]){
      await routeHandler({requestId:'fixture',frameId:'main',resourceType:type==='document'?'Document':'Script',request:{url:target,method}});assert.equal(action,expected);
    }return {ok:()=>true,headers:()=>({'content-type':'text/html'})};
  }};
  const context={newCDPSession:async()=>({on:(_event,handler)=>{routeHandler=handler;},send:async command=>{if(command==='Page.getFrameTree')return {frameTree:{frame:{id:'main'}}};if(command==='Fetch.continueRequest')action='continue';if(command==='Fetch.failRequest')action='abort';}}),routeWebSocket:async()=>{},on:()=>{},newPage:async()=>page,close:async()=>{closed++;}};
  const browser={newContext:async value=>{options=value;return context;},version:()=> 'fixture',close:async()=>{closed++;}};
  const value=await readPublicPage(url,[url],{targets:async()=>new Map(),proxy:async()=>({settings:{server:'http://127.0.0.1:12345'},metrics:()=>({bytes:10}),close:async()=>{closed++;}}),chromium:{launch:async value=>{launch=value;return browser;}}});
  assert.equal(launch.chromiumSandbox,true);assert.equal(launch.channel,'msedge');assert.ok(launch.args.includes('--disable-gpu'));assert.ok(!launch.args.includes('--no-sandbox'));
  assert.equal(options.javaScriptEnabled,false);assert.equal(options.acceptDownloads,false);assert.equal(options.serviceWorkers,'block');assert.deepEqual(options.permissions,[]);assert.equal(options.ignoreHTTPSErrors,false);assert.equal(closed,3);assert.equal(value.network.blocked,4);
});
test('pesquisa persiste evidencia por projeto e preserva erro generico sem chave ou caminhos internos',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-research-'));t.after(()=>rm(data,{recursive:true,force:true}));
  const service=new BrowserService({data,projects:{detail:async()=>({})},reader:async()=>({url,title:'Titulo',text:'Pagina',links:[],untrusted:true})});
  await assert.rejects(service.read({project:'p',url,urls:[url]}));
  const page=await service.read({project:'p',url,urls:[url],allowRead:true});assert.equal(page.sha256.length,64);assert.equal((await service.list('p')).pages[0].id,page.id);assert.equal((await service.list('other')).pages.length,0);
  service.reader=async()=>{throw Error('C:\\secret\\private-key');};await assert.rejects(service.read({project:'p',url,urls:[url],allowRead:true}));
  const records=await service.list('p');assert.ok(!JSON.stringify(records).includes('private-key'));assert.ok(records.pages.some(record=>record.status==='error'));
});
test('interrupcao cancela a leitura ativa e libera a proxima sem perder o registro',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-browser-cancel-'));t.after(()=>rm(data,{recursive:true,force:true}));
  let ready;const started=new Promise(resolve=>{ready=resolve;});
  const service=new BrowserService({data,projects:{detail:async()=>({})},reader:async(target,scope,{signal})=>{ready();return new Promise((resolve,reject)=>signal.addEventListener('abort',()=>reject(signal.reason),{once:true}));}});
  const reading=assert.rejects(service.read({project:'p',url,urls:[url],allowRead:true}));await started;
  await assert.rejects(service.read({project:'p',url,urls:[url],allowRead:true}),/ativa/);await service.close();await reading;
  assert.equal(service.active,null);assert.equal((await service.list('p')).pages[0].status,'cancelled');
});
test('reinicio preserva leitura interrompida e nao repete acesso a rede',async t=>{
  const data=await mkdtemp(join(tmpdir(),'hx-browser-recovery-'));t.after(()=>rm(data,{recursive:true,force:true}));const id='a'.repeat(32);
  const record={id,project:'p',url,status:'reading',controller:{pid:42,startedMs:1000}};await writeFile(join(data,id+'.json'),JSON.stringify(record));
  const service=new BrowserService({data,inspect:async()=>({alive:false}),reader:async()=>{assert.fail('Nao deve reler a rede');}});
  assert.deepEqual(await service.reconcile(),{interrupted:1,review:0});assert.equal((await service.list('p')).pages[0].status,'interrupted');assert.equal((await service.list('p')).pages[0].controller,undefined);
  assert.equal(JSON.parse(await readFile(join(data,id+'.before-recovery.json'),'utf8')).status,'reading');
});
test('concessoes MCP limitam URL, projeto, quantidade e revogam chamadas ativas',async()=>{
  const inputs=[];const tools=new ToolGrants({endpoint:()=> 'http://127.0.0.1:8077/api/agent-tools',browser:{read:async(input,options)=>{inputs.push({input,options});return {id:'page',url,title:'T',text:'x'.repeat(9000),sha256:'hash'};}}});
  const grant=tools.issue({project:'p',jobId:'a'.repeat(32),urls:[url],minutes:1});
  await assert.rejects(tools.call('wrong',{}),{status:403});await assert.rejects(tools.call(grant.token,{tool:'hx_read_page',arguments:{url:'https://outside.example.com'}}));
  for(let i=0;i<4;i++)assert.equal((await tools.call(grant.token,{tool:'hx_read_page',arguments:{url}})).text.length,4800);
  await assert.rejects(tools.call(grant.token,{tool:'hx_read_page',arguments:{url}}),/quatro/);
  assert.equal(inputs[0].input.project,'p');assert.equal(inputs[0].options.jobId,'a'.repeat(32));tools.revoke(grant.token);assert.equal(inputs[0].options.signal.aborted,true);await assert.rejects(tools.call(grant.token,{}),{status:403});tools.close();
});
test('API exige controle privado para navegador e ativacao MCP; chamada do agente usa somente concessao',async t=>{
  let reads=0,jobs=0;const browser={read:async()=>{reads++;return {text:'publico'};},list:async()=>({pages:[]}),close:async()=>{}};
  const tools=new ToolGrants({browser});const developer={start:async()=>{jobs++;return {};},jobs:async()=>({jobs:[]}),close:async()=>{}};
  const server=createServer({browser,tools,developer,windowsControl:{key:'private'}});server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));
  const base=`http://127.0.0.1:${server.address().port}`,{token}=await(await fetch(base+'/api/session')).json();const headers={Origin:base,'X-HX-Session':token,'Content-Type':'application/json'};
  assert.equal((await fetch(base+'/api/browser/read',{method:'POST',headers,body:'{}'})).status,403);
  assert.equal((await fetch(base+'/api/developer/jobs',{method:'POST',headers,body:JSON.stringify({research:{allowRead:true,urls:[url]}})})).status,403);assert.equal(jobs,0);
  assert.equal((await fetch(base+'/api/browser/read',{method:'POST',headers:{...headers,'X-HX-Windows':'private'},body:'{"project":"p"}'})).status,200);assert.equal(reads,1);
  assert.equal((await fetch(base+'/api/agent-tools',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})).status,403);
  const grant=tools.issue({project:'p',jobId:'a'.repeat(32),urls:[url],minutes:1});const agentHeaders={'Content-Type':'application/json',Authorization:'Bearer '+grant.token};
  assert.equal((await fetch(base+'/api/agent-tools',{method:'POST',headers:{...agentHeaders,Origin:'https://evil.example'},body:'{}'})).status,403);
  assert.equal((await fetch(base+'/api/agent-tools',{method:'POST',headers:agentHeaders,body:JSON.stringify({tool:'hx_read_page',arguments:{url}})})).status,200);assert.equal(reads,2);
});
