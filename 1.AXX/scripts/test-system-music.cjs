const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const {createRequire}=require('node:module');
const {chromium}=createRequire(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'))('playwright');
(async()=>{
 const server=http.createServer((req,res)=>{const clean=req.url.split('?')[0],root=path.resolve(__dirname,'..');let file=path.join(root,'Axx.html');if(clean.startsWith('/styles/')&&/\.css$/.test(clean))file=path.resolve(root,`.${clean}`);else if(clean.startsWith('/scripts/'))file=require('./test-static-assets.cjs').scriptPath(clean);if(!file.startsWith(root+path.sep)&&file!==path.join(root,'Axx.html')){res.writeHead(403);res.end();return;}res.setHeader('Content-Type',file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':'text/html');res.end(fs.readFileSync(file));});
 await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const browser=await chromium.launch({headless:true,executablePath:process.env.AXX_TEST_CHROMIUM});
 try {
  const page=await browser.newPage({viewport:{width:1300,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.stack));
  await page.addInitScript(()=>{
   window.controls=[];window.fixture={available:true,audioAvailable:true,peak:.4,currentId:'a',sessions:[{id:'a',app:'Browser',title:'Vídeo de prueba',playing:true,canPlay:true,canPause:true,canNext:false,canPrevious:false,canSeek:false,time:4,duration:60},{id:'b',app:'Player',title:'Otra pista',playing:false,canPlay:true,canPause:true,canNext:true,canPrevious:true,canSeek:true,time:0,duration:120}]};
   window.__TAURI__={core:{invoke:async(name,args)=>{
    const desktop={workWidth:1920,workHeight:1080,spaceLeft:1000,spaceRight:920,spaceAbove:540,spaceBelow:540};
    if(name==='native_status')return {native:true,backendReady:false,desktop};
    if(name==='desktop_layout')return {...desktop,...args};
    if(name==='system_media_status')return structuredClone({...fixture,updatedAt:Date.now()});
    if(name==='system_media_control'){controls.push(args);await new Promise(r=>setTimeout(r,80));const s=fixture.sessions.find(s=>s.id===args.id);if(!s)throw Error('La sesión terminó');if(['mute','unmute'].includes(args.command)) { s.muted=args.command==='mute';s.playing=!s.muted; } else if(['play','pause'].includes(args.command)) s.playing=args.command==='play';return true;}
    if(name==='backend_request'){if(args.path==='/axx-api/connect/ui/claim')return {tasks:[]};return {};}
    return null;
   }},event:{listen:async()=>()=>{}}};
  });
  await page.goto(`http://127.0.0.1:${server.address().port}`);
  await page.waitForFunction(()=>Axx.nativeMusic?.snapshot?.sessions?.length===2,{},{timeout:10000});
  await page.evaluate(()=>{document.getElementById('chat-input').value='Borrador conservado';Axx.notch.openMusic();});
  await page.waitForFunction(()=>Axx.notch.getState().physical==='docked'&&Axx.notch.getState().content==='media'&&Axx.notch.getState().size==='expanded');
  await page.waitForTimeout(650);
  const dir=path.resolve(__dirname,'../../build/system-music-0.23.6/browser');fs.mkdirSync(dir,{recursive:true});
  const shell=page.locator('#axx-notch-shell');
  const bounds=await shell.boundingBox();assert(bounds.width<=460&&bounds.height<=510,JSON.stringify({bounds,state:await page.evaluate(()=>Axx.notch.getState())}));
  assert.equal(await page.locator('#panel').isVisible(),false,'The legacy music pane must stay closed');
  await shell.screenshot({path:path.join(dir,'expanded.png')});
  await page.click('#notch-media-panoramic .notch-media-btn[data-primary="true"]');
  await page.waitForFunction(()=>controls.length===1&&!Axx.nativeMusic.pending);
  assert.deepEqual(await page.evaluate(()=>controls.map(x=>[x.id,x.command])),[['a','pause']]);
  for(const [size,command] of [['compact','play'],['peek','pause']]){
   await page.evaluate(size=>Axx.notch.dispatch({type:'SET_SURFACE_SIZE',size}),size);await page.waitForTimeout(500);
   await page.click('#notch-media-toggle');await page.waitForFunction(()=>!Axx.nativeMusic.pending);
   assert.equal(await page.evaluate(()=>controls.at(-1).command),command);
   await shell.screenshot({path:path.join(dir,size+'.png')});
  }
  await page.evaluate(async()=>{fixture.currentId='b';fixture.sessions.find(s=>s.id==='b').playing=true;await Axx.nativeMusic.refresh();});
  await page.waitForFunction(()=>Axx.nativeMusic.target()?.id==='b');
  assert.equal(await page.evaluate(()=>Axx.media16.state.title),'Otra pista','AXX and notch share the selected PC playback');
  await page.evaluate(()=>Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:'media',size:'expanded'}));
  await page.getByRole('button',{name:'Mover el controlador de música'}).click();
  await page.waitForSelector('#panel[data-notch-media="true"]');await page.waitForTimeout(400);
  const panel=page.locator('#panel'), before=await panel.boundingBox(),grip=await page.locator('.notch-floating-grip').boundingBox();
  const detachedStyle=await panel.evaluate(el=>({width:getComputedStyle(el).width,height:getComputedStyle(el).height,maxWidth:getComputedStyle(el).maxWidth,maxHeight:getComputedStyle(el).maxHeight,overflow:getComputedStyle(el).overflow,scrollHeight:el.scrollHeight,clientHeight:el.clientHeight}));
  assert(before.width<=360&&before.height<=340,`Detached player must remain small: ${JSON.stringify({before,detachedStyle})}`);
  if(detachedStyle.scrollHeight>detachedStyle.clientHeight){await panel.evaluate(el=>{el.scrollTop=el.scrollHeight;});assert(await panel.evaluate(el=>el.scrollTop+el.clientHeight>=el.scrollHeight-1),'All detached player content must remain reachable by scrolling');await panel.evaluate(el=>{el.scrollTop=0;});}
  await page.mouse.move(grip.x+80,grip.y+12);await page.mouse.down();await page.mouse.move(grip.x+170,grip.y+70,{steps:10});await page.mouse.up();
  const after=await panel.boundingBox();assert(after.x>before.x+50&&after.y>before.y+30,'The small controller must actually move');
  await panel.screenshot({path:path.join(dir,'movable.png')});
  const commandsBeforeClose=await page.evaluate(()=>controls.length);
  await page.click('#notch-expand-btn');
  assert.equal(await panel.isVisible(),false,'Expanding the notch must reclaim and close the floating surface');
  await page.getByRole('button',{name:'Mover el controlador de música'}).click();
  await page.getByRole('button',{name:'Recoger controlador de música'}).click();
  assert.equal(await panel.isVisible(),false);
  assert.equal(await page.evaluate(()=>controls.length),commandsBeforeClose,'Closing the UI does not stop playback');
  assert.equal(await page.inputValue('#chat-input'),'Borrador conservado');
  for(const route of ['app','companion','flow']){
   await page.evaluate(route=>{if(route==='app')Axx.app.openPanel('music');else if(route==='flow')Axx.flow.select('music');else Axx.companion.openFeature('music');},route);
   assert.equal(await page.evaluate(()=>Axx.notch.getState().content),'media');assert.equal(await panel.isVisible(),false);
  }
  await page.evaluate(async()=>{Axx.nativeMusic.selectedId='';fixture.sessions=[{id:'volume',app:'chrome.exe',title:'Chrome',playing:true,muted:false,controlKind:'volume',canMute:true,canPlay:false,canPause:false}];fixture.currentId='';await Axx.nativeMusic.refresh();Axx.notch.dispatch({type:'SET_SURFACE_SIZE',size:'compact'});});
  await page.waitForTimeout(500);assert.equal(await page.locator('#notch-media-toggle').getAttribute('aria-label'),'Silenciar aplicación');
  await page.click('#notch-media-toggle');await page.waitForFunction(()=>!Axx.nativeMusic.pending);
  assert.equal(await page.evaluate(()=>controls.at(-1).command),'mute');
  await page.click('#notch-media-toggle');await page.waitForFunction(()=>!Axx.nativeMusic.pending);
  assert.equal(await page.evaluate(()=>controls.at(-1).command),'unmute');
  await require('./notch/test-notch-personalization.cjs')(page);
  assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(dir,'report.json'),JSON.stringify({result:'PASS',kind:'browser-controlled-Windows-transport',phases:['compact','peek','expanded'],checks:['pause/resume','automatic app switching','one surface','movable','draft preserved','close does not stop','per-app mute fallback'],controls:await page.evaluate(()=>controls)},null,2));
  console.log('PASS: system music in three notch phases, movable mini-player, synchronized routing and drafts, native pause/resume and explicit per-app mute');
 }finally{await browser.close();await new Promise(r=>server.close(r));}
})().catch(e=>{console.error(e);process.exitCode=1;});
