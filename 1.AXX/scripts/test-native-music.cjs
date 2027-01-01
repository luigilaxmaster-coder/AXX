const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const {createRequire}=require('node:module');
const {chromium}=createRequire(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'))('playwright');
(async()=>{
 const server=http.createServer((req,res)=>{/* Serve the real renderer tree (styles/, icons, scripts) so fixtures load the same CSS as Axx. */const file=/^\/(\?|$)/.test(req.url)?path.join(__dirname,'../Axx.html'):require('./test-static-assets.cjs').rendererPath(req.url);res.setHeader('Content-Type',file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':file.endsWith('.svg')?'image/svg+xml':file.endsWith('.json')?'application/json':'text/html');try{res.end(fs.readFileSync(file));}catch{res.statusCode=404;res.end();}});
 await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const browser=await chromium.launch({headless:true,executablePath:process.env.AXX_TEST_CHROMIUM});
 try {
  const page=await browser.newPage({viewport:{width:1300,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{
   window.controls=[];window.fixture={available:true,audioAvailable:true,peak:.4,currentId:'a',sessions:[{id:'a',app:'Browser',title:'Vídeo de prueba',playing:true,canPlay:true,canPause:true,canNext:false,canPrevious:false,canSeek:false,time:4,duration:60},{id:'b',app:'Player',title:'Otra pista',playing:false,canPlay:true,canPause:true,canNext:true,canPrevious:true,canSeek:true,time:0,duration:120}]};
   window.__TAURI__={core:{invoke:async(name,args)=>{
    const desktop={workWidth:1920,workHeight:1080,spaceLeft:1000,spaceRight:920,spaceAbove:540,spaceBelow:540};
    if(name==='native_status')return {native:true,backendReady:false,desktop};
    if(name==='desktop_layout')return {...desktop,...args};
    if(name==='system_media_status')return structuredClone({...fixture,updatedAt:Date.now()});
    if(name==='system_media_control'){controls.push(args);await new Promise(r=>setTimeout(r,80));const s=fixture.sessions.find(s=>s.id===args.id);if(!s)throw Error('La sesión terminó');s.playing=args.command==='play';return true;}
    if(name==='backend_request'){if(args.path==='/axx-api/connect/ui/claim')return {tasks:[]};return {};}
    return null;
   }},event:{listen:async()=>()=>{}}};
  });
  await page.goto(`http://127.0.0.1:${server.address().port}`);
  await page.waitForFunction(()=>Axx.nativeMusic?.snapshot?.sessions?.length===2,{},{timeout:5000});
  // System playback used to inject an unrelated floating button on top of chat.
  await page.evaluate(()=>Axx.flow.select('chat'));
  await page.locator('#chat-input').waitFor({state:'visible'});
  const activities=page.locator('#a11-activities button');
  for(const playing of [true,false,true]){
   await page.evaluate(async playing=>{fixture.sessions[0].playing=playing;await Axx.nativeMusic.refresh();},playing);
   await page.waitForFunction(playing=>Axx.media16.state.playing===playing,playing);
   assert.equal(await activities.filter({hasText:/^Música$/}).count(),0,'System playback must not overlay the composer, including after resume');
  }
  await page.evaluate(()=>{Axx.app.store.data.timer=Axx.createTimer(120000,'timer');Axx.actions.sync();});
  assert.equal(await activities.count(),1,'Keep the timer activity when music is playing');
  assert.match(await activities.first().textContent(),/^(Temporizador|Tiempo ·)/);
  await page.evaluate(()=>{Axx.app.store.data.timer=null;Axx.actions.sync();});
  await page.evaluate(()=>{Axx.notch.setPreferences({enabled:false});Axx.resident.summon(false);Axx.flow.select('music');});
  assert.equal(await page.evaluate(()=>Axx.media16.source),'system');
  assert.equal(await page.evaluate(()=>{const p=document.getElementById('panel').getBoundingClientRect(),b=document.getElementById('m16-play').getBoundingClientRect();return b.top>=p.top&&b.bottom<=p.bottom;}),true,'Playback control is visible without scrolling');
  const dir=path.resolve(__dirname,'../../build/system-music-0.23.6/legacy');fs.mkdirSync(dir,{recursive:true});
  await page.screenshot({path:path.join(dir,'music-playing.png')});
  await page.evaluate(()=>{document.getElementById('m16-play').click();document.getElementById('m16-play').click();});
  await page.waitForFunction(()=>!Axx.nativeMusic.pending);
  assert.deepEqual(await page.evaluate(()=>controls.map(x=>[x.id,x.command])),[['a','pause']]);
  assert.equal(await page.evaluate(()=>Axx.media16.state.playing),false);
  await page.selectOption('#m16-system-sessions','b');
  await page.click('#m16-play');
  await page.waitForFunction(()=>controls.length===2&&!Axx.nativeMusic.pending);
  assert.deepEqual(await page.evaluate(()=>controls.map(x=>[x.id,x.command])),[['a','pause'],['b','play']]);
  await page.evaluate(async()=>{fixture.sessions=fixture.sessions.filter(x=>x.id!=='b');await Axx.nativeMusic.refresh();});
  assert.equal(await page.evaluate(()=>Axx.nativeMusic.selectedId),'b','A disappeared manual target must not redirect to another app');
  assert.equal(await page.locator('#m16-play').isDisabled(),true);
  await page.selectOption('#m16-system-sessions','');
  await page.evaluate(async()=>{fixture.sessions=[];fixture.peak=.6;await Axx.nativeMusic.refresh();});
  assert.equal(await page.locator('#m16-play').isDisabled(),true);
  assert.match(await page.locator('#m16-system-info').innerText(),/audio|sonido/i);
  const signal=await page.evaluate(()=>{Axx.nativeMusic.level=0;const s=Axx.nativeMusic.signal(.016);return {level:s.level,bass:s.bass};});
  assert.ok(signal.level>0&&signal.level<.6,'Amplitude reaction eases towards the measured level');
  await page.evaluate(()=>{Axx.nativeMusic.snapshot.updatedAt=0;for(let i=0;i<200;i++)Axx.nativeMusic.signal(.016);});
  assert.ok(await page.evaluate(()=>Axx.nativeMusic.level<.001),'Stale audio decays to silence');
  await page.evaluate(()=>Axx.media16.choose('local'));
  assert.equal(await page.evaluate(()=>Axx.actions.remoteMusic.active),false);
  const stableSync=await page.evaluate(()=>{
   const media=Axx.media16,host=document.getElementById('view-music');media.sync();
   const observer=new MutationObserver(()=>{});observer.observe(host,{subtree:true,childList:true,attributes:true,characterData:true});
   media.sync();media.sync();const stable=observer.takeRecords().length===0;
   const previous=media.notice;media.notice='Fixture: estado actualizado';media.sync();
   const refreshed=document.getElementById('m16-error').textContent===media.notice;
   media.notice=previous;media.sync();observer.disconnect();return {stable,refreshed};
  });
  assert.deepEqual(stableSync,{stable:true,refreshed:true},'Stable media UI must avoid DOM writes while changed status remains immediate');
  assert.deepEqual(errors,[]);
  await page.evaluate(()=>Axx.media16.choose('system'));await page.screenshot({path:path.join(dir,'music.png')});
  console.log('PASS: automatic detection, playback control, duplicate suppression, explicit session resume, disappeared target, audio without controls, local source, stable DOM sync, no JS errors');
 }finally{await browser.close();await new Promise(r=>server.close(r));}
})().catch(e=>{console.error(e);process.exitCode=1;});
