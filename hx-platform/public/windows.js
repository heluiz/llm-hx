import {api} from './developer.js';
const el=id=>document.getElementById(id);
function receiveKey(){
  const bootstrap=new URLSearchParams(location.hash.slice(1)).get('windows-key');
  if(bootstrap&&/^[a-f0-9]{64}$/.test(bootstrap)){sessionStorage.setItem('hx-windows-key',bootstrap);history.replaceState(null,'','#start');scrollTo({top:0,behavior:'instant'});dispatchEvent(new Event('hx-controls-changed'));}
}
receiveKey();addEventListener('hashchange',receiveKey);
export function windowsApi(path,body,signal){
  const key=sessionStorage.getItem('hx-windows-key');if(!key)throw Error('Abra o atalho ABRIR-CONTROLES-WINDOWS.bat para habilitar os controles Windows.');
  return api(path,body,{'X-HX-Windows':key},signal);
}
const labels={'export-documents':'Exportar documentos','open-folder':'Abrir pasta','open-plan':'Abrir plano no Bloco de Notas'};
async function exportsList(selected=''){
  const project=el('windows-project').value;el('windows-export').replaceChildren();if(!project)return;
  const result=await windowsApi('/api/windows/exports/'+project);
  for(const item of result.exports){const option=document.createElement('option');option.value=item.id;option.textContent=new Date(item.createdAt).toLocaleString('pt-BR')+' · '+item.files.length+' documentos · '+item.id.slice(0,8);el('windows-export').append(option);}
  if(selected)el('windows-export').value=selected;
}
el('windows-connect').addEventListener('click',async()=>{
  try{if(!sessionStorage.getItem('hx-windows-key'))throw Error('Abra o atalho ABRIR-CONTROLES-WINDOWS.bat para habilitar os controles Windows.');const result=await api('/api/developer/projects');const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent='Selecione um projeto…';
    el('windows-project').replaceChildren(placeholder,...result.projects.map(project=>{const option=document.createElement('option');option.value=project.name;option.textContent=project.name;return option;}));
    el('windows-export').replaceChildren();el('windows-approve').checked=false;el('windows-status').textContent='Selecione o projeto e a ação; revise o escopo antes de autorizar.';
  }catch(error){el('windows-status').textContent=error.message;}
});
el('windows-project').addEventListener('change',()=>{el('windows-approve').checked=false;exportsList().catch(error=>el('windows-status').textContent=error.message);});
for(const name of ['windows-tool','windows-export'])el(name).addEventListener('change',()=>{el('windows-approve').checked=false;});
el('windows-run').addEventListener('click',async()=>{
  const project=el('windows-project').value,tool=el('windows-tool').value,id=el('windows-export').value;
  if(!project||!el('windows-approve').checked||(tool!=='export-documents'&&!id)){el('windows-status').textContent='Selecione projeto, ação e exportação e autorize esta operação.';return;}
  el('windows-run').disabled=true;
  try{const result=await windowsApi('/api/windows/run',{project,tool,...(id?{id}:{}),allow:true});
    if(tool==='export-documents'){if(el('windows-project').value===project)await exportsList(result.id);el('windows-status').textContent=`${project}: ${result.files.length} documentos exportados com hashes. Os arquivos originais do WSL foram preservados.`;}
    else el('windows-status').textContent=`${project}: solicitação de ${labels[tool].toLowerCase()} enviada ao Windows.`;
  }catch(error){el('windows-status').textContent=error.message;}finally{el('windows-run').disabled=false;el('windows-approve').checked=false;}
});
