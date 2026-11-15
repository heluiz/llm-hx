import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { homedir } from 'node:os';
import { fileURLToPath } from 'node:url';

export async function loadConfig(candidates) {
  const paths=candidates || (process.env.LLMHX_KIT?[process.env.LLMHX_KIT]:[
    join(homedir(),'Desktop','LLM_HX','9 - Sistema (nao mexer)','agente'),
    fileURLToPath(new URL('../../9 - Sistema (nao mexer)/agente/',import.meta.url)),
    fileURLToPath(new URL('../../LLM_HX/9 - Sistema (nao mexer)/agente/',import.meta.url))
  ]);
  for(const path of paths){
    let source;
    try{source=await readFile(join(path,'config.json'),'utf8');}catch(error){if(error.code==='ENOENT')continue;throw error;}
    const config=JSON.parse(source.replace(/^\uFEFF/,''));
    if(!config.pausaPregao || typeof config.pausaPregao.ativa!=='boolean')throw Error('Configuracao de pausa ausente ou invalida');
    return config;
  }
  throw Error('Config do agente nao encontrado; configure LLMHX_KIT');
}
