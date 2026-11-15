import http from 'node:http';
import {once} from 'node:events';
import assert from 'node:assert/strict';
import {randomBytes} from 'node:crypto';
import {readFile,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {ProjectService} from '../developer/projects.mjs';
import {CredentialVault} from '../security/credentials.mjs';
import {WebAuditService} from '../security/web.mjs';
const tokens=[randomBytes(24).toString('base64url'),randomBytes(24).toString('base64url')];let hardened=false;
const fixture=http.createServer((req,res)=>{
  const account=tokens.indexOf((req.headers.authorization||'').replace(/^Bearer /,''));res.setHeader('Content-Type','application/json');
  if(account<0){res.writeHead(401).end('{"error":"unauthorized"}');return;}
  res.setHeader('X-Powered-By',req.headers.authorization);
  if(req.url==='/api/status'){res.end(JSON.stringify({status:'synthetic',echo:req.headers.authorization}));return;}
  const resource=req.url==='/api/items/a'?0:req.url==='/api/items/b'?1:-1;
  if(resource<0){res.writeHead(404).end('{}');return;}
  if(hardened&&resource!==account){res.writeHead(403).end('{"error":"denied"}');return;}
  res.end(JSON.stringify({id:resource===0?'object-a':'object-b',data:'synthetic-private-'+resource}));
});
fixture.listen(0,'127.0.0.1');await once(fixture,'listening');const base='http://127.0.0.1:'+fixture.address().port,project='hx-local-mcp-9562db',projects=new ProjectService(),vault=new CredentialVault({projects}),web=new WebAuditService({projects,vault}),credentials=[];
try{
  for(const [index,token] of tokens.entries())credentials.push(await vault.save({project,label:'HX synthetic auth '+(index===0?'A':'B'),baseUrl:base+'/api',token,allowCredentialStore:true}));
  const authenticated=await web.scan({project,urls:[base+'/api/status'],authorization:'Own synthetic loopback API; three authenticated GETs; no real account or customer data.',allowWebAudit:true,credentialId:credentials[0].id,allowAuthenticatedAudit:true});assert.equal(authenticated.coverage.authenticated,true);
  const input={project,urls:[base+'/api/items/a',base+'/api/items/b'],authorization:'Own synthetic accounts and objects; expected A/A and B/B only; four GETs authorized.',credentialIds:credentials.map(item=>item.id),idKey:'id',expectedIds:['object-a','object-b'],allowAccessCheck:true};
  const before=await web.access(input);assert.equal(before.findings.length,2);hardened=true;const after=await web.access({...input,previous:before.id});assert.equal(after.findings.length,0);assert.equal(after.access.outcome,'declared-denials-observed');assert.equal(after.comparison.notObserved,2);assert.equal(after.retest.summary.fixed,2);assert.equal(after.coverageLedger.gaps,0);assert.equal((await web.load(after.id)).integrity.sha256,after.integrity.sha256);
  for(const record of [authenticated,before,after]){const raw=await readFile(join(web.data,record.id+'.json'),'utf8');for(const token of tokens)assert.ok(!raw.includes(token));}
  for(const item of credentials){const raw=await readFile(join(vault.data,item.id+'.json'),'utf8');for(const token of tokens)assert.ok(!raw.includes(token));}
  const evidence={at:new Date().toISOString(),project,scope:'Own synthetic loopback API only; no external target or real credential',authenticated:authenticated.id,before:before.id,after:after.id,findingsBefore:before.findings.length,findingsAfter:after.findings.length,comparison:after.comparison,access:after.access,retest:after.retest,integrity:after.integrity,coverageLedger:after.coverageLedger,tokensAbsentFromReports:true,dpapiRecordsDoNotContainPlaintext:true,credentialIds:credentials.map(item=>item.id)};
  await writeFile(new URL('../data/authenticated-security-real.json',import.meta.url),JSON.stringify(evidence,null,2));console.log(JSON.stringify(evidence));
}finally{await web.close();for(const item of credentials)await vault.revoke({id:item.id,allowCredentialRevoke:true});fixture.closeAllConnections();await new Promise(resolve=>fixture.close(resolve));}
