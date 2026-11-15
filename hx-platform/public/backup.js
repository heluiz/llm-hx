import {windowsApi} from './windows.js';
const el=id=>document.getElementById(id);
async function refresh(id){const result=await windowsApi('/api/backup/list');el('backup-history').replaceChildren(...result.backups.map(item=>{const option=document.createElement('option');option.value=item.id;option.textContent=`${new Date(item.createdAt).toLocaleString('pt-BR')} · ${item.files} arquivos · ${Math.ceil(item.bytes/1024)} KiB`;return option;}));if(id)el('backup-history').value=id;}
el('backup-load').addEventListener('click',()=>refresh().catch(error=>el('backup-status').textContent=error.message));
for(const [button,path,field] of [['backup-create','create','allowBackup'],['backup-check','check','allowRestoreTest']])el(button).addEventListener('click',async()=>{
  if(!el('backup-approve').checked){el('backup-status').textContent='Revise o escopo e autorize esta operação.';return;}
  if(path==='check'&&!el('backup-history').value){el('backup-status').textContent='Selecione um backup.';return;}
  el('backup-create').disabled=true;el('backup-check').disabled=true;el('backup-status').textContent='Conferindo estado e integridade…';
  try{const result=await windowsApi('/api/backup/'+path,{[field]:true,...(path==='check'?{id:el('backup-history').value}:{})});el('backup-status').textContent=path==='create'?`Backup privado criado: ${result.files} arquivos. SHA256 ${result.sha256}`:`Restauração de teste conferida: ${result.files} arquivos. O estado ativo foi preservado.`;await refresh(result.id);}
  catch(error){el('backup-status').textContent=error.message;}finally{el('backup-create').disabled=false;el('backup-check').disabled=false;el('backup-approve').checked=false;}
});
