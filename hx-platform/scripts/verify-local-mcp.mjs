import {randomBytes} from 'node:crypto';
import {writeFile} from 'node:fs/promises';
import {once} from 'node:events';
import {createServer} from '../server.mjs';
import {ProjectService} from '../developer/projects.mjs';
import {DeveloperService} from '../developer/service.mjs';
import {SecurityService} from '../security/service.mjs';
import {ToolGrants} from '../tools/grants.mjs';
const projects=new ProjectService(),security=new SecurityService({projects}),calls=[],tools=new ToolGrants({projects,security}),developer=new DeveloperService({projects,tools});
const original=tools.call.bind(tools);tools.call=async(token,input,options)=>{const result=await original(token,input,options);calls.push(input.tool);return result;};
const key=randomBytes(32).toString('hex'),server=createServer({projects,security,tools,developer,windowsControl:{key}});server.listen(0,'127.0.0.1');await once(server,'listening');const base=`http://127.0.0.1:${server.address().port}`,{token}=await(await fetch(base+'/api/session')).json(),headers={Origin:base,'X-HX-Session':token,'X-HX-Windows':key,'Content-Type':'application/json'};
async function api(path,body){const response=await fetch(base+path,{method:body?'POST':'GET',headers,...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(30000)});const result=await response.json();if(!response.ok)throw Error(result.error||'API failed');return result;}
const name='hx-local-mcp-'+randomBytes(3).toString('hex');
try{
  await api('/api/developer/projects',{name,description:'Python 3.12 e pytest instalados. Antes de editar, consulte SPEC.md pela ferramenta MCP hx_browser_hx_read_project_document. Implemente soma.py com somar(a,b) e testes de positivos, negativos e zero. Depois de criar o codigo use obrigatoriamente hx_browser_hx_audit_project para triagem estatica. Registre em auditoria.md o ID real retornado e o escopo. Sem rede ou instalar pacotes. Nao simule resultados das ferramentas.',tasks:['Consultar SPEC pelo MCP, implementar somar e testes, executar a auditoria pelo MCP, registrar ID real em auditoria.md e rodar bash verificar.sh.']});
  const job=await api('/api/developer/jobs',{project:name,model:'qwen3-coder-30b-a3b',minutes:5,allowExecution:true,localTools:{allowRead:true,documents:true,audit:true}});console.log(JSON.stringify({project:name,job:job.id}));await developer.tail;
  const record=(await developer.jobs()).jobs.find(item=>item.id===job.id),project=await projects.detail(name),reports=(await security.list()).reports.filter(report=>report.project===name),result={project:name,job:job.id,status:record.status,counts:project.counts,calls,reports:reports.map(report=>report.id)};
  await writeFile(new URL('../data/local-mcp-real.json',import.meta.url),JSON.stringify(result,null,2));console.log(JSON.stringify(result));if(record.status!=='completed'||project.counts.done!==1||!calls.includes('hx_read_project_document')||!calls.includes('hx_audit_project')||!reports.length)process.exitCode=1;
}finally{await server.closeChat();server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}
