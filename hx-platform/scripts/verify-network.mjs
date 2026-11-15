import http from 'node:http';
import {once} from 'node:events';
import {writeFile} from 'node:fs/promises';
import {NetworkService} from '../security/network.mjs';
import {ProjectService} from '../developer/projects.mjs';
import {reportHtml} from '../security/service.mjs';
import {reportPdf} from '../security/pdf.mjs';
const server=http.createServer((req,res)=>res.end('HX disposable local fixture'));server.listen(0,'127.0.0.1');await once(server,'listening');
try{
  const network=new NetworkService({projects:new ProjectService()});
  const report=await network.scan({project:'hx-queue-a-dad90f',targets:['127.0.0.1'],ports:[server.address().port],authorization:'Servico HTTP sintetico criado por este teste; somente uma porta loopback propria.',allowScan:true});
  if(report.assets.length!==1||report.assets[0].ports[0]?.state!=='open')throw Error('Fixture TCP not observed');
  const html=reportHtml(report);await writeFile(new URL('../data/network-real.html',import.meta.url),html);const pdf=await reportPdf(html,{signal:AbortSignal.timeout(15000)});await writeFile(new URL('../data/network-real.pdf',import.meta.url),pdf);await writeFile(new URL('../data/network-real.json',import.meta.url),JSON.stringify({id:report.id,port:server.address().port,assets:report.assets,pdfBytes:pdf.length},null,2));
  console.log(JSON.stringify({id:report.id,assets:report.assets,pdfBytes:pdf.length}));
}finally{server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}
