import {readFile} from 'node:fs/promises';
import {spawn} from 'node:child_process';
const runner=await readFile(new URL('../terminal/runner.py',import.meta.url),'utf8'),tests=await readFile(new URL('../terminal/runner_test.py',import.meta.url),'utf8');
const child=spawn('wsl.exe',['-d','AgenteHX','-u','agente','--exec','python3','-I','-c',"import json,sys; payload=json.load(sys.stdin); exec(compile(payload['tests'],'<hx-terminal-tests>','exec'))"],{windowsHide:true,env:{...process.env,WSL_UTF8:'1'},stdio:['pipe','inherit','inherit']});
const timer=setTimeout(()=>child.kill(),45000);child.stdin.end(JSON.stringify({runner,tests}));
child.once('exit',code=>{clearTimeout(timer);process.exitCode=code||0;});child.once('error',()=>{clearTimeout(timer);process.exitCode=1;});
