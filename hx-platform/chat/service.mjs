import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import { randomBytes } from 'node:crypto';
import { inventory } from '../state.mjs';
import { acquireLease,atomicJson,ModelSession } from '../evaluation/session.mjs';
import { loadConfig } from '../evaluation/config.mjs';
import { streamSession } from './stream.mjs';

export function validateChat(payload) {
  if(!payload || typeof payload.model!=='string'||!/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$/.test(payload.model))throw Error('Selecione um modelo valido');
  if(!Array.isArray(payload.messages)||payload.messages.length<1||payload.messages.length>9||payload.messages.length%2!==1)throw Error('Historico invalido');
  let bytes=0;
  const messages=payload.messages.map((message,index)=>{
    if(message?.role!==(index%2?'assistant':'user')||typeof message.content!=='string'||!message.content.trim()||message.content.length>4000)throw Error('Mensagem invalida ou muito longa');
    bytes+=Buffer.byteLength(message.content);return {role:message.role,content:message.content};
  });
  if(bytes>20000)throw Error('Conversa muito longa');
  return {model:payload.model,messages};
}

export class ChatService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',data=join(root,'HX-state','chat'),getModels=()=>inventory(root),config=loadConfig,
    makeSession=options=>new ModelSession(options),stream=streamSession,lease=details=>acquireLease(root,details)}={}) {
    Object.assign(this,{root,data,getModels,config,makeSession,stream,lease});
    this.tail=Promise.resolve();this.pending=0;this.shutdown=new AbortController();
    this.controller={pid:process.pid,startedMs:Date.now()-process.uptime()*1000};
  }
  close(){this.shutdown.abort(Error('Painel encerrado'));}
  async chat(payload,{signal,emit=()=>{}}={}) {
    const input=validateChat(payload);
    if(this.pending>=4)throw Error('Fila cheia. Aguarde a conversa atual.');
    const effective=signal?AbortSignal.any([signal,this.shutdown.signal]):this.shutdown.signal;
    effective.throwIfAborted();
    const id=randomBytes(16).toString('hex'),directory=join(this.data,id);
    const record={id,model:input.model,messages:input.messages,status:'queued',createdAt:new Date().toISOString(),assistant:'',controller:this.controller};
    const previous=this.tail;let finish;
    this.tail=new Promise(resolve=>{finish=resolve;});this.pending++;
    let session,release;
    let lastCheckpoint=0;
    const save=()=>{lastCheckpoint=Date.now();record.updatedAt=new Date().toISOString();return atomicJson(join(directory,'conversation.json'),record);};
    try {
      await mkdir(directory,{recursive:true});await save();emit({type:'state',status:'queued',id});
      await previous;effective.throwIfAborted();
      const {models}=await this.getModels();const model=models.find(m=>m.id===input.model);
      if(!model)throw Error('Modelo nao encontrado');
      const config=await this.config();
      release=await this.lease({purpose:'chat',chatId:id});
      record.status='loading';await save();emit({type:'state',status:'loading',id});
      session=this.makeSession({root:this.root,model,config,signal:effective,lease:release,directory});
      await session.start();record.status='running';await save();emit({type:'state',status:'running',id});
      for await(const chunk of this.stream(session,input.messages,effective)) {
        effective.throwIfAborted();
        if(chunk.text){record.assistant+=chunk.text;if(record.assistant.length>65536)throw Error('Resposta excessiva');emit({type:'delta',text:chunk.text});if(Date.now()-lastCheckpoint>=500)await save();}
        if(chunk.finishReason)record.finishReason=chunk.finishReason;
      }
      if(!record.assistant.trim())throw Error('O modelo nao retornou texto');
      record.status='completed';
    } catch(error) {
      record.status=effective.aborted?'cancelled':'error';record.error=String(error.message).slice(0,200);throw error;
    } finally {
      try{
        if(session)await session.stop();
      }finally{
        try{
          if(release)await release();
          record.finishedAt=new Date().toISOString();await save();
        }finally{this.pending--;finish();}
      }
    }
    emit({type:'done',id,finishReason:record.finishReason||'stop'});
    return {id,text:record.assistant};
  }
}
