import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn,execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {once} from 'node:events';
import {mkdtemp,rm,access} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {existsSync} from 'node:fs';
import {acquireWindowsLease,recoverRuntime} from '../runtime/lease.mjs';
const execute=promisify(execFile);
const helper=['../../LLM_HX/9 - Sistema (nao mexer)/gpu-lease.ps1','../../9 - Sistema (nao mexer)/gpu-lease.ps1'].map(path=>fileURLToPath(new URL(path,import.meta.url))).find(existsSync);

test('atalhos e painel disputam a mesma reserva; encerramento e queda liberam com identidade', {skip:process.platform!=='win32',timeout:40000},async t=>{
  const root=await mkdtemp(join(tmpdir(),'hx-legacy-'));t.after(()=>rm(root,{recursive:true,force:true}));
  const env={...process.env,HX_TEST_ROOT:root,HX_TEST_HELPER:helper};
  const command="$ErrorActionPreference='Stop'; . $env:HX_TEST_HELPER; $reservation=Open-HxGpuLease $env:HX_TEST_ROOT 'legacy-test'; try { [Console]::WriteLine('LEASE_READY'); [void][Console]::ReadLine() } finally { Close-HxGpuLease $reservation }";
  const args=['-NoProfile','-NonInteractive','-Command',command];
  const panel=await acquireWindowsLease(root,{purpose:'test'});
  try{await assert.rejects(execute('powershell.exe',args,{env,windowsHide:true,timeout:10000}),error=>error.stderr.includes('Reserva de GPU recusada'));}finally{await panel();}
  async function start(){
    const child=spawn('powershell.exe',args,{env,windowsHide:true,stdio:['pipe','pipe','pipe']});t.after(()=>{if(child.exitCode===null)child.kill();});
    let output='',errors='';child.stdout.setEncoding('utf8');child.stderr.on('data',chunk=>{errors+=chunk;});
    await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{child.kill();reject(Error('Reserva nao iniciou: '+errors));},10000);
      child.stdout.on('data',chunk=>{output+=chunk;if(output.includes('LEASE_READY')){clearTimeout(timer);resolve();}});
      child.once('error',error=>{clearTimeout(timer);reject(error);});
      child.once('exit',()=>{clearTimeout(timer);reject(Error('Reserva encerrou antes do prazo: '+errors));});
    });return child;
  }
  const legacy=await start();
  await assert.rejects(acquireWindowsLease(root,{purpose:'blocked'}),{code:'EBUSY'});
  const ended=once(legacy,'exit');legacy.stdin.end('\n');await ended;
  const next=await acquireWindowsLease(root,{purpose:'after-close'});await next();
  const crashed=await start();const exited=once(crashed,'exit');crashed.kill();await exited;
  assert.equal((await recoverRuntime(root)).recovered,true);
  await assert.rejects(access(join(root,'.hx-supervisor.lock')),{code:'ENOENT'});
});
