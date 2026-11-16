import {PublicError} from '../errors.mjs';
import {completeReport,verifyReport} from './evidence.mjs';
import {networkScope} from './network.mjs';
import {readHttp} from './http-read.mjs';
import {randomBytes,createHash} from 'node:crypto';
import {mkdir,readFile,readdir,lstat} from 'node:fs/promises';
import {join} from 'node:path';
import {controlDirectory} from '../windows/service.mjs';
import {atomicJson} from '../evaluation/session.mjs';
import {inspectProcess} from '../runtime/lease.mjs';
import {setTimeout} from 'node:timers/promises';
import {CredentialVault} from './credentials.mjs';
import {accessFields,auditAccess} from './access.mjs';

export function webScope(input){
  if(input?.allowWebAudit!==true||!Array.isArray(input.urls)||!input.urls.length||input.urls.length>2)throw new PublicError('Autorize ate duas URLs exatas');
  const urls=input.urls.map(value=>{
    if(typeof value!=='string'||value.length>1000)throw new PublicError('URL invalida');let url;try{url=new URL(value);}catch{throw new PublicError('URL invalida');}
    if(!['http:','https:'].includes(url.protocol)||url.username||url.password||url.search||url.hash||Number(url.port|| (url.protocol==='https:'?443:80))===Number(process.env.LLMHX_PORT||8077))throw new PublicError('URL fora do escopo');
    networkScope({project:input.project,targets:[url.hostname],ports:[Number(url.port||(url.protocol==='https:'?443:80))],authorization:input.authorization,allowScan:true});
    return url.href;
  });
  if(new Set(urls.map(value=>new URL(value).origin)).size!==1)throw new PublicError('Use somente uma origem autorizada');
  if(input.credentialId!=null&&(input.allowAuthenticatedAudit!==true||typeof input.credentialId!=='string'||!/^[a-f0-9]{32}$/.test(input.credentialId)))throw new PublicError('Autorize o uso da credencial selecionada');
  return {project:input.project,authorization:input.authorization.trim(),urls:[...new Set(urls)],...(input.credentialId?{credentialIds:[input.credentialId]}:{})};
}
const origins=['https://hx-probe.invalid','https://hx-check.invalid'];
export async function auditWeb(scope,{authorization,signal,read=readHttp,delay=()=>setTimeout(250,undefined,{signal})}={}){
  const responses=[],findings=[],observations=[];let requests=0;
  for(const value of scope.urls){
    const url=new URL(value),samples=[];
    for(const origin of [null,...origins]){signal?.throwIfAborted();const sample=await read(url,{origin,authorization,signal});sample.observedAt=new Date().toISOString();samples.push(sample);requests++;await delay();}
    const [base,a,b]=samples,h=base.headers,html=String(h['content-type']||'').includes('text/html');
    const captured=samples.map((sample,index)=>({id:'http-'+(observations.length+index+1),url:value,method:'GET',probe:index===0?'baseline':'cors-'+index,observedAt:sample.observedAt,status:sample.status,bytes:sample.bytes,bodySha256:sample.sha256,contentTypeKnown:!!sample.headers['content-type'],html:String(sample.headers['content-type']||'').includes('text/html'),cookieCount:(sample.headers['set-cookie']||[]).length}));observations.push(...captured);
    const finding=(rule,cwe,severity,message,evidence,verified=false)=>findings.push({rule,file:value,line:'GET',cwe,severity,message,evidence,verified,evidenceRefs:(rule==='cors-reflection'?captured:captured.slice(0,1)).map(item=>item.id)});
    if(a.headers['access-control-allow-origin']===origins[0]&&b.headers['access-control-allow-origin']===origins[1]&&[a,b].every(sample=>sample.headers['access-control-allow-credentials']==='true'))finding('cors-reflection','CWE-942','media','Restringir origens CORS. Reflexao de duas origens arbitrarias com credenciais foi observada; impacto autenticado exige validacao adicional.','Duas origens .invalid refletidas com Access-Control-Allow-Credentials: true',true);
    if(base.status>=200&&base.status<300){
      if(html&&!h['content-security-policy'])finding('missing-csp','CWE-693','baixa','Definir CSP apropriada ao HTML. A ausencia nao comprova XSS.','Content-Security-Policy ausente');
      if(html&&!h['x-frame-options']&&!/frame-ancestors/i.test(h['content-security-policy']||''))finding('missing-framing','CWE-1021','baixa','Avaliar protecao contra enquadramento com CSP frame-ancestors.','X-Frame-Options e CSP frame-ancestors ausentes');
      if(!/^nosniff$/i.test(h['x-content-type-options']||''))finding('missing-nosniff','CWE-693','baixa','Enviar X-Content-Type-Options: nosniff.','nosniff ausente');
      if(url.protocol==='https:'&&!h['strict-transport-security'])finding('missing-hsts','CWE-319','baixa','Avaliar HSTS apos confirmar HTTPS em todo o escopo.','Strict-Transport-Security ausente');
    }
    const cookies=(h['set-cookie']||[]).slice(0,20).map(cookie=>({secure:/;\s*secure(?:;|$)/i.test(cookie),httpOnly:/;\s*httponly(?:;|$)/i.test(cookie),sameSite:/;\s*samesite=(strict|lax|none)/i.exec(cookie)?.[1]?.toLowerCase()||null}));
    if(cookies.some(cookie=>!cookie.httpOnly||!cookie.sameSite||url.protocol==='https:'&&!cookie.secure))finding('cookie-attributes','CWE-614','baixa','Revisar finalidade e atributos dos cookies; cookies acessiveis a scripts podem ser intencionais.','Atributos ausentes; nomes e valores de cookies nao armazenados');
    const headers=Object.fromEntries(['content-type','server','x-powered-by','content-security-policy','x-frame-options','x-content-type-options','strict-transport-security','referrer-policy'].filter(name=>typeof h[name]==='string').map(name=>[name,h[name].slice(0,1024)]));
    responses.push({url:value,status:base.status,bytes:base.bytes,bodySha256:base.sha256,redirectBlocked:[301,302,303,307,308].includes(base.status),...(authorization?{headerPresence:Object.fromEntries(Object.keys(headers).map(name=>[name,true]))}:{headers}),cookies});
  }
  return {findings,responses,observations,coverage:{urls:scope.urls.length,requests,bodyBytesLimit:262144,methods:['GET'],redirectsFollowed:0,authenticated:!!authorization},...(authorization?{authenticationNotice:'Bearer enviado manualmente pelo teste; CORS observado nao demonstra que um site externo obtem o token. Valores de cabecalhos e corpos nao foram armazenados.'}:{})};
}
export class WebAuditService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',data=join(controlDirectory(root),'web-audit'),projects,vault=new CredentialVault({root,projects}),scanner=auditWeb,inspect=inspectProcess}={}){Object.assign(this,{data,projects,vault,scanner,inspect});this.active=null;this.controller={pid:process.pid,startedMs:Date.now()-process.uptime()*1000};}
  async scan(input,{signal}={}){
    const scope=webScope(input);return this.execute(scope,async combined=>{
      const previous=input.previous?await this.load(input.previous):null;
      if(previous&&(previous.engine!=='http-bounded'||previous.project!==scope.project||JSON.stringify(previous.credentialIds||[])!==JSON.stringify(scope.credentialIds||[])||JSON.stringify([...previous.urls].sort())!==JSON.stringify([...scope.urls].sort())))throw new PublicError('Reteste exige o mesmo projeto, credenciais e URLs');
      const credential=scope.credentialIds?.length?await this.vault.resolve(scope.credentialIds[0],scope.project,scope.urls,{signal:combined}):undefined;
      combined.throwIfAborted();const result=await this.scanner(scope,{signal:combined,authorization:credential?.authorization});if(credential)result.authContexts=[credential.context];
      if(previous){const key=f=>JSON.stringify([f.rule,f.file]),before=new Set(previous.findings.map(key)),after=new Set(result.findings.map(key));result.comparison={previous:previous.id,remaining:[...after].filter(key=>before.has(key)).length,new:[...after].filter(key=>!before.has(key)).length,notObserved:[...before].filter(key=>!after.has(key)).length,notice:'Nao observado neste reteste nao comprova correcao completa; compare escopo, status HTTP e cobertura.'};}
      return {...result,previousReport:previous};
    },{signal});
  }
  async access(input,{signal}={}){
    const fields=accessFields(input),base=webScope({...input,allowWebAudit:true,credentialId:undefined});if(base.urls.length!==2)throw new PublicError('Informe duas URLs distintas');const scope={...base,...fields,expectedPolicy:'A pode acessar somente A; B pode acessar somente B'};
    return this.execute(scope,async combined=>{
      const previous=input.previous?await this.load(input.previous):null;
      if(previous&&(previous.engine!=='http-access-check'||previous.project!==scope.project||['urls','credentialIds','expectedIds','idKey'].some(key=>JSON.stringify(previous[key])!==JSON.stringify(scope[key]))))throw new PublicError('Reteste exige a mesma matriz, contas e objetos');
      const resolved=await Promise.all(scope.credentialIds.map(id=>this.vault.resolve(id,scope.project,scope.urls,{signal:combined})));combined.throwIfAborted();const result=await auditAccess(scope,{authorizations:resolved.map(item=>item.authorization),signal:combined});result.authContexts=resolved.map(item=>item.context);
      if(previous){const key=f=>JSON.stringify([f.rule,f.file]),before=new Set(previous.findings.map(key)),after=new Set(result.findings.map(key));result.comparison={previous:previous.id,remaining:[...after].filter(key=>before.has(key)).length,new:[...after].filter(key=>!before.has(key)).length,notObserved:[...before].filter(key=>!after.has(key)).length,notice:'Comparacao somente para a matriz declarada; nao atesta outros objetos, contas ou configuracoes.'};}return {...result,previousReport:previous};
    },{signal,engine:'http-access-check'});
  }
  async lab(input,{signal}={}){
    if(input?.allowLab!==true)throw new PublicError('Autorize o laboratorio sintetico');
    networkScope({project:input.project,authorization:'Laboratorio sintetico proprio offline',targets:['127.0.0.1'],ports:[1],allowScan:true});
    const scope={project:input.project,authorization:'Laboratorio proprio HTTP/SQLite; somente dados sinteticos',urls:[]};
    return this.execute(scope,async()=>{
      const labSource=await readFile(new URL('./http-lab.py',import.meta.url),'utf8'),sandboxSource=await readFile(new URL('../terminal/runner.py',import.meta.url),'utf8');
      const proof=await this.projects.call({action:'security-lab',labSource,sandboxSource});
      if(proof.bypass!==true||proof.fixedRejected!==true||proof.invalidRejected!==true||proof.validAccepted!==true)throw new PublicError('Laboratorio nao verificado');
      return {lab:proof,coverage:{synthetic:true,requests:4,sourceSha256:createHash('sha256').update(labSource).digest('hex')},findings:[{file:'HTTP sintetico /vulnerable',line:'GET',rule:'synthetic-sqli',cwe:'CWE-89',severity:'alta no laboratorio',verified:true,evidence:'Login invalido recusado; entrada SQL sintetica aceita na versao vulneravel e recusada apos parametrizacao.',message:'Usar parametros no driver. A validacao se aplica exclusivamente a este laboratorio descartavel.'}]};
    },{lab:true,signal});
  }
  async execute(scope,operation,{signal,lab=false,engine=lab?'http-lab-synthetic':'http-bounded'}={}){
    if(this.active)throw new PublicError('Auditoria web ocupada');const controller=new AbortController(),combined=AbortSignal.any([controller.signal,AbortSignal.timeout(35000),...(signal?[signal]:[])]);let finish,baseline;
    this.active={controller,project:scope.project,credentialIds:scope.credentialIds||[],done:new Promise(resolve=>finish=resolve)};
    const record={id:randomBytes(16).toString('hex'),...scope,engine,controller:this.controller,createdAt:new Date().toISOString(),status:'running',limitations:['Somente URLs privadas exatas; ate seis GETs, sem cookies, formularios, descoberta de caminhos ou redirecionamentos.',scope.credentialIds?.length?'Bearer selecionado exige aprovacao propria e fica restrito ao projeto, origem e prefixo; somente HTTPS fora do loopback.':'Nenhuma credencial enviada.','Ausencia de indicios nao comprova seguranca. A matriz de acesso e declarada pelo operador; variacoes de resposta podem ser inconclusivas.','O laboratorio SQLi testa somente aplicacao sintetica em namespace offline; nao aceita amostras.']};
    try{await this.projects.detail(scope.project);await mkdir(this.data,{recursive:true});await atomicJson(join(this.data,record.id+'.json'),record);combined.throwIfAborted();const {previousReport,...result}=await operation(combined);baseline=previousReport;combined.throwIfAborted();Object.assign(record,result,{status:'completed'});return record;}
    catch(error){record.status=combined.aborted?'cancelled':'error';record.error='Auditoria interrompida ou indisponivel';throw error;}
    finally{record.finishedAt=new Date().toISOString();try{completeReport(record,{previous:baseline});await mkdir(this.data,{recursive:true});await atomicJson(join(this.data,record.id+'.json'),record);}finally{this.active=null;finish();}}
  }
  async load(id){if(typeof id!=='string'||!/^[a-f0-9]{32}$/.test(id))throw new PublicError('Relatorio invalido');const path=join(this.data,id+'.json'),info=await lstat(path);if(!info.isFile()||info.isSymbolicLink()||info.size>262144)throw new PublicError('Relatorio invalido');const record=JSON.parse(await readFile(path,'utf8'));if(record.id!==id)throw new PublicError('Identidade invalida');verifyReport(record);return record;}
  async list(){let files;try{files=await readdir(this.data);}catch(error){if(error.code==='ENOENT')return {reports:[]};throw error;}const reports=[];for(const file of files.filter(name=>/^[a-f0-9]{32}\.json$/.test(name))){try{reports.push(await this.load(file.slice(0,-5)));}catch{}}return {reports:reports.sort((a,b)=>b.createdAt.localeCompare(a.createdAt)).slice(0,20)};}
  async close(){if(this.active){this.active.controller.abort();await this.active.done;}}
  async reconcile(){let interrupted=0;for(const record of (await this.list()).reports){if(record.status!=='running'||!record.controller)continue;const owner=await this.inspect(record.controller.pid);if(owner.alive&&(owner.startedMs===null||Math.abs(owner.startedMs-record.controller.startedMs)<=2000))continue;await atomicJson(join(this.data,record.id+'.before-recovery.json'),record);record.status='interrupted';record.finishedAt=new Date().toISOString();completeReport(record);await atomicJson(join(this.data,record.id+'.json'),record);interrupted++;}return {interrupted};}
}
