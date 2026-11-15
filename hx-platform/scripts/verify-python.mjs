import {readFile} from 'node:fs/promises';
import {spawn} from 'node:child_process';
const bridge=await readFile(new URL('../developer/bridge.py',import.meta.url),'utf8');
const scanner=await readFile(new URL('../security/scanner.py',import.meta.url),'utf8');
const tests=await readFile(new URL('../developer/bridge_test.py',import.meta.url),'utf8')+'\n'+await readFile(new URL('../tools/stdio_test.py',import.meta.url),'utf8');
const mcp=await readFile(new URL('../tools/stdio.py',import.meta.url),'utf8');
let loop;
for(const path of ['../../LLM_HX/9 - Sistema (nao mexer)/agente/wsl/bin/agente-loop.sh','../../9 - Sistema (nao mexer)/agente/wsl/bin/agente-loop.sh']){
  try{loop=await readFile(new URL(path,import.meta.url),'utf8');break;}catch(error){if(error.code!=='ENOENT')throw error;}
}
if(!loop)throw Error('Kit do agente nao encontrado');
const bootstrap="import json, sys; payload=json.load(sys.stdin); exec(compile(payload['tests'], '<hx-tests>', 'exec'))";
const child=spawn('wsl.exe',['-d','AgenteHX','-u','agente','--exec','python3','-I','-c',bootstrap],{windowsHide:true,env:{...process.env,WSL_UTF8:'1'},stdio:['pipe','inherit','inherit']});
const timer=setTimeout(()=>child.kill(),40000);child.stdin.end(JSON.stringify({bridge,scanner,tests,mcp,loop:loop.replace(/\r\n/g,'\n')}));
child.once('exit',code=>{clearTimeout(timer);process.exitCode=code||0;});child.once('error',()=>{clearTimeout(timer);process.exitCode=1;});
