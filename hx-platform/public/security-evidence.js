const outcomes={observed:'Observado','not-observed':'Não observado','not-applicable':'Não se aplica',inconclusive:'Inconclusivo',reproduced:'Reproduzido',fixed:'Corrigido no escopo'};
const node=(tag,text)=>{const item=document.createElement(tag);item.textContent=text;return item;};
function table(headers,rows){const wrap=node('div','');wrap.className='table-wrap';const result=node('table',''),head=node('thead',''),line=node('tr','');for(const title of headers)line.append(node('th',title));head.append(line);const body=node('tbody','');for(const values of rows){const row=node('tr','');for(const value of values)row.append(node('td',value));body.append(row);}result.append(head,body);wrap.append(result);return wrap;}
export function renderEvidence(target,report){
  target.classList.add('evidence-panel');target.replaceChildren();if(!report)return;
  target.append(node('h3','Cobertura, evidências e reteste'));
  if(!report.coverageLedger){target.append(node('p','Relatório anterior sem registro detalhado de cobertura. Ausência de achados não comprova segurança.'));return;}
  target.append(node('p',`${report.coverageLedger.entries.length} verificações registradas · ${report.coverageLedger.gaps} lacunas inconclusivas. ${report.coverageLedger.notice}`));
  target.append(table(['Superfície','Verificação','Resultado','Evidências'],report.coverageLedger.entries.map(item=>[item.surface,item.riskArea,outcomes[item.outcome]||item.outcome,item.evidenceRefs.join(', ')||'Sem evidência vinculada'])));
  if(report.retest){target.append(node('h3','Vereditos do reteste'));const summary=report.retest.summary;target.append(node('p',`${summary.reproduced} reproduzidos · ${summary.fixed} corrigidos no escopo · ${summary.inconclusive} inconclusivos. ${report.retest.notice}`));target.append(table(['Achado anterior','Veredito','Fundamento'],report.retest.verdicts.map(item=>[item.findingId,outcomes[item.verdict]||item.verdict,item.reason])));}
  const details=node('details','');details.append(node('summary','Ver fontes e vínculos das evidências'),node('pre',JSON.stringify({observations:report.observations,bindings:report.evidenceBindings,baseline:report.retest?.baseline,integrity:report.integrity},null,2)));target.append(details);
  target.append(node('p',report.integrity?`Revisão ${report.integrity.revision} · SHA256 ${report.integrity.sha256}. O hash detecta alterações no registro; não é assinatura digital nem prova de segurança.`:'Sem manifesto de integridade.'));
}
