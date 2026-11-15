import {api} from './developer.js';
import {windowsApi} from './windows.js';
const el=id=>document.getElementById(id);let reports=[],selected='',controller;
function show(report){selected=report?.id||'';el('network-output').textContent=report?JSON.stringify({status:report.status,targets:report.targets,ports:report.ports,assets:report.assets,limitations:report.limitations},null,2):'';for(const id of ['network-html','network-pdf'])el(id).disabled=!selected;}
async function history(id){const result=await windowsApi('/api/network/reports');reports=result.reports;el('network-history').replaceChildren(...reports.map(report=>{const option=document.createElement('option');option.value=report.id;option.textContent=`${report.project} · ${report.status} · ${new Date(report.createdAt).toLocaleString('pt-BR')}`;return option;}));if(id)el('network-history').value=id;show(reports.find(report=>report.id===el('network-history').value));}
el('network-connect').addEventListener('click',async()=>{try{const result=await api('/api/developer/projects');const option=document.createElement('option');option.value='';option.textContent='Selecione um projeto…';el('network-project').replaceChildren(option,...result.projects.map(project=>{const o=document.createElement('option');o.value=project.name;o.textContent=project.name;return o;}));await history();el('network-status').textContent='Revise os IPs e portas exatos. Nenhuma varredura começou.';}catch(error){el('network-status').textContent=error.message;}});
for(const id of ['network-project','network-targets','network-ports','network-authorization'])el(id).addEventListener('input',()=>{el('network-approve').checked=false;});
el('network-history').addEventListener('change',()=>show(reports.find(report=>report.id===el('network-history').value)));
el('network-cancel').addEventListener('click',()=>controller?.abort());
el('network-run').addEventListener('click',async()=>{
  if(!el('network-approve').checked){el('network-status').textContent='Revise e autorize o escopo de conexões TCP.';return;}
  const key=sessionStorage.getItem('hx-windows-key');if(!key){el('network-status').textContent='Abra o atalho de controles Windows.';return;}
  const input={project:el('network-project').value,targets:el('network-targets').value.split(/\s+/).filter(Boolean),ports:el('network-ports').value.split(',').map(value=>Number(value.trim())),authorization:el('network-authorization').value.trim(),allowScan:true};
  controller=new AbortController();el('network-run').disabled=true;el('network-cancel').disabled=false;el('network-status').textContent='Conectando somente às portas TCP autorizadas…';
  try{const {token}=await(await fetch('/api/session')).json();const response=await fetch('/api/network/scan',{method:'POST',headers:{'Content-Type':'application/json','X-HX-Session':token,'X-HX-Windows':key},body:JSON.stringify(input),signal:AbortSignal.any([controller.signal,AbortSignal.timeout(185000)])});const report=await response.json();if(!response.ok)throw Error(report.error);await history(report.id);el('network-status').textContent='Inventário concluído. Portas abertas exigem análise de contexto; não são vulnerabilidades confirmadas.';}
  catch(error){el('network-status').textContent=controller.signal.aborted?'Inventário interrompido.':error.message;}
  finally{controller=null;el('network-run').disabled=false;el('network-cancel').disabled=true;el('network-approve').checked=false;}
});
for(const format of ['html','pdf'])el('network-'+format).addEventListener('click',async()=>{
  if(!selected)return;const button=el('network-'+format);button.disabled=true;
  try{const key=sessionStorage.getItem('hx-windows-key'),{token}=await(await fetch('/api/session')).json();const response=await fetch(`/api/network/reports/${selected}/${format}`,{headers:{'X-HX-Session':token,'X-HX-Windows':key},signal:AbortSignal.timeout(20000)});if(!response.ok)throw Error('Relatório indisponível');const url=URL.createObjectURL(await response.blob()),link=document.createElement('a');link.href=url;link.download=`hx-network-${selected}.${format}`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(error){el('network-status').textContent=error.message;}finally{button.disabled=false;}
});
