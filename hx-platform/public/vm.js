import {windowsApi} from './windows.js';
const el=id=>document.getElementById(id);let polling=false;
function clearAccess(){el('vm-user').value='';el('vm-password').value='';el('vm-password').type='password';}
el('vm-refresh').addEventListener('click',async()=>{
  if(polling)return;polling=true;clearAccess();
  try{const report=await windowsApi('/api/lab-vm/list'),previous=el('vm-instance').value;el('vm-instance').replaceChildren(...report.machines.map(vm=>{const option=document.createElement('option');option.value=vm.instance;option.textContent=vm.instance+' · '+vm.status;return option;}));if(report.machines.some(vm=>vm.instance===previous))el('vm-instance').value=previous;el('vm-status').textContent=report.machines.length?'Selecione a VM própria. Abrir a console exige confirmação do UAC.':'Nenhuma VM própria foi preparada.';el('vm-evidence').textContent=JSON.stringify(report,null,2);el('vm-approve').checked=false;}
  catch(error){el('vm-status').textContent=error.message;}finally{polling=false;}
});
el('vm-instance').addEventListener('change',()=>{el('vm-approve').checked=false;clearAccess();});
for(const [button,action] of [['vm-open','open'],['vm-access','access']])el(button).addEventListener('click',async()=>{
  if(!el('vm-approve').checked||!el('vm-instance').value){el('vm-status').textContent='Selecione a VM e autorize a ação.';return;}
  el(button).disabled=true;
  try{const result=await windowsApi('/api/lab-vm/'+action,{instance:el('vm-instance').value,allowVm:true});if(action==='access'){el('vm-user').value=result.username;el('vm-password').value=result.password;el('vm-status').textContent='Acesso exclusivo da VM. Use a console; a senha não é de nenhuma conta Windows.';}else el('vm-status').textContent=result.notice;}
  catch(error){el('vm-status').textContent=error.message;}finally{el(button).disabled=false;el('vm-approve').checked=false;}
});
el('vm-show-password').addEventListener('click',()=>{el('vm-password').type=el('vm-password').type==='password'?'text':'password';});
