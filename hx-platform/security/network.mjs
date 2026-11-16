import {PublicError} from '../errors.mjs';
import {completeReport,verifyReport} from './evidence.mjs';
import {isIPv4} from 'node:net';
import {execFile,spawn} from 'node:child_process';
import {promisify} from 'node:util';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {mkdir,readFile,lstat,readdir} from 'node:fs/promises';
import {randomBytes,createHash} from 'node:crypto';
import {controlDirectory} from '../windows/service.mjs';
import {atomicJson,childEnvironment} from '../evaluation/session.mjs';
import {inspectProcess} from '../runtime/lease.mjs';
const execute=promisify(execFile);
export function networkScope(input){
  if(input?.allowScan!==true||typeof input.project!=='string'||!/^[a-z0-9][a-z0-9_-]{0,63}$/.test(input.project)||typeof input.authorization!=='string'||input.authorization.trim().length<10||input.authorization.length>1000)throw new PublicError('Informe projeto e evidencia da autorizacao');
  if(!Array.isArray(input.targets)||!input.targets.length||input.targets.length>8||input.targets.some(value=>{if(typeof value!=='string'||!isIPv4(value))return true;const [a,b]=value.split('.').map(Number);return !(a===10||a===127||a===172&&b>=16&&b<=31||a===192&&b===168);}))throw new PublicError('Autorize ate oito IPv4 privados ou loopback exatos; sem redes ou nomes');
  if(!Array.isArray(input.ports)||!input.ports.length||input.ports.length>16||input.ports.some(port=>!Number.isInteger(port)||port<1||port>65535))throw new PublicError('Autorize ate dezesseis portas TCP exatas');
  if(input.mode!=null&&!['ports','services'].includes(input.mode))throw new PublicError('Modo de rede invalido');
  if(input.mode==='services'&&(input.allowServiceProbes!==true||input.targets.length!==1||input.ports.length>4))throw new PublicError('Autorize sondagens de servico em um IPv4 e ate quatro portas');
  return {project:input.project,authorization:input.authorization.trim(),targets:[...new Set(input.targets)],ports:[...new Set(input.ports)].sort((a,b)=>a-b),...(input.mode==='services'?{mode:'services'}:{})};
}
export function scanArguments(scope){return ['-sT','--unprivileged','-Pn','-n','--max-retries','1','--host-timeout',scope.mode==='services'?'45s':'20s','--max-rate','10','--max-parallelism','2','--no-stylesheet',...(scope.mode==='services'?['-sV','--version-light','--datadir',fileURLToPath(new URL('./version-data/',import.meta.url))]:[]),'-p',scope.ports.join(','),'-oX','-',...scope.targets];}
export async function parseNmap(xml){
  if(typeof xml!=='string'||Buffer.byteLength(xml)>1024*1024)throw new PublicError('XML excessivo');
  const script=fileURLToPath(new URL('./nmap-xml.ps1',import.meta.url));
  return new Promise((resolve,reject)=>{
    const child=spawn('powershell.exe',['-NoProfile','-NonInteractive','-File',script],{windowsHide:true,env:childEnvironment(),stdio:['pipe','pipe','pipe']});let output='';
    const timer=setTimeout(()=>{child.kill();reject(Error('XML nao processado'));},5000);
    child.stdout.setEncoding('utf8');child.stdout.on('data',chunk=>{output+=chunk;if(output.length>128*1024){child.kill();reject(Error('Inventario excessivo'));}});
    child.stdin.on('error',()=>{});child.once('error',error=>{clearTimeout(timer);reject(error);});child.once('close',code=>{clearTimeout(timer);try{if(code!==0)throw new PublicError('XML recusado');resolve(JSON.parse(output.replace(/^\uFEFF/,'')));}catch(error){reject(error);}});child.stdin.end(xml);
  });
}
export async function scanPorts(scope,{signal}={}){
  if(scope.mode==='services'){
    const path=fileURLToPath(new URL('./version-data/scripts/script.db',import.meta.url)),info=await lstat(path);
    if(!info.isFile()||info.isSymbolicLink()||(await readFile(path,'utf8')).trim()!=='-- Intentionally empty: service probes may run, NSE scripts must not be selected.')throw new PublicError('Base NSE vazia indisponivel; sondagens recusadas');
  }
  const executable=join(process.env['ProgramFiles(x86)']||'C:\\Program Files (x86)','Nmap','nmap.exe');
  const {stdout}=await execute(executable,scanArguments(scope),{windowsHide:true,env:childEnvironment(),timeout:180000,maxBuffer:1024*1024,signal,encoding:'utf8'});
  const result=await parseNmap(stdout);
  if(result.assets.some(asset=>!scope.targets.includes(asset.address)||asset.ports.some(port=>!scope.ports.includes(port.port))))throw new PublicError('Resultado fora do escopo');
  return {...result,xmlSha256:createHash('sha256').update(stdout).digest('hex')};
}
export class NetworkService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',projects,data=join(controlDirectory(root),'network'),scanner=scanPorts,inspect=inspectProcess}={}){Object.assign(this,{data,projects,scanner,inspect});this.active=null;this.controller={pid:process.pid,startedMs:Date.now()-process.uptime()*1000};}
  async scan(input,{signal}={}){
    const scope=networkScope(input);if(this.active)throw new PublicError('Inventario de rede ocupado');
    const controller=new AbortController(),combined=AbortSignal.any([controller.signal,AbortSignal.timeout(185000),...(signal?[signal]:[])]);
    let finish;this.active={controller,project:scope.project,done:new Promise(resolve=>finish=resolve)};
    const record={id:randomBytes(16).toString('hex'),...scope,engine:'nmap-tcp-connect',controller:this.controller,createdAt:new Date().toISOString(),status:'running',policy:'private-ipv4-explicit-tcp-connect-v2',limitations:['Inventario ativo TCP connect; envia conexoes aos alvos autorizados.',scope.mode==='services'?'Sondagens de versao leves com base NSE vazia exclusiva desta aplicacao. Sem scripts NSE, templates de exploracao ou descoberta de SO.':'Sem deteccao de versao, NSE, exploracao ou descoberta de SO.','Porta aberta, banner e CPE sao evidencias de identificacao, nao comprovacao de vulnerabilidade.','Se o controlador for encerrado a forca, Nmap pode continuar ate o limite de '+(scope.mode==='services'?'45':'20')+' s por host; nunca repete a varredura ao reiniciar.']};
    try{await this.projects.detail(scope.project);await mkdir(this.data,{recursive:true});await atomicJson(join(this.data,record.id+'.json'),record);const result=await this.scanner(scope,{signal:combined});combined.throwIfAborted();Object.assign(record,result,{status:'completed'});return record;}
    catch(error){record.status=combined.aborted?'cancelled':'error';record.error='Inventario interrompido ou indisponivel';throw error;}
    finally{record.finishedAt=new Date().toISOString();try{completeReport(record);await mkdir(this.data,{recursive:true});await atomicJson(join(this.data,record.id+'.json'),record);}finally{this.active=null;finish();}}
  }
  async load(id){if(typeof id!=='string'||!/^[a-f0-9]{32}$/.test(id))throw new PublicError('Inventario invalido');const path=join(this.data,id+'.json'),info=await lstat(path);if(!info.isFile()||info.isSymbolicLink()||info.size>512*1024)throw new PublicError('Inventario invalido');const record=JSON.parse(await readFile(path,'utf8'));if(record.id!==id)throw new PublicError('Identidade invalida');verifyReport(record);return record;}
  async list(){let files;try{files=await readdir(this.data);}catch(error){if(error.code==='ENOENT')return {reports:[]};throw error;}const reports=[];for(const file of files.filter(name=>/^[a-f0-9]{32}\.json$/.test(name))){try{reports.push(await this.load(file.slice(0,-5)));}catch{}}return {reports:reports.sort((a,b)=>b.createdAt.localeCompare(a.createdAt)).slice(0,20)};}
  async close(){if(this.active){this.active.controller.abort();await this.active.done;}}
  async reconcile(){let interrupted=0;for(const record of (await this.list()).reports){if(record.status!=='running'||!record.controller)continue;const owner=await this.inspect(record.controller.pid);if(owner.alive&&(owner.startedMs===null||Math.abs(owner.startedMs-record.controller.startedMs)<=2000))continue;await atomicJson(join(this.data,record.id+'.before-recovery.json'),record);record.status='interrupted';record.finishedAt=new Date().toISOString();completeReport(record);await atomicJson(join(this.data,record.id+'.json'),record);interrupted++;}return {interrupted};}
}
