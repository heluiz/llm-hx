import {loadConfig} from '../evaluation/config.mjs';
import {tradingPause} from '../evaluation/policy.mjs';

const states=new Set(['queued','loading','running','stopping','completed','checkpoint','cancelled','interrupted','blocked','skipped','error','timeout','output-limit']);
export async function activityView({history,developer,terminal,network,web}){
  const sources=[['chat','conversations',()=>history.list()],['developer','jobs',()=>developer.jobs()],['terminal','jobs',()=>terminal.jobs()],['network','reports',()=>network.list()]];
  if(web)sources.push(['web','reports',()=>web.list()]);
  const results=await Promise.allSettled(sources.map(([, ,read])=>Promise.resolve().then(read))),events=[],unavailable=[];
  for(const [index,result] of results.entries()){
    const [kind,key]=sources[index];
    if(result.status==='rejected'||!Array.isArray(result.value?.[key])){unavailable.push(kind);continue;}
    for(const record of result.value[key]){
      if(!record||typeof record!=='object')continue;
      const at=record.finishedAt||record.createdAt;
      if(!/^[a-f0-9]{32}$/.test(record.id)||!states.has(record.status)||typeof at!=='string'||!Number.isFinite(Date.parse(at)))continue;
      events.push({id:record.id,kind,status:record.status,at:new Date(at).toISOString(),project:typeof record.project==='string'&&/^[a-z0-9][a-z0-9_-]{0,63}$/.test(record.project)?record.project:null});
    }
  }
  return {events:events.sort((a,b)=>b.at.localeCompare(a.at)||a.kind.localeCompare(b.kind)||a.id.localeCompare(b.id)).slice(0,40),unavailable};
}

export async function settingsView(config=loadConfig,now=new Date()){
  const source=await config(),pause=source.pausaPregao;
  if(!pause||typeof pause.ativa!=='boolean'||typeof source.modeloPadrao!=='string'||!/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$/.test(source.modeloPadrao))throw Error('Configuracao invalida');
  // Validate the saved schedule even while disabled; never publish the raw config.
  tradingPause({pausaPregao:{...pause,ativa:true}},now);
  return {preferredModel:source.modeloPadrao,pause:{active:pause.ativa,days:String(pause.dias),start:pause.inicio,end:pause.fim,timeZone:'America/Sao_Paulo',pausedNow:tradingPause(source,now)}};
}
