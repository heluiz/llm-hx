import {panelTarget} from './targets.mjs';
import {isIPv4} from 'node:net';
import {Resolver} from 'node:dns/promises';
import {PublicError} from '../errors.mjs';
import http from 'node:http';
import https from 'node:https';
import {createHash} from 'node:crypto';

// Never follows redirects or cookies. Authorization comes only from the scoped vault.
export function readHttp(url,{origin,authorization,signal,timeout=3000,maxBytes=262144,address}={}){
  if(address!=null&&!isIPv4(address))return Promise.reject(new PublicError('Destino IPv4 resolvido invalido'));
  return new Promise((resolve,reject)=>{
    const request=(url.protocol==='https:'?https:http).request(url,{method:'GET',agent:false,...(address?{family:4,autoSelectFamily:false,lookup:(_host,options,callback)=>callback(null,...(options?.all?[[{address,family:4}]]:[address,4]))}:{}),rejectUnauthorized:true,maxHeaderSize:16384,signal:AbortSignal.any([AbortSignal.timeout(timeout),...(signal?[signal]:[])]),headers:{'User-Agent':'LLM-HX-authorized-audit/0.19','Accept-Encoding':'identity',...(origin?{Origin:origin}:{}),...(authorization?{Authorization:authorization}:{})}},response=>{
      const chunks=[];let size=0;
      response.on('data',chunk=>{size+=chunk.length;if(size>maxBytes)response.destroy(Error('Resposta excessiva'));else chunks.push(chunk);});
      response.on('error',reject);response.on('end',()=>{const body=Buffer.concat(chunks);resolve({status:response.statusCode,headers:response.headers,bytes:size,body,sha256:createHash('sha256').update(body).digest('hex')});});
    });request.on('error',reject);request.end();
  });
}


// Resolve once per audit and connect to the pinned IP while preserving Host and TLS SNI.
export async function auditReader(urls,{signal,lookup=host=>new Resolver({timeout:3000,tries:1}).resolve4(host)}={}){
  const allowed=new Set(urls),pins=new Map();
  for(const value of allowed){
    signal?.throwIfAborted();const url=new URL(value),host=url.hostname;
    if(!pins.has(host)){
      const addresses=isIPv4(host)?[host]:await lookup(host);
      signal?.throwIfAborted();if(!Array.isArray(addresses)||!addresses.length||addresses.length>32||addresses.some(address=>!isIPv4(address)))throw new PublicError('DNS sem IPv4 valido para o destino informado');
      pins.set(host,addresses[0]);
    }
    if(panelTarget(pins.get(host),url.port||(url.protocol==='https:'?443:80)))throw new PublicError('O proprio painel nao pode receber sondagens ou credenciais de auditoria');
  }
  const read=(url,options)=>{if(!allowed.has(url.href))throw new PublicError('URL fora do escopo declarado');return readHttp(url,{...options,address:pins.get(url.hostname)});};
  read.targets=[...pins].map(([hostname,address])=>({hostname,address}));return read;
}
