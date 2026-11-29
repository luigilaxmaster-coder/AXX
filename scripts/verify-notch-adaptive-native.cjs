/* Real native host/geometry and real provider responses in owned test conversations. */
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
module.exports=async({page,check,out,receipt})=>{
 await check('No legacy music labels outside the notch',async()=>{
  await page.evaluate(()=>{Axx.notch.openMusic();Axx.actions.select('music');});
  await page.waitForFunction(()=>Axx.notch.getState().physical==='docked');
  const stray=await page.evaluate(()=>[...document.querySelectorAll('body *')].filter(n=>n.children.length===0&&n.textContent.trim()==='Música'&&!n.closest('#axx-notch-root,#notch-media-float')).filter(n=>{const r=n.getBoundingClientRect();if(!r.width||!r.height)return false;for(let a=n;a;a=a.parentElement){const s=getComputedStyle(a);if(s.display==='none'||s.visibility==='hidden'||Number(s.opacity)===0)return false;}return true;}).map(n=>({id:n.id,parent:n.parentElement?.id,cls:n.className})));
  assert.deepEqual(stray,[]);
 });
 await check('Native multi-monitor placement, mixed DPI and restoration',async()=>{
  await page.evaluate(()=>Axx.notch.dockNow());await page.waitForFunction(()=>Axx.notch.getState().physical==='docked');
  const monitors=await page.evaluate(()=>Axx.notch.listMonitors());receipt.monitors=monitors;
  const original=(await page.evaluate(()=>Axx.nativeInvoke('native_status'))).desktop.displayId;
  for(const monitor of monitors){
   await page.evaluate(id=>Axx.notch.moveToMonitor(id),monitor.id);
   await page.waitForFunction(async id=>(await Axx.nativeInvoke('native_status')).desktop.displayId===id,monitor.id);
   await page.waitForTimeout(700);
   receipt.monitorObservations=receipt.monitorObservations||[];
   receipt.monitorObservations.push(await page.evaluate(async()=>({innerWidth,innerHeight,dpr:devicePixelRatio,status:await Axx.nativeInvoke('native_status')})));
   await page.waitForFunction(width=>Math.abs(innerWidth-width)<3,monitor.workWidth);
   const g=(await page.evaluate(()=>Axx.nativeInvoke('native_status'))).desktop;
   assert(Math.abs(g.workWidth-monitor.workWidth)<2&&Math.abs(g.workHeight-monitor.workHeight)<2);
   await page.locator('#axx-notch-shell').screenshot({path:path.join(out,`monitor-${monitors.indexOf(monitor)+1}.png`)});
  }
  await page.evaluate(id=>Axx.notch.moveToMonitor(id),original);
 });
 await check('Native auto-hide hit regions and recovery',async()=>{
  await page.evaluate(()=>{document.activeElement?.blur();Axx.notch.setPreferences({idleFadeEnabled:true,idleFadeAction:'hide',idleFadeSeconds:1,compactWidthPx:184,compactHeightPx:28});Axx.notch.dispatch({type:'SET_SURFACE_SIZE',size:'compact'});});
  await page.mouse.move(20,400);await page.waitForFunction(()=>document.getElementById('axx-notch-shell').dataset.idleHidden==='true');
  const regions=await page.evaluate(()=>Axx.notch.interactiveRegions());assert.equal(regions.length,1);assert(regions[0].width<=56&&regions[0].height<=10);
  await page.keyboard.press('Alt+Shift+N');await page.waitForFunction(()=>document.getElementById('axx-notch-shell').dataset.idleHidden==='false');
  await page.evaluate(()=>Axx.notch.setPreferences({idleFadeEnabled:false,compactWidthPx:0,compactHeightPx:0}));
 });
 if(process.env.AXX_NATIVE_CHAT!=='1')return;
 await check('Real Codex, Claude and Antigravity sends from the notch UI',async()=>{
  const fixtures=JSON.parse(fs.readFileSync('build/notch-adaptive-0.23.7/provider-fixtures.json'));
  const seedId='axx-notch-native-'+Date.now();
  const seed=await page.evaluate(async id=>Axx.backendRequest('POST','/axx-api/connect/start',{request_id:id,conversation_id:id,model:'gpt-6.1-sol',message:'No uses herramientas. Responde exactamente AXX_NATIVE_SEED_OK.'}),seedId);
  let seeded;
  for(let attempt=0;attempt<80;attempt++){
   seeded=await page.evaluate(rid=>Axx.backendRequest('GET','/axx-api/connect/run?request_id='+encodeURIComponent(rid)),seed.request_id);
   if(['completed','failed','unknown','limit_reached'].includes(seeded.state))break;
   await page.waitForTimeout(1000);
  }
  receipt.seed={request_id:seed.request_id,state:seeded.state,error:seeded.error};
  assert.equal(seeded.state,'completed',JSON.stringify(seeded.error));
  fixtures.codex=seeded.thread_id;
  await page.evaluate(()=>{Axx.notch.setPreferences({expandedScalePercent:100,expandedMaxHeightPx:0});Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:'chat',size:'expanded'});});
  receipt.chat=[];
  for(const provider of ['codex','claude','antigravity']){
   await page.locator(`.notch-chat-providers [data-provider="${provider}"]`).click();
   const sid=fixtures[provider];
   await page.waitForFunction(()=>!document.querySelector('.notch-chat-provider[aria-pressed="true"]').disabled&&document.querySelector('.notch-chat-surface').dataset.state!=='loading',null,{timeout:60000});
   const metadata=await page.evaluate(async provider=>(await Axx.backendRequest('GET','/axx-api/connect/sessions?provider='+provider)).sessions,provider);
   const target=metadata.find(row=>row.id===sid);assert(target,provider+' must list the owned conversation');
   await page.locator('select[aria-label="Proyecto del chat directo"]').selectOption(target.project,{force:true});
   await page.locator('select[aria-label="Conversación del chat directo"]').selectOption(sid,{force:true});
   const expected='AXX_'+provider.toUpperCase()+'_UI_OK';
   await page.locator('#notch-chat-input').fill('No uses herramientas. Responde exactamente '+expected+'.');await page.waitForFunction(()=>!document.querySelector('.notch-chat-send-btn').disabled);await page.locator('#notch-chat-input').press('Enter');
   await page.waitForFunction(text=>document.querySelector('.notch-chat-response').textContent.trim().replace(/[.!]$/,'')===text,expected,{timeout:80000});
   // Streaming text can arrive before the durable terminal state/clear draft.
   await page.waitForFunction(()=>document.querySelector('#notch-chat-input').value==='',null,{timeout:20000});
   assert.equal(await page.inputValue('#notch-chat-input'),'');
   await page.locator('#axx-notch-shell').screenshot({path:path.join(out,`chat-${provider}-real.png`)});
   receipt.chat.push({provider,result:'PASS',response:await page.locator('.notch-chat-response').textContent(),same_session:true});
  }
 });
};
