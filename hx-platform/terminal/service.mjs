import {PublicError} from '../errors.mjs';
import {mkdir,readFile,readdir,lstat} from 'node:fs/promises';
import {join} from 'node:path';
import {randomBytes,createHash,timingSafeEqual} from 'node:crypto';
import {ProjectService} from '../developer/projects.mjs';
import {atomicJson} from '../evaluation/session.mjs';
import {inspectProcess} from '../runtime/lease.mjs';
import {controlDirectory} from '../windows/service.mjs';

const validId=id=>typeof id==='string'&&/^[a-f0-9]{32}$/.test(id);
const running=status=>['queued','running','stopping'].includes(status);
const runnerSource=()=>readFile(new URL('./runner.py',import.meta.url),'utf8');
export function validateCommand(input){
  if(!input||input.allowExecution!==true||typeof input.project!=='string'||!/^[a-z0-9][a-z0-9_-]{0,63}$/.test(input.project)||typeof input.command!=='string'||!input.command.trim()||input.command.length>4096||input.command.includes('\0'))throw new PublicError('Autorize o comando e o projeto');
  const seconds=input.seconds??30;if(!Number.isInteger(seconds)||seconds<5||seconds>120)throw new PublicError('Limite de tempo invalido');
  return {project:input.project,command:input.command.replace(/\r\n?/g,'\n'),seconds};
}
export class TerminalService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',data=join(controlDirectory(root),'terminal'),projects=new ProjectService(),source=runnerSource,inspect=inspectProcess}={}){
    Object.assign(this,{data,projects,source,inspect});this.active=null;this.controller={pid:process.pid,startedMs:Date.now()-process.uptime()*1000};
  }
  async folder(id,create=false){
    if(!validId(id))throw new PublicError('Execucao invalida');
    if(create)await mkdir(this.data,{recursive:true});
    const base=await lstat(this.data);if(!base.isDirectory()||base.isSymbolicLink())throw new PublicError('Historico invalido');
    const path=join(this.data,id);if(create)await mkdir(path);
    const info=await lstat(path);if(!info.isDirectory()||info.isSymbolicLink())throw new PublicError('Historico invalido');return path;
  }
  async start(input){
    const scope=validateCommand(input);if(this.active)throw new PublicError('Terminal ocupado');
    const project=await this.projects.detail(scope.project);if(project.loopRunning||project.chatRunning)throw new PublicError('Projeto ocupado');
    if(this.active)throw new PublicError('Terminal ocupado');
    const endpoint=this.endpoint?.();if(!endpoint)throw new PublicError('Painel indisponivel');
    const source=await this.source();if(this.active)throw new PublicError('Terminal ocupado');
    const id=randomBytes(16).toString('hex');
    const record={id,...scope,status:'queued',output:'',bytes:0,createdAt:new Date().toISOString(),controller:this.controller,runnerHash:createHash('sha256').update(source).digest('hex'),approval:{at:new Date().toISOString(),actions:['read-project','execute-offline'],policy:'project-readonly-no-network-v1'}};
    const active={id,record,token:randomBytes(32).toString('hex'),controller:new AbortController()};this.active=active;
    try{const path=await this.folder(id,true);await atomicJson(join(path,'job.json'),record);}
    catch(error){this.active=null;throw error;}
    active.done=this.run(active,source,endpoint).catch(()=>{});
    return {id,status:record.status};
  }
  heartbeat(bearer){
    const active=this.active;
    return !!(active&&active.token.length===64&&!active.controller.signal.aborted&&typeof bearer==='string'&&/^[a-f0-9]{64}$/.test(bearer)&&timingSafeEqual(Buffer.from(bearer),Buffer.from(active.token)));
  }
  async run(active,source,endpoint){
    const {record,controller}=active,path=join(this.data,record.id);let timer,checkpoint,stopping,saveError;
    let writes=Promise.resolve();
    const save=()=>{const copy=structuredClone(record);writes=writes.then(()=>atomicJson(join(path,'job.json'),copy));return writes;};
    const stop=()=>stopping??=this.projects.call({action:'terminal-stop',name:record.project,id:record.id,source}).catch(()=>{}).finally(()=>{stopping=null;});
    try{
      record.status='running';await save();
      controller.signal.throwIfAborted();
      timer=setInterval(()=>{if(controller.signal.aborted)stop();},500);
      checkpoint=setInterval(()=>{save().catch(error=>{saveError=error;controller.abort();});},500);
      const result=await this.projects.call({action:'terminal-run',name:record.project,id:record.id,command:record.command,seconds:record.seconds,endpoint,token:active.token,source},{onEvent:event=>{
        if(event.event!=='terminal-output'||typeof event.text!=='string'||Buffer.byteLength(record.output)+Buffer.byteLength(event.text)>196608)throw new PublicError('Saida excessiva');record.output+=event.text;
      }});
      Object.assign(record,result);record.status=controller.signal.aborted?'cancelled':result.reason==='timeout'?'timeout':result.reason==='output-limit'?'output-limit':result.code===0?'completed':'error';
      if(saveError)throw saveError;
    }catch{record.status=controller.signal.aborted?'cancelled':'error';record.error=saveError?'Historico indisponivel; execucao interrompida.':'Comando nao concluido. Confira Bubblewrap, projeto e registro de saida.';controller.abort();await stop();}
    finally{
      clearInterval(timer);clearInterval(checkpoint);if(stopping)await stopping;
      active.token='';record.finishedAt=new Date().toISOString();
      try{await writes.catch(()=>{});await atomicJson(join(path,'job.json'),record);}finally{if(this.active===active)this.active=null;}
    }
  }
  async cancel(id){if(this.active?.id!==id)return {cancelled:false};this.active.record.status='stopping';this.active.controller.abort();return {cancelled:true};}
  async close(){if(this.active){await this.cancel(this.active.id);await this.active?.done;}}
  async load(id){
    if(this.active?.id===id)return structuredClone(this.active.record);
    const path=join(await this.folder(id),'job.json'),info=await lstat(path);if(!info.isFile()||info.isSymbolicLink()||info.size>512*1024)throw new PublicError('Registro invalido');
    const record=JSON.parse(await readFile(path,'utf8'));if(record.id!==id)throw new PublicError('Registro invalido');return record;
  }
  async jobs(){
    let folders;try{folders=await readdir(this.data,{withFileTypes:true});}catch(error){if(error.code==='ENOENT')return {jobs:[]};throw error;}
    const jobs=[];
    for(const item of folders.filter(f=>f.isDirectory()&&validId(f.name))){try{const r=await this.load(item.name);jobs.push({id:r.id,project:r.project,status:r.status,createdAt:r.createdAt,finishedAt:r.finishedAt,code:r.code});}catch{}}
    return {jobs:jobs.sort((a,b)=>String(b.createdAt).localeCompare(String(a.createdAt))).slice(0,30)};
  }
  async reconcile(){
    let interrupted=0;
    for(const job of (await this.jobs()).jobs){
      if(!running(job.status))continue;const record=await this.load(job.id);if(!record.controller)continue;
      const owner=await this.inspect(record.controller.pid);if(owner.alive&&(owner.startedMs===null||Math.abs(owner.startedMs-record.controller.startedMs)<=2000))continue;
      const path=await this.folder(job.id);await atomicJson(join(path,'before-recovery.json'),record);
      try{await this.projects.call({action:'terminal-stop',name:record.project,id:record.id,source:await this.source()});record.stopChecked=true;}catch{record.stopChecked=false;}
      record.status='interrupted';record.finishedAt=new Date().toISOString();await atomicJson(join(path,'job.json'),record);interrupted++;
    }
    return {interrupted};
  }
}
