import test from 'node:test';
import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {fileURLToPath} from 'node:url';
import {mkdtemp,mkdir,writeFile,rm} from 'node:fs/promises';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {VmService} from '../cyberlab/vm.mjs';
test('console VM exige mensagem completa e distingue eco do comando de resultado real',{skip:process.platform!=='win32'},async()=>{
  const helper=fileURLToPath(new URL('../cyberlab/console.ps1',import.meta.url));
  const command=`$ErrorActionPreference='Stop'; . $env:HX_VM_CONSOLE; if(Read-HxLabEvidence 'HX_LAB_EVIDENCE {"checks":{"integrity":true}'){throw 'Partial JSON accepted'}; $event='HX_LAB_EVIDENCE {"status":"ready","interfaces":["lo"],"checks":{"integrity":true,"sqlParameters":true}}'; foreach($nl in @("\u0060n","\u0060r","\u0060r\u0060n","\u0060r\u0060r\u0060n")){if((Read-HxLabEvidence ($event+$nl+'HX_LAB_READY'+$nl)).status -ne 'ready'){throw 'Console newline not parsed'}}; if(Test-HxLabMarker "print('HX_PROBE_WRITTEN')" 'HX_PROBE_WRITTEN'){throw 'Command echo accepted'}; if(-not (Test-HxLabMarker ("[?2004l\u0060rHX_PROBE_WRITTEN\u0060r\u0060n") 'HX_PROBE_WRITTEN')){throw 'Real marker not parsed'}; 'passed'`;
  const compact=`. $env:HX_VM_CONSOLE; $log='HX_LAB_EVIDENCE'+ '{"status":"ready","interfaces":["lo"],"checks":{"integrity":true,"sqlParameters":true}}'+[Environment]::NewLine+'HX_LAB_READY'+[Environment]::NewLine; if((Read-HxLabEvidence $log).status -ne 'ready'){throw 'Compact serial marker refused'}`;
  const {stdout}=await promisify(execFile)('powershell.exe',['-NoProfile','-NonInteractive','-Command',compact+'; '+command],{windowsHide:true,env:{...process.env,HX_VM_CONSOLE:helper},timeout:10000});assert.equal(stdout.trim(),'passed');
});
test('gestao de VM limita instancia propria verificada e nao publica senha no inventario',async t=>{
  const root=await mkdtemp(join(tmpdir(),'hx-vm-'));t.after(()=>rm(root,{recursive:true,force:true}));const folder=join(root,'machines'),privateRoot=join(root,'private'),id='hx-lab-01234567';await mkdir(join(folder,id),{recursive:true});await mkdir(privateRoot);const record={instance:id,vmId:'fixture',status:'ready',restoreTest:true,policy:{networkAdapters:0}};await writeFile(join(folder,id,'hyperv-result.json'),JSON.stringify(record));await writeFile(join(privateRoot,id+'.credentials.json'),JSON.stringify({instance:id,username:'hxlab',password:'a'.repeat(32)}));let launches=0;const service=new VmService({folder,privateRoot,launch:async instance=>{assert.equal(instance,id);launches++;}});
  const list=await service.list();assert.equal(list.machines.length,1);assert.ok(!JSON.stringify(list).includes('a'.repeat(32)));await assert.rejects(service.access({instance:id}),/Autorize/);assert.equal((await service.access({instance:id,allowVm:true})).username,'hxlab');await service.open({instance:id,allowVm:true});await service.opening.done;assert.equal(launches,1);await assert.rejects(service.access({instance:'../escape',allowVm:true}));await writeFile(join(folder,id,'hyperv-result.json'),JSON.stringify({...record,status:'error'}));await assert.rejects(service.open({instance:id,allowVm:true}),/incompleta/);
});
