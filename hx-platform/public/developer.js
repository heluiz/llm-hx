import {resolvePage} from './guide-data.js';
import {requirePrivate,accessDenied,accessMessage} from './access.js';
const el=id=>document.getElementById(id);
let connected=false,polling=false,detailSignature='',jobSignature='',selectedProject=null,jobActive=false;
function updateRunButton(){el('developer-run').disabled=jobActive||!selectedProject||selectedProject.counts.pending===0||selectedProject.loopRunning||selectedProject.chatRunning;}
const labels={queued:'na fila',loading:'carregando modelo',running:'executando',stopping:'interrompendo',completed:'concluída',checkpoint:'limite da rodada',cancelled:'cancelada',interrupted:'interrompida',blocked:'tarefas bloqueadas',skipped:'já concluída ao iniciar',error:'com erro'};
export async function api(path,body,extraHeaders={},signal){
  requirePrivate();
  const auth=await fetch('/api/session',{signal:AbortSignal.timeout(5000)});const {token}=await auth.json();
  const response=await fetch(path,{method:body?'POST':'GET',headers:{'X-HX-Session':token,...(sessionStorage.getItem('hx-windows-key')?{'X-HX-Windows':sessionStorage.getItem('hx-windows-key')}:{}),...(body?{'Content-Type':'application/json'}:{}),...extraHeaders},...(body?{body:JSON.stringify(body)}:{}),signal:signal?AbortSignal.any([signal,AbortSignal.timeout(30000)]):AbortSignal.timeout(30000)});
  if(accessDenied(response))throw Error(accessMessage);const result=await response.json().catch(()=>{throw Error('Resposta do painel indisponível. Tente novamente.');});if(!response.ok)throw Error(result.error||'Operação indisponível');if(body)dispatchEvent(new Event('hx-operations-changed'));return result;
}
export function updateDeveloperModels(models,preferred){
  const select=el('developer-model'),previous=select.value;
  for(const option of select.options)option.textContent=option.value+(option.value===preferred?' · preferido do kit':'');
  if(Array.from(select.options).map(o=>o.value).join('|')===models.map(m=>m.id).join('|'))return;
  select.replaceChildren(...models.map(model=>{const option=document.createElement('option');option.value=model.id;option.textContent=model.id+(model.id===preferred?' · preferido do kit':'');return option;}));
  select.value=models.some(m=>m.id===previous)?previous:models.some(m=>m.id===preferred)?preferred:models[0]?.id||'';
}
async function detail(){
  const name=el('developer-project').value;if(!name)return;
  const project=await api('/api/developer/projects/'+name);
  selectedProject=project;updateRunButton();
  const signature=JSON.stringify(project);if(signature===detailSignature)return;detailSignature=signature;
  el('developer-summary').textContent=`${project.counts.done} concluídas · ${project.counts.pending} pendentes · ${project.counts.blocked} bloqueadas${project.loopRunning?' · agente em execução':''}${project.chatRunning?' · conversa aberta':''}`;
  el('developer-tasks').replaceChildren(...project.tasks.map(task=>{const li=document.createElement('li');li.textContent=`${{done:'✓',pending:'○',blocked:'!'}[task.status]} ${task.text}`;return li;}));
  const opened=new Set(Array.from(el('developer-documents').querySelectorAll('details[open]')).map(box=>box.querySelector('summary').textContent));
  el('developer-documents').replaceChildren(...Object.entries(project.documents).map(([name,doc])=>{const box=document.createElement('details'),summary=document.createElement('summary'),pre=document.createElement('pre');summary.textContent=name;pre.textContent=doc.text+(doc.truncated?'\n[Documento limitado na visualização]':'');box.open=opened.has(name);box.append(summary,pre);return box;}));
  el('developer-log').textContent=project.loopLog.text||'Ainda não há registro de execução neste projeto.';
}
async function refresh(){
  if(polling)return;polling=true;
  try{
    const [report,runs]=await Promise.all([api('/api/developer/projects'),api('/api/developer/jobs')]);
    jobActive=(runs.pending??runs.jobs.filter(job=>['queued','loading','running','stopping'].includes(job.status)).length)>=(runs.capacity??4);el('developer-run').textContent=(runs.pending||0)>0?'Adicionar à fila':'Executar tarefa autorizada';updateRunButton();
    const select=el('developer-project'),previous=select.value;const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent='Selecione um projeto…';
    const options=report.projects.map(project=>({value:project.name,label:`${project.name} · ${project.counts.done} feitas / ${project.counts.pending} pendentes`}));
    if(JSON.stringify(Array.from(select.options).slice(1).map(o=>({value:o.value,label:o.textContent})))!==JSON.stringify(options))select.replaceChildren(placeholder,...options.map(project=>{const option=document.createElement('option');option.value=project.value;option.textContent=project.label;return option;}));
    if(report.projects.some(p=>p.name===previous))select.value=previous;
    if(jobSignature!==JSON.stringify(runs.jobs))el('developer-jobs').replaceChildren(...runs.jobs.map(job=>{
      const row=document.createElement('tr');for(const value of [job.project,job.model,labels[job.status]||job.status,new Date(job.createdAt).toLocaleString('pt-BR')]){const td=document.createElement('td');td.textContent=value;row.append(td);}
      const action=document.createElement('td');if(job.error){const message=document.createElement('p');message.className='muted';message.textContent=job.error;action.append(message);}
      if(['queued','loading','running'].includes(job.status)){const button=document.createElement('button');button.textContent='Interromper';button.addEventListener('click',async()=>{button.disabled=true;try{await api('/api/developer/jobs/'+job.id+'/cancel',{});el('developer-status').textContent='Parada solicitada. O modelo e o processo da rodada serão encerrados.';}catch(error){el('developer-status').textContent=error.message;}});action.append(button);}
      row.append(action);return row;
    }));
    jobSignature=JSON.stringify(runs.jobs);
    if(select.value)await detail();
    el('developer-status').textContent=`Agente conectado · ${report.projects.length} projetos · atualização a cada 8 s.`;connected=true;
  }catch(error){el('developer-status').textContent=error.message;}finally{polling=false;}
}
el('developer-connect').addEventListener('click',refresh);
el('developer-project').addEventListener('change',()=>{el('developer-authorize').checked=false;el('developer-research').checked=false;el('developer-local-approve').checked=false;selectedProject=null;updateRunButton();detail().catch(error=>el('developer-status').textContent=error.message);});
el('developer-urls').addEventListener('input',()=>{el('developer-research').checked=false;});
for(const id of ['developer-minutes','developer-rounds','developer-model','developer-mcp-docs','developer-mcp-audit'])el(id).addEventListener('change',()=>{el('developer-authorize').checked=false;el('developer-research').checked=false;el('developer-local-approve').checked=false;});
el('developer-create').addEventListener('submit',async event=>{
  event.preventDefault();const button=el('developer-create-button');button.disabled=true;
  try{
    const project=await api('/api/developer/projects',{name:el('developer-name').value.trim(),description:el('developer-spec').value.trim(),tasks:el('developer-plan').value.split('\n').map(s=>s.trim()).filter(Boolean)});
    await refresh();el('developer-project').value=project.name;el('developer-authorize').checked=false;el('developer-research').checked=false;await detail();el('developer-status').textContent='Projeto criado com plano e histórico Git. Revise antes de executar.';
  }catch(error){el('developer-status').textContent=error.message;}finally{button.disabled=false;}
});
el('developer-run').addEventListener('click',async()=>{
  const project=el('developer-project').value,model=el('developer-model').value;
  if(!project||!model||!el('developer-authorize').checked){el('developer-status').textContent='Selecione projeto e modelo e autorize a edição e os testes.';return;}
  const research=el('developer-research').checked?{allowRead:true,urls:el('developer-urls').value.split('\n').map(url=>url.trim()).filter(Boolean)}:null;
  const localTools=el('developer-mcp-docs').checked||el('developer-mcp-audit').checked?{allowRead:true,documents:el('developer-mcp-docs').checked,audit:el('developer-mcp-audit').checked}:null;
  if(localTools&&!el('developer-local-approve').checked){el('developer-status').textContent='Autorize explicitamente as ferramentas locais MCP selecionadas.';return;}
  if(research&&(research.urls.length<1||research.urls.length>4)){el('developer-status').textContent='Informe de uma a quatro URLs HTTPS para a pesquisa autorizada.';return;}
  el('developer-run').disabled=true;
  try{const run=research||localTools?(await import('./windows.js')).windowsApi:api;await run('/api/developer/jobs',{project,model,minutes:Number(el('developer-minutes').value),rounds:Number(el('developer-rounds').value),allowExecution:true,...(research?{research}:{}),...(localTools?{localTools}:{})});el('developer-authorize').checked=false;el('developer-research').checked=false;el('developer-local-approve').checked=false;await refresh();}
  catch(error){el('developer-status').textContent=error.message;}finally{updateRunButton();}
});
setInterval(()=>{if(connected&&!document.hidden&&resolvePage(location.hash)==='developer')refresh();},8000);

addEventListener('hashchange',()=>{if(connected&&resolvePage(location.hash)==='developer')refresh();});

addEventListener('hx-project-context-loaded',()=>{connected=true;if(resolvePage(location.hash)==='developer')refresh();});
