import {isIPv4} from 'node:net';
import {PublicError} from '../errors.mjs';

export const panelTarget=(host,port)=>Number(port)===Number(process.env.LLMHX_PORT||8077)&&(host==='localhost'||host==='0.0.0.0'||isIPv4(host)&&host.startsWith('127.'));
export function auditUrl(value){
  if(typeof value!=='string'||value.length>1000)throw new PublicError('URL invalida');
  let url;try{url=new URL(value);}catch{throw new PublicError('URL invalida');}
  const host=url.hostname.replace(/\.$/,'');
  if(!['http:','https:'].includes(url.protocol)||url.username||url.password||url.search||url.hash||panelTarget(host,url.port||(url.protocol==='https:'?443:80)))throw new PublicError('Informe URL HTTP/HTTPS exata, sem senha, parametros, fragmento ou destino do proprio painel');
  if(!isIPv4(host)&&(host.length>253||!host.split('.').every(label=>/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label))))throw new PublicError('Use dominio DNS ou IPv4 exato; IPv6 e redes nao sao suportados nesta ferramenta');
  return url;
}
