import {PublicError} from '../errors.mjs';
import {mkdir,readFile,lstat} from 'node:fs/promises';
import {join} from 'node:path';
import {randomBytes} from 'node:crypto';
import {controlDirectory} from '../windows/service.mjs';
import {atomicJson} from '../evaluation/session.mjs';
export const catalog=[
  {id:'developer',name:'HX Developer',scope:'Edicao, testes e Git no projeto WSL; ate tres rodadas autorizadas.'},
  {id:'research',name:'Pesquisa / MCP hx_read_page',scope:'URLs HTTPS exatas, navegador descartavel; ate quatro chamadas MCP por execucao.'},
  {id:'mcp-documents',name:'MCP hx_read_project_document',scope:'Somente SPEC, PLAN, PROGRESS e RELATORIO do projeto da concessao.'},
  {id:'static-audit',name:'Triagem Python / MCP hx_audit_project',scope:'AST limitado, sem executar codigo; indicios exigem revisao.'},
  {id:'terminal',name:'Terminal offline',scope:'Comando autorizado em projeto somente leitura, sem rede.'},
  {id:'windows-documents',name:'Documentos Windows',scope:'Exportar documentos e abrir somente pasta/plano exportado.'},
  {id:'network-inventory',name:'Inventario Nmap / CVEs',scope:'TCP em IPv4 publico ou privado exato; sondagens leves exigem aprovacao adicional; CVEs candidatas pelo CPE detectado.'},
  {id:'authenticated-audit',name:'Auditoria autenticada e matriz de acesso',scope:'Bearer protegido por DPAPI, projeto/origem/prefixo; ate seis GETs na auditoria ou quatro na matriz de dois objetos.'},
  {id:'web-audit',name:'Auditoria web/API e laboratorio HTTP',scope:'Ate duas URLs exatas publicas ou privadas, seis GETs; Bearer exige politica propria; SQLi somente em laboratorio sintetico offline.'}
];
const project=name=>typeof name==='string'&&/^[a-z0-9][a-z0-9_-]{0,63}$/.test(name);
export class ToolPolicies {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',data=join(controlDirectory(root),'tool-policies'),projects}={}){Object.assign(this,{data,projects});this.tail=Promise.resolve();}
  async get(name){
    if(!project(name))throw new PublicError('Projeto invalido');const path=join(this.data,name+'.json');let stat;try{stat=await lstat(path);}catch(error){if(error.code==='ENOENT')return {project:name,disabled:[]};throw error;}
    if(!stat.isFile()||stat.isSymbolicLink()||stat.size>8192)throw new PublicError('Politica invalida');const value=JSON.parse(await readFile(path,'utf8'));if(value.project!==name||!Array.isArray(value.disabled)||value.disabled.some(id=>!catalog.some(tool=>tool.id===id)))throw new PublicError('Politica invalida');return value;
  }
  async require(id,name){if(!catalog.some(tool=>tool.id===id)||(await this.get(name)).disabled.includes(id))throw new PublicError('Ferramenta desativada para este projeto');}
  admit(id,name,action){const next=this.tail.then(async()=>{await this.require(id,name);return action();});this.tail=next.catch(()=>{});return next;}
  set(input){const next=this.tail.then(()=>this.write(input));this.tail=next.catch(()=>{});return next;}
  async write(input){
    if(input?.allowPolicyChange!==true||!project(input.project)||!Array.isArray(input.disabled)||input.disabled.length>catalog.length||input.disabled.some(id=>typeof id!=='string'||!catalog.some(tool=>tool.id===id)))throw new PublicError('Autorize a politica do projeto');
    await this.projects.detail(input.project);const previous=await this.get(input.project);await mkdir(this.data,{recursive:true});
    await atomicJson(join(this.data,input.project+'.before-'+randomBytes(8).toString('hex')+'.json'),previous);
    const policy={project:input.project,disabled:[...new Set(input.disabled)],updatedAt:new Date().toISOString(),scope:'Somente ferramentas desta ponte. Nao restringe shell Linux, programas externos ou acoes manuais.'};await atomicJson(join(this.data,input.project+'.json'),policy);return policy;
  }
}
