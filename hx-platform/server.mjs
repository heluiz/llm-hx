import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { createState } from './state.mjs';
import { evaluationView } from './evaluation/view.mjs';

const assets = new Map([
  ['/', ['index.html', 'text/html; charset=utf-8']],
  ['/app.js', ['app.js', 'text/javascript; charset=utf-8']],
  ['/style.css', ['style.css', 'text/css; charset=utf-8']]
]);

export function createServer({ state = createState(), evaluations = evaluationView } = {}) {
  return http.createServer(async (req, res) => {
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
    if (req.method !== 'GET') { res.setHeader('Allow','GET'); res.writeHead(405).end('Somente leitura'); return; }
    try {
      if (req.url === '/api/state') {
        const result = await state();
        res.writeHead(200, { 'Content-Type':'application/json; charset=utf-8' }).end(JSON.stringify(result)); return;
      }
      if (req.url === '/api/evaluations') {
        res.writeHead(200, { 'Content-Type':'application/json; charset=utf-8' }).end(JSON.stringify(await evaluations())); return;
      }
      if (req.url === '/api/health') {
        res.writeHead(200, { 'Content-Type':'application/json' }).end(JSON.stringify({ status:'ok', mode:'read-only', version:'0.2.0' })); return;
      }
      const asset = assets.get(req.url);
      if (!asset) { res.writeHead(404).end('Não encontrado'); return; }
      const body = await readFile(new URL(`./public/${asset[0]}`, import.meta.url));
      res.writeHead(200, { 'Content-Type':asset[1] }).end(body);
    } catch { res.writeHead(503, { 'Content-Type':'application/json' }).end(JSON.stringify({ error:'Serviço temporariamente indisponível' })); }
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const port = Number(process.env.LLMHX_PORT || 8077);
  if (!Number.isInteger(port) || port < 1024 || port > 65535) throw Error('Porta inválida');
  const server = createServer();
  server.on('error', error => { console.error(`Não foi possível iniciar o painel: ${error.code}`); process.exitCode=1; });
  server.listen(port, '127.0.0.1', () => console.log(`LLM-HX: http://127.0.0.1:${port} (somente leitura)`));
  for (const signal of ['SIGINT','SIGTERM']) process.on(signal, () => server.close());
}
