import {api} from './developer.js';
import {resolvePage} from './guide-data.js';
const ids=['developer-project','terminal-project','browser-project','windows-project','security-project','tools-project','credential-project','web-project','network-project'];
const selectors=ids.map(id=>document.getElementById(id)),picker=document.getElementById('project-context-select'),status=document.getElementById('project-context-status');
let current='',syncing=false;
function choose(name){
  if(syncing)return;const changed=current!==name;syncing=true;current=name;
  if(changed)for(const select of selectors)for(const box of select.closest('section').querySelectorAll('.approval input[type=checkbox]'))box.checked=false;picker.value=name;document.querySelector('#project-context > summary').textContent=name?'Projeto de trabalho no WSL: '+name:'Projeto de trabalho no WSL: selecione antes de executar';
  try{for(const select of selectors){if([...select.options].some(option=>option.value===name)&&select.value!==name){select.value=name;select.dispatchEvent(new Event('input',{bubbles:true}));select.dispatchEvent(new Event('change',{bubbles:true}));}}}
  finally{syncing=false;}
  status.textContent=name?'Projeto selecionado nas ferramentas. As autorizações anteriores foram limpas; confira o escopo antes de executar.':'Selecione um projeto para organizar arquivos, autorizações e relatórios.';
}
picker.addEventListener('change',()=>choose(picker.value));
for(const select of selectors){
  select.addEventListener('change',()=>{
    if(syncing||!select.value)return;
    if(![...picker.options].some(option=>option.value===select.value)){
      const names=[...select.options].map(option=>option.value).filter(name=>/^[a-z0-9][a-z0-9_-]{0,63}$/.test(name));
      picker.replaceChildren(new Option('Selecione um projeto…',''),...names.map(name=>new Option(name,name)));
      for(const peer of selectors)if(peer!==select)peer.replaceChildren(new Option('Selecione um projeto…',''),...names.map(name=>new Option(name,name)));
    }
    choose(select.value);
  });
  new MutationObserver(()=>{if(!syncing&&current&&[...select.options].some(option=>option.value===current)&&select.value!==current){select.value=current;select.dispatchEvent(new Event('input',{bubbles:true}));select.dispatchEvent(new Event('change',{bubbles:true}));}}).observe(select,{childList:true});
}
document.getElementById('project-context-load').addEventListener('click',async()=>{
  try{const {projects}=await api('/api/developer/projects');picker.replaceChildren(new Option('Selecione um projeto…',''),...projects.map(project=>new Option(project.name,project.name)));for(const select of selectors)select.replaceChildren(new Option('Selecione um projeto…',''),...projects.map(project=>new Option(project.name,project.name)));choose(projects.some(project=>project.name===current)?current:'');dispatchEvent(new Event('hx-project-context-loaded'));if(!projects.length)status.textContent='Nenhum projeto. Abra Projetos e programação → Criar projeto. O projeto também organiza verificações de sites e rede.';}
  catch(error){status.textContent=error.message;}
});
function show(){const section=selectors.map(select=>select.closest('section')).find(section=>section.id===resolvePage(location.hash)),context=document.getElementById('project-context');context.hidden=!section;if(section)section.querySelector('h2').after(context);}
show();document.addEventListener('DOMContentLoaded',show);addEventListener('hashchange',show);
