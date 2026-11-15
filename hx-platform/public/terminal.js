import {api} from './developer.js';
import {windowsApi} from './windows.js';
const el=id=>document.getElementById(id);
const states={queued:'aguardando',running:'em execução',stopping:'interrompendo',completed:'concluído',cancelled:'cancelado',interrupted:'interrompido',timeout:'limite de tempo', 'output-limit':'limite de saída',error:'com erro'};
let selected='',polling=false;
async function show(id){
  if(!id)return;const job=await windowsApi('/api/terminal/jobs/'+id);if(selected!==id)return;
  el('terminal-output').textContent=job.output||'Sem saída até agora.';
  el('terminal-status').textContent=`${job.project} · ${states[job.status]||job.status}${job.code!=null?' · código '+job.code:''}${job.error?' · '+job.error:''}`;
  el('terminal-command-record').textContent=job.command;
  for(const option of el('terminal-history').options)if(option.value===job.id)option.textContent=`${job.project} · ${states[job.status]||job.status} · ${new Date(job.createdAt).toLocaleString('pt-BR')}`;
  el('terminal-stop').disabled=!['queued','running','stopping'].includes(job.status);
}
async function history(id=selected){
  const report=await windowsApi('/api/terminal/jobs');
  el('terminal-history').replaceChildren(...report.jobs.map(job=>{const option=document.createElement('option');option.value=job.id;option.textContent=`${job.project} · ${states[job.status]||job.status} · ${new Date(job.createdAt).toLocaleString('pt-BR')}`;return option;}));
  selected=report.jobs.some(job=>job.id===id)?id:(report.jobs[0]?.id||'');el('terminal-history').value=selected;
  if(selected)await show(selected);else{el('terminal-status').textContent='Escolha o projeto, revise o comando e autorize a execução.';el('terminal-output').textContent='';el('terminal-command-record').textContent='';el('terminal-stop').disabled=true;}
}
el('terminal-connect').addEventListener('click',async()=>{
  try{const report=await api('/api/developer/projects');const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent='Selecione um projeto…';el('terminal-project').replaceChildren(placeholder,...report.projects.map(project=>{const option=document.createElement('option');option.value=project.name;option.textContent=project.name;return option;}));await history();}
  catch(error){el('terminal-status').textContent=error.message;}
});
for(const id of ['terminal-project','terminal-command','terminal-seconds'])el(id).addEventListener('input',()=>{el('terminal-approve').checked=false;});
el('terminal-history').addEventListener('change',()=>{selected=el('terminal-history').value;show(selected).catch(error=>el('terminal-status').textContent=error.message);});
el('terminal-refresh').addEventListener('click',()=>history().catch(error=>el('terminal-status').textContent=error.message));
el('terminal-run').addEventListener('click',async()=>{
  const project=el('terminal-project').value,command=el('terminal-command').value,seconds=Number(el('terminal-seconds').value);
  if(!project||!command.trim()||!el('terminal-approve').checked){el('terminal-status').textContent='Selecione o projeto, revise o comando e autorize esta execução.';return;}
  el('terminal-run').disabled=true;
  try{const job=await windowsApi('/api/terminal/jobs',{project,command,seconds,allowExecution:true});await history(job.id);}
  catch(error){el('terminal-status').textContent=error.message;}
  finally{el('terminal-run').disabled=false;el('terminal-approve').checked=false;}
});
el('terminal-stop').addEventListener('click',async()=>{try{el('terminal-stop').disabled=true;await windowsApi('/api/terminal/jobs/'+selected+'/cancel',{});await show(selected);}catch(error){el('terminal-status').textContent=error.message;}});
setInterval(async()=>{if(!selected||polling||document.hidden||el('terminal-stop').disabled)return;polling=true;try{await show(selected);}catch(error){el('terminal-status').textContent=error.message;}finally{polling=false;}},750);
