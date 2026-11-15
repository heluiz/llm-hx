import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { createState } from './state.mjs';
import { evaluationView } from './evaluation/view.mjs';
import { randomBytes } from 'node:crypto';
import { ChatService } from './chat/service.mjs';
import { HistoryStore } from './chat/history.mjs';
import { recoverRuntime } from './runtime/lease.mjs';

const assets = new Map([
  ['/', ['index.html', 'text/html; charset=utf-8']],
  ['/app.js', ['app.js', 'text/javascript; charset=utf-8']],
  ['/style.css', ['style.css', 'text/css; charset=utf-8']]
]);

export function createServer({ state = createState(), evaluations = evaluationView, chat = new ChatService(), history = new HistoryStore(), recovery={status:'not-checked'} } = {}) {
  const token=randomBytes(32).toString('hex');
  const server=http.createServer(async (req, res) => {
    res.setHeader('X-Content-Type-Options', 'nosniff');
    res.setHeader('Referrer-Policy', 'no-referrer');
    res.setHeader('Cache-Control', 'no-store');
    res.setHeader('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'");
    const port = req.socket.localPort;
    const allowedHosts = [`127.0.0.1:${port}`, `localhost:${port}`];
    const host = req.headers.host;
    if (!allowedHosts.includes(host) || (req.headers.origin && req.headers.origin !== `http://${host}`) || req.headers['sec-fetch-site'] === 'cross-site') {
      res.writeHead(403).end('Acesso recusado'); return;
    }
    const chatRequest=req.method==='POST'&&req.url==='/api/chat';
    if(req.method!=='GET'&&!chatRequest){res.setHeader('Allow','GET');res.writeHead(405).end('Metodo nao permitido');return;}
    if(chatRequest&&(req.headers.origin!==`http://${host}`||req.headers['x-hx-session']!==token)){res.writeHead(403).end('Sessao invalida');return;}
    try {
      if(chatRequest){
        if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
        const body=await readJson(req);
        const controller=new AbortController();
        res.on('close',()=>{if(!res.writableEnded)controller.abort(Error('Conversa interrompida'));});
        res.writeHead(200,{'Content-Type':'application/x-ndjson; charset=utf-8'});
        const emit=event=>{if(!res.destroyed&&!res.writableEnded)res.write(JSON.stringify(event)+'\n');};
        try{await chat.chat(body,{signal:controller.signal,emit});}catch(error){emit({type:'error',message:publicChatError(error)});}
        res.end();return;
      }
      if(req.url==='/api/session'){res.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify({token}));return;}
      if(req.url==='/api/runtime'){res.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify(recovery));return;}
      if(req.url==='/api/chat/history'||/^\/api\/chat\/history\/[a-f0-9]{32}$/.test(req.url)){
        if(req.headers['x-hx-session']!==token){res.writeHead(403).end('Sessao invalida');return;}
        try{
          const result=req.url==='/api/chat/history'?await history.list():await history.load(req.url.split('/').at(-1));
          res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));
        }catch(error){res.writeHead(error.code==='ENOENT'?404:503,{'Content-Type':'application/json'}).end(JSON.stringify({error:'Historico indisponivel'}));}
        return;
      }
      if (req.url === '/api/state') {
        const result = await state();
        res.writeHead(200, { 'Content-Type':'application/json; charset=utf-8' }).end(JSON.stringify(result)); return;
      }
      if (req.url === '/api/evaluations') {
        res.writeHead(200, { 'Content-Type':'application/json; charset=utf-8' }).end(JSON.stringify(await evaluations())); return;
      }
      if (req.url === '/api/health') {
        res.writeHead(200, { 'Content-Type':'application/json' }).end(JSON.stringify({ status:'ok', mode:'local-chat', version:'0.4.0' })); return;
      }
      const asset = assets.get(req.url);
      if (!asset) { res.writeHead(404).end('Não encontrado'); return; }
      const body = await readFile(new URL(`./public/${asset[0]}`, import.meta.url));
      res.writeHead(200, { 'Content-Type':asset[1] }).end(body);
    } catch(error) { if(!res.headersSent)res.writeHead(error.status||503, { 'Content-Type':'application/json' }).end(JSON.stringify({ error:error.status?'Pedido JSON invalido ou excessivo':'Serviço temporariamente indisponível' })); }
  });
  server.closeChat=()=>chat.close();
  server.on('close',()=>chat.close());
  return server;
}

function publicChatError(error){
  // Do not expose OS paths, process arguments or inference keys in HTTP errors.
  const message=String(error.message);
  return /^(Selecione|Historico|Mensagem|Conversa|Fila cheia|Modelo nao|Recursos insuficientes|Pausa do pregao|RAM abaixo|O modelo nao|O chat ainda|Estado de execucao|Outra sessao local|Controle de recursos)/.test(message)?message:'Falha na conversa local. Consulte o registro da execucao.';
}

function readJson(req){
  return new Promise((resolve,reject)=>{
    let bytes=0,parts=[],finished=false;
    const fail=status=>{if(finished)return;finished=true;parts=[];const error=Error('Invalid body');error.status=status;reject(error);};
    req.on('data',chunk=>{if(finished)return;bytes+=chunk.length;if(bytes>32768)fail(413);else parts.push(chunk);});
    req.on('end',()=>{req.setTimeout(0);if(finished)return;finished=true;try{resolve(JSON.parse(Buffer.concat(parts).toString('utf8')));}catch{const error=Error('Invalid JSON');error.status=400;reject(error);}});
    req.on('aborted',()=>fail(400));req.on('error',()=>fail(400));req.setTimeout(10000,()=>fail(408));
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const port = Number(process.env.LLMHX_PORT || 8077);
  if (!Number.isInteger(port) || port < 1024 || port > 65535) throw Error('Porta inválida');
  const root=process.env.LLMHX_ROOT||'C:\\LLM';
  const history=new HistoryStore({root});
  let recovery;
  try{recovery={status:'ready',...(process.platform==='win32'?await recoverRuntime(root):{}),...await history.reconcile()};}
  catch{recovery={status:'manual',message:'Estado anterior requer revisao. Historico preservado; execucoes ambiguas nao serao iniciadas.'};}
  const server = createServer({history,recovery});
  server.on('error', error => { console.error(`Não foi possível iniciar o painel: ${error.code}`); process.exitCode=1; });
  server.listen(port, '127.0.0.1', () => console.log(`LLM-HX: http://127.0.0.1:${port} (chat local supervisionado)`));
  for (const signal of ['SIGINT','SIGTERM']) process.on(signal, () => {server.closeChat();server.close();});
}
