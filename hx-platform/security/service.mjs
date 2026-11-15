import {readFile,mkdir,lstat,readdir} from 'node:fs/promises';
import {join} from 'node:path';
import {randomBytes} from 'node:crypto';
import {atomicJson} from '../evaluation/session.mjs';
import {ProjectService} from '../developer/projects.mjs';
const escape=value=>String(value).replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
export function reportHtml(report){
  const network=report.engine==='nmap-tcp-connect',findings=report.findings||report.assets?.flatMap(asset=>asset.ports.map(port=>({file:asset.address,line:port.port,cwe:port.state,severity:'inventario',message:`${port.service||'Servico desconhecido'} (${port.method||'sem identificacao'}). Estado de porta nao comprova vulnerabilidade.`})))||[];
  return '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Relatorio HX Security</title><style>body{font:10pt Arial,sans-serif;color:#182821;line-height:1.35}h1{font-size:22pt;color:#123d2b}h2{font-size:13pt;margin-top:16pt}small{color:#52625a}table{border-collapse:collapse;width:100%;font-size:8.5pt}th{background:#e4f2e9;text-align:left}td,th{border:1px solid #c3d1c9;padding:5pt;overflow-wrap:anywhere}th:nth-child(4){white-space:nowrap}tr{break-inside:avoid}thead{display:table-header-group}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f0f5f2;padding:8pt;font-size:8pt;line-height:1.25}footer{margin-top:18pt;border-top:1px solid #b6c6bc;font-size:8pt}</style><small>LLM-HX / EVIDENCIAS LOCAIS</small><h1>HX Security — '+(network?'inventario autorizado':'triagem estatica')+'</h1><p>Projeto: <strong>'+escape(report.project)+'</strong><br>Data: '+escape(report.createdAt)+'<br>Identificador: '+escape(report.id||'')+'</p><h2>Resumo executivo</h2><p>'+escape(network?`${report.assets?.length||0} ativos registrados no escopo de portas TCP. Nao houve exploracao nem comprovacao de CVEs.`:`${report.coverage?.files||0} arquivos Python analisados; ${findings.length} indicios para revisao. Nenhum codigo do projeto foi executado.`)+'</p><p>Ausencia de indicios nao comprova seguranca. Prioridades sao de triagem; confirme contexto e impacto antes de concluir.</p><h2>Escopo e autorizacao</h2><pre>'+escape(JSON.stringify(report.authorization||{evidence:report.authorization,targets:report.targets,ports:report.ports},null,2))+'</pre><h2>Evidencias tecnicas</h2><table><thead><tr><th>Arquivo / ativo</th><th>Linha / porta</th><th>Referencia / estado</th><th>Prioridade</th><th>Revisao sugerida</th></tr></thead><tbody>'+findings.map(f=>'<tr><td>'+escape(f.file)+'</td><td>'+escape(f.line)+'</td><td>'+escape(f.cwe)+'</td><td>'+escape(f.severity)+'</td><td>'+escape(f.message)+'</td></tr>').join('')+'</tbody></table>'+(report.comparison?'<h2>Reteste</h2><pre>'+escape(JSON.stringify(report.comparison,null,2))+'</pre>':'')+'<h2>Cobertura e limites</h2><pre>'+escape(JSON.stringify(report.coverage||{targets:report.targets,ports:report.ports,xmlSha256:report.xmlSha256},null,2))+'</pre><ul>'+report.limitations.map(s=>'<li>'+escape(s)+'</li>').join('')+'</ul><footer>Gerado localmente. Preservar o JSON original e seus hashes para verificacao independente. Nenhum resultado constitui certificacao de seguranca.</footer></html>';
}
export class SecurityService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',data=join(root,'HX-state','security'),projects=new ProjectService()}={}){Object.assign(this,{data,projects});}
  async audit(input){
    if(input?.allowRead!==true||typeof input.project!=='string'||!/^[a-z0-9][a-z0-9_-]{0,63}$/.test(input.project))throw Error('Autorize o projeto local para analise');
    const previous=input.previous?await this.load(input.previous):null;if(previous&&previous.project!==input.project)throw Error('Reteste exige o mesmo projeto');
    const scannerSource=await readFile(new URL('./scanner.py',import.meta.url),'utf8');
    const result=await this.projects.call({action:'audit',name:input.project,allowRead:true,scannerSource});
    const id=randomBytes(16).toString('hex');const report={id,project:input.project,createdAt:new Date().toISOString(),authorization:{scope:'local-project-static',project:input.project},...result};
    if(previous){const key=f=>JSON.stringify([f.file,f.line,f.rule,f.cwe]);const before=new Set(previous.findings.map(key)),after=new Set(report.findings.map(key));report.comparison={previous:previous.id,remaining:[...after].filter(k=>before.has(k)).length,new:[...after].filter(k=>!before.has(k)).length,notObserved:[...before].filter(k=>!after.has(k)).length,notice:'Nao observado nao significa corrigido: mudancas de linha ou cobertura afetam a comparacao.'};}
    await mkdir(this.data,{recursive:true});await atomicJson(join(this.data,id+'.json'),report);return report;
  }
  async load(id){
    if(!/^[a-f0-9]{32}$/.test(id))throw Error('Relatorio invalido');
    const path=join(this.data,id+'.json'),stat=await lstat(path);if(!stat.isFile()||stat.isSymbolicLink()||stat.size>2*1024*1024)throw Error('Relatorio invalido');
    return JSON.parse(await readFile(path,'utf8'));
  }
  async list(){let files;try{files=await readdir(this.data);}catch(error){if(error.code==='ENOENT')return {reports:[]};throw error;}const reports=[];for(const file of files.filter(name=>/^[a-f0-9]{32}\.json$/.test(name))){try{const r=await this.load(file.slice(0,-5));reports.push({id:r.id,project:r.project,createdAt:r.createdAt,findings:r.findings.length});}catch{}}return {reports:reports.sort((a,b)=>b.createdAt.localeCompare(a.createdAt)).slice(0,30)};}
}
