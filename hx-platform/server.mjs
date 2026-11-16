import {publicError} from './errors.mjs';
import {join} from 'node:path';
import {atomicJson} from './evaluation/session.mjs';
import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { createState } from './state.mjs';
import { evaluationView,qualityView } from './evaluation/view.mjs';
import { randomBytes } from 'node:crypto';
import { ChatService } from './chat/service.mjs';
import { HistoryStore } from './chat/history.mjs';
import { recoverRuntime } from './runtime/lease.mjs';
import {DeveloperService} from './developer/service.mjs';
import {ProjectService} from './developer/projects.mjs';
import {SecurityService,reportHtml} from './security/service.mjs';
import {CyberlabService} from './cyberlab/service.mjs';
import {WindowsService,controlDirectory,prepareWindowsControl} from './windows/service.mjs';
import {BrowserService} from './browser/service.mjs';
import {ToolGrants} from './tools/grants.mjs';
import {TerminalService} from './terminal/service.mjs';
import {NetworkService} from './security/network.mjs';
import {reportPdf} from './security/pdf.mjs';
import {BackupService} from './maintenance/backup.mjs';
import {VmService} from './cyberlab/vm.mjs';
import {ToolPolicies,catalog} from './tools/catalog.mjs';
import {WebAuditService} from './security/web.mjs';
import {CredentialVault} from './security/credentials.mjs';
import {CveService} from './security/cve.mjs';
import {activityView,settingsView} from './maintenance/overview.mjs';

const assets = new Map([
  ['/project-context.js', ['project-context.js', 'text/javascript; charset=utf-8']],
  ['/', ['index.html', 'text/html; charset=utf-8']],
  ['/guide-data.js', ['guide-data.js', 'text/javascript; charset=utf-8']],
  ['/navigation.js', ['navigation.js', 'text/javascript; charset=utf-8']],
  ['/access.js', ['access.js', 'text/javascript; charset=utf-8']],
  ['/app.js', ['app.js', 'text/javascript; charset=utf-8']],
  ['/developer.js', ['developer.js', 'text/javascript; charset=utf-8']],
  ['/security-lab.js', ['security-lab.js', 'text/javascript; charset=utf-8']],
  ['/windows.js', ['windows.js', 'text/javascript; charset=utf-8']],
  ['/browser.js', ['browser.js', 'text/javascript; charset=utf-8']],
  ['/terminal.js', ['terminal.js', 'text/javascript; charset=utf-8']],
  ['/credentials.js', ['credentials.js', 'text/javascript; charset=utf-8']],
  ['/security-evidence.js', ['security-evidence.js', 'text/javascript; charset=utf-8']],
  ['/web-audit.js', ['web-audit.js', 'text/javascript; charset=utf-8']],
  ['/network.js', ['network.js', 'text/javascript; charset=utf-8']],
  ['/backup.js', ['backup.js', 'text/javascript; charset=utf-8']],
  ['/vm.js', ['vm.js', 'text/javascript; charset=utf-8']],
  ['/quality.js', ['quality.js', 'text/javascript; charset=utf-8']],
  ['/tools.js', ['tools.js', 'text/javascript; charset=utf-8']],
  ['/overview.js', ['overview.js', 'text/javascript; charset=utf-8']],
  ['/preferences.js', ['preferences.js', 'text/javascript; charset=utf-8']],
  ['/style.css', ['style.css', 'text/css; charset=utf-8']]
]);

export function createServer({ state = createState(), evaluations = evaluationView, chat = new ChatService(), history = new HistoryStore(), projects=new ProjectService(),browser=new BrowserService({projects}),security=new SecurityService({projects}),policies=new ToolPolicies({projects}),tools=new ToolGrants({browser,projects,security,authorize:(id,project)=>policies.require(id,project)}),developer=new DeveloperService({projects,tools}),cyberlab=new CyberlabService({projects}),windows=new WindowsService({projects}),terminal=new TerminalService({projects}),network=new NetworkService({projects}),vault=new CredentialVault({projects}),web=new WebAuditService({projects,vault}),cve=new CveService({network}),backup=new BackupService(),vm=new VmService(),settings=settingsView,windowsControl={key:randomBytes(32).toString('hex')},recovery={status:'not-checked'} } = {}) {
  const token=randomBytes(32).toString('hex');
  let maintenance=false,mutations=0;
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
    if(req.method==='POST'){
      if(maintenance){res.writeHead(503,{'Content-Type':'application/json'}).end(JSON.stringify({error:'Backup em andamento; aguarde antes de alterar o estado.'}));return;}
      mutations++;let ended=false;const finish=()=>{if(!ended){ended=true;mutations--;}};res.once('finish',finish);res.once('close',finish);
    }
    const chatRequest=req.method==='POST'&&req.url==='/api/chat';
    const chatControl=req.method==='POST'&&['/api/chat/session/keepalive','/api/chat/session/end'].includes(req.url);
    const developerWrite=req.method==='POST'&&(['/api/developer/projects','/api/developer/jobs'].includes(req.url)||/^\/api\/developer\/jobs\/[a-f0-9]{32}\/cancel$/.test(req.url));
    const labWrite=req.method==='POST'&&['/api/security/audit','/api/cyberlab/answer','/api/cyberlab/lab'].includes(req.url);
    const windowsWrite=req.method==='POST'&&req.url==='/api/windows/run';
    const browserWrite=req.method==='POST'&&req.url==='/api/browser/read';
    const webWrite=req.method==='POST'&&['/api/web/scan','/api/web/lab','/api/web/access'].includes(req.url);
    const credentialWrite=req.method==='POST'&&['/api/credentials/save','/api/credentials/revoke'].includes(req.url);
    const cveWrite=req.method==='POST'&&req.url==='/api/network/cves';
    const networkWrite=req.method==='POST'&&req.url==='/api/network/scan';
    const backupWrite=req.method==='POST'&&['/api/backup/create','/api/backup/check'].includes(req.url);
    const vmWrite=req.method==='POST'&&['/api/lab-vm/open','/api/lab-vm/access'].includes(req.url);
    const policyWrite=req.method==='POST'&&req.url==='/api/tools/policy';
    const terminalWrite=req.method==='POST'&&(req.url==='/api/terminal/jobs'||/^\/api\/terminal\/jobs\/[a-f0-9]{32}\/cancel$/.test(req.url));
    const agentRequest=req.method==='POST'&&req.url==='/api/agent-tools';
    if(req.method!=='GET'&&!chatRequest&&!chatControl&&!developerWrite&&!labWrite&&!windowsWrite&&!browserWrite&&!networkWrite&&!webWrite&&!credentialWrite&&!cveWrite&&!backupWrite&&!vmWrite&&!policyWrite&&!terminalWrite&&!agentRequest){res.setHeader('Allow','GET');res.writeHead(405).end('Metodo nao permitido');return;}
    if((chatRequest||chatControl||developerWrite||labWrite||windowsWrite||browserWrite||networkWrite||webWrite||credentialWrite||cveWrite||backupWrite||vmWrite||policyWrite||terminalWrite)&&(req.headers.origin!==`http://${host}`||req.headers['x-hx-session']!==token)){res.writeHead(403).end('Sessao invalida');return;}
    try {
      if(req.method==='GET'&&req.url==='/api/terminal/heartbeat'){
        const bearer=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.authorization||'');res.writeHead(terminal.heartbeat(bearer?.[1])?200:403).end();return;
      }
      if(agentRequest){
        const bearer=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.authorization||'');
        if(!bearer){res.writeHead(403,{'Content-Type':'application/json'}).end(JSON.stringify({error:'Concessao obrigatoria'}));return;}
        if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
        const controller=new AbortController();res.on('close',()=>{if(!res.writableEnded)controller.abort();});
        try{const result=await tools.call(bearer[1],await readJson(req),{signal:controller.signal});res.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify(result));}
        catch(error){res.writeHead(error.status||400,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Ferramenta indisponivel ou fora da concessao')}));}return;
      }
      const publicApi=['/api/session','/api/health','/api/state','/api/runtime','/api/evaluations','/api/code-evaluations'];
      if(req.url.startsWith('/api/')&&!publicApi.includes(req.url)){
        if(req.headers['x-hx-session']!==token){res.writeHead(403,{'Content-Type':'application/json'}).end(JSON.stringify({error:'Sessao invalida'}));return;}
        if(!windowsControl.key||req.headers['x-hx-windows']!==windowsControl.key){res.writeHead(403,{'Content-Type':'application/json'}).end(JSON.stringify({error:'Reabra o painel pelo atalho Windows para autorizar o acesso privado.'}));return;}
      }
      if(req.url==='/api/operations'){
        const operations=[];
        for(const [area,label,count] of [['chat','Chat',chat.pending||0],['developer','Programação',developer.queue?.length||0],['terminal','Comando',terminal.active?1:0],['research','Leitura de página',browser.active?1:0],['network','Inventário',network.active||cve.active?1:0],['web-security','Verificação web',web.active?1:0],['backup','Backup',backup.active?1:0]])if(count)operations.push({area,label,count});
        res.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify({operations}));return;
      }
      if(req.method==='GET'&&(req.url==='/api/activity'||req.url==='/api/settings')){
        try{const result=req.url==='/api/activity'?await activityView({history,developer,terminal,network,web}):await settings();res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));}
        catch(error){res.writeHead(503,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Resumo indisponivel. Os registros foram preservados.')}));}return;
      }
      if(req.url.startsWith('/api/tools/')){
        try{
          let result;
          if(policyWrite){
            if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
            result=await policies.set(await readJson(req));tools.revokeProject(result.project);
            if(result.disabled.includes('developer'))await Promise.all((developer.queue||[]).filter(job=>job.record.project===result.project).map(job=>developer.cancel(job.id)));
            if(result.disabled.includes('terminal')&&terminal.active?.record.project===result.project)await terminal.cancel(terminal.active.id);
            if(result.disabled.includes('research')&&browser.active?.project===result.project)await browser.close();
            if((result.disabled.includes('web-audit')||result.disabled.includes('authenticated-audit')&&web.active?.credentialIds?.length)&&web.active?.project===result.project)await web.close();
            if(result.disabled.includes('network-inventory'))await Promise.all([network.active?.project===result.project?network.close():null,cve.active?.project===result.project?cve.close():null]);
          }else if(req.url==='/api/tools/catalog')result={tools:catalog,notice:'Habilitar nao concede execucao. Cada acao ainda exige seu escopo e autorizacao. Shell Linux e acoes externas nao sao controlados por esta politica.'};
          else if(/^\/api\/tools\/policy\/[a-z0-9][a-z0-9_-]{0,63}$/.test(req.url))result=await policies.get(req.url.split('/').at(-1));
          else{res.writeHead(404).end('Nao encontrado');return;}
          res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));
        }catch(error){res.writeHead(400,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Politica nao alterada. Confira projeto, autorizacao e integridade do registro.')}));}return;
      }
      if(req.url.startsWith('/api/lab-vm/')){
        try{
          let result;
          if(vmWrite){if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}const input=await readJson(req);result=req.url.endsWith('/open')?await vm.open(input):await vm.access(input);}
          else if(req.url==='/api/lab-vm/list')result=await vm.list();else{res.writeHead(404).end('Nao encontrado');return;}
          res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));
        }catch(error){res.writeHead(400,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Laboratorio indisponivel. Confira VM verificada, escopo, acesso e UAC do Windows.')}));}return;
      }
      if(req.url.startsWith('/api/backup/')){
        try{
          let result;
          if(backupWrite){
            if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
            const input=await readJson(req);
            if(mutations>1||chat.pending||developer.queue?.length||developer.active||browser.active||terminal.active||network.active||web.active||cve.active)throw Error('Operacoes ativas');
            await chat.releaseIdle?.();maintenance=true;try{result=req.url.endsWith('/create')?await backup.create(input):await backup.check(input);}finally{maintenance=false;}
          }else if(req.url==='/api/backup/list')result=await backup.list();
          else{res.writeHead(404).end('Nao encontrado');return;}
          res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));
        }catch(error){res.writeHead(400,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Backup nao concluido. Feche execucoes ativas e confira autorizacao, limites e integridade.')}));}return;
      }
      if(req.url.startsWith('/api/credentials/')){
        try{
          let result;
          if(credentialWrite){if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}const input=await readJson(req);
            if(req.url.endsWith('/save')){result=await policies.admit('authenticated-audit',input.project,()=>vault.save(input));}
            else{result=await vault.revoke(input);if(web.active?.credentialIds?.includes(input.id))await web.close();}
          }else if(req.url==='/api/credentials/list')result=await vault.list();else{res.writeHead(404).end('Nao encontrado');return;}
          res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));
        }catch(error){res.writeHead(400,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Credencial indisponivel. Confira projeto, prefixo privado, HTTPS, Bearer e autorizacao. Nenhum token e devolvido pela API.')}));}return;
      }
      if(req.url.startsWith('/api/web/')){
        try{
          let result;
          if(webWrite){
            if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
            const input=await readJson(req),controller=new AbortController();res.on('close',()=>{if(!res.writableEnded)controller.abort();});
            const authenticated=req.url.endsWith('/access')||!!input.credentialId;const {pending}=await policies.admit('web-audit',input.project,async()=>{if(authenticated)await policies.require('authenticated-audit',input.project);return {pending:req.url.endsWith('/lab')?web.lab(input,{signal:controller.signal}):req.url.endsWith('/access')?web.access(input,{signal:controller.signal}):web.scan(input,{signal:controller.signal})};});result=await pending;
          }else if(req.url==='/api/web/reports')result=await web.list();
          else if(/^\/api\/web\/reports\/[a-f0-9]{32}(?:\/(?:html|pdf))?$/.test(req.url)){
            result=await web.load(req.url.split('/')[4]);
            if(req.url.endsWith('/html')||req.url.endsWith('/pdf')){const pdf=req.url.endsWith('/pdf'),controller=new AbortController();res.on('close',()=>{if(!res.writableEnded)controller.abort();});const body=pdf?await reportPdf(reportHtml(result),{signal:AbortSignal.any([controller.signal,AbortSignal.timeout(15000)])}):reportHtml(result);res.writeHead(200,{'Content-Type':pdf?'application/pdf':'text/html; charset=utf-8'}).end(body);return;}
          }else{res.writeHead(404).end('Nao encontrado');return;}
          res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));
        }catch(error){if(!res.destroyed)res.writeHead(400,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Auditoria nao concluida. Confira URLs exatas publicas ou privadas, autorizacao, politica, TLS e limites.')}));}return;
      }
      if(req.url.startsWith('/api/network/')){
        try{
          let result;
          if(cveWrite){
            if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
            const input=await readJson(req),report=await network.load(input.id),controller=new AbortController();res.on('close',()=>{if(!res.writableEnded)controller.abort();});const {pending}=await policies.admit('network-inventory',report.project,()=>({pending:cve.lookup({...input,project:report.project},{signal:controller.signal})}));result=await pending;
          }else if(networkWrite){
            if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
            const controller=new AbortController();res.on('close',()=>{if(!res.writableEnded)controller.abort();});const input=await readJson(req);const {pending}=await policies.admit('network-inventory',input.project,()=>({pending:network.scan(input,{signal:controller.signal})}));result=await pending;
          }else if(req.url==='/api/network/reports')result=await network.list();
          else if(/^\/api\/network\/reports\/[a-f0-9]{32}(?:\/(?:html|pdf))?$/.test(req.url)){
            result=await network.load(req.url.split('/')[4]);
            if(req.url.endsWith('/html')||req.url.endsWith('/pdf')){const pdf=req.url.endsWith('/pdf'),controller=new AbortController();res.on('close',()=>{if(!res.writableEnded)controller.abort();});const body=pdf?await reportPdf(reportHtml(result),{signal:AbortSignal.any([controller.signal,AbortSignal.timeout(15000)])}):reportHtml(result);res.writeHead(200,{'Content-Type':pdf?'application/pdf':'text/html; charset=utf-8'}).end(body);return;}
          }else{res.writeHead(404).end('Nao encontrado');return;}
          res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));
        }catch(error){if(!res.destroyed)res.writeHead(400,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,cveWrite?'Consulta CVE indisponivel. Aguarde sete segundos, confira CPE, autorizacao e internet/NVD. Evidencias anteriores preservadas.':'Inventario indisponivel. Confira autorizacao, IPs exatos publicos ou privados, portas e Nmap.')}));}return;
      }
      if(req.url.startsWith('/api/terminal/')){
        try{
          let result;
          if(terminalWrite){
            if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
            const input=await readJson(req);result=req.url==='/api/terminal/jobs'?await policies.admit('terminal',input.project,()=>terminal.start(input)):await terminal.cancel(req.url.split('/')[4]);
          }else if(req.url==='/api/terminal/jobs')result=await terminal.jobs();
          else if(/^\/api\/terminal\/jobs\/[a-f0-9]{32}$/.test(req.url))result=await terminal.load(req.url.split('/').at(-1));
          else{res.writeHead(404).end('Nao encontrado');return;}
          res.writeHead(terminalWrite?202:200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));
        }catch(error){res.writeHead(400,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Terminal indisponivel. Confira autorizacao, projeto livre e Bubblewrap.')}));}return;
      }
      if(req.url.startsWith('/api/browser/')){
        try{
          let result;
          if(browserWrite){
            if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
            const controller=new AbortController();res.on('close',()=>{if(!res.writableEnded)controller.abort();});
            const input=await readJson(req);await policies.require('research',input.project);result=await browser.read(input,{signal:controller.signal});
          }else if(/^\/api\/browser\/pages\/[a-z0-9][a-z0-9_-]{0,63}$/.test(req.url))result=await browser.list(req.url.split('/').at(-1));
          else{res.writeHead(404).end('Nao encontrado');return;}
          res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));
        }catch(error){res.writeHead(error.status||400,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Leitura indisponivel. Confira pagina HTTPS publica, escopo, navegador e disponibilidade.')}));}return;
      }
      if(req.url.startsWith('/api/windows/')){
        try{
          let result;
          if(windowsWrite){
            if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
            const input=await readJson(req);await policies.require('windows-documents',input.project);result=await windows.run(input);
          }else if(/^\/api\/windows\/exports\/[a-z0-9][a-z0-9_-]{0,63}$/.test(req.url))result=await windows.list(req.url.split('/').at(-1));
          else{res.writeHead(404).end('Nao encontrado');return;}
          res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));
        }catch(error){res.writeHead(error.status||400,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Operacao Windows nao concluida. Confira autorizacao, exportacao e registro local.')}));}return;
      }
      if(req.url.startsWith('/api/security/')||req.url.startsWith('/api/cyberlab/')){
        if(req.headers['x-hx-session']!==token){res.writeHead(403).end('Sessao invalida');return;}
        try{
          let result;
          if(labWrite){
            if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
            const input=await readJson(req);
            if(req.url==='/api/security/audit')await policies.require('static-audit',input.project);
            result=req.url==='/api/security/audit'?await security.audit(input):req.url==='/api/cyberlab/answer'?await cyberlab.answer(input):await cyberlab.lab(input);
          }else if(req.url==='/api/cyberlab/catalog')result=await cyberlab.catalog();
          else if(req.url==='/api/security/reports')result=await security.list();
          else if(/^\/api\/security\/reports\/[a-f0-9]{32}\/pdf$/.test(req.url)){
            const report=await security.load(req.url.split('/')[4]),controller=new AbortController();res.on('close',()=>{if(!res.writableEnded)controller.abort();});const body=await reportPdf(reportHtml(report),{signal:AbortSignal.any([controller.signal,AbortSignal.timeout(15000)])});res.writeHead(200,{'Content-Type':'application/pdf'}).end(body);return;
          }
          else if(/^\/api\/security\/reports\/[a-f0-9]{32}\/html$/.test(req.url)){
            const report=await security.load(req.url.split('/')[4]);res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'}).end(reportHtml(report));return;
          }else{res.writeHead(404).end('Nao encontrado');return;}
          res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));
        }catch(error){res.writeHead(400,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Operacao nao concluida. Confira o escopo local e a disponibilidade do WSL.')}));}return;
      }
      if(req.url.startsWith('/api/developer/')){
        if(req.headers['x-hx-session']!==token){res.writeHead(403).end('Sessao invalida');return;}
        try{
          let result;
          if(developerWrite){
            if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
            const input=await readJson(req);
            if(req.url==='/api/developer/jobs'){
              await policies.require('developer',input.project);await chat.releaseIdle?.();
              if((input.research!=null||input.localTools!=null)&&(!windowsControl.key||req.headers['x-hx-windows']!==windowsControl.key)){res.writeHead(403,{'Content-Type':'application/json'}).end(JSON.stringify({error:'Use o atalho de controles para autorizar ferramentas MCP'}));return;}
              if(input.research)await policies.require('research',input.project);if(input.localTools?.documents)await policies.require('mcp-documents',input.project);if(input.localTools?.audit)await policies.require('static-audit',input.project);
            }
            result=req.url==='/api/developer/projects'?await projects.create(input):req.url==='/api/developer/jobs'?await policies.admit('developer',input.project,()=>developer.start(input)):await developer.cancel(req.url.split('/')[4]);
          }else if(req.url==='/api/developer/projects')result=await projects.list();
          else if(/^\/api\/developer\/projects\/[a-z0-9][a-z0-9_-]{0,63}$/.test(req.url))result=await projects.detail(req.url.split('/').at(-1));
          else if(req.url==='/api/developer/jobs')result=await developer.jobs();
          else {res.writeHead(404).end('Nao encontrado');return;}
          res.writeHead(developerWrite?202:200,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(result));
        }catch(error){res.writeHead(400,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Operacao do agente nao concluida. Confira projeto, autorizacao e disponibilidade do WSL.')}));}
        return;
      }
      if(req.url==='/api/chat/session'||chatControl){
        if(chatControl){if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}const input=await readJson(req);if(req.url.endsWith('/end'))await chat.end();else chat.heartbeat(input.conversationId);}
        res.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify(chat.status()));return;
      }
      if(chatRequest){
        if(req.headers['content-type']?.split(';')[0].trim()!=='application/json'){res.writeHead(415).end('JSON obrigatorio');return;}
        const body=await readJson(req,128*1024);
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
        }catch(error){res.writeHead(error.code==='ENOENT'?404:503,{'Content-Type':'application/json'}).end(JSON.stringify({error:publicError(error,'Historico indisponivel')}));}
        return;
      }
      if (req.url === '/api/state') {
        const result = await state();
        res.writeHead(200, { 'Content-Type':'application/json; charset=utf-8' }).end(JSON.stringify(result)); return;
      }
      if (req.url === '/api/evaluations') {
        res.writeHead(200, { 'Content-Type':'application/json; charset=utf-8' }).end(JSON.stringify(await evaluations())); return;
      }
      if(req.url==='/api/code-evaluations'){res.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify(await qualityView()));return;}
      if (req.url === '/api/health') {
        res.writeHead(200, { 'Content-Type':'application/json' }).end(JSON.stringify({ status:'ok', mode:'local-chat', version:'0.19.0',controlsReady:!!windowsControl.key })); return;
      }
      const asset = assets.get(req.url);
      if (!asset) { res.writeHead(404).end('Não encontrado'); return; }
      const body = await readFile(new URL(`./public/${asset[0]}`, import.meta.url));
      res.writeHead(200, { 'Content-Type':asset[1] }).end(body);
    } catch(error) { if(!res.headersSent)res.writeHead(error.status||503, { 'Content-Type':'application/json' }).end(JSON.stringify({ error:error.status?'Pedido JSON invalido ou excessivo':'Serviço temporariamente indisponível' })); }
  });
  tools.endpoint=()=>server.address()?`http://127.0.0.1:${server.address().port}/api/agent-tools`:null;
  terminal.endpoint=()=>server.address()?`http://127.0.0.1:${server.address().port}/api/terminal/heartbeat`:null;
  server.closeChat=()=>{tools.close();return Promise.all([chat.close(),developer.close(),browser.close(),terminal.close(),network.close(),web.close(),cve.close()]);};
  server.on('close',()=>{server.closeChat().catch(()=>{});});
  return server;
}

function publicChatError(error){return publicError(error,'Falha na conversa local. Consulte o registro da execucao.');}

function readJson(req,limit=32768){
  return new Promise((resolve,reject)=>{
    let bytes=0,parts=[],finished=false;
    const fail=status=>{if(finished)return;finished=true;parts=[];const error=Error('Invalid body');error.status=status;reject(error);};
    req.on('data',chunk=>{if(finished)return;bytes+=chunk.length;if(bytes>limit)fail(413);else parts.push(chunk);});
    req.on('end',()=>{req.setTimeout(0);if(finished)return;finished=true;try{resolve(JSON.parse(Buffer.concat(parts).toString('utf8')));}catch{const error=Error('Invalid JSON');error.status=400;reject(error);}});
    req.on('aborted',()=>fail(400));req.on('error',()=>fail(400));req.setTimeout(10000,()=>fail(408));
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const port = Number(process.env.LLMHX_PORT || 8077);
  if (!Number.isInteger(port) || port < 1024 || port > 65535) throw Error('Porta inválida');
  const root=process.env.LLMHX_ROOT||'C:\\LLM';
  const history=new HistoryStore({root});
  const projects=new ProjectService(),browser=new BrowserService({root,projects}),security=new SecurityService({root,projects}),policies=new ToolPolicies({root,projects}),tools=new ToolGrants({browser,projects,security,authorize:(id,project)=>policies.require(id,project)});
  const developer=new DeveloperService({root,projects,tools});
  const terminal=new TerminalService({root,projects});
  const vault=new CredentialVault({root,projects}),network=new NetworkService({root,projects}),web=new WebAuditService({root,projects,vault}),cve=new CveService({root,network});
  let recovery;
  try{recovery={status:'ready',...(process.platform==='win32'?await recoverRuntime(root):{}),...await history.reconcile(),developer:await developer.reconcile(),browser:await browser.reconcile(),terminal:await terminal.reconcile(),network:await network.reconcile(),web:await web.reconcile()};}
  catch{recovery={status:'manual',message:'Estado anterior requer revisao. Historico preservado; execucoes ambiguas nao serao iniciadas.'};}
  const windowsControl={key:null};
  const server = createServer({history,recovery,projects,developer,windowsControl,browser,tools,terminal,network,web,vault,cve,security,policies});
  server.on('error', error => { if(process.send){process.send({event:'hx-listen-error',code:error.code});process.disconnect();}else console.error(`Não foi possível iniciar o painel: ${error.code}`);process.exitCode=1; });
  server.listen(port, '127.0.0.1', async () => {
    console.log(`LLM-HX: http://127.0.0.1:${port} (chat local supervisionado)`);
    if(process.platform==='win32'){try{const key=await prepareWindowsControl(root);await atomicJson(join(controlDirectory(root),'panel-instance.json'),{pid:process.pid,startedMs:Date.now()-process.uptime()*1000,port});windowsControl.key=key;}catch{console.error('Controles Windows desabilitados: chave privada local indisponivel.');}}
    if(windowsControl.key)console.log('Controles Windows: ABRIR-CONTROLES-WINDOWS.bat (chave privada local).');
    if(process.send)process.send({event:'hx-ready'});
  });
  for (const signal of ['SIGINT','SIGTERM']) process.on(signal, () => {server.closeChat();server.close();});
}
