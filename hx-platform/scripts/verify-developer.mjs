import {randomBytes} from 'node:crypto';
import {ProjectService} from '../developer/projects.mjs';
import {DeveloperService} from '../developer/service.mjs';
const projects=new ProjectService();
const name='hx-smoke-20261115-'+randomBytes(3).toString('hex');
await projects.create({name,description:'Python 3.12. Criar calculo.py na raiz com funcao somar(a, b), retornando a soma. Criar tests/test_calculo.py com pytest para inteiros positivos, negativos e zero. Usar apenas biblioteca padrao e pytest ja instalado. Nao usar rede nem instalar pacotes.',tasks:['Implementar somar em calculo.py, adicionar testes pytest para positivos, negativos e zero, executar bash verificar.sh e registrar a conclusao.']});
console.log(JSON.stringify({project:name,created:true}));
const service=new DeveloperService({projects});
try{
 const job=await service.start({project:name,model:'qwen3-coder-30b-a3b',allowExecution:true,minutes:3});
 console.log(JSON.stringify({job:job.id}));
 await service.active.done;
 const final=(await service.jobs()).jobs.find(r=>r.id===job.id);
 const project=await projects.detail(name);
 console.log(JSON.stringify({jobStatus:final.status,code:final.code,counts:project.counts,loopLog:project.loopLog.text.slice(-3000)}));
 if(!['completed','checkpoint'].includes(final.status)||project.counts.done!==1)process.exitCode=1;
}finally{await service.close();}
