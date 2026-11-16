import {PublicError} from '../errors.mjs';
import { spawn, execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { open, mkdir, rename, unlink } from 'node:fs/promises';
import { join } from 'node:path';
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { setTimeout as delay } from 'node:timers/promises';
import { tradingPause, serverArguments, requiredFreeRamMiB } from './policy.mjs';
import { acquireWindowsLease } from '../runtime/lease.mjs';

const execute=promisify(execFile);
const resourceScript=fileURLToPath(new URL('./resources.ps1',import.meta.url));
const preflightScript=fileURLToPath(new URL('./preflight.ps1',import.meta.url));

export async function atomicJson(path, value) {
  const temp=`${path}.${randomBytes(8).toString('hex')}.tmp`;
  await open(temp,'wx').then(async file => {try {await file.writeFile(JSON.stringify(value,null,2));await file.sync();} finally {await file.close();}});
  await rename(temp,path);
}

export async function acquireLease(root, details) {
  if(process.platform==='win32')return acquireWindowsLease(root,details);
  const path=join(root,'.hx-supervisor.lock');
  const file=await open(path,'wx');
  try {await file.writeFile(JSON.stringify({pid:process.pid,...details}));await file.sync();} catch(error) {await file.close();await unlink(path);throw error;}
  let released=false;
  return async () => {if(released)return;released=true;await file.close();await unlink(path);};
}

export function childEnvironment(source=process.env) {
  // NVML needs the public ProgramFiles/ProgramData paths. Do not inherit cloud keys.
  return Object.fromEntries(Object.entries(source).filter(([key]) => /^(PATH|SYSTEMROOT|WINDIR|TEMP|TMP|USERPROFILE|LOCALAPPDATA|SYSTEMDRIVE|NUMBER_OF_PROCESSORS|PROGRAMFILES|PROGRAMFILES\(X86\)|PROGRAMW6432|PROGRAMDATA|ALLUSERSPROFILE)$/i.test(key)));
}

export async function requestJson(url, key, body, signal, timeoutMs=120000) {
  const target=new URL(url);
  if(target.protocol!=='http:' || target.hostname!=='127.0.0.1' || target.username || target.password) throw new PublicError('Endpoint deve ser loopback HTTP');
  const timed=AbortSignal.timeout(timeoutMs);
  const response=await fetch(target,{method:body?'POST':'GET',headers:{Authorization:`Bearer ${key}`,...(body?{'Content-Type':'application/json'}:{})},
    ...(body?{body:JSON.stringify(body)}:{}),signal:signal?AbortSignal.any([signal,timed]):timed,redirect:'error'});
  if(!response.ok) throw new PublicError(`API local respondeu HTTP ${response.status}`);
  const text=await response.text();
  if(text.length>2*1024*1024)throw new PublicError('Resposta local excessiva');
  return JSON.parse(text);
}

export class ModelSession {
  constructor({root, model, directory, config, signal, lease, port=8091, context=4096}) {
    Object.assign(this,{root,model,directory,config,signal,lease,port,context});
    this.key=randomBytes(24).toString('hex');
    this.resources={samples:0,processPeakRamMiB:null,gpuPeakUsedMiB:null,minFreeRamMiB:null};
  }
  async event(status, extra={}) {
    this.status=status;
    const record={at:new Date().toISOString(),status,model:this.model.id,...extra};
    await atomicJson(join(this.directory,'session.json'),record);
    const file=await open(join(this.directory,'events.jsonl'),'a');
    try {await file.writeFile(JSON.stringify(record)+'\n');}finally{await file.close();}
  }
  async start() {
    if(process.platform!=='win32')throw new PublicError('Supervisao de modelos requer Windows');
    if(!this.lease?.attach)throw new PublicError('Sessao requer uma reserva de recursos verificavel');
    this.signal?.throwIfAborted();
    if(tradingPause(this.config))throw new PublicError('Pausa do pregao ativa');
    await mkdir(this.directory,{recursive:true});
    await this.event('checking');
    const {stdout}=await execute('powershell.exe',['-NoProfile','-NonInteractive','-File',preflightScript,'-Root',this.root],{timeout:15000,windowsHide:true,maxBuffer:65536});
    const free=JSON.parse(stdout.replace(/^\uFEFF/,'').trim());
    const needed=requiredFreeRamMiB(this.model.bytes,free.gpuTotalMiB)+(this.context>4096?1024:0);
    if(free.existingLlamaProcesses || free.externalGpuWorkloads || free.gpuUsedMiB>512 || free.freeRamMiB<needed)throw new PublicError(`Recursos insuficientes: RAM livre ${Math.floor(free.freeRamMiB)} MiB; estimativa necessaria ${needed} MiB; VRAM usada ${Math.floor(free.gpuUsedMiB)} MiB (maximo ocioso 512); processos de modelo ${free.existingLlamaProcesses}, imagem/voz ${free.externalGpuWorkloads}. Feche a carga existente ou escolha um modelo menor`);
    this.before=free;
    this.signal?.throwIfAborted();
    const log=await open(join(this.directory,'server.log'),'a');
    try {
      this.child=spawn(join(this.root,'llama.cpp','llama-server.exe'),serverArguments(this.root,this.model,this.port,this.key,this.context),{windowsHide:true,env:childEnvironment(),stdio:['ignore',log.fd,log.fd]});
      this.exited=new Promise(resolve => {this.child.once('error',error=>{this.childError=error;resolve();});this.child.once('exit',(code,signal)=>{this.exitInfo={code,signal};resolve();});});
    } finally {await log.close();}
    await this.lease.attach(this.child.pid);
    this.onAbort=()=>{this.child?.kill();};
    this.signal?.addEventListener('abort',this.onAbort,{once:true});
    if(this.signal?.aborted)this.onAbort();
    await this.event('loading',{pid:this.child.pid ?? null});
    this.startMonitor();
    // Enforce trading pause even during a slow load or request.
    this.pauseTimer=setInterval(()=>{try{if(tradingPause(this.config)){this.pauseTriggered=true;this.child?.kill();}}catch{this.pauseTriggered=true;this.child?.kill();}},1000);
    const start=Date.now();
    while(Date.now()-start<180000) {
      this.signal?.throwIfAborted();
      if(this.childError || this.exitInfo || this.pauseTriggered || this.resourceAbort)throw new PublicError(this.resourceAbort?'RAM abaixo da reserva minima':this.pauseTriggered?'Pausa do pregao ativa':'Servidor terminou durante a carga; consulte o log local');
      try {
        await requestJson(`http://127.0.0.1:${this.port}/health`,this.key,null,this.signal,1500);
        const models=await requestJson(`http://127.0.0.1:${this.port}/v1/models`,this.key,null,this.signal,1500);
        if(models.data?.[0]?.id===this.model.id) {
          this.loadMs=Date.now()-start;await this.event('running',{pid:this.child.pid});return;
        }
      } catch(error){if(this.signal?.aborted)throw error;}
      await delay(400,undefined,{signal:this.signal});
    }
    throw new PublicError('Tempo de carga excedido (180 s)');
  }
  startMonitor() {
    if(!this.child.pid)return;
    // Trusted telemetry uses the OS environment: NVML fails under an allowlisted
    // environment on this driver. The inference process remains allowlisted.
    this.monitor=spawn('powershell.exe',['-NoProfile','-NonInteractive','-File',resourceScript,'-TargetPid',String(this.child.pid),'-OwnerPid',String(process.pid)],{windowsHide:true,stdio:['ignore','pipe','ignore']});
    this.monitor.once('error',()=>{});
    let buffer='';
    this.monitor.stdout.setEncoding('utf8');
    this.monitor.stdout.on('data',chunk=>{
      buffer+=chunk;
      const lines=buffer.split('\n');buffer=lines.pop();
      if(buffer.length>65536)buffer='';
      for(const line of lines){try{
        const sample=JSON.parse(line.replace(/^\uFEFF/,'').trim());const r=this.resources;r.samples++;
        for(const [source,target,op] of [['processRamMiB','processPeakRamMiB',Math.max],['gpuUsedMiB','gpuPeakUsedMiB',Math.max],['freeRamMiB','minFreeRamMiB',Math.min]]){
          const value=sample[source];if(typeof value==='number'&&Number.isFinite(value))r[target]=r[target]===null?value:op(r[target],value);
        }
        if(typeof sample.freeRamMiB==='number'&&sample.freeRamMiB<2048){this.resourceAbort=true;this.child?.kill();}
      }catch{}}
    });
  }
  async request(body) {
    this.signal?.throwIfAborted();
    if(this.pauseTriggered)throw new PublicError('Pausa do pregao ativa');
    if(this.resourceAbort)throw new PublicError('RAM abaixo da reserva minima');
    if(this.status!=='running')throw new PublicError('Servidor nao esta pronto');
    return requestJson(`http://127.0.0.1:${this.port}/v1/chat/completions`,this.key,body,this.signal);
  }
  async stop() {
    clearInterval(this.pauseTimer);
    this.signal?.removeEventListener('abort',this.onAbort);
    try {await this.event('stopping',{pid:this.child?.pid ?? null});}
    finally {
      this.monitor?.kill();
      if(this.child){this.child.kill();await this.exited;}
    }
    await this.event('idle',{resources:this.resources});
  }
}
