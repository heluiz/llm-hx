import {PublicError} from '../errors.mjs';
import {mkdir,lstat,readdir,readFile,writeFile,appendFile} from 'node:fs/promises';
import {resolve,parse,relative,sep,join} from 'node:path';
import {randomBytes,createHash} from 'node:crypto';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {fileURLToPath} from 'node:url';
import {homedir} from 'node:os';
import {ProjectService} from '../developer/projects.mjs';
import {childEnvironment} from '../evaluation/session.mjs';

const documents=['SPEC.md','PLAN.md','PROGRESS.md','RELATORIO.md'];
const projectName=name=>typeof name==='string'&&/^[a-z0-9][a-z0-9_-]{0,63}$/.test(name);
const exportId=id=>typeof id==='string'&&/^[a-f0-9]{32}$/.test(id);
async function directory(path,create=false){
  const absolute=resolve(path);let current=parse(absolute).root;
  for(const part of relative(current,absolute).split(sep).filter(Boolean)){
    current=join(current,part);
    try{if(create)await mkdir(current);}catch(error){if(error.code!=='EEXIST')throw error;}
    const stat=await lstat(current);if(!stat.isDirectory()||stat.isSymbolicLink())throw new PublicError('Diretorio Windows fora do escopo');
  }
  return absolute;
}
async function regular(path,limit){const stat=await lstat(path);if(!stat.isFile()||stat.isSymbolicLink()||stat.size>limit)throw new PublicError('Arquivo exportado invalido');return readFile(path,'utf8');}
export async function launchDesktop(tool,target){
  if(!['open-plan','open-folder','open-panel'].includes(tool)||typeof target!=='string'||target.includes('"'))throw new PublicError('Aplicativo fora do escopo');
  const script=fileURLToPath(new URL('./open-app.ps1',import.meta.url));
  await promisify(execFile)('powershell.exe',['-NoProfile','-NonInteractive','-File',script,'-Action',tool,'-Target',target],{windowsHide:true,env:childEnvironment(),timeout:10000,maxBuffer:8192});
}
export function controlDirectory(root){
  const profile=process.env.LOCALAPPDATA||join(homedir(),'AppData','Local');
  return join(profile,'LLM-HX','controls',createHash('sha256').update(resolve(root).toLowerCase()).digest('hex'));
}
export async function prepareWindowsControl(root){
  const path=await directory(controlDirectory(root),true);
  const script=fileURLToPath(new URL('./control-key.ps1',import.meta.url));
  const {stdout}=await promisify(execFile)('powershell.exe',['-NoProfile','-NonInteractive','-File',script,'-Directory',path],{windowsHide:true,env:childEnvironment(),timeout:15000,maxBuffer:8192});
  const {key}=JSON.parse(stdout.replace(/^\uFEFF/,''));if(!/^[a-f0-9]{64}$/.test(key))throw new PublicError('Chave Windows invalida');return key;
}
export class WindowsService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',projects=new ProjectService(),launcher=launchDesktop,platform=process.platform}={}){Object.assign(this,{root,projects,launcher,platform});}
  async folder(project,id,create=false){
    if(!projectName(project)||(id!==undefined&&!exportId(id)))throw new PublicError('Escopo Windows invalido');
    return directory(join(this.root,'HX-workspaces',project,...(id?[id]:[])),create);
  }
  async list(project){
    let path;try{path=await this.folder(project);}catch(error){if(error.code==='ENOENT')return {exports:[]};throw error;}
    const exports=[];
    for(const item of await readdir(path,{withFileTypes:true})){
      if(!item.isDirectory()||!exportId(item.name))continue;
      try{const folder=await this.folder(project,item.name);const record=JSON.parse(await regular(join(folder,'export.json'),8192));
        if(record.id===item.name&&record.project===project)exports.push(record);
      }catch{}
    }
    return {exports:exports.sort((a,b)=>String(b.createdAt).localeCompare(String(a.createdAt))).slice(0,30)};
  }
  async event(project,id,tool,result){
    const path=await directory(join(this.root,'HX-state','windows'),true);
    try{const stat=await lstat(join(path,'events.jsonl'));if(!stat.isFile()||stat.isSymbolicLink()||stat.size>8*1024*1024)throw new PublicError('Registro Windows requer revisao');}catch(error){if(error.code!=='ENOENT')throw error;}
    await appendFile(join(path,'events.jsonl'),JSON.stringify({at:new Date().toISOString(),project,id,tool,result})+'\n',{flag:'a'});
  }
  async run(input){
    const {project,id,tool,allow}=input||{};
    if(allow!==true||!projectName(project)||!['export-documents','open-folder','open-plan'].includes(tool))throw new PublicError('Autorize a ferramenta e o projeto Windows');
    if(tool==='export-documents'){
      const detail=await this.projects.detail(project),newId=randomBytes(16).toString('hex');
      const folder=await this.folder(project,undefined,true);const output=join(folder,newId);await mkdir(output);
      const record={id:newId,project,createdAt:new Date().toISOString(),files:[],approval:{tool,scope:'project-documents'}};
      await this.event(project,newId,tool,'approved');
      try{
        for(const name of documents){
          const doc=detail.documents[name];if(!doc||doc.missing)continue;
          if(doc.truncated||typeof doc.text!=='string'||Buffer.byteLength(doc.text)>256*1024)throw new PublicError('Documento incompleto; exportacao interrompida');
          await writeFile(join(output,name),doc.text,{flag:'wx'});
          record.files.push({name,bytes:Buffer.byteLength(doc.text),sha256:createHash('sha256').update(doc.text).digest('hex')});
        }
        await writeFile(join(output,'export.json'),JSON.stringify(record,null,2),{flag:'wx'});
        await this.event(project,newId,tool,'completed');return record;
      }catch(error){await this.event(project,newId,tool,'error');throw error;}
    }
    if(!exportId(id)||this.platform!=='win32')throw new PublicError('Exportacao Windows invalida');
    const folder=await this.folder(project,id),record=JSON.parse(await regular(join(folder,'export.json'),8192));
    if(record.id!==id||record.project!==project)throw new PublicError('Exportacao nao corresponde ao projeto');
    const target=tool==='open-plan'?join(folder,'PLAN.md'):folder;
    if(tool==='open-plan')await regular(target,256*1024);
    await this.event(project,id,tool,'approved');
    try{await this.launcher(tool,target);await this.event(project,id,tool,'requested');return {requested:true,tool,project,id};}
    catch(error){await this.event(project,id,tool,'error');throw error;}
  }
}
