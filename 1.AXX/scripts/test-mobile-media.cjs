/** The PC publishes only title, app and the playing flag to the phone, and nothing under the Notch privacy curtain. */
const assert=require('node:assert/strict'),path=require('node:path');
const {requirePlaywright,launchChromium}=require('./test-browser-runtime.cjs');
(async()=>{
 const browser=await launchChromium(requirePlaywright().chromium);
 try{
  const page=await browser.newPage();
  await page.setContent('<section id="view-settings"></section><div id="context-menu"><hr></div>');
  await page.evaluate(()=>{
   window.intervals=[];window.setInterval=(fn,ms)=>{intervals.push({fn,ms});return intervals.length;};window.clearInterval=()=>{};
   window.media=[];window.failMedia=false;window.privacy=false;
   window.musicTarget={title:'Pista',app:'Spotify',playing:true,path:'C:/secret/file.mp3',id:'private-id'};
   window.Axx={isNative:()=>true,newId:()=>'shared',chatWorkspace:{ready:false},normalizeSettings:x=>x,
    companion:{data:{prefs:{},messages:[]},save(){},renderChat(){},pending:false,chatToolsEnabled:()=>false},
    app:{store:{data:{settings:{}}},renderer:{getStudio:()=>({}),getCamera20:()=>({}),moving:()=>false}},
    notch:{getPreferences:()=>({privacyCurtain:privacy})},
    nativeMusic:{snapshot:{updatedAt:Date.now()},target:()=>musicTarget},
    backendRequest:async(method,path,body)=>{
     if(path.endsWith('/media')){if(failMedia)throw Error('PC busy');media.push(structuredClone(body));return{updated:true};}
     return{enabled:true,devices:[],endpoint:'https://127.0.0.1:1'};
    }};
  });
  await page.addScriptTag({path:path.join(__dirname,'mobile-gateway.js')});
  const tick=async()=>{await page.evaluate(()=>intervals.find(x=>x.fn.toString().includes('syncMedia')).fn());await page.waitForTimeout(20);};
  await page.waitForTimeout(20);
  await tick();
  assert.deepEqual(await page.evaluate(()=>media),[{title:'Pista',app:'Spotify',playing:true}],'only title, app and flag are sent');
  await tick();assert.equal(await page.evaluate(()=>media.length),1,'unchanged state is not resent before the heartbeat');
  await page.evaluate(()=>{musicTarget.playing=false;});await tick();
  assert.equal(await page.evaluate(()=>media.at(-1).playing),false);
  await page.evaluate(()=>{privacy=true;});await tick();
  assert.deepEqual(await page.evaluate(()=>media.at(-1)),{playing:false,hidden:true},'privacy curtain hides the track');
  await page.evaluate(()=>{privacy=false;Axx.nativeMusic.snapshot.updatedAt=Date.now()-60000;});await tick();
  assert.deepEqual(await page.evaluate(()=>media.at(-1)),{playing:false},'a stale Windows reading publishes no track');
  await page.evaluate(()=>{Axx.nativeMusic.snapshot.updatedAt=Date.now();failMedia=true;});await tick();
  const sentBefore=await page.evaluate(()=>media.length);
  await page.evaluate(()=>{failMedia=false;});await tick();
  assert.equal(await page.evaluate(()=>media.length),sentBefore+1,'a failed publish is retried on the next tick');
  console.log('PASS: mobile media publishing is minimal, private, deduplicated and retried');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
