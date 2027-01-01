/** Real renderer/production modules, isolated local fixture transport. No native acceptance. */
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const {createRequire}=require('node:module');
const {chromium}=createRequire(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'))('playwright');
const {rendererPath}=require('./test-static-assets.cjs');
const root=path.resolve(__dirname,'..'),tag=process.argv[2]||'after',out=path.resolve(process.env.AXX_GRAPHICS_EVIDENCE||'build/spaces-acts-ui');
const ownFiles=['scripts/agents/acts-studio.js','scripts/agents/acts-studio.css','scripts/notch/spaces-portal.js','scripts/notch/notch.css'];
const {execFileSync}=require('node:child_process'),{createHash}=require('node:crypto');
const source=Object.fromEntries(ownFiles.map(file=>[file,tag==='before'?execFileSync('git',['show',`HEAD:1.AXX/${file}`],{cwd:root}):fs.readFileSync(path.join(root,file))]));
// Reuse the project's source-browser host rather than a second application renderer.
const harness=fs.readFileSync(path.join(__dirname,'phase7-ui-harness.cjs'),'utf8');
const fakeNative=eval('('+harness.slice(harness.indexOf('const fakeNative = ')+19,harness.indexOf('// Every control')).trim().replace(/;$/,'')+')');
const server=http.createServer((req,res)=>{try{const f=req.url==='/'?path.join(root,'Axx.html'):rendererPath(req.url);res.setHeader('Content-Type',({'.html':'text/html','.js':'application/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml'})[path.extname(f)]||'application/octet-stream');res.end(source[path.relative(root,f).split(path.sep).join('/')]||fs.readFileSync(f));}catch{res.writeHead(404);res.end();}});
(async()=>{
 fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const browser=await chromium.launch({headless:true,executablePath:process.env.AXX_TEST_CHROMIUM||path.join(process.env.LOCALAPPDATA,'ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-win64/chrome-headless-shell.exe')});
 const rows=[];
 try{for(const width of [1440,390])for(const theme of ['dark','light']){
  const page=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce'});page.setDefaultTimeout(10000);await page.addInitScript(fakeNative);
  await page.addInitScript(()=>{const invoke=__TAURI__.core.invoke;__TAURI__.core.invoke=async(cmd,args)=>{
   if(cmd==='notch_monitors')return[{id:'D1',primary:true,scaleFactor:1,workX:0,workY:0,workWidth:innerWidth,workHeight:900}];
   if(cmd==='desktop_layout')return{screenX:0,screenY:0,width:args.width||innerWidth,height:args.height||900,anchorX:args.anchorX||innerWidth/2,anchorY:args.anchorY||0,scaleFactor:1,workX:0,workY:0,workWidth:innerWidth,workHeight:900,dockEpoch:args.dockEpoch,geometryRevision:args.geometryRevision,displayId:'D1',ready:true};
   if(cmd==='hit_map')return{accepted:true,epoch:args.map?.epoch||0,revision:args.map?.revision||0};return invoke(cmd,args);
  };});
  await page.goto(`http://127.0.0.1:${server.address().port}`);await page.waitForFunction(()=>window.Axx?.acts&&Axx.notch?.dispatch);
  await page.evaluate(theme=>{
   Axx.interfaceTheme.apply(theme);window.__uiFailure=false;
   const original=Axx.backendRequest;
   Axx.backendRequest=async(method,p,b)=>{
    if(p.startsWith('/axx-api/agents/v1/profiles')){if(window.__uiFailure)throw Error('Conexión no disponible');return{profiles:window.__uiProfiles?['FORGE','PRISM','SCOUT'].map((name,i)=>({schema_version:'1.0',agent_id:name,revision:1,name,role:['Ingeniería y documentos','Diseño y revisión visual','Investigación y fuentes'][i],enabled:i!==2,appearance:{form_id:i,palette_id:i+2,material_preset:'optical_glass'},intelligence:{route:'manual',fallback:'none',provider_profile_ref:'ollama-cloud',model_id:'fixture-model'},workspace:{runtime:'none',foreground_policy:'deny'},permissions:{tool_grant_refs:[],delegation_enabled:false},limits:{max_concurrent_jobs:1,max_retries:0},memory_scope:'agent',collaboration:{mention:name.toLowerCase()}})):[]};}
    if(p.endsWith('governor/status'))return{profile:'balanced',telemetry:{cpu_percent:0,ram_percent:12}};
    if(p.endsWith('/spaces/screens')||p.endsWith('/space-forge/screen')){
     const step=(tool,on,said='')=>({tool,ok:true,at:'2026-12-30T10:00:00+00:00',on,said});
     return{screens:[{space_id:'space-forge',mission_id:'m1',status:'RUNNING',instruction:'Datos de la Luna',at:1,acts:[
      {act_id:'FORGE',state:'running',goal:'Escribir los datos',steps:[step('web_search','luna'),step('write_file','datos/luna.txt')],screen:{kind:'text',title:'datos/luna.txt',text:'1. La Luna está a 384.400 km',truncated:false}},
      {act_id:'SCOUT',state:'done',goal:'Buscar fuentes',steps:[step('web_search','luna')],screen:{kind:'web_search',title:'luna',text:'{"ok": true, "results": [{"title": "La <b>Luna</b> - NASA", "url": "https://x"}, {"title": "Cort',ok:true}}]}]};}
    if(p.endsWith('/browser-preview')){window.__previews=(window.__previews||0)+1;return{jpeg_base64:'/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkICQkKDA8MCgsOCwkJDRENDg8QEBEQCgwSExIQEw8QEBD/yQALCAABAAEBAREA/8wABgAQEAX/2gAIAQEAAD8A0s8g/9k='};}
    if(p==='/axx-api/workspaces/v1/spaces')return{spaces:[{space_id:'space-forge',display_name:'FORGE · Recherche et documents',owner_act_id:'FORGE',space_type:'LIGHT',lifecycle_state:'READY',active_missions:[]},{space_id:'space-scout',display_name:'SCOUT · Veille',owner_act_id:'SCOUT',space_type:'BROWSER',lifecycle_state:'PAUSED',active_missions:[],occupancy:{browser_bound:true,desktop_bound:false,active_runs:0}}]};
    return original(method,p,b);
   };
  },theme);
  assert.equal(await page.evaluate(t=>document.body.dataset.uiTheme===t&&Axx.interfaceTheme.value===t,theme),true);
  await page.evaluate(()=>Axx.companion.openFeature('acts'));await page.locator('.axx-acts-studio:not([hidden])').waitFor();await page.waitForTimeout(150);
  await page.screenshot({path:path.join(out,`${tag}-acts-empty-${theme}-${width}.png`),animations:'disabled'});
  await page.evaluate(async()=>{window.__uiProfiles=true;await Axx.acts.load();});
  await page.screenshot({path:path.join(out,`${tag}-acts-${theme}-${width}.png`),animations:'disabled'});
  assert.equal(await page.locator('.axx-acts-library .axx-acts-card').count(),3);
  if(tag!=='before')assert.equal(await page.locator('.axx-acts-library').evaluate(e=>e.scrollWidth<=e.clientWidth+2),true,'Acts library must not overflow horizontally');
  await page.getByRole('button',{name:'Crear Act',exact:true}).click();
  await page.locator('.axx-acts-editor').scrollIntoViewIfNeeded();
  await page.screenshot({path:path.join(out,`${tag}-acts-editor-${theme}-${width}.png`),animations:'disabled'});
  await page.getByRole('button',{name:'Descartar',exact:true}).click();
  await page.getByRole('tab',{name:'Equipos (Teams)',exact:true}).click();
  await page.screenshot({path:path.join(out,`${tag}-acts-teams-${theme}-${width}.png`),animations:'disabled'});
  await page.getByRole('tab',{name:'Biblioteca de Acts',exact:true}).click();
  if(tag!=='before'){
   assert.match(await page.locator('.axx-acts-gov-status').innerText(),/CPU 0%/);assert.doesNotMatch(await page.locator('.axx-acts-gov-status').innerText(),/FPS 60/);
   const tabs=page.locator('.axx-acts-toolbar [role="tab"]');await tabs.first().focus();await page.keyboard.press('ArrowRight');
   assert.equal(await tabs.nth(1).getAttribute('aria-selected'),'true');await page.keyboard.press('Home');
   assert.equal(await tabs.first().getAttribute('aria-selected'),'true');
  }
  await page.evaluate(()=>{Axx.notch.setPreferences({enabled:true});Axx.notch.dockNow();});
  await page.waitForFunction(()=>Axx.notch.getState().physical==='docked');
  await page.evaluate(()=>Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:'spaces',size:'expanded',activate:true}));
  // The Notch view opens on its own content: no extra click, and the chosen Act with its mission box fits without scrolling.
  await page.locator('.axx-space-card').first().waitFor();
  assert.equal(await page.getByRole('button',{name:'Cerrar Spaces'}).count(),0);
  if(tag!=='before'){
   // Each Act's working screen: on its card, and one tap away in full, inside the Notch.
   const card=page.locator('.axx-space-card[data-space-id="space-forge"]');await card.locator('.axx-screen').waitFor();
   assert.match(await card.innerText(),/384\.400 km/);
   const scoutCard=page.locator('.axx-space-card[data-space-id="space-scout"]');
   await scoutCard.waitFor();
   assert.equal(await scoutCard.locator('.axx-screen').count(),0,'a custom Space cannot show work from another Space');
   assert.doesNotMatch(await scoutCard.innerText(),/NASA|384\.400/);
   assert.equal(await page.evaluate(()=>Axx.actScreens.mini({space_id:'own-scout',owner_act_id:'SCOUT',display_name:'SCOUT'})?.textContent.includes('NASA')),true,'SCOUT still has its team result in its own default Space');
   await page.screenshot({path:path.join(out,`${tag}-spaces-wall-${theme}-${width}.png`),animations:'disabled'});
   await card.click();await page.locator('.axx-screen[data-big="true"]').waitFor();
   assert.equal(await page.locator('.axx-space-gallery').count(),0,'one tap goes into the Space');
   assert.match(await page.locator('.axx-screens').innerText(),/Escribió datos\/luna\.txt/);
   await page.getByRole('button',{name:/Ver la pantalla de SCOUT/}).click();
   assert.equal((await page.locator('.axx-screen[data-big="true"] .axx-screen-body').innerText()).trim(),'• La <b>Luna</b> - NASA\n• Cort','page text stays text, and a cut record is still readable');
   await page.getByRole('button',{name:/Ver la pantalla de FORGE/}).click();
   await page.waitForFunction(()=>document.querySelector('.axx-space-stage canvas.axx-act-live'));
   if(width===1440)assert.equal(await page.evaluate(()=>{const b=document.querySelector('#notch-body').getBoundingClientRect(),s=[...document.querySelectorAll('.axx-space-mission .axx-space-primary')][0].getBoundingClientRect();return s.bottom<=b.bottom;}),true,'the mission box must be visible without scrolling');
   const goal=page.getByRole('textbox',{name:'Objetivo de la misión'});await goal.fill('Un objetivo largo');await goal.evaluate(e=>e.setSelectionRange(2,2));
   await page.evaluate(()=>Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:'spaces',size:'expanded',activate:true}));await page.waitForTimeout(200);
   assert.deepEqual(await goal.evaluate(e=>[document.activeElement===e,e.value,e.selectionStart]),[true,'Un objetivo largo',2],'Notch activity must not take the caret while writing a mission');
   await goal.fill('');
  }
  await page.screenshot({path:path.join(out,`${tag}-spaces-${theme}-${width}.png`),animations:'disabled'});
  assert.match(await page.getByRole('combobox',{name:'Espacio y especialista'}).locator('option:checked').innerText(),/FORGE · Recherche et documents/);
  if(tag!=='before'){
   await page.getByRole('button',{name:'‹ Todos los Spaces'}).click();
   const thumb=page.locator('.axx-space-card[data-space-id="space-scout"] img.axx-space-thumb');
   await page.waitForFunction(()=>document.querySelector('.axx-space-card[data-space-id="space-scout"] img.axx-space-thumb')?.src.startsWith('data:image/jpeg'));
   assert.equal(await thumb.isVisible(),true);
   assert.equal(await page.locator('.axx-space-card[data-space-id="space-forge"] img.axx-space-thumb').count(),0,'no fabricated preview for an unbound Space');
   const calls=await page.evaluate(()=>window.__previews);
   await page.evaluate(()=>{const host=document.querySelector('.axx-space-portal').parentElement;Axx.spacesPortal.render(host,[]);Axx.spacesPortal.render(host,[]);});
   assert.equal(await page.evaluate(()=>window.__previews),calls,'cached thumbnail is reused within its TTL');
  }
  const notchTheme=await page.locator('#axx-notch-root').getAttribute('data-theme');
  assert.equal(notchTheme,await page.evaluate(()=>Axx.notch.getPreferences().surfaceTheme||'obsidian'));
  await page.locator('#notch-body').evaluate(e=>e.scrollTop=e.scrollHeight);
  await page.screenshot({path:path.join(out,`${tag}-spaces-bottom-${theme}-${width}.png`),animations:'disabled'});
  await page.locator('#notch-body').evaluate(e=>e.scrollTop=0);
  if(tag!=='before'){
   await page.getByRole('button',{name:'Buscar',exact:true}).click();
   const search=page.getByRole('searchbox',{name:'Buscar Spaces'});await search.fill('FORGE');await page.waitForTimeout(30);
   assert.equal(await search.evaluate(e=>document.activeElement===e),true);
   await search.fill('');await page.waitForTimeout(30);assert.equal(await search.evaluate(e=>document.activeElement===e),true);
   assert.equal(await page.locator('.axx-space-card').count(),2);
   await search.fill('aucun');await page.waitForTimeout(30);assert.equal(await page.locator('.axx-space-card').count(),0);
   await page.screenshot({path:path.join(out,`${tag}-spaces-empty-${theme}-${width}.png`),animations:'disabled'});
   // A subsequent refresh must not pull focus from another control back to the search box.
   const filter=page.getByRole('combobox',{name:'Filtrar Spaces por tipo'});await filter.focus();
   await filter.selectOption('LIGHT');assert.equal(await filter.evaluate(e=>document.activeElement===e),true);
   await page.evaluate(()=>window.__uiFailure=true);await page.evaluate(()=>Axx.acts.load().catch(()=>{}));
   assert.equal(await page.locator('.axx-acts-studio').getAttribute('aria-busy'),'false');
   assert.equal(await page.getByRole('button',{name:'Reintentar carga',exact:true}).count(),1);
   await page.evaluate(()=>{window.__uiFailure=false});await page.evaluate(()=>Axx.acts.load());
   assert.doesNotMatch(await page.locator('.axx-acts-studio').innerText(),/No se pudo cargar Acts/,'a load that succeeds clears the previous load error');
   await filter.selectOption('');
   // Smart Intake: a dropped file is listed, can be prepared as a mission and added through the verified intake.
   await page.evaluate(()=>{window.__intake=[];const prev=Axx.backendRequest;Axx.backendRequest=async(m,p,b)=>{if(p.endsWith('/resources')){window.__intake.push([p,b.path]);return{resource:{resource_id:'r1',preview:{kind:'metadata'}},space:{revision:2}};}return prev(m,p,b);};
     const host=document.querySelector('.axx-space-portal').parentElement;Axx.spacesPortal.render(host,[{name:'informe.pdf',path:'C:/ensayo/informe.pdf'}]);});
   const intake=page.locator('.axx-space-intake');
   assert.match(await intake.innerText(),/informe\.pdf/);
   await intake.getByRole('button',{name:'Resumir',exact:true}).click();
   assert.equal(await page.getByRole('textbox',{name:'Objetivo de la misión'}).inputValue(),'Resumir el archivo «informe.pdf».');
   await page.locator('.axx-space-intake').getByRole('button',{name:'Añadir al Space',exact:true}).click();
   await page.waitForFunction(()=>window.__intake.length===1);
   assert.deepEqual(await page.evaluate(()=>window.__intake[0]),['/axx-api/workspaces/v1/spaces/space-forge/resources','C:/ensayo/informe.pdf']);
   if(width===1440)await page.screenshot({path:path.join(out,`${tag}-spaces-intake-${theme}-${width}.png`),animations:'disabled'});
   // "Conversar con FORGE" binds the chat to the Space's Act through Acts Studio and opens Chat.
   await page.evaluate(()=>{window.__chosen=[];const real=Axx.acts.chooseForChat;Axx.acts.chooseForChat=async id=>{window.__chosen.push(id);};window.__restoreChoose=()=>{Axx.acts.chooseForChat=real;};});
   await page.getByRole('button',{name:'Conversar con FORGE',exact:true}).click();
   await page.waitForFunction(()=>window.__chosen.length===1);
   assert.deepEqual(await page.evaluate(()=>window.__chosen),['FORGE']);
   await page.waitForFunction(()=>document.querySelector('#panel')?.dataset.view==='chat');
   await page.evaluate(()=>window.__restoreChoose());
  }
  rows.push({width,theme,notchTheme,status:'PASS'});await page.close();
 }
 fs.writeFileSync(path.join(out,`${tag}-receipt.json`),JSON.stringify({commit:execFileSync('git',['rev-parse','HEAD'],{cwd:root,encoding:'utf8'}).trim(),source:tag==='before'?'HEAD owning modules served through the actual renderer':'working tree owning modules',sha256:Object.fromEntries(Object.entries(source).map(([file,bytes])=>[file,createHash('sha256').update(bytes).digest('hex')])),environment:'Chromium source browser, project fakeNative adapter, fixture transport, reduced motion; no installed/native/physical evidence',rows},null,2));console.log(JSON.stringify(rows));
 }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);server.close();process.exitCode=1;});
