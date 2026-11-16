import {PublicError} from '../errors.mjs';
export const CHAT_CONTEXT=16384,CHAT_OUTPUT=1536;
export async function* decodeSSE(body) {
  const reader=body.getReader(), decoder=new TextDecoder();
  let buffer='', bytes=0, ended=false;
  try {
    while(!ended) {
      const {done,value}=await reader.read();
      if(done)break;
      bytes+=value.byteLength;if(bytes>512*1024)throw new PublicError('Resposta excedeu o limite');
      buffer+=decoder.decode(value,{stream:true});
      const lines=buffer.split('\n');buffer=lines.pop();
      for(const raw of lines){
        const line=raw.trim();if(!line.startsWith('data:'))continue;
        const data=line.slice(5).trim();if(data==='[DONE]'){ended=true;break;}
        if(!data)continue;
        const chunk=JSON.parse(data);
        if(chunk.error)throw new PublicError('Erro na resposta do modelo');
        const choice=chunk.choices?.[0];
        if(choice?.delta?.tool_calls?.length)throw new PublicError('O chat ainda nao executa ferramentas');
        if(typeof choice?.delta?.content==='string')yield {text:choice.delta.content};
        if(choice?.finish_reason)yield {finishReason:choice.finish_reason};
      }
    }
    if(!ended)throw new PublicError('Resposta interrompida antes da conclusao');
  } finally {await reader.cancel().catch(()=>{});reader.releaseLock();}
}

export async function* streamSession(session,messages,signal) {
  const base=`http://127.0.0.1:${session.port}`;
  const {requestJson}=await import('../evaluation/session.mjs');
  const template=await requestJson(`${base}/apply-template`,session.key,{messages,add_generation_prompt:true},signal);
  if(typeof template.prompt!=='string')throw new PublicError('Nao foi possivel medir o contexto');
  const encoded=await requestJson(`${base}/tokenize`,session.key,{content:template.prompt},signal);
  if(!Array.isArray(encoded.tokens)||encoded.tokens.length+CHAT_OUTPUT+128>session.context)throw new PublicError('Conversa longa para o contexto atual. Inicie uma nova conversa.');
  yield {contextUsage:{inputTokens:encoded.tokens.length,outputReserve:CHAT_OUTPUT,context:session.context}};
  const response=await fetch(`${base}/v1/chat/completions`,{method:'POST',headers:{Authorization:`Bearer ${session.key}`,'Content-Type':'application/json'},
    body:JSON.stringify({model:session.model.id,messages,max_tokens:CHAT_OUTPUT,temperature:0.6,stream:true}),
    signal:AbortSignal.any([signal,AbortSignal.timeout(300000)]),redirect:'error'});
  if(!response.ok)throw new PublicError(`Modelo respondeu HTTP ${response.status}`);
  yield* decodeSSE(response.body);
}
