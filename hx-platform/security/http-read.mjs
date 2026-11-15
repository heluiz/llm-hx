import http from 'node:http';
import https from 'node:https';
import {createHash} from 'node:crypto';

// Never follows redirects or cookies. Authorization comes only from the scoped vault.
export function readHttp(url,{origin,authorization,signal,timeout=3000,maxBytes=262144}={}){
  return new Promise((resolve,reject)=>{
    const request=(url.protocol==='https:'?https:http).request(url,{method:'GET',agent:false,rejectUnauthorized:true,maxHeaderSize:16384,signal:AbortSignal.any([AbortSignal.timeout(timeout),...(signal?[signal]:[])]),headers:{'User-Agent':'LLM-HX-authorized-audit/0.13','Accept-Encoding':'identity',...(origin?{Origin:origin}:{}),...(authorization?{Authorization:authorization}:{})}},response=>{
      const chunks=[];let size=0;
      response.on('data',chunk=>{size+=chunk.length;if(size>maxBytes)response.destroy(Error('Resposta excessiva'));else chunks.push(chunk);});
      response.on('error',reject);response.on('end',()=>{const body=Buffer.concat(chunks);resolve({status:response.statusCode,headers:response.headers,bytes:size,body,sha256:createHash('sha256').update(body).digest('hex')});});
    });request.on('error',reject);request.end();
  });
}
