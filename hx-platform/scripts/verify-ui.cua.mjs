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
