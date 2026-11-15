import http from 'node:http';
import assert from 'node:assert/strict';
import {once} from 'node:events';
import {chromium} from 'playwright-core';
import {guardNavigation} from '../browser/guard.mjs';
import {childEnvironment} from '../evaluation/session.mjs';
const paths=[],fixture=http.createServer((req,res)=>{paths.push(req.url);if(req.url==='/approved')res.writeHead(302,{Location:'/destination'}).end();else res.end('HX synthetic redirect fixture');});
fixture.listen(0,'127.0.0.1');await once(fixture,'listening');const base=`http://127.0.0.1:${fixture.address().port}`;let browser;
try{
  browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true,env:childEnvironment(),args:['--disable-gpu']});
  for(const approvedDestination of [false,true]){
    paths.length=0;const context=await browser.newContext({javaScriptEnabled:false,serviceWorkers:'block'}),page=await context.newPage(),allowed=new Set([base+'/approved',...(approvedDestination?[base+'/destination']:[])]);
    const blocked=await guardNavigation(context,page,url=>allowed.has(url));
    if(approvedDestination){await page.goto(base+'/approved');assert.deepEqual(paths,['/approved','/destination']);assert.equal(blocked(),0);}
    else{await assert.rejects(page.goto(base+'/approved'));assert.deepEqual(paths,['/approved']);assert.equal(blocked(),1);}
    await context.close();console.log(JSON.stringify({approvedDestination,paths:[...paths],passed:true}));
  }
}finally{await browser?.close();fixture.closeAllConnections();await new Promise(resolve=>fixture.close(resolve));}
