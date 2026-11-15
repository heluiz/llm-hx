import {readFile,lstat} from 'node:fs/promises';
import {join} from 'node:path';
import {pathToFileURL,fileURLToPath} from 'node:url';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {childEnvironment} from '../evaluation/session.mjs';
import {controlDirectory,launchDesktop} from './service.mjs';
import {setTimeout as delay} from 'node:timers/promises';
export function isPanelHealth(value){return value?.status==='ok'&&value.mode==='local-chat'&&typeof value.controlsReady==='boolean'&&/^0\.\d+\.\d+$/.test(value.version);}
export async function openPanel({root=process.env.LLMHX_ROOT||'C:\\LLM',port=Number(process.env.LLMHX_PORT||8077),platform=process.platform,launch=launchDesktop}={}){
  if(platform!=='win32'||!Number.isInteger(port)||port<1024||port>65535)throw Error('Porta ou plataforma invalida');
  let ready=false;
  for(let attempt=0;attempt<40;attempt++){
    try{const response=await fetch(`http://127.0.0.1:${port}/api/health`,{redirect:'error',signal:AbortSignal.timeout(1000)});if(response.ok){const health=await response.json();if(!isPanelHealth(health))throw Error('Outra aplicacao nesta porta');if(health.controlsReady){ready=true;break;}}}catch{}
    await delay(250);
  }
  if(!ready)throw Error('Painel indisponivel');
  const identityPath=join(controlDirectory(root),'panel-instance.json'),identityStat=await lstat(identityPath);if(!identityStat.isFile()||identityStat.isSymbolicLink()||identityStat.size>4096)throw Error('Identidade indisponivel');
  const identity=JSON.parse(await readFile(identityPath,'utf8'));if(identity.port!==port||!Number.isInteger(identity.pid)||identity.pid<1||!Number.isFinite(identity.startedMs))throw Error('Identidade invalida');
  await promisify(execFile)('powershell.exe',['-NoProfile','-NonInteractive','-File',fileURLToPath(new URL('./panel-identity.ps1',import.meta.url)),'-Port',String(port),'-OwnerPid',String(identity.pid),'-StartedMs',String(identity.startedMs)],{windowsHide:true,env:childEnvironment(),timeout:10000,maxBuffer:4096});
  const path=join(controlDirectory(root),'control-key.txt'),stat=await lstat(path);if(!stat.isFile()||stat.isSymbolicLink()||stat.size>128)throw Error('Chave indisponivel');
  const key=(await readFile(path,'utf8')).trim();if(!/^[a-f0-9]{64}$/.test(key))throw Error('Chave invalida');
  const base=`http://127.0.0.1:${port}`,session=await fetch(base+'/api/session',{signal:AbortSignal.timeout(2000),redirect:'error'}),{token}=await session.json();
  const access=await fetch(base+'/api/settings',{headers:{'X-HX-Session':token,'X-HX-Windows':key},redirect:'error',signal:AbortSignal.timeout(5000)});if(!access.ok)throw Error('Chave nao corresponde a instancia');
  await launch('open-panel',base+'/#windows-key='+key);
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){try{await openPanel();}catch{console.error('Nao foi possivel abrir o acesso privado. Inicie ABRIR-PAINEL.bat ou confira a instancia e tente novamente.');process.exitCode=1;}}
