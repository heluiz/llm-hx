import {renderEvidence} from './security-evidence.js';
import {accessDenied,accessMessage} from './access.js';
const el=id=>document.getElementById(id);let lastReport=null;
async function api(path,body,html=false){
  const {token}=await(await fetch('/api/session')).json();
  const key=sessionStorage.getItem('hx-windows-key');if(!key)throw Error('Abra o atalho de controles Windows para exportar PDF.');
  const response=await fetch(path,{method:body?'POST':'GET',headers:{'X-HX-Session':token,...(body?{'Content-Type':'application/json'}:{}),...(key?{'X-HX-Windows':key}:{})},...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(30000)});
  if(accessDenied(response))throw Error(accessMessage);if(!response.ok)throw Error('Operação indisponível. Confira escopo, WSL e dados locais.');return html==='pdf'?response.blob():html?response.text():response.json();
}
el('security-connect').addEventListener('click',async()=>{
  try{const report=await api('/api/developer/projects');el('security-project').replaceChildren(...report.projects.map(project=>{const option=document.createElement('option');option.value=project.name;option.textContent=project.name;return option;}));el('security-status').textContent='Escolha um projeto e autorize somente a leitura estática.';el('security-authorize').checked=false;}
  catch(error){el('security-status').textContent=error.message;}
});
el('security-project').addEventListener('change',()=>{el('security-authorize').checked=false;el('security-baseline').replaceChildren(new Option('Sem comparação',''));lastReport=null;renderEvidence(el('security-evidence'),null);el('security-download').disabled=true;el('security-pdf').disabled=true;});
el('security-audit').addEventListener('click',async()=>{
  if(!el('security-authorize').checked||!el('security-project').value){el('security-status').textContent='Escolha o projeto e autorize a leitura.';return;}
  el('security-audit').disabled=true;
  try{
    const report=await api('/api/security/audit',{project:el('security-project').value,allowRead:true,...(el('security-baseline').value?{previous:el('security-baseline').value}:{})});lastReport=report.id;renderEvidence(el('security-evidence'),report);el('security-download').disabled=false;el('security-pdf').disabled=false;
    el('security-status').textContent=`${report.coverage.files} arquivos Python analisados · ${report.findings.length} indícios · ${report.coverage.skipped} ignorados · ${report.coverage.unparsed} não interpretados${report.coverage.limited?' · limite de cobertura atingido':''}. Ausência de indícios não comprova segurança.`;
    if(report.comparison)el('security-status').textContent+=` Reteste: ${report.comparison.remaining} repetidos, ${report.comparison.new} novos, ${report.comparison.notObserved} não observados; alterações de linha e cobertura podem afetar a comparação.`;
    el('security-findings').replaceChildren(...report.findings.map(finding=>{const row=document.createElement('tr');for(const value of [finding.file,finding.line,finding.cwe,finding.severity,finding.message]){const td=document.createElement('td');td.textContent=value;row.append(td);}return row;}));
  }catch(error){el('security-status').textContent=error.message;}finally{el('security-audit').disabled=false;el('security-authorize').checked=false;}
});
el('security-pdf').addEventListener('click',async()=>{if(!lastReport)return;el('security-pdf').disabled=true;try{const blob=await api('/api/security/reports/'+lastReport+'/pdf',undefined,'pdf'),url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download='hx-security-'+lastReport+'.pdf';link.click();el('security-status').textContent='Relatório PDF exportado. O JSON original permanece preservado.';setTimeout(()=>URL.revokeObjectURL(url),1000);}catch{el('security-status').textContent='Não foi possível exportar o PDF. O relatório foi preservado; tente novamente.';}finally{el('security-pdf').disabled=false;}});
el('security-baselines-load').addEventListener('click',async()=>{try{const result=await api('/api/security/reports');const empty=document.createElement('option');empty.value='';empty.textContent='Sem comparação';el('security-baseline').replaceChildren(empty,...result.reports.filter(report=>report.project===el('security-project').value).map(report=>{const option=document.createElement('option');option.value=report.id;option.textContent=new Date(report.createdAt).toLocaleString('pt-BR')+' · '+report.findings+' indícios';return option;}));}catch(error){el('security-status').textContent=error.message;}});
el('security-download').addEventListener('click',async()=>{
  if(!lastReport)return;
  try{const html=await api('/api/security/reports/'+lastReport+'/html',undefined,true),url=URL.createObjectURL(new Blob([html],{type:'text/html;charset=utf-8'}));const link=document.createElement('a');link.href=url;link.download='hx-security-'+lastReport+'.html';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(error){el('security-status').textContent=error.message;}
});
el('professor-load').addEventListener('click',async()=>{
  try{
    const catalog=await api('/api/cyberlab/catalog');el('professor-status').textContent=catalog.limits;
    el('professor-lessons').replaceChildren(...catalog.lessons.map(lesson=>{
      const article=document.createElement('article');article.className='lesson';const title=document.createElement('h3'),body=document.createElement('p'),question=document.createElement('p'),form=document.createElement('form'),feedback=document.createElement('p');
      title.textContent=lesson.title+(lesson.completed?' · concluída':'');body.textContent=lesson.body;question.textContent=lesson.question;feedback.setAttribute('role','status');article.append(title,body,question);
      for(const [choice,text] of lesson.choices.entries()){const label=document.createElement('label'),radio=document.createElement('input');radio.type='radio';radio.name='choice';radio.value=String(choice);radio.required=true;label.append(radio,document.createTextNode(text));form.append(label);}
      const send=document.createElement('button');send.type='submit';send.textContent='Verificar resposta';form.append(send);
      form.addEventListener('submit',async event=>{event.preventDefault();send.disabled=true;try{const result=await api('/api/cyberlab/answer',{lesson:lesson.id,choice:Number(new FormData(form).get('choice'))});feedback.textContent=result.feedback;if(result.completed)title.textContent=lesson.title+' · concluída';}catch(error){feedback.textContent=error.message;}finally{send.disabled=false;}});
      article.append(form,feedback);
      if(lesson.lab){const run=document.createElement('button'),output=document.createElement('pre');run.type='button';run.textContent='Executar laboratório sintético';run.addEventListener('click',async()=>{run.disabled=true;try{const result=await api('/api/cyberlab/lab',{id:lesson.lab,allowSimulation:true});output.textContent=result.environment+'\n\n'+(result.cases?result.cases.map(item=>'Entrada: '+item.input+'\nConsulta concatenada: '+item.unsafeRows+' registros\nConsulta parametrizada: '+item.parameterizedRows+' registros').join('\n\n'):'Hash original: '+result.original+'\nHash alterado: '+result.changed+'\nConteúdo correspondente: '+(result.matches?'sim':'não'))+'\n\n'+result.conclusion;}catch(error){output.textContent=error.message;}finally{run.disabled=false;}});article.append(run,output);}
      return article;
    }));
  }catch(error){el('professor-status').textContent=error.message;}
});
