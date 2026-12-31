// Actual quick UI + original openChat/tap methods; microphone/model are controlled contracts.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.USERPROFILE+'/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.AXX_TEST_CHROMIUM||path.join(process.env.LOCALAPPDATA,'ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-win64/chrome-headless-shell.exe')});
 try{
  const p=await browser.newPage({viewport:{width:1000,height:800}}),errors=[];p.on('pageerror',e=>errors.push(e.message));
  await p.route('http://127.0.0.1:14173/**',route=>route.fulfill({contentType:'text/html',body:'<body class="native axx-resident"><canvas id="avatar" tabindex="0" style="position:fixed;left:450px;top:300px;width:100px;height:100px"></canvas><section id="panel" hidden></section><section id="view-settings"></section><section id="view-help"><div class="help-copy"></div></section></body>'}));await p.goto('http://127.0.0.1:14173/');
  const source=fs.readFileSync('1.AXX/Axx.html','utf8');const start=source.indexOf('        openChat(reposition = true) {'),end=source.indexOf('        openFamily(',start);
  const tapBody=source.indexOf('Axx.quickReply?.close(); if(Axx.flow.nav.step'),tapStart=source.lastIndexOf('        tap() {',tapBody),tapEnd=source.indexOf('        summon(',tapStart); // tap() now opens with the recorder guard (5c95e8b3)
  assert.ok(start>0&&end>start&&tapBody>0&&tapStart>0&&tapEnd>tapBody);
  await p.evaluate(({open,tap})=>{
   window.fullChat=0;window.captures=0;window.sent=[];window.stopped=0;window.hits=0;window.focusActions=[];window.penOpen=false;
   window.Axx={isNative:()=>true,chatWorkspace:{ready:true,active:{id:'chat-one'}},liveConversation:{stop(){}},flow:{nav:{step:0},fold(){this.nav.step=0;},tap(){this.nav.step=2;}},
    nativeVoice:{inputLevel:null,attach(owner){owner.start=()=>{captures++;owner.state='starting';owner.onState();};owner.finish=()=>{owner.state='stopping';owner.onState();};owner.stop=()=>{owner.state='idle';owner.onState();};}},
    app:{bridge:{available:true,async action(name){focusActions.push(name);}},toast(){},stopDemo(){},updateHitMap:async()=>{hits++;},setVisible(){}},magicPen:{open(){penOpen=true;},isOpen(){return penOpen;}},symbiosis:{prefs:{language:'es-DO'},reader:{state:'idle'}},
    commandLibrary:{busy:false,operation:null,cancel(){stopped++;},open(){window.libraryOpened=true;}}};
   const c=Axx.companion={data:{messages:[],prefs:{mode:'companion'}},pending:null,dictating:false,renderChat(){},sayStatus(){},refreshVoiceState(){window.bodyPhase=this.dictating?'listening':'idle';},
    stopSpeech(){Axx.symbiosis.reader.state='idle';},stopDictation(){},cancelRequest(){stopped++;this.pending=null;window.releaseResponse?.();},read(text){window.spoken=text;Axx.symbiosis.reader.state='speaking';},
    setSize(){},follower:{go(){}},openFeature(){fullChat++;document.getElementById('panel').hidden=false;},positionPanel(){},
    async send(text,metadata){sent.push({text,metadata});this.openChat();this.data.messages.push({id:'user-'+sent.length,role:'user',text});this.pending={};
     await new Promise(resolve=>{window.releaseResponse=resolve;});this.data.messages.push({id:'reply-'+sent.length,role:'assistant',text:'Respuesta comprobada',status:'complete'});this.pending=null;this.renderChat();}};
   c.app=Axx.app;
   c.openChat=new Function('Axx','node','return ({'+open+'}).openChat')(Axx,id=>document.getElementById(id));
   const g={workWidth:1000,workHeight:800,spaceLeft:500,spaceRight:500,spaceAbove:350,spaceBelow:450};
   const layout=()=>{if(!Axx.quickReply)return;Axx.quickReply.layout(g,240,(id,x,y,width,height)=>Object.assign(document.getElementById(id).style,{left:x+500+'px',top:y+g.spaceAbove+'px',width:width+'px',height:height+'px'}));};
   Axx.resident={drag:null,geometry:g,size:240,fold(){Axx.flow.nav.step=0;document.getElementById('panel').hidden=true;},schedule(){queueMicrotask(layout);}};
   Axx.resident.tap=new Function('Axx','return ({'+tap+'}).tap')(Axx);
   window.layout=layout;window.quickGeometry=g;window.localStorageSnapshot='shape-preserved';
  },{open:source.slice(start,end),tap:source.slice(tapStart,tapEnd)});
  await p.addScriptTag({path:'1.AXX/scripts/quick-reply.js'});
  await p.addScriptTag({path:'1.AXX/scripts/interface-theme.js'});
  await p.addStyleTag({path:'1.AXX/scripts/interface-theme.css'});
  assert.equal(await p.evaluate(()=>captures),0);
  await p.focus('#avatar');await p.keyboard.press('Tab');assert.equal(await p.evaluate(()=>document.activeElement.id),'quick-write');await p.keyboard.press('ArrowRight');assert.equal(await p.evaluate(()=>document.activeElement.id),'quick-pen');await p.keyboard.press('ArrowRight');assert.equal(await p.evaluate(()=>document.activeElement.id),'quick-talk');await p.keyboard.press('ArrowRight');assert.equal(await p.evaluate(()=>document.activeElement.id),'quick-write');await p.keyboard.press('End');assert.equal(await p.evaluate(()=>document.activeElement.id),'quick-talk');
  await p.hover('#avatar');await p.waitForFunction(()=>!document.getElementById('quick-actions').hidden);assert.equal(await p.locator('#quick-actions button').count(),3);
  await p.click('#quick-write');assert.equal(await p.evaluate(()=>fullChat),0);
  assert.ok((await p.locator('#quick-compose').boundingBox()).y>400);assert.ok((await p.locator('#quick-compose').boundingBox()).height<=56);assert.ok(await p.evaluate(()=>focusActions.includes('open_panel')));
  assert.equal(await p.locator('#quick-input').getAttribute('placeholder'),null);assert.equal(await p.locator('#quick-state').evaluate(el=>getComputedStyle(el).clipPath),'inset(50%)');
  const activitiesStart=source.indexOf('        activities() {'),activitiesEnd=source.indexOf('        arrange() {',activitiesStart);assert.ok(activitiesStart>0&&activitiesEnd>activitiesStart);
  // Music has dedicated controls. The compact activity bar must still surface running tools.
  const activityState=await p.evaluate(fragment=>{
   const host=document.createElement('nav');host.id='a11-activities';document.body.append(host);
   const controller={music:{tracks:[{}],audio:{paused:true}},remoteMusic:{state:{connected:true,playing:false}},screen:{active:false,blob:null},app:{store:{data:{timer:null}}},tools:{stopwatch:{running:false}},selected:null};
   const activities=new Function('ac','ACTION_NAMES','return ({'+fragment+'}).activities')(id=>document.getElementById(id),{music:'Música',timer:'Temporizador'});
   const render=()=>{activities.call(controller);return [host.hidden,host.textContent];};
   const idle=render();
   controller.music.audio.paused=false;
   const playing=render();
   controller.remoteMusic.state.playing=true;
   controller.app.store.data.timer={status:'running'};
   const timer=render();
   controller.app.store.data.timer=null;
   const remote=render();
   controller.music.audio.paused=true;controller.remoteMusic.state.playing=false;
   const stopped=render();
   host.remove();
   return {idle,playing,timer,remote,stopped};
  },source.slice(activitiesStart,activitiesEnd));
  assert.deepEqual(activityState,{idle:[true,''],playing:[true,''],timer:[false,'Temporizador'],remote:[true,''],stopped:[true,'']});
  await p.fill('#quick-input','Una pregunta');await p.press('#quick-input','Enter');await p.waitForFunction(()=>sent.length===1);
  assert.equal(await p.evaluate(()=>document.activeElement.id),'quick-input','Sending must keep the input focused while the response is pending');
  assert.equal(await p.locator('#quick-input').evaluate(el=>el.readOnly),true);
  assert.equal(await p.evaluate(()=>fullChat),0);assert.equal(await p.locator('#quick-reply').isVisible(),true);
  const hiddenTask=await p.evaluate(()=>{const before=stopped;Axx.app.machine={visible:false,setConversation(){}};Axx.quickReply.refresh();layout();return {hidden:document.getElementById('quick-root').hidden,active:Axx.quickReply.active,pending:!!Axx.companion.pending,cancelled:stopped-before};});
  assert.deepEqual(hiddenTask,{hidden:true,active:true,pending:true,cancelled:0},'Hiding the avatar removes quick surfaces without cancelling their work');
  await p.evaluate(()=>releaseResponse());await p.waitForFunction(()=>!Axx.companion.pending);
  assert.equal(await p.locator('#quick-root').isVisible(),false,'A completed background reply must not reopen a hidden surface');
  await p.evaluate(()=>{Axx.app.machine.visible=true;Axx.quickReply.refresh();layout();});await p.waitForFunction(()=>document.getElementById('quick-reply-text').textContent==='Respuesta comprobada');
  assert.equal(await p.evaluate(()=>document.activeElement.id),'','Restoring a hidden reply must not steal focus');assert.equal(await p.locator('#quick-input').evaluate(el=>el.readOnly),false);
  await p.waitForFunction(()=>!document.getElementById('quick-reply').getAnimations().length);const replySize=await p.locator('#quick-reply').boundingBox();assert.equal(replySize.width,260);assert.ok(replySize.height<=160);
  await p.evaluate(()=>{const change=(id,value,event='input')=>{const input=document.getElementById(id);input.value=value;input.dispatchEvent(new Event(event));};change('axx-widget-opacity','55');change('axx-widget-size','125');change('axx-widget-motion','700');change('axx-interface-font','serif','change');change('axx-color-background','#272035');});
  await p.waitForFunction(()=>document.getElementById('quick-reply').offsetWidth===325);assert.equal(await p.locator('#quick-root').evaluate(el=>getComputedStyle(el).fontFamily),'Georgia, serif');assert.equal(await p.evaluate(()=>Axx.interfaceTheme.motionDuration),700);assert.equal(await p.evaluate(()=>JSON.parse(localStorage.getItem('axx.interface.customization')).opacity),55);assert.match(await p.locator('#quick-compose').evaluate(el=>getComputedStyle(el).backgroundColor),/0.55/);
  await p.evaluate(()=>document.getElementById('axx-widgets-reset').click());await p.waitForFunction(()=>document.getElementById('quick-reply').offsetWidth===260);
  await p.click('#quick-replay');assert.equal(await p.evaluate(()=>spoken),'Respuesta comprobada');await p.evaluate(()=>{Axx.symbiosis.reader.state='paused';Axx.quickReply.refresh();});assert.equal(await p.locator('#quick-phase').innerText(),'Voz en pausa');assert.equal(await p.locator('#quick-stop').isEnabled(),true);assert.equal(await p.locator('#quick-replay').isEnabled(),false);await p.click('#quick-stop');assert.equal(await p.evaluate(()=>Axx.symbiosis.reader.state),'idle');
  await p.waitForFunction(()=>![...document.querySelectorAll('#quick-actions,#quick-compose,#quick-reply')].some(n=>n.getAnimations().length));
  const idleWrites=await p.evaluate(()=>new Promise(resolve=>{const writes=[];const observer=new MutationObserver(changes=>writes.push(...changes.map(c=>({target:c.target.id||c.target.parentElement?.id,attribute:c.attributeName,type:c.type}))));observer.observe(document.getElementById('quick-root'),{subtree:true,attributes:true,childList:true,characterData:true});setTimeout(()=>{observer.disconnect();resolve(writes);},480);}));assert.deepEqual(idleWrites,[],'An unchanged quick reply must not rewrite the DOM each polling tick');
  await p.click('#quick-talk');assert.equal(await p.evaluate(()=>captures),1);assert.equal(await p.evaluate(()=>bodyPhase),'idle');
  await p.evaluate(()=>{const q=Axx.quickReply.capture;q.state='listening';Axx.nativeVoice.inputLevel={owner:q,rms:.04};q.onState();});
  await p.waitForFunction(()=>bodyPhase==='listening'&&!document.getElementById('quick-level').hidden);assert.ok(await p.evaluate(()=>Axx.quickReply.microphoneLevel>.4));
  await p.waitForFunction(()=>parseFloat(document.querySelector('#quick-level i').style.getPropertyValue('--bar'))>4);await p.evaluate(()=>Axx.nativeVoice.inputLevel.rms=.001);await p.waitForFunction(()=>document.querySelector('#quick-level i').style.getPropertyValue('--bar')==='4px');
  assert.equal(await p.locator('#quick-input').isVisible(),false);assert.equal(await p.locator('#quick-send').getAttribute('aria-label'),'Terminar grabación');assert.ok((await p.locator('#quick-compose').boundingBox()).height<=76);
  await p.click('#quick-pen');assert.equal(await p.evaluate(()=>penOpen),true);assert.equal(await p.evaluate(()=>Axx.quickReply.active),false);assert.equal(await p.evaluate(()=>Axx.quickReply.capture.state),'idle');assert.equal(await p.evaluate(()=>fullChat),0);await p.waitForFunction(()=>document.getElementById('quick-actions').hidden);await p.evaluate(()=>penOpen=false);
  await p.evaluate(()=>Axx.quickReply.write());assert.equal(await p.evaluate(()=>Axx.quickReply.capture.state),'idle');await p.click('#quick-talk');assert.equal(await p.evaluate(()=>captures),2);
  await p.evaluate(()=>Axx.quickReply.capture.onFinal('Consulta por voz'));await p.waitForFunction(()=>sent.length===2);assert.equal(await p.evaluate(()=>sent[1].metadata.source),'voice');assert.equal(await p.evaluate(()=>fullChat),0);
  await p.evaluate(()=>releaseResponse());await p.waitForFunction(()=>!Axx.companion.pending);
  await p.click('#quick-full');assert.equal(await p.evaluate(()=>fullChat),1);assert.equal(await p.evaluate(()=>Axx.quickReply.active),false);
  await p.evaluate(()=>{Axx.resident.fold();Axx.quickReply.write();Axx.quickReply.capture.onError('Micrófono desconectado');});
  assert.match(await p.locator('#quick-state').innerText(),/Micrófono desconectado/);
  await p.evaluate(()=>Axx.chatWorkspace.active={id:'chat-two'});await p.waitForFunction(()=>!Axx.quickReply.active);
  await p.evaluate(()=>{Axx.quickReply.write();Axx.resident.tap();});assert.equal(await p.evaluate(()=>Axx.flow.nav.step),2);assert.equal(await p.evaluate(()=>Axx.quickReply.active),false);
  await p.evaluate(()=>{Axx.resident.fold();Axx.quickReply.write();});await p.keyboard.press('Escape');assert.equal(await p.evaluate(()=>Axx.quickReply.active),false);
  assert.equal(await p.evaluate(()=>focusActions.at(-1)),'close_panel');
  await p.emulateMedia({reducedMotion:'reduce'});await p.evaluate(()=>Axx.quickReply.write());assert.equal(await p.locator('#quick-compose').evaluate(el=>getComputedStyle(el).animationName),'none');
  await p.waitForFunction(()=>!document.getElementById('quick-compose').getAnimations().length);await p.evaluate(()=>Axx.quickReply.close());await p.waitForFunction(()=>document.getElementById('quick-actions').hidden);
  await p.emulateMedia({reducedMotion:'no-preference'});await p.hover('#avatar');await p.waitForFunction(()=>document.getElementById('quick-actions').getAnimations().length>0);assert.notEqual(await p.locator('#quick-actions').evaluate(el=>getComputedStyle(el).translate),'none');
  await p.mouse.move(20,20);await p.waitForTimeout(380);await p.hover('#avatar');await p.waitForTimeout(650);assert.equal(await p.locator('#quick-actions').isVisible(),true);assert.equal(await p.locator('#quick-actions').getAttribute('inert'),null);
  await p.emulateMedia({reducedMotion:'reduce'});
  await p.focus('#quick-write');await p.mouse.move(20,20);await p.waitForTimeout(400);assert.equal(await p.locator('#quick-actions').getAttribute('inert'),null,'Keyboard focus must keep quick controls interactive');await p.evaluate(()=>document.activeElement.blur());
  await p.setViewportSize({width:1000,height:816});
  for(const [above,below] of [[616,200],[100,716],[400,416]]){
   await p.evaluate(({above,below})=>{Object.assign(quickGeometry,{workHeight:above+below,spaceAbove:above,spaceBelow:below});Axx.quickReply.write();Axx.companion.data.messages.push({id:'edge-'+above,role:'assistant',text:'Respuesta en el borde',status:'complete'});Axx.quickReply.refresh();layout();},{above,below});await p.waitForFunction(()=>!document.getElementById('quick-compose').getAnimations().length);
   const bounds=await p.locator('#quick-actions,#quick-compose,#quick-reply').evaluateAll(nodes=>nodes.map(n=>{const r=n.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height};}));
   assert.ok(bounds.every(r=>r.x>=0&&r.y>=0&&r.x+r.width<=1000&&r.y+r.height<=816),'Edge widgets must remain on screen');
   for(let i=0;i<bounds.length;i++)for(let j=i+1;j<bounds.length;j++){const a=bounds[i],b=bounds[j];assert.ok(a.x+a.width<=b.x||b.x+b.width<=a.x||a.y+a.height<=b.y||b.y+b.height<=a.y,'Edge widgets must not overlap');}
   await p.evaluate(()=>Axx.quickReply.close());
  }
  assert.equal(await p.evaluate(()=>{Axx.nativeVoice.activeCapture={owner:{state:'listening'}};Axx.companion.dictating=true;Axx.quickReply.close();const retained=Axx.companion.dictating;Axx.nativeVoice.activeCapture=null;Axx.companion.dictating=false;return retained;}),true,'Closing an inactive quick capture must preserve another voice owner');
  await p.evaluate(()=>{window.revokedComputer=0;Axx.computerUse={stop:async()=>revokedComputer++};Axx.quickReply.write();Axx.quickReply.talk();Axx.quickReply.write();});assert.equal(await p.evaluate(()=>revokedComputer),0,'Changing input mode must preserve the Computer Use grant');await p.click('#quick-close');assert.equal(await p.evaluate(()=>revokedComputer),1,'Closing the active quick task must revoke Computer Use');
  await p.evaluate(()=>{Axx.quickReply.write();Axx.commandLibrary.operation={operation_id:'pending-review',state:'awaiting_approval'};});
  const closeStart=source.indexOf('        closePanel() { if (!this.panelName)'),closeEnd=source.indexOf('        setVisible(',closeStart);assert.ok(closeStart>0&&closeEnd>closeStart);
  await p.evaluate(fragment=>{const before=focusActions.filter(n=>n==='close_panel').length;const close=new Function('Axx','el','return ({'+fragment+'}).closePanel')(Axx,id=>document.getElementById(id));close.call({panelName:'chat',bridge:Axx.app.bridge,updateHitMap(){}});window.quickLeaseRetained=focusActions.filter(n=>n==='close_panel').length===before;},source.slice(closeStart,closeEnd));
  assert.equal(await p.evaluate(()=>quickLeaseRetained),true,'Closing another panel must retain the active quick input focus lease');
  const sentBeforeClick=await p.evaluate(()=>sent.length);
  await p.fill('#quick-input','Orden pendiente');await p.click('#quick-send');
  await p.waitForFunction(()=>document.getElementById('quick-reply-text').textContent.includes('Hay una tarea pendiente'));
  assert.equal(await p.locator('#quick-reply').isVisible(),true,'A blocked click must explain itself in the visible widget');
  assert.equal(await p.locator('#quick-approval').isVisible(),true);assert.equal(await p.evaluate(()=>sent.length),sentBeforeClick);
  assert.equal(await p.locator('#quick-input').inputValue(),'Orden pendiente');
  const beforeReview=await p.evaluate(()=>focusActions.filter(n=>n==='close_panel').length);
  await p.click('#quick-approval');
  assert.equal(await p.evaluate(()=>libraryOpened),true);
  assert.equal(await p.evaluate(()=>focusActions.filter(n=>n==='close_panel').length),beforeReview,'Review handoff must not revoke native focus from the approval panel');
  await p.evaluate(()=>{Axx.commandLibrary.operation=null;Axx.quickReply.write();Axx.commandLibrary.operation={operation_id:'pending-review',state:'awaiting_approval'};});
  await p.fill('#quick-input','Orden pendiente');
  await p.evaluate(()=>Axx.commandLibrary.operation=null);await p.click('#quick-send');
  await p.waitForFunction(n=>sent.length===n+1,sentBeforeClick);await p.evaluate(()=>releaseResponse());
  await p.waitForFunction(()=>!Axx.companion.pending);await p.waitForTimeout(200);
  assert.equal(await p.evaluate(()=>sent.length),sentBeforeClick+1,'Click must dispatch once through the existing form, without duplicate execution');
  assert.equal(await p.evaluate(()=>document.activeElement.id),'quick-input','After activating Send, the next command must be ready to type');
  assert.deepEqual(errors,[]);console.log('QUICK_REPLY_HOVER_COMPOSER_VOICE_STATE_RESPONSE_CANCEL_SCOPE_PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
