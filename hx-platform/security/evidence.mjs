import {createHash} from 'node:crypto';
const digest=value=>createHash('sha256').update(value).digest('hex');
const canonical=value=>JSON.stringify(value,(_key,item)=>item&&typeof item==='object'&&!Array.isArray(item)?Object.fromEntries(Object.keys(item).sort().map(key=>[key,item[key]])):item);
const hash=report=>{const {integrity,...payload}=report;const {sha256,...proof}=integrity||{};return digest(canonical({...payload,integrity:proof}));};
const validHash=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
export function verifyReport(report){
  if(!report.integrity)return false;
  if(report.integrity.schema!=='hx-report-sha256-v1'||!Number.isSafeInteger(report.integrity.revision)||report.integrity.revision<1||report.integrity.sha256!==hash(report))throw Error('Integridade do relatorio nao confere');
  return true;
}
export function sealReport(report){
  const previous=report.integrity;report.integrity={schema:'hx-report-sha256-v1',revision:(previous?.revision||0)+1,...(previous?{previousSha256:previous.sha256}:{})};report.integrity.sha256=hash(report);return report;
}
const webRules=['cors-reflection','missing-csp','missing-framing','missing-nosniff','missing-hsts','cookie-attributes'];
const staticRules=['shell','dynamic','deserialize','sql','secret','debug'];
const key=finding=>JSON.stringify([finding.rule,finding.file,finding.line,finding.cwe]);
function observations(report){
  if(report.engine==='hx-python-ast-v1')return (report.evidence||[]).map((file,index)=>({id:'file-'+(index+1),kind:'source-file',recordedAt:report.createdAt,...file}));
  if(report.engine==='http-lab-synthetic')return ['invalidRejected','validAccepted','bypass','fixedRejected'].map((control,index)=>({id:'lab-'+(index+1),kind:'synthetic-control',control,passed:report.lab?.[control]===true,sourceSha256:report.coverage?.sourceSha256,recordedAt:report.finishedAt}));
  if(report.engine==='nmap-tcp-connect')return [...(report.assets||[]).flatMap(asset=>asset.ports.map(port=>({id:`tcp-${asset.address}-${port.port}`,kind:'tcp-state',address:asset.address,...port,sourceSha256:report.xmlSha256,recordedAt:report.finishedAt}))),...(report.cveLookups||[]).map((query,index)=>({id:'nvd-'+(index+1),kind:'cve-candidates',cpe:query.cpe,source:query.source,queriedAt:query.queriedAt,sourceSha256:query.responseSha256,total:query.total,returned:query.candidates.length,truncated:query.truncated}))];
  return report.observations||(report.responses||[]).map((sample,index)=>({id:'http-'+(index+1),...sample}));
}
function ledger(report,items){
  const entries=[],refs=items.filter(item=>validHash(item.bodySha256||item.sha256||item.sourceSha256)).map(item=>item.id),add=(surface,riskArea,outcome,evidenceRefs,reason)=>entries.push({surface,riskArea,outcome,evidenceRefs,reason});
  if(report.engine==='http-bounded')for(const url of report.urls||[]){
    const samples=items.filter(item=>item.url===url),base=samples.find(item=>item.probe==='baseline'),complete=samples.length===3&&samples.every(item=>item.status>=200&&item.status<300&&refs.includes(item.id));
    for(const rule of webRules){
      const relevant=(rule==='cors-reflection'?samples:samples.filter(item=>item.probe==='baseline')).map(item=>item.id).filter(id=>refs.includes(id));
      const found=report.findings.some(finding=>finding.file===url&&finding.rule===rule);
      const notApplicable=base&&(rule==='missing-hsts'&&new URL(url).protocol==='http:'||['missing-csp','missing-framing'].includes(rule)&&base.contentTypeKnown&&!base.html||rule==='cookie-attributes'&&base.cookieCount===0);
      add(url,rule,!complete?'inconclusive':found?'observed':notApplicable?'not-applicable':'not-observed',relevant,!complete?'Controles HTTP completos e bem sucedidos indisponiveis.':found?'Observacao registrada; impacto depende do contexto.':notApplicable?'Condicao da verificacao ausente nesta resposta.':'Nao observado nas respostas delimitadas; nao atesta seguranca.');
    }
  }
  else if(report.engine==='http-access-check')for(const [index,url] of (report.urls||[]).entries()){
    const resource=index===0?'A':'B',check=report.access?.checks?.find(item=>item.resource===resource),samples=items.filter(item=>item.resource===resource),complete=report.access?.baselineValidated===true&&refs.length===4;
    add(url,'declared-access-matrix',!complete||!check||check.result==='inconclusive'?'inconclusive':check.result==='denied'?'not-observed':'observed',samples.map(item=>item.id).filter(id=>refs.includes(id)),complete?'Somente a matriz de contas e objetos declarada pelo operador.':'Titularidade ou respostas completas nao confirmadas.');
  }
  else if(report.engine==='hx-python-ast-v1')for(const rule of staticRules){
    const c=report.coverage||{},complete=report.status==='completed'&&c.files>0&&c.skipped===0&&c.unparsed===0&&!c.limited&&!c.findingLimitReached&&items.every(item=>item.parsed===true)&&refs.length===items.length;
    add('Arquivos Python lidos',rule,!complete?'inconclusive':report.findings.some(item=>item.rule===rule)?'observed':'not-observed',refs,complete?'Regra AST heuristica; nao confirma exploracao.':'Cobertura parcial, vazia ou sem metadados de parsing; sem conclusao negativa.');
  }
  else if(report.engine==='nmap-tcp-connect')for(const address of report.targets||[])for(const port of report.ports||[]){
    const item=items.find(item=>item.kind==='tcp-state'&&item.address===address&&item.port===port),found=item&&refs.includes(item.id),surface=address+':'+port;
    add(surface,'tcp-state',found?'observed':'inconclusive',found?[item.id]:[],found?'Estado de porta observado; nao e achado de vulnerabilidade.':'Porta solicitada sem evidencia XML correspondente.');
    if(report.mode==='services')add(surface,'service-identification',found&&item.state==='open'&&(item.product||item.version)?'observed':found&&item.state==='closed'?'not-applicable':'inconclusive',found?[item.id]:[],'Banner e versao nao confirmam CVEs.');
  }
  else if(report.engine==='http-lab-synthetic')add('HTTP/SQLite proprio offline','synthetic-sqli',items.length===4&&items.every(item=>item.passed)&&refs.length===4?'observed':'inconclusive',refs,'Falha e correcao verificadas somente na aplicacao sintetica.');
  for(const item of items.filter(item=>item.kind==='cve-candidates'))add(item.cpe,'cpe-cve-candidates',refs.includes(item.id)?'observed':'inconclusive',refs.includes(item.id)?[item.id]:[],'Somente correlacao com NVD; candidatas nao comprovam exploracao.');
  for(const finding of report.findings||[])if(!finding.evidenceRefs.length)add(finding.file,finding.rule,'inconclusive',[],'Achado sem vinculo a evidencia disponivel.');
  if(!entries.length)add('Escopo sem evidencias','execution','inconclusive',[],'Nenhuma verificacao com cobertura registrada.');
  if(report.status!=='completed')for(const entry of entries){entry.outcome='inconclusive';entry.reason='Execucao incompleta; nao permite concluir ausencia de falha.';}
  return {entries,gaps:entries.filter(entry=>entry.outcome==='inconclusive').length,notice:'Cobertura somente dos itens listados. Classes, ativos e caminhos nao listados nao foram testados; nao observado nao significa seguro.'};
}
function retest(previous,report){
  const verified=verifyReport(previous),verdicts=[];
  for(const finding of previous.findings||[]){
    const current=report.findings.find(item=>key(item)===key(finding)),entry=report.coverageLedger.entries.find(item=>item.surface===finding.file&&item.riskArea===finding.rule);
    const linked=verified&&finding.evidenceRefs?.length>0&&report.status==='completed';let verdict='inconclusive',reason='Evidencia anterior, cobertura ou controles comparaveis insuficientes.';
    if(linked&&current?.evidenceRefs?.length&&entry?.outcome==='observed'){verdict='reproduced';reason='A mesma observacao foi repetida com novas evidencias no escopo correspondente.';}
    else if(linked&&!current&&entry?.outcome==='not-observed'){
      if(report.engine==='http-access-check'&&previous.access?.baselineValidated&&report.access?.baselineValidated){verdict='fixed';reason='Titulares continuam validos e o acesso cruzado foi recusado na matriz declarada.';}
      else if(report.engine==='http-bounded'){
        const before=previous.observations?.find(item=>item.url===finding.file&&item.probe==='baseline'),after=report.observations.find(item=>item.url===finding.file&&item.probe==='baseline');
        if(before&&after&&before.status>=200&&before.status<300&&before.status===after.status&&before.bodySha256===after.bodySha256){verdict='fixed';reason='Observacao de configuracao tratada; controle de conteudo/status permaneceu comparavel.';}
      }
    }
    if(report.engine==='hx-python-ast-v1'){verdict='inconclusive';reason=current?'Indicio AST permanece; nao comprova exploracao.':'Indicio nao observado; mudanca estatica nao comprova correcao.';}
    const relevant=entry?.evidenceRefs||current?.evidenceRefs||[];
    verdicts.push({findingId:finding.id||key(finding),verdict,reason,previousEvidenceRefs:finding.evidenceRefs||[],evidenceRefs:relevant});
  }
  return {baseline:{id:previous.id,integrity:verified?'verified':'legacy',revision:previous.integrity?.revision||null,sha256:previous.integrity?.sha256||null},verdicts,summary:Object.fromEntries(['reproduced','fixed','inconclusive'].map(verdict=>[verdict,verdicts.filter(item=>item.verdict===verdict).length])),notice:'Vereditos valem para as observacoes e controles registrados. Nao equivalem a certificacao nem correcao completa do sistema.'};
}
export function completeReport(report,{previous}={}){
  report.observations=observations(report);const available=new Set(report.observations.filter(item=>validHash(item.bodySha256||item.sha256||item.sourceSha256)).map(item=>item.id));
  report.findings=(report.findings||[]).map((finding,index)=>{
    const refs=finding.evidenceRefs||(report.engine==='hx-python-ast-v1'?report.observations.filter(item=>item.file===finding.file).map(item=>item.id):report.engine==='http-lab-synthetic'?report.observations.map(item=>item.id):[]);
    return {...finding,id:'finding-'+digest(key(finding)).slice(0,16)+'-'+(index+1),evidenceRefs:refs.filter(id=>available.has(id))};
  });
  report.evidenceBindings=report.findings.map(finding=>({findingId:finding.id,observationIds:finding.evidenceRefs}));report.coverageLedger=ledger(report,report.observations);
  if(previous)report.retest=retest(previous,report);
  return sealReport(report);
}
