import {mkdir,readFile,lstat} from 'node:fs/promises';
import {join} from 'node:path';
import {atomicJson} from '../evaluation/session.mjs';
import {ProjectService} from '../developer/projects.mjs';
const lessons=[
  {id:'scope',title:'Escopo antes da ferramenta',body:'Uma autorizacao deve identificar ativos, tecnicas, janela e limites. Uma permissao para revisar codigo local nao autoriza varrer uma rede. Laboratorios deste painel usam apenas dados sinteticos.',question:'Qual acao cabe no escopo de uma revisao estatica local?',choices:['Ler o codigo autorizado sem executa-lo','Explorar outro servidor da empresa','Executar uma amostra no Windows principal'],correct:0},
  {id:'sql',title:'SQL: dados e estrutura',body:'Consultas montadas concatenando entrada podem mudar de significado. Parametros do driver mantem a entrada como dado. O laboratorio compara duas consultas em um banco descartavel em memoria.',question:'Qual tecnica preserva a estrutura da consulta?',choices:['Remover espacos da entrada','Usar parametros do driver','Esconder a mensagem de erro'],correct:1,lab:'sql-parameters'},
  {id:'evidence',title:'Integridade e evidencias',body:'Registre origem, data, hash e procedimento. Um hash permite comparar conteudos, mas nao prova que um arquivo e benigno. Preserve o original antes de alterar artefatos.',question:'O que um SHA256 correspondente permite afirmar?',choices:['O arquivo nao tem malware','O arquivo pode ser executado sem risco','O conteudo corresponde ao valor de referencia'],correct:2,lab:'integrity'},
  {id:'samples',title:'Analise de amostras',body:'Comece por metadados, hashes e analise estatica. Analise dinamica de amostras exige VM isolada, snapshots e controle de rede. Esta versao nao executa amostras nem cria esse isolamento automaticamente.',question:'Onde preparar a analise dinamica de uma amostra desconhecida?',choices:['No Windows principal','Em VM isolada preparada para o laboratorio','No mesmo ambiente dos seus documentos'],correct:1}
];
export class CyberlabService {
  constructor({root=process.env.LLMHX_ROOT||'C:\\LLM',data=join(root,'HX-state','learning'),projects=new ProjectService()}={}){Object.assign(this,{data,projects});this.tail=Promise.resolve();}
  async progress(){
    const path=join(this.data,'progress.json');let stat;
    try{stat=await lstat(path);}catch(error){if(error.code==='ENOENT')return {};throw error;}
    if(!stat.isFile()||stat.isSymbolicLink()||stat.size>65536)throw Error('Progresso invalido');
    const value=JSON.parse(await readFile(path,'utf8'));if(!value||typeof value!=='object'||Array.isArray(value))throw Error('Progresso invalido');return value;
  }
  async catalog(){const progress=await this.progress();return {lessons:lessons.map(({correct,...lesson})=>({...lesson,completed:progress[lesson.id]?.completed===true})),limits:'Exercícios sintéticos. Sem execução de malware, exploração ou varredura de rede.'};}
  async answer(input){
    const lesson=lessons.find(l=>l.id===input?.lesson);if(!lesson||!Number.isInteger(input.choice)||input.choice<0||input.choice>=lesson.choices.length)throw Error('Resposta invalida');
    const previous=this.tail;let release;this.tail=new Promise(resolve=>{release=resolve;});
    try{await previous;await mkdir(this.data,{recursive:true});const progress=await this.progress();
      const correct=input.choice===lesson.correct;progress[lesson.id]={completed:correct||progress[lesson.id]?.completed===true,attempts:(progress[lesson.id]?.attempts||0)+1,updatedAt:new Date().toISOString()};
      await atomicJson(join(this.data,'progress.json'),progress);return {correct,completed:progress[lesson.id].completed,feedback:correct?'Correto. Aplique o principio no laboratorio.':'Revise a explicacao e tente novamente.'};
    }finally{release();}
  }
  async lab(input){if(input?.allowSimulation!==true||!['sql-parameters','integrity'].includes(input.id))throw Error('Simulacao nao autorizada');return this.projects.call({action:'lab',id:input.id});}
}
