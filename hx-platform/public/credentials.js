import {api} from './developer.js';
import {windowsApi} from './windows.js';
const el=id=>document.getElementById(id);let credentials=[];
export async function loadCredentialOptions(project){
  const result=await windowsApi('/api/credentials/list'),own=result.credentials.filter(item=>item.enabled&&item.project===project);
  for(const id of ['web-credential','web-credential-b']){const select=el(id),previous=select.value;select.replaceChildren(new Option('Sem credencial',''),...own.map(item=>new Option(item.label+' · '+item.baseUrl,item.id)));if(own.some(item=>item.id===previous))select.value=previous;if(select.value!==previous)select.dispatchEvent(new Event('change',{bubbles:true}));}
}
async function refresh(){const result=await windowsApi('/api/credentials/list');credentials=result.credentials.filter(item=>item.project===el('credential-project').value);el('credential-list').replaceChildren(...credentials.map(item=>new Option(item.label+' · '+(item.enabled?'ativa':'revogada'),item.id)));show();}
function show(){const item=credentials.find(item=>item.id===el('credential-list').value);el('credential-output').textContent=item?JSON.stringify(item,null,2):'Nenhuma credencial neste projeto.';el('credential-revoke-approve').checked=false;}
el('credential-connect').addEventListener('click',async()=>{try{const result=await api('/api/developer/projects');el('credential-project').replaceChildren(new Option('Selecione um projeto…',''),...result.projects.map(item=>new Option(item.name,item.name)));await refresh();el('credential-status').textContent='Somente metadados são exibidos. O token não pode ser recuperado pela interface.';}catch(error){el('credential-status').textContent=error.message;}});
el('credential-project').addEventListener('change',()=>{el('credential-store-approve').checked=false;el('credential-token').value='';refresh().catch(error=>el('credential-status').textContent=error.message);});
el('credential-list').addEventListener('change',show);
for(const id of ['credential-label','credential-base','credential-token'])el(id).addEventListener('input',()=>{el('credential-store-approve').checked=false;});
el('credential-save').addEventListener('click',async()=>{
  if(!el('credential-store-approve').checked){el('credential-status').textContent='Revise projeto e prefixo e autorize o armazenamento.';return;}
  el('credential-save').disabled=true;
  try{await windowsApi('/api/credentials/save',{project:el('credential-project').value,label:el('credential-label').value,baseUrl:el('credential-base').value,token:el('credential-token').value,allowCredentialStore:true});await refresh();await loadCredentialOptions(el('web-project').value);el('credential-status').textContent='Bearer protegido no perfil Windows. O segredo não será mostrado novamente.';}
  catch(error){el('credential-status').textContent=error.message;}
  finally{el('credential-token').value='';el('credential-store-approve').checked=false;el('credential-save').disabled=false;}
});
el('credential-revoke').addEventListener('click',async()=>{if(!el('credential-revoke-approve').checked||!el('credential-list').value){el('credential-status').textContent='Selecione a credencial e autorize a revogação.';return;}try{await windowsApi('/api/credentials/revoke',{id:el('credential-list').value,allowCredentialRevoke:true});await refresh();await loadCredentialOptions(el('web-project').value);el('credential-status').textContent='Uso no painel revogado; auditorias ativas recebem interrupção. O registro cifrado foi preservado. Para invalidar o token, revogue-o também no serviço emissor.';}catch(error){el('credential-status').textContent=error.message;}});
