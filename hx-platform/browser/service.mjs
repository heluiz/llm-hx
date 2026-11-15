import {mkdir,readFile,readdir,lstat} from 'node:fs/promises';
import {join} from 'node:path';
import {randomBytes,createHash} from 'node:crypto';
import {documentUrl,researchScope,publicTargets} from './policy.mjs';
import {publicProxy} from './proxy.mjs';
import {ProjectService} from '../developer/projects.mjs';
import {atomicJson,childEnvironment} from '../evaluation/session.mjs';
import {inspectProcess} from '../runtime/lease.mjs';

export async function readPublicPage(url,urls,{signal,targets=publicTargets,proxy=publicProxy,chromium}={}){
  const addresses=await targets(urls);signal?.throwIfAborted();
  const tunnel=await proxy(addresses);let browser,context,blocked=0,page;
  const stop=()=>browser?.close().catch(()=>{});
  try{
    chromium??=(await import('playwright-core')).chromium;
    browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true,timeout:8000,env:childEnvironment(),proxy:tunnel.settings,args:['--disable-gpu','--disable-extensions','--proxy-bypass-list=<-loopback>']});
    signal?.addEventListener('abort',stop,{once:true});signal?.throwIfAborted();
    context=await browser.newContext({javaScriptEnabled:false,acceptDownloads:false,serviceWorkers:'block',permissions:[],ignoreHTTPSErrors:false,viewport:{width:1280,height:800}});
    const allowed=new Set(urls.map(documentUrl));
    await context.route('**/*',async route=>{
      const request=route.request();let permitted=false;
      try{permitted=request.method()==='GET'&&request.resourceType()==='document'&&request.isNavigationRequest()&&request.frame()===page?.mainFrame()&&allowed.has(documentUrl(request.url()));}catch{}
      if(!permitted){blocked++;return route.abort();}return route.continue();
    });
    await context.routeWebSocket('**/*',socket=>socket.close());
    context.on('page',other=>{if(page&&other!==page)other.close().catch(()=>{});});
    page=await context.newPage();page.on('dialog',dialog=>dialog.dismiss().catch(()=>{}));page.on('download',download=>download.cancel().catch(()=>{}));
    const response=await page.goto(url,{waitUntil:'domcontentloaded',timeout:12000});
    if(!response||!response.ok()||!allowed.has(documentUrl(page.url())))throw Error('Pagina publica nao carregada');
    const type=response.headers()['content-type']||'';if(!/^text\/(html|plain)\b/i.test(type))throw Error('Somente documentos de texto sao permitidos');
    const result=await page.evaluate(()=>{
      const root=document.querySelector('main,article,[role="main"]')||document.body;
      const text=root?.innerText||'';
      return {title:document.title.slice(0,200),text:text.slice(0,12000),truncated:text.length>12000,links:Array.from(root?.querySelectorAll('a[href]')||[]).slice(0,10).map(link=>({text:link.textContent.trim().slice(0,100),url:link.href.slice(0,2048)}))};
    });
    signal?.throwIfAborted();
    return {...result,url:documentUrl(page.url()),browser:browser.version(),network:{blocked,...tunnel.metrics()},untrusted:true};
  }finally{signal?.removeEventListener('abort',stop);try{await context?.close();}finally{try{await browser?.close();}finally{await tunnel.close();}}}
}
export class BrowserService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',data=join(root,'HX-state','research'),projects=new ProjectService(),reader=readPublicPage,inspect=inspectProcess}={}){Object.assign(this,{data,projects,reader,inspect});this.active=null;this.controller={pid:process.pid,startedMs:Date.now()-process.uptime()*1000};}
  async read(input,{signal,jobId}={}){
    const scope=researchScope(input);const url=documentUrl(input?.url);
    if(!scope||!scope.urls.includes(url)||typeof input.project!=='string'||!/^[a-z0-9][a-z0-9_-]{0,63}$/.test(input.project))throw Error('Pagina ou projeto fora do escopo');
    if(this.active)throw Error('Outra leitura de navegador esta ativa');
    const controller=new AbortController();const combined=AbortSignal.any([controller.signal,AbortSignal.timeout(25000),...(signal?[signal]:[])]);
    let done;const completed=new Promise(resolve=>{done=resolve;});this.active={controller,done:completed};
    const id=randomBytes(16).toString('hex');const record={id,project:input.project,url,urls:scope.urls,controller:this.controller,createdAt:new Date().toISOString(),...(jobId?{jobId}:{}),approval:{scope:'exact-public-pages',actions:['read-text'],at:new Date().toISOString()},status:'reading'};
    try{
      await this.projects.detail(input.project);combined.throwIfAborted();await mkdir(this.data,{recursive:true});await atomicJson(join(this.data,id+'.json'),record);
      const result=await this.reader(url,scope.urls,{signal:combined});combined.throwIfAborted();
      Object.assign(record,result,{id,project:input.project,status:'completed',finishedAt:new Date().toISOString()});record.sha256=createHash('sha256').update(record.text).digest('hex');
      await atomicJson(join(this.data,id+'.json'),record);return record;
    }catch(error){record.status=combined.aborted?'cancelled':'error';record.error='Leitura interrompida ou pagina fora das condicoes permitidas';record.finishedAt=new Date().toISOString();await mkdir(this.data,{recursive:true});await atomicJson(join(this.data,id+'.json'),record);throw error;}
    finally{this.active=null;done();}
  }
  async records(){
    let files;try{files=await readdir(this.data);}catch(error){if(error.code==='ENOENT')return [];throw error;}
    const pages=[];
    for(const file of files.filter(name=>/^[a-f0-9]{32}\.json$/.test(name))){try{const path=join(this.data,file),stat=await lstat(path);if(!stat.isFile()||stat.isSymbolicLink()||stat.size>128*1024)continue;const record=JSON.parse(await readFile(path,'utf8'));if(record.id===file.slice(0,-5))pages.push(record);}catch{}}
    return pages;
  }
  async list(project){
    if(typeof project!=='string'||!/^[a-z0-9][a-z0-9_-]{0,63}$/.test(project))throw Error('Projeto invalido');
    return {pages:(await this.records()).filter(page=>page.project===project).sort((a,b)=>String(b.createdAt).localeCompare(String(a.createdAt))).slice(0,20).map(({controller,...page})=>page)};
  }
  async reconcile(){
    let interrupted=0,review=0;
    for(const record of await this.records()){
      if(record.status!=='reading')continue;
      if(!Number.isInteger(record.controller?.pid)||!Number.isFinite(record.controller?.startedMs)){review++;continue;}
      const owner=await this.inspect(record.controller.pid);
      if(owner.alive&&(owner.startedMs===null||Math.abs(owner.startedMs-record.controller.startedMs)<=2000))continue;
      await atomicJson(join(this.data,record.id+'.before-recovery.json'),record);
      record.status='interrupted';record.finishedAt=new Date().toISOString();record.error='Leitura interrompida; nao sera repetida automaticamente';
      await atomicJson(join(this.data,record.id+'.json'),record);interrupted++;
    }
    return {interrupted,review};
  }
  async close(){if(this.active){this.active.controller.abort(Error('Navegador encerrado'));await this.active.done;}}
}
