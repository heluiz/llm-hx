import { readFile, lstat } from 'node:fs/promises';
import { join } from 'node:path';

const finite = value => typeof value==='number' && Number.isFinite(value) ? value : null;
const text = value => typeof value==='string'?value.slice(0,160):null;
async function boundedJson(path) {
  const stat=await lstat(path);
  if(!stat.isFile()||stat.isSymbolicLink()||stat.size>4*1024*1024)throw Error('Invalid report');
  return JSON.parse((await readFile(path,'utf8')).replace(/^\uFEFF/,''));
}
export async function evaluationView({root=process.env.LLMHX_ROOT||'C:\\LLM',data=process.env.LLMHX_EVALUATIONS||join(root,'HX-state','evaluations')}={}) {
  let reportPath=join(data,'latest.json');
  try{
    const lock=await boundedJson(join(root,'.hx-supervisor.lock'));
    if(lock.purpose==='evaluation' && /^\d{4}-\d{2}-\d{2}T[\dTZ-]+$/.test(lock.runId))reportPath=join(data,lock.runId,'summary.json');
  }catch{}
  let report;
  try{report=await boundedJson(reportPath);}catch(error){return {available:false,unavailable:error.code!=='ENOENT',models:[]};}
  if(!Array.isArray(report.models))return {available:false,unavailable:true,models:[]};
  return {available:true,runId:text(report.runId),suite:text(report.suite),status:text(report.status),startedAt:text(report.startedAt),finishedAt:text(report.finishedAt),
    models:report.models.slice(0,100).filter(model=>model&&typeof model==='object').map(model=>{
      const cases=Array.isArray(model.cases)?model.cases:[];
      const rates=cases.map(c=>finite(c.decodeTokensPerSecond)).filter(n=>n!==null&&n>=0).sort((a,b)=>a-b);
      const resources=model.resources||{};
      const assessed=cases.filter(c=>!c.error).length;
      return {id:text(model.id),status:text(model.status),passed:assessed?finite(model.passed):null,assessed,total:finite(model.total),loadMs:finite(model.loadMs),
        medianDecodeTokensPerSecond:rates.length ? rates.length%2?rates[Math.floor(rates.length/2)]:(rates[rates.length/2-1]+rates[rates.length/2])/2:null,
        resources:{samples:finite(resources.samples),processPeakRamMiB:finite(resources.processPeakRamMiB),gpuPeakUsedMiB:finite(resources.gpuPeakUsedMiB),minFreeRamMiB:finite(resources.minFreeRamMiB)},
        categories:Object.fromEntries(['reasoning','programming-static','tool-calling'].map(category=>[category,{passed:cases.filter(c=>c.category===category&&!c.error&&c.passed===true).length,total:cases.filter(c=>c.category===category&&!c.error).length}]))};
    })};
}
