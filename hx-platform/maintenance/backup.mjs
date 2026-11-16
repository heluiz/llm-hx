import {PublicError} from '../errors.mjs';
import {readFile,writeFile,mkdir,readdir,lstat} from 'node:fs/promises';
import {join} from 'node:path';
import {gzip,gunzip} from 'node:zlib';
import {promisify} from 'node:util';
import {createHash,randomBytes} from 'node:crypto';
import {controlDirectory} from '../windows/service.mjs';
import {atomicJson,acquireLease} from '../evaluation/session.mjs';
const zip=promisify(gzip),unzip=promisify(gunzip),idPattern=/^[a-f0-9]{32}$/;
const digest=bytes=>createHash('sha256').update(bytes).digest('hex');
const known=(area,path)=>area==='state'&&(/^(chat\/[a-f0-9]{32}\/conversation|developer\/[a-f0-9]{32}\/job|security\/[a-f0-9]{32}|research\/[a-f0-9]{32}|learning\/progress|evaluations\/(?:latest|quality-latest))\.json$/.test(path))||area==='private'&&/^(terminal\/[a-f0-9]{32}\/job|(?:network|web-audit)\/[a-f0-9]{32}|network\/[a-f0-9]{32}\.before-cve-[0-9]{1,16}|tool-policies\/[a-z0-9][a-z0-9_-]{0,63})\.json$/.test(path);
export class BackupService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',privateRoot=controlDirectory(root),data=join(privateRoot,'backups'),lease=()=>acquireLease(root,{purpose:'state-backup'})}={}){Object.assign(this,{root,privateRoot,data,lease});this.active=false;}
  async entries(){
    const entries=[];let total=0;
    for(const [area,base,folders] of [['state',join(this.root,'HX-state'),['chat','developer','security','research','learning','evaluations']],['private',this.privateRoot,['terminal','network','web-audit','tool-policies']]]){
      async function visit(path,relative,depth){
        let info;try{info=await lstat(path);}catch(error){if(error.code==='ENOENT')return;throw error;}
        if(info.isSymbolicLink())throw new PublicError('Backup recusa links');
        if(info.isDirectory()){if(depth>2)return;for(const name of await readdir(path))await visit(join(path,name),relative+'/'+name,depth+1);return;}
        if(!known(area,relative))return;if(!info.isFile()||info.size>4*1024*1024||entries.length>=1000||(total+=info.size)>32*1024*1024)throw new PublicError('Limite do backup de estado atingido');
        const bytes=await readFile(path);JSON.parse(bytes.toString('utf8').replace(/^\uFEFF/,''));entries.push({area,path:relative,bytes:bytes.length,sha256:digest(bytes),content:bytes.toString('base64')});
      }
      for(const folder of folders)await visit(join(base,folder),folder,0);
    }
    return entries;
  }
  async create(input){
    if(input?.allowBackup!==true||this.active)throw new PublicError('Autorize o backup privado');this.active=true;
    let release;try{
      release=await this.lease();
      const id=randomBytes(16).toString('hex'),entries=await this.entries(),archive={schema:'hx-panel-state-v1',id,createdAt:new Date().toISOString(),entries};
      const bytes=await zip(Buffer.from(JSON.stringify(archive)));await mkdir(this.data,{recursive:true});await writeFile(join(this.data,id+'.hx.gz'),bytes,{flag:'wx'});
      const record={id,createdAt:archive.createdAt,files:entries.length,bytes:bytes.length,sha256:digest(bytes),scope:'Estado JSON do painel. Exclui pesos, projetos WSL, exportacoes Windows, discos de VM, chaves e credenciais.'};await atomicJson(join(this.data,id+'.json'),record);return record;
    }finally{try{if(release)await release();}finally{this.active=false;}}
  }
  async load(id){if(typeof id!=='string'||!idPattern.test(id))throw new PublicError('Backup invalido');const path=join(this.data,id+'.json'),info=await lstat(path);if(!info.isFile()||info.isSymbolicLink()||info.size>4096)throw new PublicError('Manifesto invalido');const record=JSON.parse(await readFile(path,'utf8'));if(record.id!==id)throw new PublicError('Manifesto invalido');return record;}
  async list(){let files;try{files=await readdir(this.data);}catch(error){if(error.code==='ENOENT')return {backups:[]};throw error;}const backups=[];for(const file of files.filter(name=>/^[a-f0-9]{32}\.json$/.test(name))){try{backups.push(await this.load(file.slice(0,-5)));}catch{}}return {backups:backups.sort((a,b)=>b.createdAt.localeCompare(a.createdAt)).slice(0,30)};}
  async check(input){
    if(input?.allowRestoreTest!==true||this.active)throw new PublicError('Autorize o teste em nova pasta');const metadata=await this.load(input.id);this.active=true;
    try{
      const path=join(this.data,input.id+'.hx.gz'),info=await lstat(path);if(!info.isFile()||info.isSymbolicLink()||info.size>40*1024*1024)throw new PublicError('Arquivo invalido');const bytes=await readFile(path);if(digest(bytes)!==metadata.sha256)throw new PublicError('Integridade do arquivo nao confere');
      const archive=JSON.parse((await unzip(bytes,{maxOutputLength:48*1024*1024})).toString('utf8'));if(archive.schema!=='hx-panel-state-v1'||archive.id!==input.id||!Array.isArray(archive.entries)||archive.entries.length>1000||archive.entries.length!==metadata.files)throw new PublicError('Conteudo invalido');
      const seen=new Set(),validated=[];let size=0;
      for(const entry of archive.entries){
        const key=entry.area+'/'+entry.path;
        if(typeof entry.path!=='string'||!known(entry.area,entry.path)||seen.has(key)||typeof entry.content!=='string'||entry.content.length>6*1024*1024)throw new PublicError('Caminho ou conteudo fora do escopo');seen.add(key);
        const content=Buffer.from(entry.content,'base64');if(content.length!==entry.bytes||digest(content)!==entry.sha256||(size+=content.length)>32*1024*1024)throw new PublicError('Conteudo danificado');JSON.parse(content.toString('utf8').replace(/^\uFEFF/,''));validated.push({...entry,content});
      }
      const test=randomBytes(16).toString('hex'),folder=join(this.data,'restore-tests',test);await mkdir(folder,{recursive:true});
      for(const entry of validated){const destination=join(folder,entry.area,...entry.path.split('/'));await mkdir(join(destination,'..'),{recursive:true});await writeFile(destination,entry.content,{flag:'wx'});if(digest(await readFile(destination))!==entry.sha256)throw new PublicError('Restauracao nao confere');}
      const result={id:metadata.id,test,files:validated.length,checkedAt:new Date().toISOString(),status:'verified',scope:'Restaurado e conferido em nova pasta privada. Estado ativo nao foi sobrescrito; nenhum comando foi executado.'};await atomicJson(join(this.data,metadata.id+'.restore.json'),result);return result;
    }finally{this.active=false;}
  }
}
