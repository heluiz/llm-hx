import './project-context.js';
import './navigation.js';
import {resolvePage} from './guide-data.js';
import {isPrivateReady,requirePrivate,accessDenied,accessMessage} from './access.js';
import {updateDeveloperModels} from './developer.js';
import './security-lab.js';
import './windows.js';
import './browser.js';
import './terminal.js';
import './network.js';
import './web-audit.js';
import './backup.js';
import './vm.js';
import {renderQuality} from './quality.js';
import './tools.js';
import {refreshActivity} from './overview.js';
import {readPreferences} from './preferences.js';
const el = id => document.getElementById(id);
const format = n => typeof n === 'number' && Number.isFinite(n) ? n.toLocaleString('pt-BR', { maximumFractionDigits:1 }) : '—';
function card(label, value, detail) {
  const article = document.createElement('article');
  for (const [tag,text] of [['span',label],['strong',value],['small',detail]]) {
    const item = document.createElement(tag); item.textContent=text; article.append(item);
  }
  return article;
}
async function renderEvaluations() {
  const response=await fetch('/api/evaluations',{signal:AbortSignal.timeout(5000)});
  if(!response.ok)throw Error('Avaliações indisponíveis');
  const report=await response.json();
  const states={running:'em andamento',completed:'concluída',partial:'parcial',error:'com erro',cancelled:'interrompida'};
  el('evaluation-status').textContent=report.available?`Último registro: ${states[report.status]||report.status} · ${report.suite} · ${new Date(report.startedAt).toLocaleString('pt-BR')}`:report.unavailable?'Não foi possível ler o relatório.':'Nenhuma avaliação registrada.';
  el('evaluation-rows').replaceChildren(...report.models.map(model=>{
    const row=document.createElement('tr');
    const resources=model.resources;
    const score=model.passed===null?'Não avaliado':`${model.passed}/${model.assessed}${model.assessed<model.total?' · parcial':''}`;
    for(const value of [model.id,score,model.medianDecodeTokensPerSecond===null?'—':`${format(model.medianDecodeTokensPerSecond)} tok/s`,resources.processPeakRamMiB===null?'—':`${format(resources.processPeakRamMiB/1024)} GiB`,resources.gpuPeakUsedMiB===null?'—':`${format(resources.gpuPeakUsedMiB/1024)} GiB`,states[model.status]||model.status]) {
      const td=document.createElement('td');td.textContent=value;row.append(td);
    }
    return row;
  }));
}
let busy=false;
async function refresh() {
  if (busy) return;
  busy=true; el('refresh').disabled=true;
  try {
    const response=await fetch('/api/state', { signal:AbortSignal.timeout(20000) });
    if (!response.ok) throw Error('Coleta indisponível');
    const state=await response.json(); const m=state.metrics; const gpu=m.gpu?.[0];
    populateChatModels(state.models,state.preferredModel);
    updateDeveloperModels(state.models,state.preferredModel);
    if(!historyLoaded&&isPrivateReady()){historyLoaded=true;loadHistory().catch(showHistoryError);renderRuntime().catch(()=>{});}
    const ram=m.memory;
    el('metrics').replaceChildren(
      card('CPU', `${format(m.cpuPercent)} %`, 'Carga atual do processador'),
      card('MEMÓRIA RAM', ram ? `${format((ram.totalMiB-ram.freeMiB)/1024)} GiB` : '—', ram ? `${format(ram.totalMiB/1024)} GiB totais` : 'Não disponível'),
      card('GPU', gpu ? `${format(gpu.utilization)} %` : '—', gpu?.name || 'Não disponível'),
      card('MEMÓRIA VRAM', gpu ? `${format(gpu.usedMiB/1024)} GiB` : '—', gpu ? `${format(gpu.totalMiB/1024)} GiB totais` : 'Não disponível'));
    el('warnings').textContent=state.warnings.join(' · ');
    el('model-count').textContent=`${state.models.length} MODELOS`;
    el('model-rows').replaceChildren(...state.models.map(model => {
      const row=document.createElement('tr');
      for (const text of [model.id, `${format(model.bytes/2**30)} GiB`, model.tuning?.generation != null ? `${format(model.tuning.generation)} tok/s · ${model.tuning.date || 'sem data'}` : 'Sem medição', model.vision ? 'Projetor presente' : 'Texto']) {
        const td=document.createElement('td'); td.textContent=text; row.append(td);
      }
      return row;
    }));
    el('service-list').replaceChildren(...[[8080,'Chat llama.cpp'],[8090,'Agente llama.cpp'],[8188,'ComfyUI'],[17493,'Voicebox'],[8000,'Porta 8000'],[5432,'PostgreSQL']].map(([port,name]) =>
      card(name, m.listeningPorts ? m.listeningPorts.includes(port) ? 'Porta aberta' : 'Porta fechada' : 'Indisponível', `Porta ${port}`)));
    el('wsl').textContent=`Distros registradas: ${m.distros?.join(', ') || 'não disponíveis'}. A coleta não inicia distros.`;
    el('status').textContent=`Atualizado ${new Date(state.sampledAt).toLocaleTimeString('pt-BR')} · atualização a cada ${readPreferences(localStorage).refreshSeconds} s`;

  } catch {
    el('status').textContent='Sem conexão com a coleta. Os valores anteriores podem estar desatualizados.';
    el('warnings').textContent='Falha ao atualizar. Use Atualizar para tentar novamente.';
  } finally { busy=false; el('refresh').disabled=false; }
}
el('refresh').addEventListener('click',refresh);
let refreshTimer;
async function refreshVisible(){if(document.hidden)return;const page=resolvePage(location.hash);if(['overview','models','services'].includes(page))await refresh();else if(page==='evaluations'){try{await renderEvaluations();await renderQuality();}catch{el('evaluation-status').textContent='Avaliações indisponíveis; registros anteriores podem estar desatualizados.';}}else if(page==='activity')await refreshActivity();}
function scheduleRefresh(){clearInterval(refreshTimer);refreshTimer=setInterval(refreshVisible,readPreferences(localStorage).refreshSeconds*1000);}
refresh();refreshVisible();scheduleRefresh();addEventListener('hx-preferences-changed',scheduleRefresh);addEventListener('hashchange',refreshVisible);addEventListener('visibilitychange',refreshVisible);

let conversation=[],conversationId=null,activeChat=null,chatModel='',historyLoaded=false;
if(!isPrivateReady())showHistoryError();
addEventListener('hx-private-access',event=>{historyLoaded=false;if(event.detail.ready)loadHistory().catch(showHistoryError);else showHistoryError();});
const historyLabels={queued:'na fila',loading:'carregando',running:'em execução',completed:'concluída',cancelled:'cancelada',error:'com erro',interrupted:'interrompida'};
async function historyRequest(path){
  const auth=await fetch('/api/session',{signal:AbortSignal.timeout(5000)});if(!auth.ok)throw Error('Sessão indisponível');
  const {token}=await auth.json();
  const response=await fetch(path,{headers:{'X-HX-Session':token,'X-HX-Windows':sessionStorage.getItem('hx-windows-key')||''},signal:AbortSignal.timeout(5000)});
  if(accessDenied(response))throw Error(accessMessage);if(!response.ok)throw Error('Histórico indisponível');return response.json();
}
function showHistoryError(){el('history-status').textContent=isPrivateReady()?'Não foi possível carregar o histórico. Os arquivos locais foram preservados.':accessMessage;}
async function loadHistory(){
  if(!isPrivateReady()){showHistoryError();return;}historyLoaded=true;
  const report=await historyRequest('/api/chat/history');const select=el('chat-history'),previous=select.value;
  const first=document.createElement('option');first.value='';first.textContent='Selecione uma conversa…';
  select.replaceChildren(first,...report.conversations.map(record=>{const option=document.createElement('option');option.value=record.id;option.textContent=`${new Date(record.createdAt).toLocaleString('pt-BR')} · ${historyLabels[record.status]||record.status} · ${record.title}`;return option;}));
  if(report.conversations.some(record=>record.id===previous))select.value=previous;
  el('history-status').textContent=`${report.conversations.length} registros recentes.${report.unreadable?` ${report.unreadable} registros não puderam ser lidos; permanecem preservados.`:''}`;
}
async function renderRuntime(){
  const response=await fetch('/api/runtime',{signal:AbortSignal.timeout(5000)});if(!response.ok)return;const runtime=await response.json();
  el('runtime-status').textContent=runtime.status==='manual'?'Uma execução anterior requer revisão. O histórico foi preservado.':runtime.recovered||runtime.interrupted?`Recuperação concluída. ${runtime.interrupted||0} conversas marcadas como interrompidas; abra o histórico para retomar.`:'Sessões verificadas ao iniciar. Pedidos interrompidos não são repetidos automaticamente.';
}
el('history-refresh').addEventListener('click',()=>loadHistory().catch(showHistoryError));
el('history-open').addEventListener('click',async()=>{
  if(activeChat||!el('chat-history').value)return;
  try{
    const record=await historyRequest('/api/chat/history/'+el('chat-history').value);conversationId=record.conversationId||record.id;
    if(!Array.from(el('chat-model').options).some(option=>option.value===record.model))throw Error('Modelo indisponível');
    el('chat-log').replaceChildren();el('chat-model').value=record.model;chatModel=record.model;
    for(const message of record.messages)addMessage(message.role==='user'?'Você':record.model,message.content);
    if(record.assistant)addMessage(record.status==='completed'?record.model:`${record.model} · resposta parcial`,record.assistant);
    if(record.status==='completed'){
      conversation=[...record.messages,{role:'assistant',content:record.assistant}];el('chat-input').value='';el('chat-status').textContent='Conversa reaberta. Envie uma mensagem para continuar.';
    }else{
      conversation=record.messages.slice(0,-1);el('chat-input').value=record.messages.at(-1).content;
      el('chat-status').textContent='Pedido anterior recuperado no campo abaixo. Envie para retomar; o texto parcial não será tratado como resposta concluída.';
    }
  }catch{showHistoryError();}
});
function populateChatModels(models,preferred) {
  const select=el('chat-model');
  if(activeChat)return;
  const previous=select.value;
  const label=model=>model.id+` · ${format(model.bytes/2**30)} GiB em arquivo`+(model.id===preferred?' · preferido do kit':'');
  for(const option of select.options){const model=models.find(m=>m.id===option.value);if(model)option.textContent=label(model);}
  if(Array.from(select.options).map(o=>o.value).join('|')!==models.map(m=>m.id).join('|')){
    select.replaceChildren(...models.map(model=>{const option=document.createElement('option');option.value=model.id;option.textContent=label(model);return option;}));
    select.value=models.some(m=>m.id===previous)?previous:models.some(m=>m.id===preferred)?preferred:models[0]?.id||'';
  }
  select.disabled=!models.length;el('chat-send').disabled=!models.length;
}
function addMessage(label,text='') {
  const article=document.createElement('article');article.className='chat-message';
  const title=document.createElement('strong');title.textContent=label;
  const content=document.createElement('div');content.className='chat-text';content.textContent=text;
  article.append(title,content);el('chat-log').append(article);return content;
}
function clearChat(){conversationId=null;conversation=[];el('chat-context').textContent='O contexto será medido ao enviar a nova conversa.';el('chat-log').replaceChildren();el('chat-input').value='';el('chat-status').textContent='Nova conversa. O histórico anterior permanece salvo localmente.';}
el('chat-new').addEventListener('click',clearChat);
el('chat-model').addEventListener('change',()=>{const draft=el('chat-input').value;clearChat();el('chat-input').value=draft;el('chat-status').textContent='Modelo alterado. Nova conversa; histórico anterior preservado e rascunho mantido.';});
el('chat-cancel').addEventListener('click',()=>activeChat?.abort());
el('chat-form').addEventListener('submit',async event=>{
  event.preventDefault();if(activeChat)return;try{requirePrivate();}catch(error){el('chat-status').textContent=error.message;return;}
  const text=el('chat-input').value.trim(),model=el('chat-model').value;if(!text||!model)return;
  if(chatModel!==model){conversationId=null;conversation=[];chatModel=model;}
  const messages=[...conversation,{role:'user',content:text}];
  let answer,output='',completed=false;
  activeChat=new AbortController();el('chat-send').disabled=true;el('chat-cancel').disabled=false;el('chat-model').disabled=true;el('chat-new').disabled=true;
  el('history-open').disabled=true;el('chat-history').disabled=true;
  try{
    const auth=await fetch('/api/session',{signal:activeChat.signal});if(!auth.ok)throw Error('Não foi possível iniciar a sessão.');
    const {token}=await auth.json();
    const response=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json','X-HX-Session':token,'X-HX-Windows':sessionStorage.getItem('hx-windows-key')||''},body:JSON.stringify({model,messages,...(conversationId?{conversationId}:{})}),signal:activeChat.signal});
    accessDenied(response);if(!response.ok)throw Error(response.status===403?'Acesso privado indisponível. Reabra ABRIR-PAINEL.bat na pasta do painel e envie novamente.':`Falha na sessão (${response.status}). Confira a mensagem e tente novamente.`);
    addMessage('Você',text);answer=addMessage(model);const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='';
    while(true){const {done,value}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});const lines=buffer.split('\n');buffer=lines.pop();
      for(const line of lines){if(!line.trim())continue;const entry=JSON.parse(line);
        if(entry.conversationId)conversationId=entry.conversationId;if(entry.type==='state'&&['queued','running'].includes(entry.status))refreshChatSession().catch(()=>{});
        if(entry.type==='context')el('chat-context').textContent=`Contexto medido: ${entry.inputTokens.toLocaleString('pt-BR')} de ${entry.context.toLocaleString('pt-BR')} tokens; ${entry.outputReserve.toLocaleString('pt-BR')} reservados para a resposta.`;
        if(entry.type==='state')el('chat-status').textContent={queued:'Na fila local…',loading:'Carregando o modelo…',running:'Respondendo no seu computador…'}[entry.status]||entry.status;
        if(entry.type==='delta'){output+=entry.text;answer.textContent=output;}
        if(entry.type==='error')throw Error(entry.message);
        if(entry.type==='done'){completed=true;el('chat-status').textContent=entry.finishReason==='length'?'Limite de resposta atingido. Você pode pedir para continuar.':`Resposta salva. ${entry.reused?'Modelo reutilizado':'Modelo carregado'}; primeiro texto em ${(entry.firstTokenMs/1000).toFixed(1)} s. Use Encerrar modelo para liberar a GPU.`;}
      }
    }
    if(!completed)throw Error('A resposta foi interrompida.');
    conversation=[...messages,{role:'assistant',content:output}];if(el('chat-input').value.trim()===text)el('chat-input').value='';
  }catch(error){el('chat-status').textContent=activeChat.signal.aborted?'Conversa interrompida. O modelo será descarregado.':error.message;if(answer&&!output)answer.textContent='Sem resposta concluída.';}
  finally{activeChat=null;refreshChatSession().catch(()=>{});el('chat-send').disabled=false;el('chat-cancel').disabled=true;el('chat-model').disabled=false;el('chat-new').disabled=false;el('history-open').disabled=false;el('chat-history').disabled=false;loadHistory().catch(showHistoryError);}
});

async function chatControl(path,payload={}){
  requirePrivate();const auth=await fetch('/api/session',{signal:AbortSignal.timeout(5000)});if(!auth.ok)throw Error('Sessão indisponível');const {token}=await auth.json();
  const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-HX-Session':token,'X-HX-Windows':sessionStorage.getItem('hx-windows-key')||''},body:JSON.stringify(payload),signal:AbortSignal.timeout(15000)});
  if(accessDenied(response))throw Error(accessMessage);if(!response.ok)throw Error('Não foi possível encerrar ou acompanhar o modelo.');return response.json();
}
async function refreshChatSession(){
  if(!isPrivateReady())return;
  const {operations}=await historyRequest('/api/operations');el('operations-status').textContent=operations.length?'Tarefas neste painel:':'Tarefas neste painel: nenhuma';el('operations-links').replaceChildren(...operations.map(item=>{const link=document.createElement('a');link.href='#'+item.area;link.textContent=item.label+(item.count>1?` · ${item.count} pedidos`:'')+' →';return link;}));
  const status=conversationId&&!document.hidden&&resolvePage(location.hash)==='chat'?await chatControl('/api/chat/session/keepalive',{conversationId}):await historyRequest('/api/chat/session');
  if(status.status==='review'){el('chat-session-state').parentElement.hidden=false;el('chat-session-end').disabled=true;el('chat-session-state').textContent='Liberação não confirmada. Encerre e reabra o painel para verificar a recuperação.';return;}
  const loaded=status.status!=='idle';el('chat-session-state').parentElement.hidden=!loaded;el('chat-session-end').disabled=!loaded;el('chat-session-state').textContent=loaded?`${status.model} · ${status.status==='ready'?'pronto para continuar':'em uso'} · GPU reservada`:'Chat sem modelo carregado · GPU liberada pelo chat';
}
el('chat-session-end').addEventListener('click',async()=>{try{await chatControl('/api/chat/session/end');await refreshChatSession();el('chat-status').textContent='Modelo encerrado. O histórico foi preservado; enviar outra mensagem carrega novamente.';}catch(error){el('chat-session-state').textContent=error.message;}});
setInterval(()=>refreshChatSession().catch(()=>{}),15000);addEventListener('hx-private-access',()=>{if(!isPrivateReady()){el('operations-status').textContent=accessMessage;el('operations-links').replaceChildren();el('chat-session-state').parentElement.hidden=true;el('chat-session-end').disabled=true;el('chat-session-state').textContent=accessMessage;}else refreshChatSession().catch(()=>{});});addEventListener('hashchange',()=>refreshChatSession().catch(()=>{}));addEventListener('visibilitychange',()=>refreshChatSession().catch(()=>{}));

addEventListener('hx-operations-changed',()=>refreshChatSession().catch(()=>{}));
