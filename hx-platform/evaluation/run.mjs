import { mkdir, readFile, unlink } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { inventory } from '../state.mjs';
import { cases, bodyFor, grade } from './cases.mjs';
import { acquireLease, atomicJson, ModelSession } from './session.mjs';
import { tradingPause } from './policy.mjs';
import { loadConfig } from './config.mjs';

export async function evaluateSession(session, model, signal) {
  const results=[];
  for(const item of cases) {
    signal?.throwIfAborted();
    const start=Date.now();
    try {
      const response=await session.request(bodyFor(item,model.id));
      const elapsedMs=Date.now()-start;
      const message=response.choices?.[0]?.message;
      results.push({id:item.id,category:item.category,passed:grade(item,message),elapsedMs,
        completionTokens:response.usage?.completion_tokens??null,
        decodeTokensPerSecond:response.timings?.predicted_per_second??null,
        finishReason:response.choices?.[0]?.finish_reason??null,message});
    }catch(error) {
      signal?.throwIfAborted();
      results.push({id:item.id,category:item.category,passed:false,elapsedMs:Date.now()-start,error:String(error.message).slice(0,200)});
    }
  }
  return results;
}

export async function run({ids=process.argv.slice(2),root=process.env.LLMHX_ROOT||'C:\\LLM',data=process.env.LLMHX_EVALUATIONS||join(root,'HX-state','evaluations'),signal}={}) {
  const {models,warnings}=await inventory(root);
  if(warnings.length)throw Error(warnings.join('; '));
  if(!models.length)throw Error('Nenhum modelo encontrado');
  if(ids.some(id=>id!=='--all'&&!models.some(model=>model.id===id)))throw Error('Modelo desconhecido');
  if(ids.includes('--all')&&ids.length!==1)throw Error('Use --all sozinho');
  if(!ids.length)throw Error('Informe um modelo ou --all');
  const selected=ids.includes('--all')?models:models.filter(m=>ids.includes(m.id));
  const config=await loadConfig();
  if(tradingPause(config))throw Error('Pausa do pregao ativa');
  const runId=new Date().toISOString().replace(/[:.]/g,'-');
  const release=await acquireLease(root,{purpose:'evaluation',runId});
  const cancellation=new AbortController();
  signal=signal?AbortSignal.any([signal,cancellation.signal]):cancellation.signal;
  const cancelPath=join(root,'.hx-supervisor.cancel');
  let checkingCancel=false;
  const cancelTimer=setInterval(async()=>{
    if(checkingCancel)return;checkingCancel=true;
    try{if((await readFile(cancelPath,'utf8')).trim()===runId)cancellation.abort(Error('Interrompido pelo operador'));}catch{}finally{checkingCancel=false;}
  },250);
  const summary={schemaVersion:1,runId,startedAt:new Date().toISOString(),status:'running',suite:'hx-smoke-v1',
    parameters:{context:4096,temperature:0,seed:42,maxTokens:384,reasoning:'off',threads:8,fitTargetMiB:768,ubatch:512,cache:'q8_0',loadMode:'none'},
    limitations:['Seis casos sinteticos; nao representam qualidade geral.','Programacao avaliada estaticamente; codigo gerado nao e executado.','Picos de memoria sao maximos amostrados; VRAM inclui toda a GPU.','Lancar programas legados durante a avaliacao ainda pode disputar a GPU.'],models:[]};
  const runDir=join(data,runId);
  try {
    await mkdir(runDir,{recursive:true});
    await atomicJson(join(runDir,'summary.json'),summary);
    for(const model of selected) {
      signal?.throwIfAborted();
      if(tradingPause(config))throw Error('Pausa do pregao ativa');
      console.log(`Avaliando ${model.id}...`);
      const session=new ModelSession({root,model,config,signal,lease:release,directory:join(runDir,model.id)});
      const result={id:model.id,file:model.file,bytes:model.bytes,status:'running',cases:[]};
      summary.models.push(result);
      await atomicJson(join(runDir,'summary.json'),summary);
      try {
        await session.start();result.loadMs=session.loadMs;
        result.cases=await evaluateSession(session,model,signal);
        result.status=result.cases.some(c=>c.error)?'partial':'completed';
      } catch(error) {
        result.status=signal?.aborted?'cancelled':'error';result.error=String(error.message).slice(0,200);
      } finally {
        await session.stop();result.resources=session.resources;
      }
      result.assessed=result.cases.filter(c=>!c.error).length;
      result.passed=result.assessed?result.cases.filter(c=>c.passed).length:null;result.total=cases.length;
      await atomicJson(join(runDir,model.id,'results.json'),result);
      await atomicJson(join(runDir,'summary.json'),summary);
      console.log(`${model.id}: ${result.passed}/${result.total}, ${result.status}`);
      signal?.throwIfAborted();
    }
    summary.status=summary.models.some(m=>m.status!=='completed')?'partial':'completed';
  } catch(error) {
    summary.status=signal?.aborted?'cancelled':'error';summary.error=String(error.message).slice(0,200);
    throw error;
  } finally {
    clearInterval(cancelTimer);
    summary.finishedAt=new Date().toISOString();
    try {await atomicJson(join(runDir,'summary.json'),summary);await atomicJson(join(data,'latest.json'),summary);}finally{
      try{if((await readFile(cancelPath,'utf8')).trim()===runId)await unlink(cancelPath);}catch{}
      await release();
    }
  }
  return summary;
}

if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  const controller=new AbortController();
  for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>controller.abort(Error('Interrompido pelo operador')));
  run({signal:controller.signal}).then(result=>{console.log(`Avaliacao ${result.status}: ${result.runId}`);if(result.status!=='completed')process.exitCode=1;}).catch(error=>{console.error(error.message);process.exitCode=1;});
}
