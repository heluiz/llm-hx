import {PublicError} from '../errors.mjs';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { realpath } from 'node:fs/promises';
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';

const execute=promisify(execFile);
const script=fileURLToPath(new URL('./lease.ps1',import.meta.url));
async function operation(root,action,leaseId='',details={},targetPid=0){
  const args=['-NoProfile','-NonInteractive','-File',script,'-Root',await realpath(root),'-Action',action,'-OwnerPid',String(process.pid)];
  if(leaseId)args.push('-LeaseId',leaseId);
  if(action==='Acquire')args.push('-DetailsBase64',Buffer.from(JSON.stringify(details)).toString('base64'));
  if(targetPid)args.push('-TargetPid',String(targetPid));
  const {stdout}=await execute('powershell.exe',args,{windowsHide:true,timeout:20000,maxBuffer:65536});
  const result=JSON.parse(stdout.replace(/^\uFEFF/,'').trim());
  if(!result.ok){const error=new PublicError(result.message);error.code=result.code;error.diagnostic=result.detail;throw error;}
  return result;
}
export const recoverRuntime=root=>operation(root,'Recover');
export async function acquireWindowsLease(root,details){
  const leaseId=randomBytes(16).toString('hex');
  await operation(root,'Acquire',leaseId,details);
  let released=false;
  const release=async()=>{if(released)return;await operation(root,'Release',leaseId);released=true;};
  release.attach=pid=>operation(root,'Attach',leaseId,{},pid);
  return release;
}
export async function inspectProcess(pid){
  if(!Number.isInteger(pid)||pid<=0)return {alive:false};
  if(process.platform!=='win32'){
    try{process.kill(pid,0);return {alive:true,startedMs:null};}catch(error){if(error.code==='ESRCH')return {alive:false};throw error;}
  }
  const {stdout}=await execute('powershell.exe',['-NoProfile','-NonInteractive','-File',script,'-Root','.', '-Action','Inspect','-TargetPid',String(pid)],{windowsHide:true,timeout:10000,maxBuffer:65536});
  const result=JSON.parse(stdout.replace(/^\uFEFF/,'').trim());
  if(!result.ok)throw Error('Identidade do processo indisponivel');return result;
}
