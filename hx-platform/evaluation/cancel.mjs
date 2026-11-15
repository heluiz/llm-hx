import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { writeFile } from 'node:fs/promises';

const root=process.env.LLMHX_ROOT||'C:\\LLM';
try {
  const lock=JSON.parse(await readFile(join(root,'.hx-supervisor.lock'),'utf8'));
  if(!['evaluation','code-evaluation'].includes(lock.purpose)||!/^\d{4}-\d{2}-\d{2}T[\dTZ-]+(?:-code)?$/.test(lock.runId))throw Error('Trava nao pertence a uma avaliacao reconhecida');
  await writeFile(join(root,'.hx-supervisor.cancel'),lock.runId,{encoding:'utf8'});
  console.log('Cancelamento solicitado. O supervisor encerrara apenas o modelo desta avaliacao.');
} catch(error) { console.error(error.code==='ENOENT'?'Nenhuma avaliacao ativa encontrada':error.message);process.exitCode=1; }
