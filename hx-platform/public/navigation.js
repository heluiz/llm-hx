import {initializeAccess,setPrivateReady} from './access.js';
import {guides,groups,routeLabels,resolvePage} from './guide-data.js';
const el=id=>document.getElementById(id),node=(tag,text)=>{const item=document.createElement(tag);if(text)item.textContent=text;return item;};
const sections=[...document.querySelectorAll('main > section')],nav=el('main-navigation'),menu=el('menu-toggle'),compact=matchMedia('(max-width:650px)');
function link(id){const item=node('a',routeLabels[id]);item.href='#'+id;return item;}
nav.append(link('start'));
for(const group of groups){const details=node('details');details.className='nav-group';details.open=['Uso diário','Segurança'].includes(group.title);details.append(node('summary',group.title));for(const id of group.ids)details.append(link(id));nav.append(details);}
nav.append(link('help'));
for(const [id,guide] of Object.entries(guides)){
  const section=el(id),heading=section.querySelector('h1,h2');heading.textContent=guide.title;
  const intro=section.querySelector(':scope > p.muted'),panel=node(id==='chat'?'details':'div');panel.className='module-guide';if(id==='chat')panel.append(node('summary','Como usar o chat, limites e privacidade'));
  for(const [label,text] of [['Use para',guide.goal],['Antes de começar',guide.requires],['Limite principal',guide.limit]]){const p=node('p');p.append(node('strong',label+': '),document.createTextNode(text));panel.append(p);}
  const instructions=node('details');instructions.append(node('summary','Passo a passo e resultado esperado'));const steps=node('ol');for(const text of guide.steps)steps.append(node('li',text));instructions.append(steps,node('p','Resultado esperado: '+guide.result));
  if(intro){const technical=node('details');technical.append(node('summary','Detalhes e limites da ferramenta'),intro);instructions.append(technical);}
  panel.append(instructions);heading.after(panel);
}
initializeAccess();
for(const id of ['chat-send','developer-run','terminal-run','browser-read','windows-run','security-audit','web-run','web-access','web-lab','network-run','credential-save','backup-create','settings-save'])document.getElementById(id)?.classList.add('primary-action');
const goals=[['chat','Conversar e escrever','Escolha uma IA local para dúvidas e textos.'],['developer','Criar ou alterar código','Trabalhe em um projeto com plano e revisão.'],['web-security','Verificar site ou API','Confira configuração HTTP ou acesso entre contas em um alvo público ou privado informado pelo operador.'],['professor','Aprender com exemplos','Use exercícios e dados sintéticos.'],['help','Gerar imagem ou voz','Abra os atalhos do kit; veja como começar.'],['overview','Conferir o computador','Veja recursos, serviços e possíveis impedimentos.']];
for(const [id,title,text] of goals){const card=node('a');card.href='#'+id;card.className='goal-card';card.append(node('h2',title),node('p',text),node('span',id==='help'?'Pelos atalhos do kit':'Abrir esta área →'));el('start-goals').append(card);}
function syncMenu(){nav.hidden=compact.matches;menu.setAttribute('aria-expanded',String(!nav.hidden));}
menu.addEventListener('click',()=>{nav.hidden=!nav.hidden;menu.setAttribute('aria-expanded',String(!nav.hidden));});compact.addEventListener('change',syncMenu);syncMenu();
function showPage(focus=false){
  const id=resolvePage(location.hash);for(const section of sections)section.hidden=section.id!==id;
  el('current-section').textContent=routeLabels[id];document.title=routeLabels[id]+' · LLM-HX';
  for(const item of nav.querySelectorAll('a')){const active=item.hash==='#'+id;if(active){item.setAttribute('aria-current','page');const group=item.closest('details');if(group)group.open=true;}else item.removeAttribute('aria-current');}
  if(focus){const heading=el(id).querySelector('h1,h2');heading.tabIndex=-1;heading.focus({preventScroll:true});if(id==='start')scrollTo({top:0,behavior:'instant'});else el(id).scrollIntoView({behavior:'instant',block:'start'});}
}
addEventListener('hashchange',()=>showPage(!location.hash.startsWith('#windows-key=')));nav.addEventListener('click',event=>{if(compact.matches&&event.target.closest('a')){nav.hidden=true;menu.setAttribute('aria-expanded','false');}});showPage();
let accessRequest=0;
async function checkAccess(){
  setPrivateReady(false);const request=++accessRequest,key=sessionStorage.getItem('hx-windows-key');el('access-status').textContent=key?'Verificando o acesso aos controles privados…':'Modo de consulta. As ações privadas estão bloqueadas. Abra ABRIR-PAINEL.bat para iniciar ou reabrir com acesso.';el('access-status').dataset.state=key?'checking':'limited';if(!key)return;
  try{const response=await fetch('/api/session',{signal:AbortSignal.timeout(5000)});if(!response.ok)throw Error();const {token}=await response.json(),privateResponse=await fetch('/api/settings',{headers:{'X-HX-Session':token,'X-HX-Windows':key},signal:AbortSignal.timeout(5000)});if(request!==accessRequest)return;
    const ready=privateResponse.ok;setPrivateReady(ready);el('access-status').textContent=ready?'Controles privados disponíveis. Cada ação ainda exige seu projeto, escopo e aprovação.':'Acesso privado indisponível ou expirado. Reabra o atalho ABRIR-PAINEL.bat; os registros foram preservados.';el('access-status').dataset.state=ready?'ready':'limited';
  }catch{if(request===accessRequest){el('access-status').textContent='Não foi possível verificar o painel. Confira se ele está aberto e use Verificar acesso novamente.';el('access-status').dataset.state='limited';}}
}
addEventListener('hx-access-expired',()=>{el('access-status').textContent='Acesso privado expirado. Reabra ABRIR-PAINEL.bat; os registros foram preservados.';el('access-status').dataset.state='limited';});
el('access-refresh').addEventListener('click',checkAccess);addEventListener('hx-controls-changed',checkAccess);checkAccess();

new ResizeObserver(entries=>document.documentElement.style.setProperty('--panel-status-height',entries[0].target.getBoundingClientRect().height+'px')).observe(el('access-status').parentElement);
