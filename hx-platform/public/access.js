export const accessMessage='Requer acesso privado. Abra ABRIR-PAINEL.bat na pasta do painel.';
let ready=false;
export const isPrivateReady=()=>ready;
export function requirePrivate(){if(!ready)throw Error(accessMessage);}
export function setPrivateReady(value){
  const changed=ready!==!!value;ready=!!value;
  for(const fieldset of document.querySelectorAll('[data-private-controls]'))fieldset.disabled=!ready;
  for(const notice of document.querySelectorAll('.private-reason'))notice.hidden=ready;
  if(changed)dispatchEvent(new CustomEvent('hx-private-access',{detail:{ready}}));
}
export function accessDenied(response){if(response.status===403){setPrivateReady(false);dispatchEvent(new Event('hx-access-expired'));return true;}return false;}
export function initializeAccess(){
  for(const id of ['chat','developer','terminal','research','windows','security','tools','credentials','web-security','network','professor','lab-vm','activity','backup']){
    const section=document.getElementById(id),fieldset=document.createElement('fieldset');fieldset.dataset.privateControls='';fieldset.disabled=true;fieldset.className='private-controls';
    for(const child of [...section.children])if(!child.matches('h1,h2,.eyebrow,.module-guide'))fieldset.append(child);
    const notice=document.createElement('p');notice.className='private-reason';notice.textContent=accessMessage;section.append(notice,fieldset);
  }
  const button=document.getElementById('settings-load'),fieldset=document.createElement('fieldset');fieldset.dataset.privateControls='';fieldset.disabled=true;fieldset.className='private-controls inline-control';button.before(fieldset);fieldset.append(button);
}
