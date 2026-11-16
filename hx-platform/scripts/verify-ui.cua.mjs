import assert from 'node:assert/strict';
// Browser operations go through the CUA tab supplied by the caller. No separate browser driver.
export async function verifyReadonly(tab){
  await tab.playwright.locator('#main-navigation a[href="#chat"]').click();
  assert.equal(await tab.playwright.locator('#chat-send').evaluate(button=>button.matches(':disabled')),true);
  assert.equal(await tab.playwright.locator('#chat-input').evaluate(input=>input.matches(':disabled')),true);
  assert.equal(await tab.playwright.locator('#chat-log .chat-message').count(),0);
  assert.match(await tab.playwright.locator('#history-status').textContent(),/acesso privado|ABRIR-PAINEL/);
  for(const id of ['developer-run','web-run','network-run','credential-save','backup-create'])assert.equal(await tab.playwright.locator('#'+id).evaluate(button=>button.matches(':disabled')),true);
  return {readonlyButtonsBlocked:true,noFalseChatBubble:true,accessReasonVisible:true};
}
export async function verifyPrivate(tab){
  await tab.playwright.locator('#main-navigation a[href="#chat"]').click();await tab.playwright.locator('#chat-input').fill('Teste sintético de interface');await tab.playwright.locator('#chat-send').click();
  await tab.playwright.locator('#main-navigation a[href="#help"]').click();await tab.back();
  return {pending:true};
}
export async function verifyReply(tab){assert.match(await tab.playwright.locator('#chat-log').innerText(),/Resposta sintética de interface/);return {chatStreamRendered:true,navigationPreservedReply:true};}
export async function verifyExpired(tab){
  const count=await tab.playwright.locator('#chat-log .chat-message').count();await tab.playwright.locator('#chat-input').fill('Pedido após expirar a chave');await tab.playwright.locator('#chat-send').click();return {bubblesBefore:count};
}
export async function verifyExpiredResult(tab,count){assert.equal(await tab.playwright.locator('#chat-log .chat-message').count(),count);assert.equal(await tab.playwright.locator('#chat-send').evaluate(button=>button.matches(':disabled')),true);assert.match(await tab.playwright.locator('#access-status').innerText(),/expirado/);return {expiredKeyBlocked:true,noFalseBubbleOn403:true};}

export async function verifyProjectContext(tab){
  await tab.playwright.locator('#main-navigation a[href="#network"]').click();
  if(await tab.playwright.locator('#project-context').getAttribute('open')===null)await tab.playwright.locator('#project-context > summary').click();
  await tab.playwright.locator('#project-context-load').click();await tab.playwright.locator('#project-context-select').selectOption('fixture');
  const ids=['developer-project','terminal-project','browser-project','windows-project','security-project','tools-project','credential-project','web-project','network-project'];
  for(const id of ids)assert.equal(await tab.playwright.locator('#'+id).evaluate(select=>select.value),'fixture');
  await tab.playwright.locator('#network-approve').check();await tab.playwright.locator('#project-context-select').selectOption('fixture-two');assert.equal(await tab.playwright.locator('#network-approve').evaluate(box=>box.checked),false);
  await tab.playwright.locator('#network-connect').click();assert.equal(await tab.playwright.locator('#network-project').evaluate(select=>select.value),'fixture-two');
  await tab.playwright.locator('#network-project').selectOption('fixture');for(const id of ids)assert.equal(await tab.playwright.locator('#'+id).evaluate(select=>select.value),'fixture');
  return {nineProjectSelectorsSynced:true,projectChangeClearsApproval:true,toolRefreshKeepsProject:true};
}

export async function verifyPublicTargetForm(tab){
  await tab.playwright.locator('#main-navigation a[href="#web-security"]').click();await tab.playwright.locator('#web-connect').click();await tab.playwright.locator('#web-project').selectOption('fixture');
  assert.equal(await tab.playwright.locator('#project-context-select').evaluate(select=>select.value),'fixture');
  await tab.playwright.locator('#web-urls').fill('https://audit.example.com/api/status');await tab.playwright.locator('#web-authorization').fill('Fixture de interface propria; respostas simuladas, sem trafego externo.');await tab.playwright.locator('#web-approve').check();await tab.playwright.locator('#web-run').click();
}
export async function verifyPublicTargetResult(tab){assert.match(await tab.playwright.locator('#web-status').innerText(),/Auditoria concluída/);assert.match(await tab.playwright.locator('#web-output').innerText(),/audit.example.com/);assert.equal(await tab.playwright.locator('#web-approve').evaluate(input=>input.checked),false);return {publicTargetFormAccepted:true,projectContextAdopted:true,approvalConsumed:true};}
