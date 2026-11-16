import {PublicError} from '../errors.mjs';
import {auditReader} from './http-read.mjs';
import {setTimeout} from 'node:timers/promises';
export function accessFields(input){
  if(input?.allowAccessCheck!==true||!Array.isArray(input.credentialIds)||input.credentialIds.length!==2||new Set(input.credentialIds).size!==2||input.credentialIds.some(id=>typeof id!=='string'||!/^[a-f0-9]{32}$/.test(id))||typeof input.idKey!=='string'||!/^[A-Za-z0-9_]{1,32}$/.test(input.idKey)||!Array.isArray(input.expectedIds)||input.expectedIds.length!==2||input.expectedIds.some(id=>!['string','number'].includes(typeof id)||!String(id).length||String(id).length>128)||String(input.expectedIds[0])===String(input.expectedIds[1]))throw new PublicError('Autorize matriz A/A, B/B e negacao cruzada com dois objetos distintos');
  return {credentialIds:[...input.credentialIds],idKey:input.idKey,expectedIds:input.expectedIds.map(String)};
}
export async function auditAccess(scope,{authorizations,signal,read,lookup,delay=()=>setTimeout(250,undefined,{signal})}={}){
  if(authorizations.length!==2||authorizations[0]===authorizations[1])throw new PublicError('Use duas credenciais distintas');
  read ||= await auditReader(scope.urls,{signal,lookup});
  const responses=[];let requests=0;
  async function sample(account,resource){
    signal?.throwIfAborted();const response=await read(new URL(scope.urls[resource]),{authorization:authorizations[account],signal});requests++;await delay();let objectMatches=false;
    if(String(response.headers['content-type']||'').includes('json')){try{const body=JSON.parse(response.body.toString('utf8'));objectMatches=!!body&&typeof body==='object'&&!Array.isArray(body)&&Object.hasOwn(body,scope.idKey)&&['string','number'].includes(typeof body[scope.idKey])&&String(body[scope.idKey])===scope.expectedIds[resource];}catch{}}
    const value={id:'http-'+(responses.length+1),url:scope.urls[resource],method:'GET',observedAt:new Date().toISOString(),account:account===0?'A':'B',resource:resource===0?'A':'B',status:response.status,bodySha256:response.sha256,objectMatches};responses.push(value);return value;
  }
  const a=await sample(0,0),b=await sample(1,1),baselineValidated=[a,b].every(value=>value.status>=200&&value.status<300&&value.objectMatches)&&a.bodySha256!==b.bodySha256;
  const findings=[],checks=[];
  if(baselineValidated){
    for(const [account,resource,owner] of [[0,1,b],[1,0,a]]){
      const value=await sample(account,resource),denied=[401,403,404].includes(value.status)&&!value.objectMatches,unexpected=value.objectMatches&&value.bodySha256===owner.bodySha256;
      checks.push({account:value.account,resource:value.resource,result:unexpected?'unexpected-access':denied?'denied':'inconclusive'});
      if(unexpected)findings.push({evidenceRefs:[a.id,b.id,value.id],rule:'declared-access-matrix',file:scope.urls[resource],line:'GET',cwe:'CWE-639',severity:'alta segundo matriz declarada',verified:true,evidence:`Conta ${value.account} recebeu objeto ${value.resource} com identificador e hash iguais a resposta do titular.`,message:'Aplicar autorizacao por objeto no servidor. Resultado depende da matriz de acesso explicitamente declarada pelo operador.'});
    }
  }
  return {findings,responses,...(read.targets?{resolvedTargets:read.targets}:{}),access:{baselineValidated,checks,outcome:!baselineValidated?'inconclusive':findings.length?'unexpected-access':checks.every(check=>check.result==='denied')?'declared-denials-observed':'inconclusive'},coverage:{requests,maximumRequests:4,authenticated:true,methods:['GET'],redirectsFollowed:0},limitations:['A matriz esperada foi declarada pelo operador; nao descobre papeis nem enumera objetos.','Respostas variaveis ou sem marcador/hash correspondente sao inconclusivas, nao prova de seguranca.','Nao grava corpos nem credenciais; identificadores fornecidos e hashes permanecem no relatorio privado.']};
}
