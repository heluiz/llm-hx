import {api} from './developer.js';
import {windowsApi} from './windows.js';
const el=id=>document.getElementById(id);let tools=[];
async function policy(){const project=el('tools-project').value;if(!project)return;const result=await windowsApi('/api/tools/policy/'+project);el('tools-list').replaceChildren(...tools.map(tool=>{const article=document.createElement('article'),label=document.createElement('label'),box=document.createElement('input'),description=document.createElement('p');box.type='checkbox';box.value=tool.id;box.checked=!result.disabled.includes(tool.id);label.append(box,document.createTextNode(' '+tool.name));description.textContent=tool.scope;article.append(label,description);return article;}));el('tools-approve').checked=false;}
el('tools-connect').addEventListener('click',async()=>{try{const [report,registry]=await Promise.all([api('/api/developer/projects'),windowsApi('/api/tools/catalog')]);tools=registry.tools;const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent='Selecione um projeto…';el('tools-project').replaceChildren(placeholder,...report.projects.map(project=>{const option=document.createElement('option');option.value=project.name;option.textContent=project.name;return option;}));el('tools-status').textContent=registry.notice;}catch(error){el('tools-status').textContent=error.message;}});
el('tools-project').addEventListener('change',()=>policy().catch(error=>el('tools-status').textContent=error.message));
el('tools-list').addEventListener('change',()=>{el('tools-approve').checked=false;});
el('tools-save').addEventListener('click',async()=>{
  if(!el('tools-project').value||!el('tools-approve').checked){el('tools-status').textContent='Selecione o projeto, revise as ferramentas e autorize a alteração.';return;}
  el('tools-save').disabled=true;
  try{await windowsApi('/api/tools/policy',{project:el('tools-project').value,disabled:Array.from(el('tools-list').querySelectorAll('input')).filter(box=>!box.checked).map(box=>box.value),allowPolicyChange:true});await policy();el('tools-status').textContent='Política salva. Concessões MCP anteriores revogadas; interrupções necessárias foram solicitadas. Habilitar uma ferramenta continua exigindo autorização de cada ação.';}
  catch(error){el('tools-status').textContent=error.message;}finally{el('tools-save').disabled=false;el('tools-approve').checked=false;}
});
