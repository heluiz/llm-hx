import {PublicError,publicError} from '../errors.mjs';
import {mkdir,readFile,readdir,lstat} from 'node:fs/promises';
import {join} from 'node:path';
import {randomBytes,createHash} from 'node:crypto';
import {ProjectService} from './projects.mjs';
import {inventory} from '../state.mjs';
import {loadConfig} from '../evaluation/config.mjs';
import {ModelSession,acquireLease,atomicJson} from '../evaluation/session.mjs';
import {inspectProcess} from '../runtime/lease.mjs';
import {researchScope} from '../browser/policy.mjs';

async function loopSource(){
  const paths=[new URL('../../LLM_HX/9 - Sistema (nao mexer)/agente/wsl/bin/agente-loop.sh',import.meta.url),new URL('../../9 - Sistema (nao mexer)/agente/wsl/bin/agente-loop.sh',import.meta.url)];
  for(const path of paths){try{return (await readFile(path,'utf8')).replace(/\r\n/g,'\n');}catch(error){if(error.code!=='ENOENT')throw error;}}
  throw new PublicError('Kit do agente nao encontrado');
}
export class DeveloperService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',projects=new ProjectService(),data=join(root,'HX-state','developer'),config=loadConfig,models=()=>inventory(root),source=loopSource,
    lease=details=>acquireLease(root,details),session=options=>new ModelSession(options),tools}={}){
    Object.assign(this,{root,projects,data,config,models,source,lease,session,tools});this.active=null;this.queue=[];this.tail=Promise.resolve();this.admission=Promise.resolve();this.closing=false;this.controller={pid:process.pid,startedMs:Date.now()-process.uptime()*1000};
  }
  start(input){const accepted=this.admission.then(()=>this.enqueue(input));this.admission=accepted.catch(()=>{});return accepted;}
  async enqueue(input){
    if(this.closing||this.queue.length>=4)throw new PublicError('Fila do Developer cheia ou encerrada');
    if(!input||input.allowExecution!==true||typeof input.project!=='string'||!/^[a-z0-9][a-z0-9_-]{0,63}$/.test(input.project)||typeof input.model!=='string')throw new PublicError('Autorize a execucao no projeto selecionado');
    const minutes=input.minutes??3;if(!Number.isInteger(minutes)||minutes<1||minutes>10)throw new PublicError('Limite de tempo invalido');
    const rounds=input.rounds??1;if(!Number.isInteger(rounds)||rounds<1||rounds>3||minutes*rounds>10)throw new PublicError('Autorize ate tres rodadas e dez minutos de geracao no total');
    if(this.queue.some(job=>job.record.project===input.project))throw new PublicError('Projeto ja esta na fila');
    const research=researchScope(input.research);if(research&&!this.tools)throw new PublicError('Pesquisa MCP requer o painel local');
    const localTools=input.localTools;
    if(localTools!=null&&(!this.tools||localTools.allowRead!==true||typeof localTools.documents!=='boolean'||typeof localTools.audit!=='boolean'||(!localTools.documents&&!localTools.audit)))throw new PublicError('Autorize as ferramentas locais MCP');
    const project=await this.projects.detail(input.project);if(project.loopRunning||project.chatRunning)throw new PublicError('Projeto ocupado');if(project.counts?.pending===0)throw new PublicError('Projeto sem tarefas pendentes');
    const {models}=await this.models();const model=models.find(m=>m.id===input.model);if(!model)throw new PublicError('Modelo nao encontrado');
    if(this.closing)throw new PublicError('Developer encerrado');
    const id=randomBytes(16).toString('hex'),controller=new AbortController();
    const record={id,project:input.project,model:model.id,minutes,rounds,status:'queued',createdAt:new Date().toISOString(),controller:this.controller,approval:{project:input.project,rounds,minutesPerRound:minutes,at:new Date().toISOString(),actions:['read-project','edit-project','run-verification','local-git'],environment:'WSL-project-network-namespace'}};
    if(research){record.research={urls:research.urls,maximumReads:4};record.approval.actions.push('read-approved-public-pages');}
    if(localTools){record.localTools={documents:localTools.documents,audit:localTools.audit};record.approval.actions.push('scoped-local-mcp');}
    const directory=join(this.data,id);await mkdir(directory,{recursive:true});await atomicJson(join(directory,'job.json'),record);
    const job={id,controller,record},previous=this.tail;this.queue.push(job);
    job.done=(async()=>{await previous;if(this.closing)controller.abort();this.active=job;await this.run(record,model,controller);})().catch(()=>{}).finally(()=>{this.queue=this.queue.filter(item=>item!==job);if(this.active===job)this.active=null;});
    this.tail=job.done;
    return {id,status:record.status};
  }
  async run(record,model,controller){
    const directory=join(this.data,record.id);let release,session,grant;
    const save=()=>atomicJson(join(directory,'job.json'),record);
    try{
      await mkdir(directory,{recursive:true});await save();
      controller.signal.throwIfAborted();
      const current=await this.projects.detail(record.project);controller.signal.throwIfAborted();
      if(current.loopRunning||current.chatRunning)throw new PublicError('Projeto ocupado ao sair da fila');
      if(current.counts?.pending===0){record.status='skipped';record.reason='Tarefas ja concluidas enquanto aguardava';return;}
      const isolationSource=await readFile(new URL('./isolation.py',import.meta.url),'utf8');record.isolationHash=createHash('sha256').update(isolationSource).digest('hex');
      const source=await this.source();record.runnerHash=createHash('sha256').update(source).digest('hex');
      const config=await this.config();release=await this.lease({purpose:'developer',runId:record.id});
      record.status='loading';await save();
      session=this.session({root:this.root,model,config,context:16384,signal:controller.signal,lease:release,directory});
      await session.start();record.status='running';await save();
      let mcp;
      if(record.research||record.localTools){grant=this.tools.issue({project:record.project,jobId:record.id,urls:record.research?.urls||[],documents:record.localTools?.documents||false,audit:record.localTools?.audit||false,minutes:record.minutes,rounds:record.rounds});mcp={...grant,source:await readFile(new URL('../tools/stdio.py',import.meta.url),'utf8')};record.relayHash=createHash('sha256').update(mcp.source).digest('hex');if(record.research)record.research.relayHash=record.relayHash;await save();}
      let stopping;
      const stop=()=>stopping??=(this.projects.call({action:'stop',name:record.project,id:record.id}).catch(()=>{}).finally(()=>{stopping=null;}));
      controller.signal.addEventListener('abort',stop,{once:true});
      if(controller.signal.aborted){await stop();controller.signal.throwIfAborted();}
      // Cancellation can arrive before the WSL process metadata is written.
      const stopTimer=setInterval(()=>{if(controller.signal.aborted)stop();},500);
      let result;
      try{result=await this.projects.call({action:'run',name:record.project,id:record.id,minutes:record.minutes,rounds:record.rounds,key:session.key,source,isolationSource,...(mcp?{mcp}:{})});}
      finally{clearInterval(stopTimer);controller.signal.removeEventListener('abort',stop);if(stopping)await stopping;}
      record.code=result.code;record.result=result.project;record.log={...result.log,text:result.log.text.split(session.key).join('[redacted]')};
      if(grant)record.log.text=record.log.text.split(grant.token).join('[redacted]');
      record.status=controller.signal.aborted?'cancelled':result.code===0?(result.project.counts?.blocked?'blocked':'completed'):result.code===4?'checkpoint':'error';
    }catch(error){record.status=controller.signal.aborted?'cancelled':'error';record.error=String(error.message).slice(0,200);record.publicError=publicError(error,'Execucao interrompida. Consulte o registro local; o trabalho foi preservado.');}
    finally{
      if(grant)this.tools.revoke(grant.token);
      try{if(session)await session.stop();}finally{
        try{if(release)await release();}finally{try{record.finishedAt=new Date().toISOString();await save();}finally{this.active=null;}}
      }
    }
  }
  async cancel(id){const job=this.queue.find(item=>item.id===id);if(!job)return {cancelled:false};job.controller.abort(Error('Interrompido pelo operador'));job.record.status=this.active===job?'stopping':'cancelled';await atomicJson(join(this.data,id,'job.json'),job.record);return {cancelled:true};}
  async close(){this.closing=true;await this.admission;for(const job of this.queue)job.controller.abort(Error('Painel encerrado'));await this.tail;}
  async jobs(){
    let folders;try{folders=await readdir(this.data,{withFileTypes:true});}catch(error){if(error.code==='ENOENT')return {jobs:[]};throw error;}
    const jobs=[];
    for(const folder of folders.filter(f=>f.isDirectory()&&/^[a-f0-9]{32}$/.test(f.name))){try{const path=join(this.data,folder.name,'job.json');const stat=await lstat(path);if(!stat.isFile()||stat.isSymbolicLink()||stat.size>128*1024)continue;const r=JSON.parse(await readFile(path,'utf8'));jobs.push({id:r.id,project:r.project,model:r.model,status:r.status,createdAt:r.createdAt,finishedAt:r.finishedAt,code:r.code,...(r.publicError?{error:r.publicError}:{})});}catch{}}
    return {jobs:jobs.sort((a,b)=>String(b.createdAt).localeCompare(String(a.createdAt))).slice(0,30),capacity:4,pending:this.queue.length};
  }
  async reconcile(){
    let interrupted=0;
    for(const job of (await this.jobs()).jobs){
      if(!['queued','loading','running','stopping'].includes(job.status))continue;
      const path=join(this.data,job.id,'job.json');const record=JSON.parse(await readFile(path,'utf8'));
      if(!record.controller)continue;const owner=await inspectProcess(record.controller.pid);
      if(owner.alive&&(owner.startedMs===null||Math.abs(owner.startedMs-record.controller.startedMs)<=2000))continue;
      await atomicJson(join(this.data,job.id,'before-recovery.json'),record);record.status='interrupted';record.finishedAt=new Date().toISOString();await atomicJson(path,record);interrupted++;
    }
    return {interrupted};
  }
}
