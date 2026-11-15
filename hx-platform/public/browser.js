import {windowsApi} from './windows.js';
import {api} from './developer.js';
const el=id=>document.getElementById(id);let pages=[],controller;
const states={reading:'em leitura',completed:'concluída',cancelled:'cancelada',interrupted:'interrompida',error:'com erro'};
function render(page){el('browser-result').textContent=page?`${page.title||states[page.status]||page.status}\n${page.url}${page.truncated?'\n[Trecho limitado]':''}\n\n${page.text||page.error||'Leitura em andamento.'}${page.sha256?'\n\nSHA256 do texto: '+page.sha256:''}`:'';}
async function history(selected){
  const project=el('browser-project').value;if(!project)return;
  const report=await windowsApi('/api/browser/pages/'+project);pages=report.pages;
  el('browser-history').replaceChildren(...pages.map(page=>{const option=document.createElement('option');option.value=page.id;option.textContent=new Date(page.createdAt).toLocaleString('pt-BR')+' · '+(page.title||states[page.status]||page.status)+' · '+page.url;return option;}));
  if(selected)el('browser-history').value=selected;render(pages.find(page=>page.id===el('browser-history').value));
}
el('browser-connect').addEventListener('click',async()=>{
  try{const report=await api('/api/developer/projects');const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent='Selecione um projeto…';el('browser-project').replaceChildren(placeholder,...report.projects.map(project=>{const option=document.createElement('option');option.value=project.name;option.textContent=project.name;return option;}));el('browser-status').textContent='Escolha o projeto e a página que deseja ler.';}
  catch(error){el('browser-status').textContent=error.message;}
});
el('browser-project').addEventListener('change',()=>{el('browser-approve').checked=false;el('browser-history').replaceChildren();render();history().catch(error=>el('browser-status').textContent=error.message);});
el('browser-url').addEventListener('input',()=>{el('browser-approve').checked=false;});
el('browser-history').addEventListener('change',()=>render(pages.find(page=>page.id===el('browser-history').value)));
el('browser-history-refresh').addEventListener('click',()=>history().catch(error=>el('browser-status').textContent=error.message));
el('browser-cancel').addEventListener('click',()=>controller?.abort());
el('browser-read').addEventListener('click',async()=>{
  const project=el('browser-project').value,url=el('browser-url').value.trim();if(!project||!url||!el('browser-approve').checked){el('browser-status').textContent='Selecione o projeto, informe a URL e autorize esta leitura.';return;}
  controller=new AbortController();el('browser-read').disabled=true;el('browser-cancel').disabled=false;el('browser-status').textContent='Lendo a página em navegador descartável…';
  try{const page=await windowsApi('/api/browser/read',{project,url,urls:[url],allowRead:true},controller.signal);if(el('browser-project').value===project)await history(page.id);el('browser-status').textContent='Leitura concluída e fonte registrada. O navegador foi encerrado.';}
  catch(error){el('browser-status').textContent=controller.signal.aborted?'Leitura interrompida.':error.message;}
  finally{controller=null;el('browser-read').disabled=false;el('browser-cancel').disabled=true;el('browser-approve').checked=false;}
});
