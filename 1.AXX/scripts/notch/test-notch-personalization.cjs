/* Integrated by test-system-music.cjs: real DOM, controlled Windows transport. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
module.exports=async function checkPersonalization(page){
 const out=path.resolve('build/notch-adaptive-0.23.7/browser');fs.mkdirSync(out,{recursive:true});
 const prefs=require('./notch-snapshot.js');
 assert.equal(prefs.normalizePreferences({expandedScalePercent:NaN,idleFadeAction:'invalid'}).idleFadeAction,'dim');
 assert.equal(prefs.normalizePreferences({expandedScalePercent:1,compactHeightPx:1,expandedMaxHeightPx:1}).expandedScalePercent,60);
 assert.equal(prefs.normalizePreferences({expandedScalePercent:999,compactHeightPx:999}).compactHeightPx,52);
 const reset={surfaceScale:'standard',expandedScalePercent:100,expandedMaxHeightPx:0,compactWidthPx:0,compactHeightPx:0,idleFadeEnabled:false,idleFadeAction:'dim'};
 await page.evaluate(p=>{Axx.notch.setPreferences(p);Axx.notch.openMusic();Axx.actions.select('music');},reset);
 await page.waitForTimeout(600);
 const legacy=await page.evaluate(()=>['flow-pill','flow-fan','a11-action-caption','orbit-state','status'].filter(id=>{const n=document.getElementById(id);return n&&getComputedStyle(n).display!=='none';}));
 assert.deepEqual(legacy,[],'No orphan music caption may survive docking');
 const layouts=[];
 for(const percent of [60,75,100,125]){
  await page.evaluate(percent=>Axx.notch.setPreferences({expandedScalePercent:percent,expandedMaxHeightPx:320}),percent);
  for(const content of ['orbit','intent','portal','media','agents','voice','resources','recall','chat','parallel']){
   await page.evaluate(content=>Axx.notch.dispatch({type:'SET_CONTENT_MODE',content,size:'expanded'}),content);await page.waitForTimeout(350);
   const layout=await page.evaluate(()=>{const shell=document.getElementById('axx-notch-shell'),body=shell.querySelector('.notch-body'),footer=shell.querySelector('.notch-context-footer'),r=shell.getBoundingClientRect();return {width:r.width,height:r.height,bodyOverflow:body.scrollWidth-body.clientWidth,footerOverflow:footer.scrollWidth-footer.clientWidth,scroll:getComputedStyle(body).overflowY,fontZoom:Number(getComputedStyle(shell.parentElement).getPropertyValue('--notch-ui-scale'))};});
   assert(layout.height<=322&&layout.width<=1290,JSON.stringify({percent,content,layout}));
   assert(layout.bodyOverflow<=2&&layout.footerOverflow<=2,JSON.stringify({percent,content,layout}));
   assert.equal(layout.scroll,'auto');assert(layout.fontZoom>=1,'Small panels must not shrink typography');layouts.push({percent,content,...layout});
  }
 }
 await page.evaluate(()=>{Axx.notch.setPreferences({expandedScalePercent:60,compactWidthPx:184,compactHeightPx:28});Axx.notch.dispatch({type:'SET_SURFACE_SIZE',size:'compact'});});await page.waitForFunction(()=>{const r=document.getElementById('axx-notch-shell').getBoundingClientRect();return Math.abs(r.width-184)<1&&Math.abs(r.height-28)<1;});
 const compact=await page.locator('#axx-notch-shell').boundingBox();assert(Math.abs(compact.width-184)<2&&Math.abs(compact.height-28)<2,JSON.stringify({compact,state:await page.evaluate(()=>Axx.notch.getState())}));
 assert(await page.locator('#notch-media-toggle').isVisible());assert(await page.locator('#notch-undock-btn').isVisible());
 await page.locator('#axx-notch-shell').screenshot({path:path.join(out,'mini-compact.png')});
 await page.evaluate(()=>{Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:'media',size:'expanded'});document.activeElement?.blur();});await page.waitForTimeout(350);
 await page.locator('#axx-notch-shell').screenshot({path:path.join(out,'mini-music.png')});
 await page.getByRole('button',{name:'Personalizar Notch',exact:true}).click();
 await page.getByRole('tab',{name:'Permanencia',exact:true}).click();
 await page.selectOption('[data-notch-presence-mode]','hide');assert.equal(await page.evaluate(()=>Axx.notch.getPreferences().idleFadeAction),'hide');
 await page.locator('#axx-notch-shell').screenshot({path:path.join(out,'presence-settings.png')});
 await page.getByRole('button',{name:'Cerrar personalización',exact:true}).click();
 await page.mouse.move(1250,950);await page.evaluate(()=>{document.activeElement?.blur();Axx.notch.setPreferences({idleFadeSeconds:1});Axx.notch.wakeFromIdleFade();});
 await page.waitForTimeout(1300);
 assert.equal(await page.locator('#axx-notch-shell').getAttribute('data-idle-hidden'),'true');
 assert(await page.locator('#notch-reveal-edge').isVisible());
 const regions=await page.evaluate(()=>Axx.notch.interactiveRegions());assert.equal(regions.length,1);assert(regions[0].width<=56&&regions[0].height<=10,'Hidden content must not intercept desktop clicks');
 const physical=await page.evaluate(()=>Axx.notch.getState().physical);
 await page.keyboard.press('Alt+Shift+N');assert.equal(await page.evaluate(()=>Axx.notch.getState().physical),physical,'Reveal shortcut must not undock');
 assert.equal(await page.locator('#axx-notch-shell').getAttribute('data-idle-hidden'),'false');
 await page.waitForTimeout(1300);const edge=await page.locator('#notch-reveal-edge').boundingBox();await page.mouse.move(edge.x+edge.width/2,edge.y+edge.height/2);assert.equal(await page.locator('#axx-notch-shell').getAttribute('data-idle-hidden'),'false');
 await page.mouse.move(1250,950);await page.evaluate(()=>Axx.notch.setPreferences({idleFadeEnabled:false}));await page.waitForTimeout(1300);assert.equal(await page.evaluate(()=>Axx.notch.isIdleFaded()),false);
 await page.evaluate(()=>{Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:'intent',size:'expanded'});Axx.notch.setPreferences({idleFadeEnabled:true,idleFadeAction:'hide',idleFadeSeconds:1});});
 await page.locator('#notch-intent-input').fill('Borrador protegido durante el reposo');await page.mouse.move(1250,950);await page.waitForTimeout(1300);
 assert.equal(await page.locator('#axx-notch-shell').getAttribute('data-idle-hidden'),'false');assert.equal(await page.inputValue('#notch-intent-input'),'Borrador protegido durante el reposo');
 const exported=await page.evaluate(()=>Axx.notch.exportPreferencesJSON());assert.equal(JSON.parse(exported).idleFadeAction,'hide');
 const restored=await page.evaluate(()=>{const expected={expandedScalePercent:60,compactWidthPx:184,compactHeightPx:28,expandedMaxHeightPx:320,idleFadeAction:'hide'};Axx.notch.setPreferences(expected);Axx.notch.saveCustomPreset();Axx.notch.setPreferences({expandedScalePercent:100,compactWidthPx:0,compactHeightPx:0,expandedMaxHeightPx:0,idleFadeAction:'dim'});Axx.notch.applyCustomPreset();return {expected,actual:Axx.notch.getPreferences()};});
 for(const [key,value] of Object.entries(restored.expected))assert.equal(restored.actual[key],value,`Custom preset must restore ${key}`);
 await page.evaluate(p=>{document.activeElement?.blur();Axx.notch.setPreferences(p);},reset);
 await page.evaluate(async()=>{
  window.originalNotchInvoke=Axx.nativeInvoke;window.monitorCalls=[];window.savedGeometry=Axx.resident?.geometry;
  const screens=[{id:'main',primary:true,workX:0,workY:0,workWidth:1536,workHeight:816,scaleFactor:1.25},{id:'secondary',primary:false,workX:-1920,workY:120,workWidth:1280,workHeight:720,scaleFactor:1.5}];
  Axx.nativeInvoke=async(name,args)=>{
   if(name==='notch_monitors')return screens;
   if(name==='desktop_layout') {monitorCalls.push(args);const m=screens.find(m=>m.id===args.displayId)||screens[0];return {...args,displayId:m.id,workX:m.workX,workY:m.workY,workWidth:m.workWidth,workHeight:m.workHeight,scaleFactor:m.scaleFactor};}
   return originalNotchInvoke(name,args);
  };
  await Axx.notch.moveToMonitor('secondary');
 });
 await page.waitForFunction(()=>Axx.notch.getState().displayId==='secondary');
 const moved=await page.evaluate(()=>monitorCalls.at(-1));assert.equal(moved.width,1280);assert.equal(moved.height,720);assert.equal(moved.anchorX,640);
 await page.keyboard.press('Alt+Shift+ArrowLeft');await page.waitForFunction(()=>Axx.notch.getState().displayId==='main');
 assert.equal(await page.evaluate(()=>Axx.notch.getPreferences().preferredMonitor),'main');
 await page.evaluate(()=>{Axx.nativeInvoke=originalNotchInvoke;if(Axx.resident)Axx.resident.geometry=savedGeometry;Axx.notch.setPreferences({preferredMonitor:'auto'});});
 fs.writeFileSync(path.join(out,'report.json'),JSON.stringify({result:'PASS',kind:'browser-controlled-Windows',layouts,checks:['legacy captions suppressed','compact dimensions','readable responsive sections','real auto-hide timer','edge and hotkey recovery','hit regions shrink','always visible','focused draft protected','exported settings']},null,2));
 console.log('PASS: adaptive sizes, true auto-hide, recovery, click-through regions, protected typing, monitor sizing/shortcuts and legacy caption suppression');
};
