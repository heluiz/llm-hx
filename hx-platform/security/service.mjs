import {readFile,mkdir,lstat} from 'node:fs/promises';
import {join} from 'node:path';
import {randomBytes} from 'node:crypto';
import {atomicJson} from '../evaluation/session.mjs';
import {ProjectService} from '../developer/projects.mjs';
const escape=value=>String(value).replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
export function reportHtml(report){
  return '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Relatorio HX Security</title><h1>HX Security — triagem estatica</h1><p>Projeto: '+escape(report.project)+'</p><p>Data: '+escape(report.createdAt)+'</p><p>Indicios sujeitos a revisao. Nenhum teste intrusivo ou codigo do projeto foi executado.</p><table><thead><tr><th>Arquivo</th><th>Linha</th><th>Regra</th><th>Prioridade</th><th>Revisao sugerida</th></tr></thead><tbody>'+report.findings.map(f=>'<tr><td>'+escape(f.file)+'</td><td>'+escape(f.line)+'</td><td>'+escape(f.cwe)+'</td><td>'+escape(f.severity)+'</td><td>'+escape(f.message)+'</td></tr>').join('')+'</tbody></table><h2>Cobertura e limites</h2><pre>'+escape(JSON.stringify(report.coverage,null,2))+'</pre><ul>'+report.limitations.map(s=>'<li>'+escape(s)+'</li>').join('')+'</ul></html>';
}
export class SecurityService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',data=join(root,'HX-state','security'),projects=new ProjectService()}={}){Object.assign(this,{data,projects});}
  async audit(input){
    if(input?.allowRead!==true||typeof input.project!=='string'||!/^[a-z0-9][a-z0-9_-]{0,63}$/.test(input.project))throw Error('Autorize o projeto local para analise');
    const scannerSource=await readFile(new URL('./scanner.py',import.meta.url),'utf8');
    const result=await this.projects.call({action:'audit',name:input.project,allowRead:true,scannerSource});
    const id=randomBytes(16).toString('hex');const report={id,project:input.project,createdAt:new Date().toISOString(),authorization:{scope:'local-project-static',project:input.project},...result};
    await mkdir(this.data,{recursive:true});await atomicJson(join(this.data,id+'.json'),report);return report;
  }
  async load(id){
    if(!/^[a-f0-9]{32}$/.test(id))throw Error('Relatorio invalido');
    const path=join(this.data,id+'.json'),stat=await lstat(path);if(!stat.isFile()||stat.isSymbolicLink()||stat.size>2*1024*1024)throw Error('Relatorio invalido');
    return JSON.parse(await readFile(path,'utf8'));
  }
}
