import {spawn} from 'node:child_process';
import {readFile,readdir} from 'node:fs/promises';
import {once} from 'node:events';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {recoverRuntime,inspectProcess} from '../runtime/lease.mjs';
import {HistoryStore} from '../chat/history.mjs';

const root=process.env.LLMHX_ROOT||'C:\\LLM';
try{await readFile(join(root,'.hx-supervisor.lock'));throw Error('Existe uma sessao ativa ou pendente; teste cancelado');}catch(error){if(error.code!=='ENOENT')throw error;}
const child=spawn(process.execPath,[fileURLToPath(new URL('./crash-worker.mjs',import.meta.url))],{windowsHide:true,stdio:['ignore','pipe','pipe']});
const exited=once(child,'exit');let stderr='';child.stderr.on('data',chunk=>{stderr+=chunk;});
try{
  const ready=await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(Error('Tempo de preparacao excedido')),120000);let buffer='';
    child.stdout.on('data',chunk=>{buffer+=chunk;const lines=buffer.split('\n');buffer=lines.pop();for(const line of lines){try{const event=JSON.parse(line);if(event.ready){clearTimeout(timer);resolve(event);}}catch{}}});
    child.once('exit',()=>{clearTimeout(timer);reject(Error('Fixture encerrou antes do checkpoint: '+stderr.slice(-800)));});
  });
  const before=JSON.parse(await readFile(join(root,'.hx-supervisor.lock'),'utf8'));
  if(before.owner.pid!==child.pid||!before.child?.ticks)throw Error('Identidade da fixture nao confere');
  const snapshot=JSON.parse(await readFile(join(root,'HX-state','chat',ready.id,'conversation.json'),'utf8'));
  if(!snapshot.assistant)throw Error('Checkpoint parcial ainda nao foi salvo');
  // Terminate only this integration fixture's controller, not an existing service.
  child.kill();await exited;
  const runtime=await recoverRuntime(root);const history=new HistoryStore({root});await history.reconcile();
  const record=await history.load(ready.id);const model=await inspectProcess(before.child.pid);
  const backups=(await readdir(join(root,'HX-state','chat',ready.id))).filter(name=>name.startsWith('before-recovery-'));
  if(!runtime.recovered||record.status!=='interrupted'||!record.assistant||model.alive||!backups.length)throw Error('Recuperacao real incompleta');
  console.log(JSON.stringify({recovered:true,historyStatus:record.status,partialCharacters:record.assistant.length,modelStopped:!model.alive,backupPreserved:backups.length>0}));
}finally{
  if(child.exitCode===null&&child.signalCode===null){child.kill();await exited;await recoverRuntime(root);}
}
