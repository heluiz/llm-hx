import {PublicError} from '../errors.mjs';
import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import { randomBytes } from 'node:crypto';
import { inventory } from '../state.mjs';
import { acquireLease,atomicJson,ModelSession } from '../evaluation/session.mjs';
import { loadConfig } from '../evaluation/config.mjs';
import { streamSession,CHAT_CONTEXT } from './stream.mjs';

export function validateConversationId(id){if(typeof id!=='string'||!/^[a-f0-9]{32}$/.test(id))throw new PublicError('Conversa invalida');return id;}
export function validateChat(payload) {
  if(!payload || typeof payload.model!=='string'||!/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$/.test(payload.model))throw new PublicError('Selecione um modelo valido');
  if(!Array.isArray(payload.messages)||payload.messages.length<1||payload.messages.length>63||payload.messages.length%2!==1)throw new PublicError('Historico invalido: limite de 31 respostas por conversa. Inicie uma nova conversa.');
  let bytes=0;
  const messages=payload.messages.map((message,index)=>{
    if(message?.role!==(index%2?'assistant':'user')||typeof message.content!=='string'||!message.content.trim()||message.content.length>16000)throw new PublicError('Mensagem invalida ou muito longa (limite de 16.000 caracteres)');
    bytes+=Buffer.byteLength(message.content);return {role:message.role,content:message.content};
  });
  if(bytes>80000)throw new PublicError('Conversa muito longa (limite de 80 KB). Inicie uma nova conversa.');
  return {model:payload.model,messages,...(payload.conversationId==null?{}:{conversationId:validateConversationId(payload.conversationId)})};
}

export class ChatService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',data=join(root,'HX-state','chat'),getModels=()=>inventory(root),config=loadConfig,
    makeSession=options=>new ModelSession(options),stream=streamSession,lease=details=>acquireLease(root,details),idleMs=60000}={}) {
    Object.assign(this,{root,data,getModels,config,makeSession,stream,lease,idleMs});
    this.tail=Promise.resolve();this.pending=0;this.shutdown=new AbortController();this.epoch=new AbortController();
    this.controller={pid:process.pid,startedMs:Date.now()-process.uptime()*1000};
    this.warm=null;this.disposal=Promise.resolve();
  }
  queue(){const previous=this.tail;let finish;this.tail=new Promise(resolve=>{finish=resolve;});return {previous,finish};}
  async close(){this.shutdown.abort(Error('Painel encerrado'));await this.end();}
  async unload(){
    clearInterval(this.idleTimer);const warm=this.warm;if(!warm)return this.disposal;
    this.warm=null;
    this.disposal=(async()=>{try{await warm.session.stop();}finally{await warm.release();}})().catch(error=>{this.cleanupFailed=true;throw error;});
    return this.disposal;
  }
  async end(){
    const {previous,finish}=this.queue();this.epoch.abort(Error('Conversa encerrada'));this.epoch=new AbortController();
    try{await previous;await this.unload();}finally{finish();}
  }
  async releaseIdle(){if(!this.pending){const {previous,finish}=this.queue();try{await previous;await this.unload();}finally{finish();}}}
  status(){if(this.cleanupFailed)return {status:'review',model:null,pending:this.pending};const warm=this.warm;return {status:warm?(this.active?this.active.status||'loading':'ready'):'idle',model:warm?.model||null,conversationId:warm?.conversationId||null,expiresAt:warm&&!this.active?new Date(warm.expiresAt).toISOString():null,pending:this.pending};}
  heartbeat(id){validateConversationId(id);if(this.warm?.conversationId===id&&!this.active)this.warm.expiresAt=Date.now()+this.idleMs;return this.status();}
  keepWarm(){
    const warm=this.warm;warm.expiresAt=Date.now()+this.idleMs;clearInterval(this.idleTimer);
    this.idleTimer=setInterval(()=>{if(this.warm===warm&&!this.active&&(Date.now()>=warm.expiresAt||warm.session.exitInfo||warm.session.childError||warm.session.pauseTriggered||warm.session.resourceAbort)){this.unload().catch(()=>{});}},Math.min(1000,this.idleMs));this.idleTimer.unref();
  }
  async chat(payload,{signal,emit=()=>{}}={}) {
    const input=validateChat(payload);
    if(this.pending>=4)throw new PublicError('Fila cheia. Aguarde a conversa atual.');
    const effective=AbortSignal.any([...(signal?[signal]:[]),this.shutdown.signal,this.epoch.signal]);effective.throwIfAborted();
    const id=randomBytes(16).toString('hex'),conversationId=input.conversationId||id,directory=join(this.data,id),started=Date.now();
    const record={id,conversationId,model:input.model,messages:input.messages,status:'queued',createdAt:new Date().toISOString(),assistant:'',controller:this.controller};
    const {previous,finish}=this.queue();this.pending++;
    let linked,session,ownsSession=false,successful=false,lastCheckpoint=0;
    const save=()=>{lastCheckpoint=Date.now();record.updatedAt=new Date().toISOString();return atomicJson(join(directory,'conversation.json'),record);};
    try {
      await mkdir(directory,{recursive:true});await save();emit({type:'state',status:'queued',id,conversationId});
      await previous;effective.throwIfAborted();this.active={id};clearInterval(this.idleTimer);await this.disposal;
      if(this.warm&&(this.warm.model!==input.model||this.warm.conversationId!==conversationId||this.warm.session.exitInfo||this.warm.session.childError||this.warm.session.pauseTriggered||this.warm.session.resourceAbort))await this.unload();
      if(!this.warm){
        const {models}=await this.getModels();const model=models.find(m=>m.id===input.model);if(!model)throw new PublicError('Modelo nao encontrado');
        const config=await this.config(),release=await this.lease({purpose:'chat',chatId:id}),controller=new AbortController();
        // Install cleanup ownership before starting any native process.
        try{session=this.makeSession({root:this.root,model,config,signal:controller.signal,lease:release,directory,context:CHAT_CONTEXT});}catch(error){await release();throw error;}
        this.warm={session,release,controller,model:input.model,conversationId};ownsSession=true;
        linked=()=>controller.abort(effective.reason);effective.addEventListener('abort',linked,{once:true});if(effective.aborted)linked();
        record.status='loading';await save();emit({type:'state',status:'loading',id,conversationId});await session.start();record.reused=false;
      }else{
        session=this.warm.session;ownsSession=true;record.reused=true;const controller=this.warm.controller;
        linked=()=>controller.abort(effective.reason);effective.addEventListener('abort',linked,{once:true});if(effective.aborted)linked();
      }
      this.active.status='running';record.loadMs=record.reused?0:session.loadMs??null;record.status='running';await save();emit({type:'state',status:'running',id,conversationId,reused:record.reused});
      const generationStart=Date.now();
      for await(const chunk of this.stream(session,input.messages,effective)) {
        effective.throwIfAborted();
        if(chunk.contextUsage){record.contextUsage=chunk.contextUsage;emit({type:'context',...chunk.contextUsage});}
        if(chunk.text){if(record.firstTokenMs==null)record.firstTokenMs=Date.now()-started;record.assistant+=chunk.text;if(record.assistant.length>16000)throw new PublicError('Resposta excessiva');emit({type:'delta',text:chunk.text});if(Date.now()-lastCheckpoint>=500)await save();}
        if(chunk.finishReason)record.finishReason=chunk.finishReason;
      }
      if(!record.assistant.trim())throw new PublicError('O modelo nao retornou texto');
      record.generationMs=Date.now()-generationStart;record.status='completed';successful=true;
    } catch(error) {
      record.status=effective.aborted?'cancelled':'error';record.error=String(error.message).slice(0,200);throw error;
    } finally {
      if(linked)effective.removeEventListener('abort',linked);
      try{
        if(this.active?.id===id)this.active=null;
        if(ownsSession){if(successful&&!effective.aborted)this.keepWarm();else await this.unload();}
        record.finishedAt=new Date().toISOString();await save();
      }finally{this.pending--;finish();}
    }
    emit({type:'done',id,conversationId,finishReason:record.finishReason||'stop',reused:record.reused,loadMs:record.loadMs,firstTokenMs:record.firstTokenMs,generationMs:record.generationMs});
    return {id,conversationId,text:record.assistant};
  }
}
