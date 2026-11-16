import { readdir,lstat,readFile,copyFile } from 'node:fs/promises';
import { constants } from 'node:fs';
import { join } from 'node:path';
import { randomBytes } from 'node:crypto';
import { atomicJson } from '../evaluation/session.mjs';
import { inspectProcess } from '../runtime/lease.mjs';
import { validateChat,validateConversationId } from './service.mjs';

const idPattern=/^[a-f0-9]{32}$/;
const statuses=new Set(['queued','loading','running','completed','cancelled','error','interrupted']);
const active=new Set(['queued','loading','running']);
const text=(value,max=160)=>typeof value==='string'?value.slice(0,max):null;

export class HistoryStore {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',data=join(root,'HX-state','chat'),inspect=inspectProcess}={}){Object.assign(this,{data,inspect});}
  async ids(){
    let directories;try{directories=await readdir(this.data,{withFileTypes:true});}catch(error){if(error.code==='ENOENT')return [];throw error;}
    return directories.filter(entry=>entry.isDirectory()&&idPattern.test(entry.name)).map(entry=>entry.name);
  }
  async raw(id){
    if(!idPattern.test(id)){const error=Error('Conversa nao encontrada');error.code='ENOENT';throw error;}
    const directory=join(this.data,id),path=join(directory,'conversation.json');
    const dir=await lstat(directory),stat=await lstat(path);
    if(!dir.isDirectory()||dir.isSymbolicLink()||!stat.isFile()||stat.isSymbolicLink()||stat.size>512*1024)throw Error('Historico invalido');
    const record=JSON.parse((await readFile(path,'utf8')).replace(/^\uFEFF/,''));
    validateChat(record);if(record.conversationId!=null)validateConversationId(record.conversationId);
    if(record.id!==id||!statuses.has(record.status)||typeof record.assistant!=='string'||record.assistant.length>65536)throw Error('Historico invalido');
    return record;
  }
  async load(id){
    const record=await this.raw(id);
    return {id,conversationId:record.conversationId||id,contextUsage:record.contextUsage,model:record.model,status:record.status,messages:record.messages.map(m=>({role:m.role,content:m.content})),assistant:record.assistant,
      createdAt:text(record.createdAt),finishedAt:text(record.finishedAt),updatedAt:text(record.updatedAt),finishReason:text(record.finishReason)};
  }
  async list(){
    const records=[];let unreadable=0;
    for(const id of await this.ids()){
      try{const record=await this.raw(id);records.push({id,model:record.model,status:record.status,conversationId:record.conversationId||id,title:record.messages[0].content.slice(0,100),createdAt:text(record.createdAt),finishedAt:text(record.finishedAt)});}catch{unreadable++;}
    }
    records.sort((a,b)=>String(b.createdAt).localeCompare(String(a.createdAt)));
    const groups=new Map();for(const record of records)if(!groups.has(record.conversationId))groups.set(record.conversationId,record);
    return {conversations:[...groups.values()].slice(0,50),unreadable};
  }
  async reconcile(){
    let interrupted=0,review=0;
    const owners=new Map();
    for(const id of await this.ids()){
      try{
        const record=await this.raw(id);if(!active.has(record.status))continue;
        const controller=record.controller;
        if(!controller||!Number.isInteger(controller.pid)||!Number.isFinite(controller.startedMs)){review++;continue;}
        if(!owners.has(controller.pid))owners.set(controller.pid,await this.inspect(controller.pid));
        const owner=owners.get(controller.pid);
        if(owner.alive&&(owner.startedMs===null||Math.abs(owner.startedMs-controller.startedMs)<=2000))continue;
        // Keep the original checkpoint before marking a verified dead owner's job.
        await copyFile(join(this.data,id,'conversation.json'),join(this.data,id,`before-recovery-${randomBytes(8).toString('hex')}.json`),constants.COPYFILE_EXCL);
        record.previousStatus=record.status;record.status='interrupted';record.finishedAt=new Date().toISOString();record.recovery='controller-exited';
        await atomicJson(join(this.data,id,'conversation.json'),record);interrupted++;
      }catch{review++;}
    }
    return {interrupted,review};
  }
}
