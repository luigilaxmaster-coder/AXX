/* Real Windows media + real packaged WebView2. Only an owned synthetic player is controlled. */
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),net=require('node:net'),assert=require('node:assert/strict');
const {spawn,execFileSync}=require('node:child_process'),{createHash}=require('node:crypto'),{createRequire}=require('node:module');
const {chromium}=createRequire(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'))('playwright');
const root=process.cwd(),exe=path.resolve(process.argv[2]||'src-tauri/target/release/Axx.exe'),out=path.resolve(process.env.AXX_NATIVE_EVIDENCE_DIR||path.join(root,'build/notch-adaptive-0.23.7/native'));fs.mkdirSync(out,{recursive:true});
const pause=ms=>new Promise(r=>setTimeout(r,ms));
const receipt={result:'FAIL',kind:'WINDOWS_SYSTEM_MUSIC_NATIVE',version:JSON.parse(fs.readFileSync('package.json')).version,checks:[],limitations:['Synthetic owned browser audio; no Spotify account or other user media controlled','Playback/mute postconditions do not certify physical speaker output','Only the enumerated Windows monitors and DPI; no physical drag or universal application support claim']};
const save=()=>fs.writeFileSync(path.join(out,'acceptance.json'),JSON.stringify(receipt,null,2));
let child,webview,player,server,page,playerPage,log;
async function freePort(){const s=net.createServer();await new Promise(r=>s.listen(0,'127.0.0.1',r));const port=s.address().port;await new Promise(r=>s.close(r));return port;}
async function nativeState(){await page.evaluate(()=>Axx.nativeMusic.refresh());return page.evaluate(()=>Axx.nativeMusic.snapshot);}
async function check(name,work){await work();receipt.checks.push(name);save();}
(async()=>{
 try{
  save();log=fs.openSync(path.join(out,'host.log'),'a');
  const debugPort=await freePort(),profile=path.join(out,'profile');
  child=spawn(exe,[],{cwd:path.dirname(exe),windowsHide:true,stdio:['ignore',log,log],env:{...process.env,
   LOCALAPPDATA:path.join(profile,'local'),APPDATA:path.join(profile,'roaming'),WEBVIEW2_USER_DATA_FOLDER:path.join(profile,'webview'),
   ...(process.env.AXX_NATIVE_SOURCE_BACKEND==='1'?{AXX_DEV_SOURCE_BACKEND:'1'}:{}),
   WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS:`--remote-debugging-port=${debugPort} --remote-debugging-address=127.0.0.1`}});
  for(let n=0;n<180;n++){if(child.exitCode!==null)throw Error('Native host exited');try{if((await fetch(`http://127.0.0.1:${debugPort}/json/version`)).ok)break;}catch{}await pause(500);}
  webview=await chromium.connectOverCDP(`http://127.0.0.1:${debugPort}`);
  for(let n=0;n<80;n++){page=webview.contexts()[0].pages().find(p=>p.url().includes('Axx.html'));if(page)break;await pause(250);}assert(page);
  // Passive resident windows can be occluded: do not depend on foreground rAF.
  const waitNative=page.waitForFunction.bind(page);
  page.waitForFunction=(fn,arg,options={})=>waitNative(fn,arg,{polling:100,...options});
  page.setDefaultTimeout(20000);await page.waitForFunction(()=>Axx.notch&&Axx.nativeMusic);
  await page.waitForFunction(async()=>(await Axx.nativeInvoke('native_status')).backendReady,null,{timeout:120000});
  const status=await page.evaluate(()=>Axx.nativeInvoke('native_status'));
  assert(status.dataDirectory.startsWith(profile), 'Candidate must use its own data profile');
  const nativeVersion=execFileSync('powershell.exe',['-NoProfile','-Command','[Diagnostics.FileVersionInfo]::GetVersionInfo($env:AXX_ACCEPT_EXE).ProductVersion'],{encoding:'utf8',windowsHide:true,env:{...process.env,AXX_ACCEPT_EXE:exe}}).trim();
  receipt.runtime={pid:child.pid,version:nativeVersion,webview:webview.version(),sha256:createHash('sha256').update(fs.readFileSync(exe)).digest('hex'),desktop:status.desktop};
  assert.equal(nativeVersion,receipt.version);assert(await page.evaluate(()=>!!window.chrome?.webview));save();
  // A quiet synthetic tone exercises Windows audibility and SMTC without downloading media.
  const rate=22050,seconds=60,wave=Buffer.alloc(44+rate*seconds*2);wave.write('RIFF');wave.writeUInt32LE(wave.length-8,4);wave.write('WAVEfmt ',8);wave.writeUInt32LE(16,16);wave.writeUInt16LE(1,20);wave.writeUInt16LE(1,22);wave.writeUInt32LE(rate,24);wave.writeUInt32LE(rate*2,28);wave.writeUInt16LE(2,32);wave.writeUInt16LE(16,34);wave.write('data',36);wave.writeUInt32LE(wave.length-44,40);for(let i=0;i<rate*seconds;i++)wave.writeInt16LE(Math.round(256*Math.sin(2*Math.PI*220*i/rate)),44+2*i);
  const title='AXX native music acceptance '+Date.now();
  server=http.createServer((req,res)=>{if(req.url==='/audio.wav'){res.setHeader('Content-Type','audio/wav');res.end(wave);return;}res.setHeader('Content-Type','text/html');res.end(`<audio id="audio" src="/audio.wav" loop controls></audio><script>const a=document.getElementById('audio');navigator.mediaSession.metadata=new MediaMetadata({title:${JSON.stringify(title)},artist:'AXX test player'});navigator.mediaSession.setActionHandler('play',()=>a.play());navigator.mediaSession.setActionHandler('pause',()=>a.pause());a.onplay=()=>navigator.mediaSession.playbackState='playing';a.onpause=()=>navigator.mediaSession.playbackState='paused';a.volume=.2;window.start=()=>a.play();</script>`);});
  await new Promise(r=>server.listen(0,'127.0.0.1',r));
  player=await chromium.launch({headless:false,args:['--start-minimized','--autoplay-policy=no-user-gesture-required']});
  playerPage=await player.newPage();await playerPage.goto(`http://127.0.0.1:${server.address().port}`);await playerPage.evaluate(()=>window.start());
  const processInfo=await (await player.newBrowserCDPSession()).send('SystemInfo.getProcessInfo');const owned=new Set(processInfo.processInfo.map(p=>p.id));
  let target;
  for(let n=0;n<60;n++){const snapshot=await nativeState();target=snapshot.sessions.find(s=>s.title===title)||snapshot.sessions.find(s=>s.controlKind==='volume'&&owned.has(s.processId));if(target)break;await pause(500);}
  assert(target,'Windows must expose the owned player through SMTC or Core Audio');
  receipt.transport=target.controlKind==='volume'?'Core Audio per-app mute':'Windows SMTC play/pause';save();
  const targetId=target.id;
  await check('One synchronized player; no legacy music pane',async()=>{await page.evaluate(id=>{document.getElementById('chat-input').value='Native draft preservation';document.getElementById('chat-input').dispatchEvent(new Event('input',{bubbles:true}));Axx.notch.openMusic();Axx.nativeMusic.selectedId=id;Axx.nativeMusic.paint();},targetId);await page.waitForFunction(()=>Axx.notch.getState().physical==='docked'&&Axx.notch.getState().size==='expanded');await pause(900);assert.equal(await page.locator('#panel').isVisible(),false);assert((await page.locator('#axx-notch-shell').boundingBox()).width<=470);});
  const isVolume=target.controlKind==='volume';
  for(const [index,size] of ['expanded','compact','peek'].entries()){
   await check(size+' native stop/resume control',async()=>{
    await page.evaluate(size=>Axx.notch.dispatch({type:'SET_SURFACE_SIZE',size}),size);await pause(500);
    const locator=size==='expanded'?'#notch-media-panoramic .notch-media-btn[data-primary="true"]':'#notch-media-toggle';
    await page.locator(locator).click();await page.waitForFunction(()=>!Axx.nativeMusic.pending);
    for(let n=0;n<30;n++){const row=(await nativeState()).sessions.find(s=>s.id===targetId);if(row&&(isVolume?row.muted===true:row.playing===false))break;await pause(150);}
    const stopped=(await nativeState()).sessions.find(s=>s.id===targetId);assert(stopped&&(isVolume?stopped.muted:!stopped.playing),'Stop requires a real native postcondition');
    await page.locator('#axx-notch-shell').screenshot({path:path.join(out,size+'.png')});
    await page.locator(locator).click();await page.waitForFunction(()=>!Axx.nativeMusic.pending);
    const resumed=(await nativeState()).sessions.find(s=>s.id===targetId);assert(resumed&&(isVolume?!resumed.muted:resumed.playing),'Resume requires a real native postcondition');
   });
  }
  await check('Small movable controller and draft continuity',async()=>{await page.evaluate(()=>Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:'media',size:'expanded'}));await page.getByRole('button',{name:'Mover el controlador de música'}).click();const box=await page.locator('#panel').boundingBox();assert(box.width<=360&&box.height<=360);const grip=await page.locator('.notch-floating-grip').boundingBox();await page.mouse.move(grip.x+70,grip.y+12);await page.mouse.down();await page.mouse.move(grip.x+140,grip.y+64,{steps:8});await page.mouse.up();const moved=await page.locator('#panel').boundingBox();assert(moved.x>box.x+40);await page.locator('#panel').screenshot({path:path.join(out,'movable.png')});await page.getByRole('button',{name:'Recoger controlador de música'}).click();assert.equal(await page.locator('#panel').isVisible(),false);assert.equal(await page.inputValue('#chat-input'),'Native draft preservation');});
  await check('No tendrils while docked; avatar restores',async()=>{assert(await page.evaluate(()=>Axx.notch.tendrilsBlocked()));await page.evaluate(()=>Axx.notch.undockNow());await page.waitForFunction(()=>Axx.notch.getState().physical==='free');assert(await page.evaluate(()=>!Axx.notch.tendrilsBlocked()));});
  await require('./verify-notch-adaptive-native.cjs')({page,check,out,receipt});
  receipt.result='PASS';save();console.log(JSON.stringify({result:receipt.result,transport:receipt.transport,checks:receipt.checks,receipt:path.join(out,'acceptance.json')}));
 }catch(error){receipt.error=String(error.stack||error);save();throw error;}
 finally{
  if(playerPage)try{await playerPage.evaluate(()=>document.getElementById('audio').pause());}catch{}
  if(player)try{await player.close();}catch{}
  if(server)await new Promise(r=>server.close(r));
  if(webview)try{await webview.close();}catch{}
  if(child&&child.exitCode===null)try{execFileSync('taskkill.exe',['/F','/T','/PID',String(child.pid)],{windowsHide:true,stdio:'ignore'});}catch{}
  if(log!==undefined)fs.closeSync(log);
 }
})().catch(error=>{console.error(error);process.exitCode=1;});
