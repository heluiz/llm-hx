import {windowsApi} from './windows.js';
import {readPreferences} from './preferences.js';
const el=id=>document.getElementById(id),kinds={web:['Web/API','#web-security'],chat:['Chat','#chat'],developer:['Developer','#developer'],terminal:['Terminal','#terminal'],network:['Inventário','#network']};
const states={queued:'na fila',loading:'carregando',running:'em execução',stopping:'interrompendo',completed:'concluído',checkpoint:'limite da rodada',cancelled:'cancelado',interrupted:'interrompido',blocked:'bloqueado',skipped:'já concluído',error:'com erro',timeout:'tempo esgotado','output-limit':'saída limitada'};
let visible=[],seen=[];
try{const saved=JSON.parse(localStorage.getItem('hx-activity-seen'));if(Array.isArray(saved))seen=saved.filter(key=>typeof key==='string'&&key.length<150).slice(-200);}catch{}
const eventKey=event=>[event.kind,event.id,event.status,event.at].join(':');
function renderActivity(){
  const unread=visible.filter(event=>!seen.includes(eventKey(event))).length;
  el('activity-count').textContent=unread?`${unread} por ler`:'Tudo lido';
  el('activity-read').disabled=!unread;
  el('activity-items').replaceChildren(...visible.map(event=>{
    const item=document.createElement('li'),link=document.createElement('a'),detail=document.createElement('p'),when=document.createElement('time');
    const [label,href]=kinds[event.kind];link.href=href;link.textContent=`${seen.includes(eventKey(event))?'':'● '}${label} · ${states[event.status]}`;
    detail.className='muted';detail.textContent=(event.project?event.project+' · ':'')+event.id.slice(0,8);when.dateTime=event.at;when.textContent=new Date(event.at).toLocaleString('pt-BR');
    item.append(link,detail,when);return item;
  }));
}
export async function refreshActivity(){
  if(!sessionStorage.getItem('hx-windows-key')){el('activity-status').textContent='Abra o painel pelo atalho Windows para consultar as notificações privadas.';return;}
  try{const report=await windowsApi('/api/activity');visible=report.events;renderActivity();el('activity-status').textContent=report.unavailable.length?'Parte do histórico está indisponível. Os registros foram preservados.':visible.length?'Até 40 estados recentes. O acompanhamento funciona enquanto esta aba estiver aberta.':'Nenhuma execução registrada.';}
  catch{el('activity-status').textContent='Não foi possível atualizar as notificações. A lista anterior pode estar desatualizada.';}
}
el('activity-refresh').addEventListener('click',refreshActivity);
el('activity-read').addEventListener('click',()=>{seen=[...new Set([...seen,...visible.map(eventKey)])].slice(-200);try{localStorage.setItem('hx-activity-seen',JSON.stringify(seen));renderActivity();el('activity-status').textContent='Notificações visíveis marcadas como lidas neste navegador.';}catch{el('activity-status').textContent='Não foi possível salvar a leitura neste navegador.';}});
const prefs=readPreferences(localStorage);el('settings-refresh').value=String(prefs.refreshSeconds);el('settings-motion').value=prefs.motion;document.documentElement.dataset.motion=prefs.motion;
el('settings-save').addEventListener('click',()=>{
  const value={refreshSeconds:Number(el('settings-refresh').value),motion:el('settings-motion').value};
  try{localStorage.setItem('hx-panel-preferences',JSON.stringify(value));document.documentElement.dataset.motion=value.motion;dispatchEvent(new Event('hx-preferences-changed'));el('settings-status').textContent='Preferências deste navegador salvas. Os limites de execução permanecem os mesmos.';}
  catch{el('settings-status').textContent='Não foi possível salvar as preferências neste navegador.';}
});
el('settings-load').addEventListener('click',async()=>{
  try{const report=await windowsApi('/api/settings'),pause=report.pause;el('settings-summary').textContent=`Modelo preferido: ${report.preferredModel}\nPausa do pregão: ${pause.active?'ativa':'desativada'} · ${pause.days} · ${pause.start}–${pause.end} · ${pause.timeZone}\nAgora: ${pause.pausedNow?'pausa em vigor':'fora da pausa'}\nGPU: uma sessão por vez nos lançadores supervisionados.`;el('settings-status').textContent='Configuração operacional consultada. Alterar a interface não muda modelos, permissões ou horários.';}
  catch{el('settings-status').textContent='Configuração indisponível. Reabra o atalho Windows e confira a integridade do config do agente.';}
});
