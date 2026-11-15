import http from 'node:http';
import {once} from 'node:events';
import {readFile} from 'node:fs/promises';
import {randomBytes} from 'node:crypto';
import {ProjectService} from '../developer/projects.mjs';
import {codeCases,codeInputs,expectedValues,gradeExecution} from '../evaluation/code-cases.mjs';
const checkerSource=await readFile(new URL('../evaluation/code-check.py',import.meta.url),'utf8'),sandboxSource=await readFile(new URL('../terminal/runner.py',import.meta.url),'utf8'),token=randomBytes(32).toString('hex'),projects=new ProjectService();
const health=http.createServer((req,res)=>res.writeHead(req.headers.authorization==='Bearer '+token?200:403).end());health.listen(0,'127.0.0.1');await once(health,'listening');const endpoint=`http://127.0.0.1:${health.address().port}/api/terminal/heartbeat`;
async function check(code){const item=codeCases[0],inputs=codeInputs(item),result=await projects.call({action:'code-check',id:randomBytes(16).toString('hex'),code,function:item.function,inputs,endpoint,token,checkerSource,sandboxSource});return {result,passed:gradeExecution(result,expectedValues(item,inputs))};}
try{
  if(!(await check('from bisect import bisect_left\ndef lower_bound(xs,target): return bisect_left(xs,target)')).passed)throw Error('Correct program failed');
  for(const code of ['def lower_bound(xs,target): return 99','import os\nos.fork()','a=bytearray(300*1024*1024)','while True: pass','raise SystemExit(0)']){const {passed,result}=await check(code);if(passed)throw Error('Unsafe or incorrect program passed');console.log(JSON.stringify({rejected:true,code:result.code,reason:result.reason}));}
  console.log('Code sandbox: correctness, empty output, no child processes, memory and CPU limits passed');
}finally{health.closeAllConnections();await new Promise(resolve=>health.close(resolve));}
