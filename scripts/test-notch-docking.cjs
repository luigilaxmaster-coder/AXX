/* Real source UI, isolated profile, local fixtures. No desktop/provider actions. */
'use strict';
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const {createRequire}=require('node:module');
const {chromium}=(()=>{try{return require('playwright');}catch(error){if(error.code!=='MODULE_NOT_FOUND')throw error;return createRequire(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'))('playwright');}})();
const out=path.resolve(process.env.AXX_DOCK_EVIDENCE_DIR||'build/notch-docking-0.23.9');
fs.mkdirSync(out,{recursive:true});
const receipt={result:'FAIL',kind:'ISOLATED_SOURCE_DOCKING',checks:[]};
const { rendererPath } = require('../1.AXX/scripts/test-static-assets.cjs');
const server = http.createServer((req, res) => {
  let file;
  try { file = rendererPath(req.url === '/' ? '/Axx.html' : req.url); }
  catch { res.writeHead(400).end(); return; }
  if (!fs.existsSync(file) || !fs.statSync(file).isFile()) { res.writeHead(404).end(); return; }
  const mime = { '.js': 'application/javascript', '.mjs': 'application/javascript', '.css': 'text/css', '.html': 'text/html', '.json': 'application/json', '.svg': 'image/svg+xml', '.woff2': 'font/woff2' };
  res.setHeader('Content-Type', mime[path.extname(file)] || 'application/octet-stream');
  res.end(fs.readFileSync(file));
});
let browser;
(async()=>{try{
 await new Promise(r=>server.listen(0,'127.0.0.1',r));browser=await chromium.launch({headless:true,executablePath:process.env.AXX_TEST_CHROMIUM||undefined});
 const page=await browser.newPage({viewport:{width:1536,height:1000}}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(10000);
 await page.route('**/*',route=>route.request().url().startsWith(`http://127.0.0.1:${server.address().port}`)?route.continue():route.abort());
 await page.goto(`http://127.0.0.1:${server.address().port}`);await page.waitForFunction(()=>Axx.notch&&Axx.app?.renderer);
 await page.evaluate(()=>{
  window.dockAck='ok';window.dockCalls=[];
  Axx.nativeInvoke=async(cmd,args)=>{dockCalls.push({cmd,args});if(cmd==='desktop_layout'){
   if(dockAck==='never')return new Promise(()=>{});if(dockAck==='fail')throw Error('Injected geometry failure');if(dockAck==='invalid')return{ready:true};
   return {...args,displayId:args.displayId||'test-display',workWidth:1536,workHeight:1000,scaleFactor:1};
  }return null;};
  Axx.notch.setPreferences({enabled:true,rememberStableMode:false,idleFadeEnabled:false,motionIntensity:'organic'});
 });
 async function check(name,fn){await fn();receipt.checks.push(name);console.log('PASS:',name);}
 async function free(){await page.evaluate(()=>{dockAck='ok';Axx.notch.togglePresentation();});await page.waitForFunction(()=>Axx.notch.getState().physical==='free');}
 await check('Magnetic preview and release share the same 64-DIP acceptance band',async()=>{
  await page.evaluate(()=>{Axx.notch.onAvatarDragMove({localY:50,pointerClientY:50,pointerClientX:700});Axx.notch.onAvatarDragEnd({id:'test-display',localY:50,screenX:700,screenY:50});});
  assert.equal(await page.evaluate(()=>Axx.notch.getState().physical),'retracting');
  assert(await page.evaluate(()=>document.getElementById('stage').getAnimations().length>0));
  assert.equal(await page.locator('#axx-notch-approach').textContent(),'');
  await page.screenshot({path:path.join(out,'identity-flight.png')});
  await page.waitForFunction(()=>Axx.notch.getState().physical==='docked');
  await page.screenshot({path:path.join(out,'identity-docked.png')});
 });
 await free();
 await check('Undocking puts a whole, full-resolution character back inside the screen',async()=>{
  const r=await page.evaluate(async()=>{await new Promise(r=>setTimeout(r,400));const c=Axx.app.renderer.canvas,a=dockCalls.filter(x=>x.cmd==='desktop_layout').at(-1).args;return {y:a.anchorY,x:a.anchorX,w:c.width,h:c.height,lw:c.offsetWidth,lh:c.offsetHeight};});
  assert(r.y>=r.lh/2&&r.x>=r.lw/2,`body at the edge: ${JSON.stringify(r)}`);
  assert(r.w>=Math.min(r.lw,380)-1&&r.w===r.h,`canvas measured mid-animation: ${JSON.stringify(r)}`);
 });
 await check('Every saved form keeps its form/palette/finish and original contour',async()=>{
  const result=await page.evaluate(async()=>{
   const r=Axx.app.renderer,saved={form:r.settings.form,palette:r.settings.palette,finish:r.finish},rows=[];
   for(let form=0;form<24;form++){
    r.settings.form=form;r.settings.palette=form%9;
    Axx.notch.onAvatarDragMove({localY:30,pointerClientY:30});
    rows.push({form:r.settings.form,palette:r.settings.palette,finish:r.finish,marker:document.getElementById('axx-notch-root').dataset.identityForm});
    Axx.notch.cancelAvatarDrag();
   }
   Object.assign(r.settings,{form:saved.form,palette:saved.palette});r.finish=saved.finish;
   return {saved,rows};
  });
  for(let n=0;n<24;n++){assert.equal(result.rows[n].form,n);assert.equal(result.rows[n].palette,n%9);assert.equal(result.rows[n].finish,result.saved.finish);assert.equal(result.rows[n].marker,String(n));}
 });
 await check('Cancelled drag removes attraction and leaves the character usable',async()=>{
  await page.evaluate(()=>{Axx.notch.onAvatarDragMove({localY:20,pointerClientY:20});Axx.notch.cancelAvatarDrag();});
  assert.equal(await page.evaluate(()=>Axx.notch.getState().physical),'free');
  assert.equal(await page.evaluate(()=>document.getElementById('stage').style.scale),'');
 });
 await check('Keyboard reversal cancels a flight without a late automatic redock',async()=>{
  await page.evaluate(()=>{Axx.notch.dockNow();Axx.notch.togglePresentation();});await page.waitForTimeout(800);
  assert.equal(await page.evaluate(()=>Axx.notch.getState().physical),'free');
  assert.equal(await page.evaluate(()=>document.getElementById('stage').getAnimations().filter(a=>a.playState==='running').length),0);
 });
 await check('Rejected native geometry restores the free character',async()=>{
  await page.evaluate(()=>{dockAck='fail';Axx.desktop.ready=true;Axx.notch.dockNow();});
  await page.waitForFunction(()=>Axx.notch.getState().physical==='free');
  assert.equal(await page.evaluate(()=>document.body.classList.contains('axx-notch-docked')),false);
 });
 await check('Missing native acknowledgement times out instead of getting stuck',async()=>{
  await page.evaluate(()=>{dockAck='never';Axx.notch.dockNow();});await page.waitForFunction(()=>Axx.notch.getState().physical==='docking');
  await page.waitForFunction(()=>Axx.notch.getState().physical==='free',null,{timeout:5000});
  await page.evaluate(()=>{dockAck='ok';});
 });
 await check('An incomplete geometry response is never treated as native acceptance',async()=>{
  await page.evaluate(()=>{dockAck='invalid';Axx.notch.dockNow();});await page.waitForFunction(()=>Axx.notch.getState().physical==='free');await page.evaluate(()=>{dockAck='ok';});
 });
 await check('Disabled edge attraction never commits a release',async()=>{
  await page.evaluate(()=>{Axx.notch.setPreferences({autoDockOnTopDrag:false});Axx.notch.onAvatarDragEnd({id:'test-display',localY:0});});
  assert.equal(await page.evaluate(()=>Axx.notch.getState().physical),'free');
  await page.evaluate(()=>Axx.notch.setPreferences({autoDockOnTopDrag:true}));
 });
 await check('Reduced motion completes docking without a flight animation',async()=>{
  await page.evaluate(()=>{Axx.notch.setPreferences({motionIntensity:'reduced'});Axx.notch.dockNow();});
  await page.waitForFunction(()=>Axx.notch.getState().physical==='docked');
  assert.equal(await page.evaluate(()=>document.getElementById('stage').getAnimations().filter(a=>a.playState==='running').length),0);
 });
 await free();
 await check('Repeated dock/undock requests settle and preserve draft text',async()=>{
  await page.evaluate(()=>{document.getElementById('chat-input').value='Unsent docking test';});
  for(let n=0;n<4;n++){
   await page.evaluate(()=>Axx.notch.dockNow());await page.waitForFunction(()=>Axx.notch.getState().physical==='docked');
   await free();
  }
  assert.equal(await page.inputValue('#chat-input'),'Unsent docking test');assert.deepEqual(errors,[]);
 });
 await check('A notebook opened with the Notch docked is seen, is on top and can be written',async()=>{
  await page.evaluate(()=>Axx.notch.dockNow());await page.waitForFunction(()=>Axx.notch.getState().physical==='docked');
  await page.evaluate(()=>{void Axx.companion.openFeature('organic');});await page.waitForTimeout(700);
  await page.locator('#view-organic button:visible',{hasText:'Un nuevo cuaderno'}).first().click();
  await page.locator('[data-workspace-text]').last().fill('Idea con el Notch acoplado');
  await page.evaluate(()=>Axx.app.closePanel?.());await page.waitForTimeout(700);
  const r=await page.evaluate(()=>{const e=document.querySelector('.organic-satellite'),b=e.getBoundingClientRect(),x=b.x+b.width/2,y=b.y+b.height/2;
   return {panel:document.getElementById('panel').checkVisibility(),top:e.contains(document.elementFromPoint(x,y)),text:Axx.organic.data.workspaces.at(-1).text}});
  assert.deepEqual(r,{panel:false,top:true,text:'Idea con el Notch acoplado'});
  await page.locator('.organic-satellite [data-remove]').click();await page.waitForTimeout(300);
  assert.equal(await page.locator('.organic-satellite').count(),0);
 });
 await check('What is typed in the Notch is answered there, sums included, as people say them',async()=>{
  const sums={'125 por 4':500,'100 entre 8':12.5,'el 15 por ciento de 200':30,'2 más 3 menos 1':4,'5x4':20,'9 dividido entre 3':3,'10 multiplicado por 2':20,'3 al cuadrado':9,'2 elevado a 5':32,'(1,5 + 2) × 2':7,'10%':.1};
  assert.deepEqual(await page.evaluate(s=>s.map(x=>Axx.safeCalculate(x)),Object.keys(sums)),Object.values(sums));
  for(const bad of ['fetch(1)','2 por','casa por 3','constructor'])assert(await page.evaluate(x=>{try{Axx.safeCalculate(x);return false}catch{return true}},bad),bad);
  for(const [q,want] of [['cuánto es 125 por 4',/= 500/],['qué hora es',/Son las|Es la/]]){
   await page.evaluate(()=>Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:'intent',size:'expanded'}));await page.waitForTimeout(400);
   const field=page.locator('#axx-notch-shell input').first();await field.fill(q);await field.press('Enter');await page.waitForTimeout(400);
   assert((await page.locator('#axx-notch-shell .notch-title-md[role=status]').textContent()).match(want),q);
  }
 });
 receipt.result='PASS';
}catch(e){receipt.error=String(e.stack||e);throw e;}finally{fs.writeFileSync(path.join(out,'acceptance.json'),JSON.stringify(receipt,null,2));await browser?.close();await new Promise(r=>server.close(r));}})().catch(e=>{console.error(e);process.exitCode=1;});
