import {PublicError} from '../errors.mjs';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {randomBytes,createHash} from 'node:crypto';
import {join} from 'node:path';
import {mkdir,lstat,readFile,readdir} from 'node:fs/promises';
import {networkScope} from './network.mjs';
import {controlDirectory} from '../windows/service.mjs';
import {atomicJson,childEnvironment} from '../evaluation/session.mjs';
const validId=id=>typeof id==='string'&&/^[a-f0-9]{32}$/.test(id);
const validToken=value=>typeof value==='string'&&value.length>=16&&value.length<=4096&&/^[A-Za-z0-9._~+\/=\-]+$/.test(value);
const context=record=>createHash('sha256').update(JSON.stringify([record.id,record.project,record.baseUrl])).digest('base64');
export function credentialTarget(project,value){
  if(typeof value!=='string'||value.length>1000)throw new PublicError('Prefixo invalido');let url;try{url=new URL(value);}catch{throw new PublicError('Prefixo invalido');}
  if(!['http:','https:'].includes(url.protocol)||url.username||url.password||url.search||url.hash||!/^\/[A-Za-z0-9._~\/-]*$/.test(url.pathname)||Number(url.port||(url.protocol==='https:'?443:80))===Number(process.env.LLMHX_PORT||8077))throw new PublicError('Destino da credencial invalido');
  networkScope({project,authorization:'Escopo de credencial definido pelo operador',targets:[url.hostname],ports:[Number(url.port||(url.protocol==='https:'?443:80))],allowScan:true});
  if(url.protocol==='http:'&&!url.hostname.startsWith('127.'))throw new PublicError('Bearer exige HTTPS fora do loopback');
  return url.origin+(url.pathname.replace(/\/+$/,'')||'/');
}
export async function protectCredential(action,payload,{signal}={}){
  signal?.throwIfAborted();
  if(process.platform!=='win32')throw new PublicError('DPAPI exige Windows');
  return new Promise((resolve,reject)=>{
    const child=spawn('powershell.exe',['-NoProfile','-NonInteractive','-File',fileURLToPath(new URL('./credential-protect.ps1',import.meta.url)),'-Action',action],{windowsHide:true,env:childEnvironment(),stdio:['pipe','pipe','pipe']});let output='';
    const abort=()=>child.kill();signal?.addEventListener('abort',abort,{once:true});
    const cleanup=()=>{clearTimeout(timer);signal?.removeEventListener('abort',abort);};
    const timer=setTimeout(abort,10000);child.stdout.setEncoding('utf8');child.stdout.on('data',chunk=>{output+=chunk;if(output.length>32768)child.kill();});child.stderr.resume();child.stdin.on('error',()=>{});child.once('error',()=>{cleanup();reject(Error('Protecao de credencial indisponivel'));});child.once('close',code=>{cleanup();try{signal?.throwIfAborted();if(code!==0)throw new PublicError();const value=JSON.parse(output.replace(/^\uFEFF/,''));if(typeof value.value!=='string')throw new PublicError();resolve(value.value);}catch{reject(Error('Protecao de credencial indisponivel'));}});child.stdin.end(JSON.stringify(payload));
  });
}
export class CredentialVault {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',data=join(controlDirectory(root),'credentials'),projects,protect=protectCredential}={}){Object.assign(this,{data,projects,protect});this.tail=Promise.resolve();}
  metadata(record){return {id:record.id,project:record.project,label:record.label,baseUrl:record.baseUrl,enabled:record.enabled===true,createdAt:record.createdAt,...(record.revokedAt?{revokedAt:record.revokedAt}:{})};}
  async load(id){if(!validId(id))throw new PublicError('Credencial invalida');const directory=await lstat(this.data);if(!directory.isDirectory()||directory.isSymbolicLink())throw new PublicError('Cofre invalido');const path=join(this.data,id+'.json'),stat=await lstat(path);if(!stat.isFile()||stat.isSymbolicLink()||stat.size>32768)throw new PublicError('Credencial invalida');const value=JSON.parse(await readFile(path,'utf8'));if(value.id!==id||credentialTarget(value.project,value.baseUrl)!==value.baseUrl||typeof value.sealed!=='string')throw new PublicError('Registro de credencial invalido');return value;}
  async list(){let files;try{files=await readdir(this.data);}catch(error){if(error.code==='ENOENT')return {credentials:[]};throw error;}const credentials=[];for(const name of files.filter(name=>/^[a-f0-9]{32}\.json$/.test(name))){const value=await this.load(name.slice(0,-5));credentials.push(this.metadata(value));}return {credentials};}
  save(input){const next=this.tail.then(()=>this.create(input));this.tail=next.catch(()=>{});return next;}
  async create(input){
    if(input?.allowCredentialStore!==true||typeof input.label!=='string'||!input.label.trim()||input.label.length>80||/[\r\n]/.test(input.label)||!validToken(input.token)||input.label.includes(input.token))throw new PublicError('Autorize um Bearer valido, sem prefixo Bearer');
    const baseUrl=credentialTarget(input.project,input.baseUrl);await this.projects.detail(input.project);
    const record={id:randomBytes(16).toString('hex'),project:input.project,label:input.label.trim(),baseUrl,enabled:true,createdAt:new Date().toISOString()};
    record.sealed=await this.protect('Seal',{secret:input.token,entropy:context(record)});await mkdir(this.data,{recursive:true});const info=await lstat(this.data);if(!info.isDirectory()||info.isSymbolicLink())throw new PublicError('Cofre invalido');await atomicJson(join(this.data,record.id+'.json'),record);return this.metadata(record);
  }
  async resolve(id,project,urls,{signal}={}){
    signal?.throwIfAborted();
    const record=await this.load(id);if(record.enabled!==true||record.project!==project||!Array.isArray(urls)||!urls.length)throw new PublicError('Credencial revogada ou fora do projeto');
    const prefix=new URL(record.baseUrl);for(const value of urls){let url;try{url=new URL(value);}catch{throw new PublicError('Prefixo invalido');}credentialTarget(project,value);if(url.href!==value||url.origin!==prefix.origin||!(prefix.pathname==='/'||url.pathname===prefix.pathname||url.pathname.startsWith(prefix.pathname+'/')))throw new PublicError('URL fora do prefixo autorizado');}
    const token=await this.protect('Open',{sealed:record.sealed,entropy:context(record)},{signal});signal?.throwIfAborted();if(!validToken(token))throw new PublicError('Credencial indisponivel');return {authorization:'Bearer '+token,context:{id:record.id,project:record.project,baseUrl:record.baseUrl}};
  }
  revoke(input){const next=this.tail.then(async()=>{if(input?.allowCredentialRevoke!==true)throw new PublicError('Autorize a revogacao');const record=await this.load(input.id);record.enabled=false;record.revokedAt=new Date().toISOString();await atomicJson(join(this.data,record.id+'.json'),record);return this.metadata(record);});this.tail=next.catch(()=>{});return next;}
}
