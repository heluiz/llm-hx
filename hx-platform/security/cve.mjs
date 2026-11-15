import {completeReport} from './evidence.mjs';
import {readHttp} from './http-read.mjs';
import {readFile,mkdir,lstat,copyFile} from 'node:fs/promises';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {atomicJson} from '../evaluation/session.mjs';
import {controlDirectory} from '../windows/service.mjs';

export function cpe23(value){
  if(typeof value!=='string'||value.length>256)throw Error('CPE invalido');
  if(/^cpe:\/[aho]:[a-zA-Z0-9_.~+-]+:[a-zA-Z0-9_.~+-]+:[a-zA-Z0-9_.~+-]+$/.test(value))return 'cpe:2.3:'+value.slice(5)+':*:*:*:*:*:*:*';
  if(/^cpe:2\.3:[aho]:[a-zA-Z0-9_.~+-]+:[a-zA-Z0-9_.~+-]+:[a-zA-Z0-9_.~+-]+(?::[a-zA-Z0-9_.~+*\-]+){7}$/.test(value))return value;
  throw Error('CPE exige produto e versao exatos suportados; nao adivinhar');
}
export function nvdSummary(data,cpe){
  if(!Number.isInteger(data?.totalResults)||data.totalResults<0||!Array.isArray(data.vulnerabilities)||data.vulnerabilities.length>20)throw Error('NVD invalido');
  const candidates=data.vulnerabilities.map(item=>{
    const cve=item.cve;if(!/^CVE-\d{4}-\d{4,}$/.test(cve?.id))throw Error('CVE invalido');
    const metric=(cve.metrics?.cvssMetricV40||cve.metrics?.cvssMetricV31||cve.metrics?.cvssMetricV30||cve.metrics?.cvssMetricV2||[])[0]?.cvssData;
    return {id:cve.id,description:String(cve.descriptions?.find(item=>item.lang==='en')?.value||'Sem descricao').slice(0,500),score:typeof metric?.baseScore==='number'&&metric.baseScore>=0&&metric.baseScore<=10?metric.baseScore:null,severity:String(metric?.baseSeverity||'nao informada').slice(0,20),url:'https://nvd.nist.gov/vuln/detail/'+cve.id};
  });
  return {cpe,source:'NVD CVE API 2.0',queriedAt:new Date().toISOString(),total:data.totalResults,truncated:data.totalResults>candidates.length,candidates,notice:'Candidatos associados ao CPE informado pelo servico. Banner pode ser falso, versao pode ter backport e condicoes adicionais podem impedir exploracao. Nao confirma vulnerabilidade nem ausencia de outras CVEs.'};
}
export class CveService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',data=join(controlDirectory(root),'cve-cache'),network,read=readHttp,now=Date.now}={}){Object.assign(this,{data,network,read,now});this.lastQuery=-Infinity;this.active=false;}
  async lookup(input,{signal}={}){
    if(input?.allowCveLookup!==true||this.active)throw Error('Autorize a consulta CPE ao NVD');const controller=new AbortController(),combined=AbortSignal.any([controller.signal,...(signal?[signal]:[])]);let finish;this.active={controller,project:input.project,done:new Promise(resolve=>finish=resolve)};
    try{
      const report=await this.network.load(input.id),available=report.assets?.flatMap(asset=>asset.ports.flatMap(port=>port.cpe||[]))||[];
      if(report.status!=='completed'||!available.includes(input.cpe))throw Error('Selecione um CPE do inventario concluido');
      const cpe=cpe23(input.cpe);if((report.cveLookups||[]).some(item=>item.cpe===cpe))return report;
      if((report.cveLookups||[]).length>=3)throw Error('Limite de tres CPEs por inventario');
      const path=join(this.data,createHash('sha256').update(cpe).digest('hex')+'.json');let result;
      try{const stat=await lstat(path);if(!stat.isFile()||stat.isSymbolicLink()||stat.size>65536)throw Error('Cache invalido');const cache=JSON.parse(await readFile(path,'utf8'));if(cache.cpe===cpe&&this.now()-Date.parse(cache.queriedAt)>=0&&this.now()-Date.parse(cache.queriedAt)<86400000&&Array.isArray(cache.candidates))result={...cache,cached:true};}catch(error){if(error.code!=='ENOENT')throw error;}
      if(!result){
        if(this.now()-this.lastQuery<6500)throw Error('Aguarde sete segundos entre consultas NVD');this.lastQuery=this.now();
        const url=new URL('https://services.nvd.nist.gov/rest/json/cves/2.0');url.searchParams.set('cpeName',cpe);url.searchParams.set('isVulnerable','');url.searchParams.set('resultsPerPage','20');
        const response=await this.read(url,{timeout:15000,maxBytes:2097152,signal:combined});combined.throwIfAborted();if(response.status!==200)throw Error('NVD indisponivel ou limite remoto');result=nvdSummary(JSON.parse(response.body.toString('utf8')),cpe);result.responseSha256=response.sha256;await mkdir(this.data,{recursive:true});await atomicJson(path,result);
      }
      combined.throwIfAborted();await copyFile(join(this.network.data,report.id+'.json'),join(this.network.data,report.id+'.before-cve-'+this.now()+'.json'));
      report.cveLookups=[...(report.cveLookups||[]),result];completeReport(report);await atomicJson(join(this.network.data,report.id+'.json'),report);return report;
    }finally{this.active=null;finish();}
  }
  async close(){if(this.active){this.active.controller.abort();await this.active.done;}}
}
