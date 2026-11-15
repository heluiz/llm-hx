import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn,execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {once} from 'node:events';
import {mkdtemp,rm,access,readFile,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {existsSync} from 'node:fs';
import {acquireWindowsLease,recoverRuntime} from '../runtime/lease.mjs';
const execute=promisify(execFile);
const helper=['../../LLM_HX/9 - Sistema (nao mexer)/gpu-lease.ps1','../../9 - Sistema (nao mexer)/gpu-lease.ps1'].map(path=>fileURLToPath(new URL(path,import.meta.url))).find(existsSync);
const diagnostic=[fileURLToPath(new URL('../../C-LLM/Imagem/Ferramentas_HX/voz/voz_diagnostico.bat',import.meta.url)),'C:\\LLM\\Imagem\\Ferramentas_HX\\voz\\voz_diagnostico.bat'].find(existsSync);
test('diagnostico de voz informa presenca e nunca os valores de tokens',{skip:process.platform!=='win32'||!diagnostic},async t=>{
  const root=await mkdtemp(join(tmpdir(),'hx-voice-presence-'));t.after(()=>rm(root,{recursive:true,force:true}));const source=await readFile(diagnostic,'utf8'),output=join(root,'diagnostic.txt'),script=join(root,'presence.bat');
  await writeFile(script,source.split('REM END_ENVIRONMENT_PRESENCE')[0].replace(/^set OUT=.*$/m,'set OUT='+output));const marker='hx-synthetic-token-must-never-be-logged';await execute('cmd.exe',['/d','/c',script],{windowsHide:true,timeout:10000,env:{...process.env,HF_TOKEN:marker,HUGGING_FACE_HUB_TOKEN:marker}});const report=await readFile(output,'utf8');assert.ok(report.includes('HF_TOKEN=definida no processo'));assert.ok(!report.includes(marker));
});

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

test('reconhecimento de imagem e voz compara apenas executaveis instalados exatos', {skip:process.platform!=='win32'},async()=>{
  const script=fileURLToPath(new URL('../runtime/workloads.ps1',import.meta.url));
  const command="$ErrorActionPreference='Stop'; . $env:HX_WORKLOAD_HELPER; $env:APPDATA='C:\\fixture-appdata'; function Get-CimInstance { param($ClassName,$Filter,$ErrorAction) @('C:\\fixture\\Imagem\\ComfyUI_windows_portable\\python_embeded\\python.exe','C:\\fixture\\Voz\\models\\voicebox.exe','C:\\fixture\\Voz\\models\\voicebox-server.exe','C:\\fixture-appdata\\sh.voicebox.app\\backends\\cuda\\voicebox-server-cuda.exe','C:\\other\\voicebox-server-cuda.exe','C:\\other\\python.exe','C:\\fixture\\Voz\\models-other\\voicebox.exe') | ForEach-Object { [pscustomobject]@{ExecutablePath=$_} } }; $found=@(Get-HxExternalGpuWorkloads 'C:\\fixture'); if($found.Count -ne 4){throw 'Incorrect workload scope'}; @{matched=$found.Count} | ConvertTo-Json -Compress";
  const {stdout}=await execute('powershell.exe',['-NoProfile','-NonInteractive','-Command',command],{env:{...process.env,HX_WORKLOAD_HELPER:script},windowsHide:true,timeout:10000});assert.equal(JSON.parse(stdout).matched,4);
});
