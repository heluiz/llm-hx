// Manual, opt-in integration fixture. Parent verifies crash recovery of our model.
import {ChatService} from '../chat/service.mjs';
const service=new ChatService();
let id,started,sent=false;
await service.chat({model:'gemma4-12b-heretic',messages:[{role:'user',content:'Escreva uma lista detalhada de 100 numeros por extenso em portugues.'}]},{emit:event=>{
  if(event.id)id=event.id;
  if(event.status==='running')started=Date.now();
  if(event.type==='delta'&&Date.now()-started>1000&&!sent){sent=true;console.log(JSON.stringify({ready:true,id}));}
}});
service.close();
