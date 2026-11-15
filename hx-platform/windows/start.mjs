import {spawn} from 'node:child_process';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {childEnvironment} from '../evaluation/session.mjs';
import {isPanelHealth,openPanel} from './open.mjs';
export async function probePanel(port){
  let response;try{response=await fetch(`http://127.0.0.1:${port}/api/health`,{redirect:'error',signal:AbortSignal.timeout(1500)});}catch(error){if(error.cause?.code==='ECONNREFUSED')return false;throw Error('Nao foi possivel conferir a porta do painel');}
  let health;try{health=await response.json();}catch{throw Error('Porta ocupada por outro servico');}if(!response.ok||!isPanelHealth(health))throw Error('Porta ocupada por outro servico');return true;
}
export function spawnPanel({root,port,kit}){
  const env={...childEnvironment(),LLMHX_ROOT:root,LLMHX_PORT:String(port),...(kit?{LLMHX_KIT:kit}:{})},child=spawn(process.execPath,[fileURLToPath(new URL('../server.mjs',import.meta.url))],{env,windowsHide:true,stdio:['inherit','inherit','inherit','ipc']});
  const done=new Promise(resolve=>child.once('exit',code=>resolve(code))),ready=new Promise((resolve,reject)=>{child.once('error',reject);child.once('exit',()=>reject(Error('Painel terminou antes de ficar pronto')));child.on('message',message=>{if(message?.event==='hx-ready')resolve('started');if(message?.event==='hx-listen-error'){if(message.code==='EADDRINUSE')resolve('in-use');else reject(Error('Nao foi possivel iniciar o painel'));}});});return {ready,done,stop:()=>child.kill()};
}
export async function startOrOpenPanel({root=process.env.LLMHX_ROOT||'C:\\LLM',port=Number(process.env.LLMHX_PORT||8077),kit=process.env.LLMHX_KIT,probe=probePanel,start=spawnPanel,open=openPanel}={}){
  if(!Number.isInteger(port)||port<1024||port>65535)throw Error('Porta invalida');
  if(await probe(port)){await open({root,port});return;}
  const child=start({root,port,kit}),state=await child.ready;await open({root,port});if(state!=='in-use')await child.done;
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){try{if(process.platform!=='win32')throw Error('Windows necessario');await startOrOpenPanel();}catch{console.error('Nao foi possivel abrir o painel. Confira a porta, o Node.js e a instancia local.');process.exitCode=1;}}
