// CDP pauses every redirect hop; Playwright route.continue only guards the first.
export async function guardNavigation(context,page,allowed){
  const session=await context.newCDPSession(page),{frameTree}=await session.send('Page.getFrameTree');let blocked=0;
  session.on('Fetch.requestPaused',async event=>{
    let permit=false;try{permit=event.frameId===frameTree.frame.id&&event.resourceType==='Document'&&event.request.method==='GET'&&allowed(event.request.url);}catch{}
    if(!permit)blocked++;
    try{await session.send(permit?'Fetch.continueRequest':'Fetch.failRequest',{requestId:event.requestId,...(permit?{}:{errorReason:'BlockedByClient'})});}
    catch{await page.close().catch(()=>{});}
  });
  await session.send('Fetch.enable',{patterns:[{urlPattern:'*',requestStage:'Request'}]});
  return ()=>blocked;
}
