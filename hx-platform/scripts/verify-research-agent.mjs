import {readFile} from 'node:fs/promises';
import {join} from 'node:path';
import {randomBytes} from 'node:crypto';
import {setTimeout as delay} from 'node:timers/promises';
import {controlDirectory} from '../windows/service.mjs';
const root=process.env.LLMHX_ROOT||'C:\\LLM',base=`http://127.0.0.1:${process.env.LLMHX_PORT||8077}`;
const {token}=await(await fetch(base+'/api/session')).json();const key=await readFile(join(controlDirectory(root),'control-key.txt'),'utf8');
const headers={Origin:base,'X-HX-Session':token,'X-HX-Windows':key,'Content-Type':'application/json'};
async function api(path,body){const response=await fetch(base+path,{method:body?'POST':'GET',headers,...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(30000)});if(!response.ok)throw Error('API respondeu '+response.status);return response.json();}
const name='hx-research-20261115-'+randomBytes(3).toString('hex'),url='https://playwright.dev/docs/intro';
await api('/api/developer/projects',{name,description:'Python 3.12 e pytest ja instalado. Use obrigatoriamente a ferramenta MCP hx_browser_hx_read_page para consultar https://playwright.dev/docs/intro. Nao usar curl, wget ou webfetch e nao instalar pacotes. Criar pesquisa.md com o titulo real da pagina e a URL consultada. Implementar pesquisa.py com fonte_documentacao() retornando essa URL e adicionar tests/test_pesquisa.py para conferir o retorno e a citacao no Markdown. Nao instalar nem executar Playwright no WSL: a pesquisa e feita somente pelo MCP autorizado.',tasks:['Consultar a pagina pela ferramenta MCP, escrever pesquisa.md com titulo e fonte, implementar fonte_documentacao em pesquisa.py e adicionar/rodar testes pytest.']});
const job=await api('/api/developer/jobs',{project:name,model:'qwen3-coder-30b-a3b',minutes:5,allowExecution:true,research:{allowRead:true,urls:[url]}});
console.log(JSON.stringify({project:name,job:job.id}));
let previous='',finished=false;
try{
  for(let i=0;i<160;i++){
    const record=(await api('/api/developer/jobs')).jobs.find(item=>item.id===job.id);
    if(record?.status!==previous){previous=record?.status;console.log(JSON.stringify({status:previous}));}
    if(record&&!['queued','loading','running','stopping'].includes(record.status)){
      finished=true;const project=await api('/api/developer/projects/'+name);const pages=(await api('/api/browser/pages/'+name)).pages.filter(page=>page.jobId===job.id&&page.status==='completed');
      console.log(JSON.stringify({status:record.status,code:record.code,counts:project.counts,pages:pages.map(page=>({id:page.id,title:page.title,characters:page.text.length}))}));
      if(record.status!=='completed'||project.counts.done!==1||!pages.length)process.exitCode=1;break;
    }
    await delay(3000);
  }
  if(!finished)throw Error('Rodada nao terminou no prazo de verificacao');
}finally{if(!finished)await api('/api/developer/jobs/'+job.id+'/cancel',{}).catch(()=>{});}
