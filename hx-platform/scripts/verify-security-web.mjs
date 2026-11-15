import http from 'node:http';
import {once} from 'node:events';
import {writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import {ProjectService} from '../developer/projects.mjs';
import {NetworkService} from '../security/network.mjs';
import {WebAuditService} from '../security/web.mjs';
import {CveService} from '../security/cve.mjs';
import {reportHtml} from '../security/service.mjs';
import {reportPdf} from '../security/pdf.mjs';

// The Apache banner is deliberately simulated; this fixture has no Apache or real CVE exploit.
let hardened=false;const server=http.createServer((req,res)=>{
  res.setHeader('Server','Apache/2.4.49');res.setHeader('Content-Type',req.url.startsWith('/api')?'application/json':'text/html');
  if(hardened){res.setHeader('Content-Security-Policy',"default-src 'none'; frame-ancestors 'none'");res.setHeader('X-Frame-Options','DENY');res.setHeader('X-Content-Type-Options','nosniff');res.setHeader('Set-Cookie','synthetic=fake; HttpOnly; SameSite=Strict');}
  else{res.setHeader('Set-Cookie','synthetic=fake');if(req.headers.origin){res.setHeader('Access-Control-Allow-Origin',req.headers.origin);res.setHeader('Access-Control-Allow-Credentials','true');}}
  res.end(req.url.startsWith('/api')?'{}':'<!doctype html><title>HX synthetic fixture</title>');
});
server.listen(0,'127.0.0.1');await once(server,'listening');
const project='hx-local-mcp-9562db',port=server.address().port,base=`http://127.0.0.1:${port}`,projects=new ProjectService(),network=new NetworkService({projects}),web=new WebAuditService({projects});
try{
  const inventory=await network.scan({project,targets:['127.0.0.1'],ports:[port],authorization:'Fixture propria sintetica; somente localhost e uma porta. Banner Apache/2.4.49 simulado para validar identificacao, sem Apache ou exploracao CVE.',mode:'services',allowServiceProbes:true,allowScan:true});
  const service=inventory.assets.flatMap(asset=>asset.ports).find(item=>item.port===port);assert.equal(service.state,'open');assert.equal(service.version,'2.4.49');const cpe=service.cpe.find(value=>value.includes('apache:http_server:2.4.49'));assert.ok(cpe);
  const correlated=await new CveService({network}).lookup({id:inventory.id,cpe,allowCveLookup:true});assert.ok(correlated.cveLookups[0].candidates.some(candidate=>candidate.id==='CVE-2021-41773'));assert.ok(correlated.cveLookups[0].truncated);
  const scope={project,urls:[base+'/',base+'/api/status'],authorization:'Fixture HTTP propria sintetica em localhost; ate seis GETs; sem credenciais ou dados pessoais.',allowWebAudit:true};
  const before=await web.scan(scope);assert.ok(before.findings.some(f=>f.rule==='cors-reflection'&&f.verified));hardened=true;
  const after=await web.scan({...scope,previous:before.id});assert.equal(after.findings.length,0);assert.equal(after.comparison.notObserved,before.findings.length);
  const lab=await web.lab({project,allowLab:true});assert.equal(lab.lab.bypass,true);assert.equal(lab.lab.fixedRejected,true);
  await writeFile(new URL('../data/security-web-real.html',import.meta.url),reportHtml(before));await writeFile(new URL('../data/security-web-real.pdf',import.meta.url),await reportPdf(reportHtml(before)));
  await writeFile(new URL('../data/security-network-cve-real.html',import.meta.url),reportHtml(correlated));
  const result={at:new Date().toISOString(),project,port,inventory:inventory.id,detected:service,cve:{total:correlated.cveLookups[0].total,returned:correlated.cveLookups[0].candidates.length,source:correlated.cveLookups[0].source,bannerSimulated:true,exploitationConfirmed:false},web:{before:before.id,after:after.id,findingsBefore:before.findings.length,findingsAfter:after.findings.length,comparison:after.comparison},lab:{id:lab.id,proof:lab.lab},scope:'Only own synthetic loopback fixture; CPE-only NVD query; no external target tested'};
  await writeFile(new URL('../data/security-web-real.json',import.meta.url),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{await web.close();await network.close();server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}
