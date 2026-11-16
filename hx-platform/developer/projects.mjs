import {PublicError} from '../errors.mjs';
import {spawn} from 'node:child_process';
import {readFile} from 'node:fs/promises';
import {loadConfig} from '../evaluation/config.mjs';

export function bridgeFailure(message){
  const safe=['Nome de projeto invalido','Projeto nao encontrado','Projeto ocupado ou ausente','Projeto contem socket ou hard link; revise antes de executar','OpenCode local indisponivel','Isolamento do Developer indisponivel','Isolamento do Developer obrigatorio'];
  if(safe.includes(message))return new PublicError(message);
  return new PublicError(typeof message==='string'&&/^\[Errno 17\]/.test(message)?'Ja existe um projeto com esse nome. Escolha outro.':'Nao foi possivel consultar o projeto no WSL. Confira se AgenteHX esta instalado e disponivel.');
}
export function validateProject(input){
  if(!input||typeof input.name!=='string'||!/^[a-z0-9][a-z0-9_-]{0,63}$/.test(input.name))throw new PublicError('Nome de projeto invalido');
  if(typeof input.description!=='string'||!input.description.trim()||input.description.length>8000)throw new PublicError('Descricao invalida');
  if(!Array.isArray(input.tasks)||input.tasks.length<1||input.tasks.length>20||input.tasks.some(task=>typeof task!=='string'||!task.trim()||task.length>300||/[\r\n]/.test(task)))throw new PublicError('Tarefas invalidas');
  return {name:input.name,description:input.description,tasks:input.tasks};
}
export class ProjectService {
  constructor({config=loadConfig,invoke}={}){Object.assign(this,{config,invoke});this.pending=null;this.cache=null;this.expires=0;}
  async call(request,{onEvent}={}){
    if(this.invoke)return this.invoke(request,{onEvent});
    const config=await this.config();
    if(typeof config.distro!=='string'||!/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$/.test(config.distro))throw new PublicError('Distro invalida');
    const source=await readFile(new URL('./bridge.py',import.meta.url),'utf8');
    return new Promise((resolve,reject)=>{
      const child=spawn('wsl.exe',['-d',config.distro,'-u','agente','--cd','~','--exec','python3','-I','-c',source],{windowsHide:true,env:{...process.env,WSL_UTF8:'1'},stdio:['pipe','pipe','pipe']});
      let stdout='',stderr='',size=0,response;const timeout=request.action==='run'?((request.minutes||3)*60+120)*(request.rounds||1)*1000:request.action==='terminal-run'?(request.seconds+30)*1000:20000;
      child.stdout.setEncoding('utf8');child.stderr.setEncoding('utf8');
      const timer=setTimeout(()=>{child.kill();reject(Error('WSL nao respondeu no prazo'));},timeout);
      child.stdin.on('error',()=>{});
      child.stdout.on('data',chunk=>{size+=Buffer.byteLength(chunk);if(size>2*1024*1024){child.kill();reject(Error('Resposta WSL excessiva'));return;}stdout+=chunk;
        if(onEvent){let end;while((end=stdout.indexOf('\n'))>=0){const line=stdout.slice(0,end);stdout=stdout.slice(end+1);try{const item=JSON.parse(line.replace(/^\uFEFF/,''));if(item.event)onEvent(item);else response=item;}catch{child.kill();reject(Error('Resposta WSL invalida'));}}}
      });
      child.stderr.on('data',chunk=>{if(stderr.length<2000)stderr+=chunk;});
      child.once('error',error=>{clearTimeout(timer);reject(error);});
      child.once('close',()=>{clearTimeout(timer);try{response??=JSON.parse(stdout.replace(/^\uFEFF/,'').trim());if(!response.ok)throw bridgeFailure(response.error);resolve(response.result);}catch(error){reject(error instanceof PublicError?error:new PublicError('Nao foi possivel consultar o projeto no WSL. Confira se AgenteHX esta instalado e disponivel.'));}});
      child.stdin.end(JSON.stringify(request));
    });
  }
  async list(){
    if(this.cache&&Date.now()<this.expires)return this.cache;
    if(this.pending)return this.pending;
    this.pending=this.call({action:'list'}).then(value=>{this.cache=value;this.expires=Date.now()+5000;return value;});
    try{return await this.pending;}finally{this.pending=null;}
  }
  detail(name){if(!/^[a-z0-9][a-z0-9_-]{0,63}$/.test(name))throw new PublicError('Projeto invalido');return this.call({action:'detail',name});}
  async create(input){const result=await this.call({action:'create',...validateProject(input)});this.cache=null;return result;}
}
