import {childEnvironment} from '../evaluation/session.mjs';
let active=false;
export async function reportPdf(html,{chromium,signal}={}){
  if(typeof html!=='string'||Buffer.byteLength(html)>1024*1024)throw Error('Relatorio excessivo');
  if(active)throw Error('Exportacao ocupada');active=true;let browser;
  const stop=()=>browser?.close().catch(()=>{});
  try{
    chromium??=(await import('playwright-core')).chromium;
    signal?.throwIfAborted();browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true,env:childEnvironment(),timeout:8000,args:['--disable-gpu','--disable-extensions']});signal?.addEventListener('abort',stop,{once:true});signal?.throwIfAborted();
    const context=await browser.newContext({javaScriptEnabled:false,serviceWorkers:'block',acceptDownloads:false});await context.route('**/*',route=>route.abort());
    const page=await context.newPage();await page.setContent(html,{waitUntil:'domcontentloaded',timeout:5000});
    const data=await page.pdf({format:'A4',printBackground:true,margin:{top:'18mm',bottom:'18mm',left:'15mm',right:'15mm'}});signal?.throwIfAborted();if(data.length>4*1024*1024)throw Error('PDF excessivo');return data;
  }finally{signal?.removeEventListener('abort',stop);try{await browser?.close();}finally{active=false;}}
}
