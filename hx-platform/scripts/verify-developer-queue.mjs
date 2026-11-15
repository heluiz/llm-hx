import {randomBytes} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {ProjectService} from '../developer/projects.mjs';
import {DeveloperService} from '../developer/service.mjs';
const projects=new ProjectService(),suffix=randomBytes(3).toString('hex'),names=['hx-queue-a-','hx-queue-b-','hx-queue-c-'].map(prefix=>prefix+suffix);
await projects.create({name:names[0],description:'Python e pytest ja instalados. Criar calculos.py. Trabalhar somente na tarefa atual. Nao usar rede ou instalar pacotes.',tasks:['Implementar dobro(n) em calculos.py, testar positivos, negativos e zero com pytest e executar bash verificar.sh.','Acrescentar triplo(n) em calculos.py, preservar dobro, acrescentar testes de triplo e executar bash verificar.sh.']});
for(const name of names.slice(1))await projects.create({name,description:'Python e pytest instalados. Somente biblioteca padrao, sem rede e sem instalar pacotes.',tasks:['Criar soma.py com somar(a,b), testes de positivos, negativos e zero, executar bash verificar.sh.']});
const service=new DeveloperService({projects});
console.log(JSON.stringify({projects:names}));
try{
  const first=await service.start({project:names[0],model:'qwen3-coder-30b-a3b',minutes:3,rounds:2,allowExecution:true});
  const second=await service.start({project:names[1],model:'qwen3-coder-30b-a3b',minutes:3,allowExecution:true});
  const third=await service.start({project:names[2],model:'qwen3-coder-30b-a3b',minutes:3,allowExecution:true});
  await service.cancel(third.id);console.log(JSON.stringify({queued:[first,second,third],cancelled:third.id}));
  await service.tail;
  const jobs=(await service.jobs()).jobs.filter(job=>[first.id,second.id,third.id].includes(job.id));
  const counts=await Promise.all(names.map(async name=>({name,counts:(await projects.detail(name)).counts})));
  const result={jobs,counts};await mkdir(new URL('../data/',import.meta.url),{recursive:true});await writeFile(new URL('../data/developer-queue-real.json',import.meta.url),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
  if(jobs.find(job=>job.id===first.id)?.status!=='completed'||jobs.find(job=>job.id===second.id)?.status!=='completed'||jobs.find(job=>job.id===third.id)?.status!=='cancelled'||counts[0].counts.done!==2||counts[1].counts.done!==1||counts[2].counts.done!==0)process.exitCode=1;
}finally{await service.close();}
