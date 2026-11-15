import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,rm,mkdir,writeFile,readFile,readdir} from 'node:fs/promises';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {gzip,gunzip} from 'node:zlib';
import {promisify} from 'node:util';
import {createHash} from 'node:crypto';
import {BackupService} from '../maintenance/backup.mjs';
import {createServer} from '../server.mjs';
import {once} from 'node:events';
const zip=promisify(gzip),unzip=promisify(gunzip);
async function fixture(t){const root=await mkdtemp(join(tmpdir(),'hx-backup-'));t.after(()=>rm(root,{recursive:true,force:true}));const privateRoot=join(root,'private'),data=join(privateRoot,'backups');await mkdir(join(root,'HX-state','chat','a'.repeat(32)),{recursive:true});await writeFile(join(root,'HX-state','chat','a'.repeat(32),'conversation.json'),'{"assistant":"fixture"}');await mkdir(join(privateRoot,'terminal','b'.repeat(32)),{recursive:true});await writeFile(join(privateRoot,'terminal','b'.repeat(32),'job.json'),'{"output":"fixture"}');await writeFile(join(privateRoot,'control-key.txt'),'must-not-copy');return {root,privateRoot,data,service:new BackupService({root,privateRoot,data,lease:async()=>async()=>{}})};}
test('backup inclui somente estado conhecido e restaura em pasta nova sem sobrescrever',async t=>{
  const {root,data,service}=await fixture(t);await assert.rejects(service.create({}),/Autorize/);const record=await service.create({allowBackup:true});assert.equal(record.files,2);const archive=JSON.parse((await unzip(await readFile(join(data,record.id+'.hx.gz')))).toString());assert.ok(!JSON.stringify(archive).includes('must-not-copy'));assert.equal((await service.list()).backups.length,1);
  const first=await service.check({id:record.id,allowRestoreTest:true}),second=await service.check({id:record.id,allowRestoreTest:true});assert.notEqual(first.test,second.test);assert.equal(first.status,'verified');assert.equal(await readFile(join(root,'HX-state','chat','a'.repeat(32),'conversation.json'),'utf8'),'{"assistant":"fixture"}');assert.equal(await readFile(join(data,'restore-tests',first.test,'private','terminal','b'.repeat(32),'job.json'),'utf8'),'{"output":"fixture"}');
});
test('backup recusa corrupcao e caminhos fora do escopo antes de criar restauracao',async t=>{
  const {data,service}=await fixture(t);const record=await service.create({allowBackup:true}),path=join(data,record.id+'.hx.gz'),original=await readFile(path);await writeFile(path,'corrupted');await assert.rejects(service.check({id:record.id,allowRestoreTest:true}),/Integridade/);
  const archive=JSON.parse((await unzip(original)).toString());archive.entries[0].path='../../outside.json';const malicious=await zip(Buffer.from(JSON.stringify(archive)));await writeFile(path,malicious);await writeFile(join(data,record.id+'.json'),JSON.stringify({...record,sha256:createHash('sha256').update(malicious).digest('hex')}));await assert.rejects(service.check({id:record.id,allowRestoreTest:true}),/fora do escopo/);assert.ok(!(await readdir(data)).includes('restore-tests'));
});
test('backup conserva resumo de codigo e politica sem copiar historico auxiliar ou credenciais',async t=>{
  const {root,privateRoot,data,service}=await fixture(t);await mkdir(join(root,'HX-state','evaluations'));await writeFile(join(root,'HX-state','evaluations','quality-latest.json'),'{"suite":"fixture"}');await mkdir(join(privateRoot,'tool-policies'));await writeFile(join(privateRoot,'tool-policies','p.json'),'{"disabled":["terminal"]}');await writeFile(join(privateRoot,'tool-policies','p.before-fixture.json'),'{"ignored":true}');
  const record=await service.create({allowBackup:true}),archive=JSON.parse((await unzip(await readFile(join(data,record.id+'.hx.gz')))).toString());assert.equal(record.files,4);assert.ok(archive.entries.some(e=>e.path==='evaluations/quality-latest.json'));assert.ok(archive.entries.some(e=>e.path==='tool-policies/p.json'));assert.ok(!archive.entries.some(e=>e.path.includes('before-')));assert.equal((await service.check({id:record.id,allowRestoreTest:true})).files,4);
});
test('backup inclui relatorios web e revisoes CVE sem cache remoto auxiliar',async t=>{
  const {privateRoot,data,service}=await fixture(t);for(const folder of ['web-audit','network','cve-cache'])await mkdir(join(privateRoot,folder));
  await writeFile(join(privateRoot,'web-audit','c'.repeat(32)+'.json'),'{}');await writeFile(join(privateRoot,'cve-cache','d'.repeat(64)+'.json'),'{}');const revision='d'.repeat(32)+'.before-cve-1794780000000.json';await writeFile(join(privateRoot,'network',revision),'{"revision":1}');await writeFile(join(privateRoot,'network','credentials.before-cve-1794780000000.json'),'{}');
  const record=await service.create({allowBackup:true}),archive=JSON.parse((await unzip(await readFile(join(data,record.id+'.hx.gz')))).toString());assert.equal(record.files,4);assert.ok(archive.entries.some(entry=>entry.path==='network/'+revision));assert.ok(archive.entries.some(entry=>entry.path.startsWith('web-audit/')));assert.ok(!archive.entries.some(entry=>/cve-cache|credentials/.test(entry.path)));const restored=await service.check({id:record.id,allowRestoreTest:true});assert.equal(restored.files,4);assert.equal(await readFile(join(data,'restore-tests',restored.test,'private','network',revision),'utf8'),'{"revision":1}');
});

test('backup de auditoria autenticada inclui IDs de credenciais mas exclui o cofre',async t=>{
  const {privateRoot,data,service}=await fixture(t);await mkdir(join(privateRoot,'credentials'));await mkdir(join(privateRoot,'web-audit'));await writeFile(join(privateRoot,'credentials','d'.repeat(32)+'.json'),'hq-credential-never-copy');await writeFile(join(privateRoot,'web-audit','e'.repeat(32)+'.json'),JSON.stringify({credentialIds:['d'.repeat(32)]}));const record=await service.create({allowBackup:true}),archive=JSON.parse((await unzip(await readFile(join(data,record.id+'.hx.gz')))).toString());assert.ok(archive.entries.some(entry=>entry.path.startsWith('web-audit/')));assert.ok(!JSON.stringify(archive).includes('hq-credential-never-copy'));assert.ok(!archive.entries.some(entry=>entry.path.startsWith('credentials/')));
});
test('API congela mutacoes durante backup e exige chave privada e autorizacao',async t=>{
  let started,finish;const ready=new Promise(resolve=>started=resolve),gate=new Promise(resolve=>finish=resolve);const backup={list:async()=>({backups:[]}),create:async()=>{started();await gate;return {id:'a'.repeat(32)};}};const server=createServer({backup,windowsControl:{key:'private'}});server.listen(0,'127.0.0.1');await once(server,'listening');t.after(()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);}));const base=`http://127.0.0.1:${server.address().port}`,{token}=await(await fetch(base+'/api/session')).json(),headers={Origin:base,'X-HX-Session':token,'X-HX-Windows':'private','Content-Type':'application/json'};
  assert.equal((await fetch(base+'/api/backup/list')).status,403);const pending=fetch(base+'/api/backup/create',{method:'POST',headers,body:'{"allowBackup":true}'});await ready;assert.equal((await fetch(base+'/api/cyberlab/answer',{method:'POST',headers,body:'{}'})).status,503);finish();assert.equal((await pending).status,200);assert.equal((await fetch(base+'/api/backup/list',{headers})).status,200);
});
