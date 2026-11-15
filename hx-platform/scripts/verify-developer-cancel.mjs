import {randomBytes} from 'node:crypto';
import {setTimeout as delay} from 'node:timers/promises';
import {ProjectService} from '../developer/projects.mjs';
import {DeveloperService} from '../developer/service.mjs';
const projects=new ProjectService();const name='hx-cancel-20261115-'+randomBytes(3).toString('hex');
await projects.create({name,description:'Python 3.12, biblioteca padrao. Criar uma calculadora de quatro operacoes com validacao de entrada e testes pytest completos. Nao usar rede.',tasks:['Criar calculadora com somar, subtrair, multiplicar e dividir; adicionar testes pytest e documentacao de uso.']});
const service=new DeveloperService({projects});
try{
  const job=await service.start({project:name,model:'qwen3-coder-30b-a3b',allowExecution:true,minutes:3});const done=service.active.done;
  let running=false;
  for(let i=0;i<100;i++){
    const project=await projects.detail(name);
    if(project.loopRunning&&project.loopLog.text.includes('rodada 1 |')){running=true;break;}
    if(!service.active)throw Error('Execucao terminou antes do teste de cancelamento');await delay(500);
  }
  if(!running)throw Error('Agente nao iniciou no prazo');
  await service.cancel(job.id);await done;
  const project=await projects.detail(name);const final=(await service.jobs()).jobs.find(j=>j.id===job.id);
  if(final.status!=='cancelled'||project.loopRunning)throw Error('Cancelamento incompleto');
  console.log(JSON.stringify({project:name,status:final.status,loopStopped:!project.loopRunning,counts:project.counts}));
}finally{await service.close();}
