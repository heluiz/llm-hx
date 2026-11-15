import http from 'node:http';
import {once} from 'node:events';
import {mkdir,readFile,unlink} from 'node:fs/promises';
import {join} from 'node:path';
import {pathToFileURL as fileUrl} from 'node:url';
import {randomBytes} from 'node:crypto';
import {inventory} from '../state.mjs';
import {ProjectService} from '../developer/projects.mjs';
import {ModelSession,acquireLease,atomicJson} from './session.mjs';
import {loadConfig} from './config.mjs';
import {codeCases,codeInputs,expectedValues,gradeExecution} from './code-cases.mjs';
export async function runCodeEvaluation(ids=process.argv.slice(2)){
  const root=process.env.LLMHX_ROOT||'C:\\LLM',{models}=await inventory(root);if(!ids.length||ids.some(id=>id!=='--all'&&!models.some(model=>model.id===id))||ids.includes('--all')&&ids.length!==1)throw Error('Informe um modelo ou --all');const selected=ids.includes('--all')?models:models.filter(model=>ids.includes(model.id));
  const checkerSource=await readFile(new URL('./code-check.py',import.meta.url),'utf8'),sandboxSource=await readFile(new URL('../terminal/runner.py',import.meta.url),'utf8'),projects=new ProjectService(),key=randomBytes(32).toString('hex'),config=await loadConfig();
  const health=http.createServer((req,res)=>{if(req.url==='/api/terminal/heartbeat'&&req.headers.authorization==='Bearer '+key)res.writeHead(200).end();else res.writeHead(403).end();});health.listen(0,'127.0.0.1');await once(health,'listening');const endpoint=`http://127.0.0.1:${health.address().port}/api/terminal/heartbeat`;
  const controller=new AbortController();for(const signal of ['SIGINT','SIGTERM'])process.once(signal,()=>controller.abort());
  const runId=new Date().toISOString().replace(/[:.]/g,'-')+'-code',data=process.env.LLMHX_EVALUATIONS||join(root,'HX-state','evaluations'),directory=join(data,runId);let release;
  const cancelPath=join(root,'.hx-supervisor.cancel');let checkingCancel=false;const cancelTimer=setInterval(async()=>{if(checkingCancel)return;checkingCancel=true;try{if((await readFile(cancelPath,'utf8')).trim()===runId)controller.abort();}catch{}finally{checkingCancel=false;}},250);
  const report={runId,suite:'hx-code-v1',status:'running',startedAt:new Date().toISOString(),parameters:{context:4096,temperature:0.2,seeds:[42,43,44],maxTokens:768,cases:2,hiddenInputsPerCase:50,cpuSeconds:2,addressSpaceMiB:256,processes:1,wallSeconds:5,network:false},models:[],limitations:['Dois algoritmos sinteticos; nao representam projetos complexos ou seguranca geral.','Mesmos casos por modelo, tres sementes; respostas executadas em sandbox offline sem dados de projetos.','A sandbox compartilha o kernel WSL; nao serve para malware.']};
  try{
    release=await acquireLease(root,{purpose:'code-evaluation',runId});await mkdir(directory,{recursive:true});
    for(const model of selected){
      controller.signal.throwIfAborted();const record={id:model.id,status:'running',cases:[]};report.models.push(record);await atomicJson(join(directory,'summary.json'),report);let session;
      try{
        session=new ModelSession({root,model,config,context:4096,signal:controller.signal,lease:release,directory:join(directory,model.id)});await session.start();
        for(const seed of [42,43,44])for(const item of codeCases){
          controller.signal.throwIfAborted();const started=Date.now();let outcome={id:item.id,seed,passed:false};
          try{
            const response=await session.request({model:model.id,temperature:0.2,seed,max_tokens:768,messages:[{role:'user',content:item.prompt}]});
            const code=String(response.choices?.[0]?.message?.content||'').trim().replace(/^```(?:python)?\s*/i,'').replace(/\s*```$/,'');
            outcome={...outcome,completionTokens:response.usage?.completion_tokens??null,decodeTokensPerSecond:response.timings?.predicted_per_second??null,finishReason:response.choices?.[0]?.finish_reason??null};
            if(!code||Buffer.byteLength(code)>8192)outcome={...outcome,assessed:true,failure:'invalid-code-response'};
            else {
              const inputs=codeInputs(item),execution=await projects.call({action:'code-check',id:randomBytes(16).toString('hex'),code,function:item.function,inputs,endpoint,token:key,checkerSource,sandboxSource});
              outcome={...outcome,assessed:true,passed:gradeExecution(execution,expectedValues(item,inputs)),code,execution};
            }
          }catch(error){outcome.error=String(error.message).slice(0,160);outcome.assessed=false;}
          record.cases.push({...outcome,elapsedMs:Date.now()-started});await atomicJson(join(directory,'summary.json'),report);console.log(JSON.stringify({model:model.id,case:item.id,seed,passed:outcome.passed}));
        }
        record.status=record.cases.every(item=>item.assessed)?'completed':'partial';
      }catch(error){record.status=controller.signal.aborted?'cancelled':'error';record.error=String(error.message).slice(0,160);}
      finally{if(session){await session.stop();record.resources=session.resources;}}
      record.passed=record.cases.filter(item=>item.passed).length;record.total=6;await atomicJson(join(directory,'summary.json'),report);
      controller.signal.throwIfAborted();
    }
    report.status=report.models.every(model=>model.status==='completed')?'completed':'partial';
  }catch(error){report.status=controller.signal.aborted?'cancelled':'error';report.error=String(error.message).slice(0,160);throw error;}
  finally{clearInterval(cancelTimer);report.finishedAt=new Date().toISOString();try{if(release){await atomicJson(join(directory,'summary.json'),report);await atomicJson(join(data,'quality-latest.json'),report);}}finally{try{try{if((await readFile(cancelPath,'utf8')).trim()===runId)await unlink(cancelPath);}catch{}if(release)await release();}finally{health.closeAllConnections();await new Promise(resolve=>health.close(resolve));}}}
  return report;
}
if(process.argv[1]&&import.meta.url===fileUrl(process.argv[1]).href)runCodeEvaluation().then(report=>console.log(JSON.stringify({runId:report.runId,status:report.status,models:report.models.map(({id,passed,total,status})=>({id,passed,total,status}))}))).catch(error=>{console.error(error.message);process.exitCode=1;});
