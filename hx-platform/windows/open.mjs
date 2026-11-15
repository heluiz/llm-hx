import {readFile,lstat} from 'node:fs/promises';
import {join} from 'node:path';
import {controlDirectory,launchDesktop} from './service.mjs';
import {setTimeout as delay} from 'node:timers/promises';
try{
  const root=process.env.LLMHX_ROOT||'C:\\LLM',port=Number(process.env.LLMHX_PORT||8077);
  if(process.platform!=='win32'||!Number.isInteger(port)||port<1024||port>65535)throw Error();
  let ready=false;
  for(let attempt=0;attempt<40;attempt++){
    try{const health=await fetch(`http://127.0.0.1:${port}/api/health`,{redirect:'error',signal:AbortSignal.timeout(1000)});if(health.ok&&(await health.json()).controlsReady){ready=true;break;}}catch{}
    await delay(250);
  }
  if(!ready)throw Error();
  const path=join(controlDirectory(root),'control-key.txt'),stat=await lstat(path);
  if(!stat.isFile()||stat.isSymbolicLink()||stat.size>128)throw Error();
  const key=(await readFile(path,'utf8')).trim();if(!/^[a-f0-9]{64}$/.test(key))throw Error();
  await launchDesktop('open-panel',`http://127.0.0.1:${port}/#windows-key=${key}`);
}catch{console.error('Nao foi possivel abrir os controles Windows. Inicie ABRIR-PAINEL.bat primeiro e tente novamente.');process.exitCode=1;}
