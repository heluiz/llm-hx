import {readFile,mkdir,writeFile} from 'node:fs/promises';
import {createReadStream,createWriteStream} from 'node:fs';
import {pipeline} from 'node:stream/promises';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {createHash,randomBytes} from 'node:crypto';
import {join} from 'node:path';
import {controlDirectory} from '../windows/service.mjs';
const root='C:\\LLM',image=join(root,'Cyberlab','images','ubuntu-noble-20261017'),manifest=JSON.parse(await readFile(join(image,'verified.json'),'utf8'));
const instance='hx-lab-'+randomBytes(4).toString('hex'),folder=join(root,'Cyberlab','machines',instance),privateFolder=join(controlDirectory(root),'cyberlab');
await mkdir(folder,{recursive:true});await mkdir(privateFolder,{recursive:true});
const password=randomBytes(24).toString('base64url');await writeFile(join(privateFolder,instance+'.credentials.json'),JSON.stringify({username:'hxlab',password,instance},null,2),{flag:'wx'});
const source=await readFile(new URL('../cyberlab/prepare-image.py',import.meta.url),'utf8');
async function build(action,destination,input,hash){
  const child=spawn('wsl.exe',['-d','AgenteHX','-u','agente','--exec','python3','-I','-c',source,action,...(hash?[hash.toLowerCase()]:[])],{windowsHide:true,env:{...process.env,WSL_UTF8:'1'},stdio:['pipe','pipe','pipe']});let stderr='';child.stderr.setEncoding('utf8');child.stderr.on('data',chunk=>{stderr+=chunk;if(stderr.length>8192)child.kill();});
  const ended=once(child,'close'),output=createWriteStream(destination,{flags:'wx'});const saving=pipeline(child.stdout,output);const feeding=typeof input==='string'?pipeline(createReadStream(input),child.stdin):(child.stdin.end(JSON.stringify(input)),Promise.resolve());
  await Promise.all([saving,feeding]);const [code]=await ended;if(code!==0)throw Error('Image build failed: '+stderr.slice(-1000));
  const result=JSON.parse(stderr.trim().split(/\r?\n/).at(-1)),digest=createHash('sha256');for await(const chunk of createReadStream(destination))digest.update(chunk);if(digest.digest('hex')!==result.sha256)throw Error('Transfer integrity mismatch');console.log(JSON.stringify({action,bytes:result.bytes,sha256:result.sha256}));return result;
}
const vhd=await build('convert',join(folder,'base.vhdx'),join(image,'ubuntu.qcow2'),manifest.sha256);
const seed=await build('seed',join(folder,'seed.iso'),{password,instance});
await writeFile(join(folder,'prepared.json'),JSON.stringify({instance,folder,image:manifest,vhd,seed,policy:{memoryMiB:2048,processors:2,networkAdapters:0,sharedFolders:false,samplesAllowed:false}},null,2),{flag:'wx'});
await writeFile(new URL('../data/cyberlab-prepared.json',import.meta.url),JSON.stringify({instance,folder},null,2));console.log(JSON.stringify({instance,folder,prepared:true}));
