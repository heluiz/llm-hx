import {BrowserService} from '../browser/service.mjs';
const service=new BrowserService();
const project=process.argv[2]||'hx-smoke-20261115-a94271';
try{
  const url='https://playwright.dev/docs/intro';
  const page=await service.read({project,url,urls:[url],allowRead:true});
  if(!page.text.includes('Playwright')||!page.untrusted)throw Error('Conteudo esperado ausente');
  console.log(JSON.stringify({id:page.id,title:page.title,browser:page.browser,characters:page.text.length,network:page.network,status:page.status}));
}catch(error){console.error(JSON.stringify({status:'failed',type:error.name,message:String(error.message).split('\n')[0].slice(0,180)}));process.exitCode=1;}
finally{await service.close();}
