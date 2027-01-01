/** The Consola of the Notch and the desktop of a Space in the real page. The shells and their routes are real; the mission is a fixture. */
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const {spawn}=require('node:child_process'),{createRequire}=require('node:module');
const {chromium}=createRequire(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'))('playwright');
const {rendererPath}=require('./test-static-assets.cjs');
const root=path.resolve(__dirname,'..'),out=path.resolve('build/console-ui'),work=fs.mkdtempSync(path.join(os.tmpdir(),'axx-consola-'));
const harness=fs.readFileSync(path.join(__dirname,'phase7-ui-harness.cjs'),'utf8');
const fakeNative=eval('('+harness.slice(harness.indexOf('const fakeNative = ')+19,harness.indexOf('// Every control')).trim().replace(/;$/,'')+')');
fs.mkdirSync(path.join(work,'Mis cosas ñ','dentro'),{recursive:true});fs.mkdirSync(out,{recursive:true});
const cliEnv=process.env.AXX_TEST_OPENCODE ? {
 HOME:work,USERPROFILE:work,XDG_CONFIG_HOME:path.join(work,'.config'),XDG_DATA_HOME:path.join(work,'.data'),
 XDG_STATE_HOME:path.join(work,'.state'),XDG_CACHE_HOME:path.join(work,'.cache'),
 OPENCODE_DISABLE_AUTOUPDATE:'true',OPENCODE_DISABLE_MODELS_FETCH:'true',OPENCODE_DISABLE_DEFAULT_PLUGINS:'true'
} : {};
const host=spawn(process.env.AXX_TEST_PYTHON||'python',['-m','backend.tests.console_test_host',path.join(work,'Mis cosas ñ')],{cwd:path.resolve(root,'..'),env:{...process.env,...cliEnv},stdio:['pipe','pipe','inherit']});
if(process.env.AXX_TEST_OPENCODE) console.log('Testing interactive CLI');
const types={'.html':'text/html','.js':'application/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml'};
let port=0;
const server=http.createServer((req,res)=>{
 if(req.url.startsWith('/axx-api/')){const up=http.request({port,host:'127.0.0.1',path:req.url,method:req.method,headers:req.headers},r=>{res.writeHead(r.statusCode,r.headers);r.pipe(res);});up.on('error',()=>{res.writeHead(502);res.end('{}');});req.pipe(up);return;}
 try{const f=req.url==='/'?path.join(root,'Axx.html'):rendererPath(req.url);res.setHeader('Content-Type',types[path.extname(f)]||'application/octet-stream');res.end(fs.readFileSync(f));}catch{res.writeHead(404);res.end();}});
async function terminalReady(con) {
 await con.locator('.xterm-helper-textarea').waitFor({state:'attached'});
 await con.locator('.xterm-rows').filter({hasText:'>'}).waitFor();
 await con.locator('.xterm-screen').click();
}
async function output(con, text, count=1) {
 const handle=await con.elementHandle();
 await con.page().waitForFunction(([el,text,n])=>el.querySelector('.xterm-rows')?.textContent.replaceAll('\u00a0',' ').split(text).length>n,[handle,text,count]);
}
async function openCode(page,con,source) {
 const capture=async name=>{
  await page.waitForTimeout(350);
  await page.screenshot({path:path.join(out,'opencode-'+source+'-'+name+'.png')});
 };
 await page.keyboard.type('opencode.cmd');await page.keyboard.press('Enter');
 await output(con,'commands');await output(con,'OpenCode');await capture('home');
 const chooser=async()=>{
  await page.keyboard.type('/models');await output(con,'/models');
  await page.keyboard.press('Enter');await output(con,'Search');
 };
 const read=()=>con.locator('.xterm-rows').evaluate(e=>e.textContent.replaceAll('\u00a0',' '));
 const model=async()=> (await read()).match(/Build\s*·\s*(.{1,60}?)\s*OpenCode/)?.[1];
 const start=await model();
 await chooser();await capture('models');
 const before=await read();
 await page.keyboard.press('ArrowDown');await capture('arrow');
 if ((await read())===before) await page.waitForTimeout(500);
 await page.keyboard.press('Enter');await capture('selected');
 assert.ok(!(await read()).includes('Search'),'model selector closed on Enter');
 if ((await read()).includes('Select variant')) {await page.keyboard.press('Enter');await capture('variant');}
 const chosen=await model(); console.log(source, start,'=>',chosen);assert.ok(start && chosen && start!==chosen,'changed active model');
 await chooser();await page.keyboard.press('Escape');await capture('esc');
 assert.ok(!(await read()).includes('Search'),'Escape stays in terminal');
 await page.keyboard.type('prueba local');await output(con,'prueba local');await capture('input');
 if (source==='act') {
  const toggle=page.getByRole('button',{name:'Ampliar o restaurar Consola'});
  await toggle.click();await page.waitForTimeout(500);await toggle.click();
  await page.waitForTimeout(600);await page.keyboard.type(' ampliada');
  await output(con,'prueba local ampliada');await capture('resized');
 }
 await page.keyboard.press('Control+c');await page.keyboard.press('Control+c');
}
/** One window per Act: what it does, talking to it, taking its work, answering what it asks. */
async function desktop(page,width,theme){
 await page.evaluate(()=>{
  const step=(tool,on,said)=>({tool,ok:true,at:'2026-12-30T10:00:0'+said.length%10+'+00:00',on,said}),said=o=>JSON.stringify(o).replaceAll('":','": '),sent=window.__sent=[],before=Axx.backendRequest;
  const space=window.__space={space_id:'team-1',display_name:'Página de la panadería',owner_act_id:'ATLAS',member_act_ids:['ATLAS','FORGE','PRISM','SCOUT'],space_type:'TEAM',lifecycle_state:'READY',revision:1,active_missions:['m1'],occupancy:{active_runs:1,last_run_status:'RUNNING'}};
  const acts=window.__acts=[
   {act_id:'FORGE',state:'running',goal:'Programar la página',held:false,pending:null,steps:[step('write_file','index.html','{"ok": true}'),step('console','npm run build',said({ok:true,output:'listo en 1.2 s\n3 archivos'}))],screen:{kind:'console',title:'npm run build',text:said({ok:true,output:'listo en 1.2 s\n3 archivos'}),ok:true}},
   {act_id:'PRISM',state:'running',goal:'Diseñar los colores',held:false,pending:null,steps:[step('opencode','Haz la paleta',said({answer:'Paleta lista en colores.css'}))],screen:{kind:'text',title:'colores.css',text:':root{ --pan:#b5651d }'}},
   {act_id:'SCOUT',state:'running',goal:'Buscar precios',held:false,pending:{operation_id:'op-9',title:'Leer hoja de precios',inputs:{hoja:'precios'}},steps:[],screen:null},
   {act_id:'SENTINEL',state:'waiting',goal:'Revisar todo',held:false,pending:null,steps:[],screen:null}];
  Axx.backendRequest=async(method,p,b)=>{
   if(method==='POST'&&/v1\/spaces\/|\/commands\//.test(p))sent.push([p.split('/').pop(),b]);
   const row={space_id:'team-1',mission_id:'m1',status:window.__status||'RUNNING',instruction:'Hacer la página de la panadería',at:1,acts:structuredClone(acts)};
   if(p==='/axx-api/workspaces/v1/spaces')return{spaces:[space]};
   if(p.endsWith('/spaces/screens')||p.endsWith('/team-1/screen'))return{screens:[row]};
   if(p.endsWith('/spaces/team-1'))return{space,events:[],resources:[],missions:[{mission_id:'m1',status:row.status,instruction:row.instruction}]};
   if(p.endsWith('/run-direct')){const a=acts.find(a=>a.act_id===b.act_id);if(b.act_id==='PRISM')throw Error('PRISM ya terminó su parte.');a.held=b.action==='take'?true:b.action==='give'?false:a.held;return{held:a.held};}
   if(p.endsWith('/commands/execute')){acts[2].pending=null;return{state:'succeeded'};}
   return before(method,p,b);};
  return Axx.spacesStudio.open('overview');});
 await page.locator('.ss-tile').first().click();
 const win=name=>page.getByRole('region',{name:'Ventana de '+name,exact:true}),posts=()=>page.evaluate(()=>window.__sent);
 await win('FORGE').getByText('listo en 1.2 s').first().waitFor();assert.equal(await page.locator('.axx-win').count(),5);
 for(const name of ['ATLAS','FORGE','PRISM','SCOUT','SENTINEL'])assert.equal(await win(name).count(),1);
 await page.waitForTimeout(300);await page.screenshot({path:path.join(out,`desk-${theme}-${width}.png`)});
 // How it worked: a step opens and shows what came out of it.
 await win('FORGE').locator('summary').first().click();assert.ok(await win('FORGE').locator('details[open] pre').first().innerText());
 // Speaking to one Act. What is being typed survives the refreshes.
 const say=win('FORGE').getByRole('textbox',{name:'Mensaje para FORGE'});await say.click();await page.keyboard.type('Ponle fondo');await page.evaluate(()=>{window.__acts[0].steps.push({tool:'write_file',ok:true,at:'2026-12-30T10:01:00+00:00',on:'nuevo.css',said:'{}'});});
 await win('FORGE').getByText('nuevo.css').first().waitFor();await page.keyboard.type(' azul');assert.equal(await say.inputValue(),'Ponle fondo azul');await page.keyboard.press('Enter');
 await win('FORGE').getByText('Se lo dije').waitFor();assert.deepEqual((await posts()).at(-1),['run-direct',{mission_id:'m1',act_id:'FORGE',action:'tell',text:'Ponle fondo azul'}]);
 // Taking its work opens a real console in the folder of the Space; giving it back carries the message.
 await win('FORGE').getByRole('button',{name:'Tomar control'}).click();const con=win('Consola');await terminalReady(con);
 await page.keyboard.type('echo hecho a mano');await page.keyboard.press('Enter');
 await output(con,'hecho a mano',2);
 if(process.env.AXX_TEST_OPENCODE && width===1440) await openCode(page,con,'act');
 assert.match(await con.locator('.axx-con-where').getAttribute('title'),/Mis cosas ñ$/);
 await page.screenshot({path:path.join(out,`desk-held-${theme}-${width}.png`)});
 // Also on his laptop screen the line to type in is whole inside its window.
 if(width>=720){await page.setViewportSize({width:1536,height:816});await page.waitForTimeout(300);const w=await con.boundingBox(),f=await con.locator('.axx-con-log').boundingBox();await page.screenshot({path:path.join(out,`desk-laptop-${theme}.png`)});assert.ok(f.y+f.height<=w.y+w.height,`the command line is cut: ${f.y+f.height} > ${w.y+w.height}`);const v=await win('FORGE').boundingBox(),g=await win('FORGE').getByRole('button',{name:'Devolver a FORGE'}).boundingBox();assert.ok(g.y+g.height<=v.y+v.height,'the button to give the work back is cut');await page.setViewportSize({width,height:900});}
 if(width>=720)await page.getByRole('button',{name:'Minimizar la ventana de Consola'}).click();
 await win('FORGE').locator('[data-pane=Control]').click();
 assert.equal(await win('FORGE').locator('.axx-screen,.axx-win-steps').count(),0);
 await say.fill('Sigue tú');await win('FORGE').getByRole('button',{name:'Devolver a FORGE'}).click();await win('FORGE').getByRole('button',{name:'Tomar control'}).waitFor();
 assert.deepEqual((await posts()).filter(x=>x[0]==='run-direct').at(-1),['run-direct',{mission_id:'m1',act_id:'FORGE',action:'give',text:'Sigue tú'}]);
 // A permission waits in its own window; an error is told in words.
 await win('SCOUT').getByText('Leer hoja de precios').waitFor();await win('SCOUT').getByRole('button',{name:'Permitir'}).click();await win('SCOUT').getByText('Permitido.').waitFor();
 assert.deepEqual((await posts()).at(-1),['execute',{operation_id:'op-9',approved:true}]);
 await win('PRISM').getByRole('textbox').fill('hola');await win('PRISM').getByRole('textbox').press('Enter');await win('PRISM').getByText('PRISM ya terminó su parte.').waitFor();
 if(width>=720){
  // Windows move, change size, fill the desktop, go to the bar, and stay as he left them.
  const box=()=>win('FORGE').boundingBox(),a=await box();await page.mouse.move(a.x+120,a.y+20);await page.mouse.down();await page.mouse.move(a.x+220,a.y+90,{steps:4});await page.mouse.up();const b=await box();
  assert.ok(b.x>a.x+60&&b.y>a.y+40,'drag');await page.mouse.move(b.x+b.width-6,b.y+b.height-6);await page.mouse.down();await page.mouse.move(b.x+b.width-90,b.y+b.height-60,{steps:4});await page.mouse.up();const c=await box();assert.ok(c.width<b.width-50,'resize');
  await win('FORGE').getByRole('button',{name:'Ampliar o restaurar FORGE'}).click();assert.ok((await box()).width>900,'maximise');await win('FORGE').getByRole('button',{name:'Ampliar o restaurar FORGE'}).click();
  await win('PRISM').getByRole('button',{name:'Minimizar PRISM'}).click();assert.equal(await win('PRISM').count(),0);await page.getByRole('button',{name:'Abrir la ventana de PRISM'}).click();await win('PRISM').waitFor();
  await win('FORGE').getByRole('group',{name:/^Ventana de FORGE/}).focus();const k=await box();await page.keyboard.press('ArrowRight');assert.ok((await box()).x>k.x,'keyboard');
  const left=await box();await page.evaluate(()=>{Axx.spacesStudio.close();return Axx.spacesStudio.open('desk','team-1');});await win('FORGE').waitFor();const back=await box();assert.ok(Math.abs(back.x-left.x)<2&&Math.abs(back.width-left.width)<2,'kept');
  await page.getByRole('button',{name:'Ordenar las ventanas'}).click();
  // Nothing hangs outside the desktop, and no two tiled windows overlap.
  const spots=await page.locator('.axx-win').evaluateAll(n=>n.map(e=>e.getBoundingClientRect().toJSON()));for(const[i,p]of spots.entries())for(const q of spots.slice(i+1))assert.ok(p.right<=q.left||q.right<=p.left||p.bottom<=q.top||q.bottom<=p.top,'overlap');
 }else assert.equal(await page.evaluate(()=>document.querySelector('.axx-desk-area').scrollWidth<=document.querySelector('.axx-desk-area').clientWidth+1),true);
 // With the mission over there is nothing to direct, and a new one says what the Acts may use only if he turned it on.
 await page.evaluate(()=>{window.__status='COMPLETED';for(const a of window.__acts)a.state='done';window.__space.occupancy={active_runs:0,last_run_status:'COMPLETED'};window.__space.active_missions=[];return Axx.spacesStudio.open('desk','team-1');});
 await page.locator('.ss-desk-new').waitFor();assert.equal(await page.locator('.axx-win .axx-hand').count(),0);
 const run=async()=>{await page.getByRole('textbox',{name:'Objetivo de la misión'}).fill('Otra');await page.getByRole('button',{name:'Iniciar misión'}).click();await page.waitForFunction(()=>window.__sent.at(-1)[0]==='run');const b=(await posts()).at(-1)[1];await page.evaluate(()=>window.__sent.push(['—']));await page.waitForTimeout(150);return[b.tools,b.console];};
 assert.deepEqual(await run(),[undefined,undefined]);await page.getByText('Lo que pueden usar').click();await page.getByRole('checkbox',{name:/^Consola, OpenCode/}).check();
 await page.screenshot({path:path.join(out,`desk-done-${theme}-${width}.png`)});assert.deepEqual(await run(),[true,true]);
 await page.evaluate(()=>Axx.spacesStudio.close());
}
(async()=>{
 port=Number(await new Promise((ok,no)=>{host.stdout.once('data',d=>ok(String(d).trim()));host.once('exit',c=>no(Error('host '+c)));}));
 await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const browser=await chromium.launch({headless:true,executablePath:process.env.AXX_TEST_CHROMIUM||undefined});
 try{for(const [width,theme] of [[1440,'dark'],[390,'light']]){
  const page=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce'}),errors=[];page.setDefaultTimeout(15000);page.on('pageerror',e=>{errors.push(String(e));console.log(String(e));});await page.addInitScript(fakeNative);
  await page.addInitScript(start=>localStorage.setItem('axx.console.v1',JSON.stringify({shell:'cmd',path:start})),work);
  await page.addInitScript(()=>{const invoke=__TAURI__.core.invoke;__TAURI__.core.invoke=async(cmd,args)=>{
   if(cmd==='notch_monitors')return[{id:'D1',primary:true,scaleFactor:1,workX:0,workY:0,workWidth:innerWidth,workHeight:900}];
   if(cmd==='desktop_layout')return{screenX:0,screenY:0,width:args.width||innerWidth,height:args.height||900,anchorX:args.anchorX||innerWidth/2,anchorY:args.anchorY||0,scaleFactor:1,workX:0,workY:0,workWidth:innerWidth,workHeight:900,dockEpoch:args.dockEpoch,geometryRevision:args.geometryRevision,displayId:'D1',ready:true};
   if(cmd==='hit_map')return{accepted:true,epoch:args.map?.epoch||0,revision:args.map?.revision||0};return invoke(cmd,args);};});
  await page.goto(`http://127.0.0.1:${server.address().port}`);await page.waitForFunction(()=>window.Axx?.console&&Axx.notch?.dispatch&&document.readyState==='complete');await page.waitForTimeout(500);
  await page.evaluate(theme=>{
   Axx.interfaceTheme.apply(theme);const original=Axx.backendRequest;
   Axx.backendRequest=async(method,p,b)=>{if(!p.startsWith('/axx-api/workspaces/v1/consoles'))return original(method,p,b);
    const r=await fetch(p,{method,body:method==='POST'?JSON.stringify(b||{}):undefined}),v=await r.json();if(!r.ok)throw Error(v.error);return v;};
   Axx.notch.setPreferences({enabled:true});Axx.notch.dockNow();
  },theme);
  await page.waitForFunction(()=>Axx.notch.getState().physical==='docked');
  // From the home of the Notch, one tap.
  await page.evaluate(()=>Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:'orbit',size:'expanded',activate:true}));
  const tile=page.locator('.notch-quick-action[data-tile="console"]');await tile.waitFor();await page.waitForTimeout(400);await page.screenshot({path:path.join(out,`home-${theme}-${width}.png`)});await tile.click();
  const con=page.locator('.axx-con');
  await terminalReady(con);
  assert.deepEqual(await page.evaluate(()=>[document.body.dataset.uiTheme,Axx.interfaceTheme.value]),[theme,theme]);
  await page.keyboard.press('Control+Shift+F6');
  assert.ok(await con.locator('.axx-con-kinds button[aria-pressed=true]').evaluate(el=>el===document.activeElement));
  await page.keyboard.press('Enter');
  assert.ok(await con.locator('.xterm-helper-textarea').evaluate(el=>el===document.activeElement));
  const run=async(text,want,n=1)=>{await page.keyboard.type(text);await page.keyboard.press('Enter');await output(con,want,n);};
  await run('echo ñandú y café','ñandú y café',2);
  await page.keyboard.press('ArrowUp');await output(con,'ñandú y café',3);await page.keyboard.press('Escape');
  await con.locator('.axx-con-where').click();await con.getByRole('button',{name:'Mis cosas ñ'}).click();
  await con.getByRole('button',{name:'dentro'}).waitFor();await page.screenshot({path:path.join(out,'folders-'+theme+'-'+width+'.png')});
  await con.getByRole('button',{name:'Usar esta carpeta'}).click();
  await page.waitForFunction(()=>document.querySelector('.axx-con-where').title.endsWith('Mis cosas ñ'));
  await terminalReady(con);await run('dir /b','dentro');
  await run('set /p wait=RESPUESTA','RESPUESTA',2);
  await con.getByRole('button',{name:/^Detener/}).click();
  await run('echo sigue','sigue',2);
  await con.getByRole('button',{name:'PowerShell',exact:true}).click();
  await con.getByRole('textbox',{name:'Terminal PowerShell'}).waitFor({state:'attached'});
  await terminalReady(con);
  await run('Get-ChildItem -Name','dentro');await run('1..3 | % { "fila $_" }','fila 3');
  assert.equal(await con.locator('.axx-con-tabs button').count(),3);
  await page.screenshot({path:path.join(out,'console-'+theme+'-'+width+'.png')});
  assert.equal(await con.evaluate(e=>e.scrollWidth<=e.clientWidth+1),true,'The console fits its panel');
  const box=await con.locator('.xterm-screen').boundingBox();assert.ok(box&&box.y+box.height<=900,'The command line is visible');
  await page.evaluate(()=>Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:'orbit',size:'expanded'}));await tile.waitFor();await tile.click();await output(con,'fila 3');
  if(process.env.AXX_TEST_OPENCODE && width===1440) await openCode(page,con,'axx');
  await con.getByRole('button',{name:'Cerrar esta consola'}).click();await output(con,'sigue');
  await con.getByRole('button',{name:'Cerrar esta consola'}).click();await output(con,'ñandú y café');
  await con.getByRole('button',{name:'Cerrar esta consola'}).click();
  // With something going on (on his PC there always is) the home still leads to it, in sight without scrolling.
  await page.evaluate(()=>{Axx.sentinel.snapshot=()=>({grant_id:'g1',state:'READY',observation_count:1});return Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:'orbit',size:'expanded'});});
  await page.locator('.notch-body').getByText('Esperando primera observación').waitFor();const pill=page.locator('.notch-mini-pill[data-mod="console"]');await pill.waitFor();await page.waitForTimeout(400);await page.screenshot({path:path.join(out,`home-busy-${theme}-${width}.png`)});
  assert.equal(await page.locator('.notch-body').evaluate((b,p)=>{const x=b.getBoundingClientRect(),y=b.querySelector(p).getBoundingClientRect();return y.top>=x.top&&y.bottom<=x.bottom&&b.querySelector('.notch-mini-strip').scrollWidth<=b.clientWidth;},'.notch-mini-pill[data-mod="console"]'),true);
  await pill.click();await con.waitFor();
  await desktop(page,width,theme);
  assert.deepEqual(errors,[]);await page.close();
 }console.log('PASS console ui');}
 catch(e){for(const c of browser.contexts())for(const p of c.pages())await p.screenshot({path:path.join(out,'fail.png')}).catch(()=>{});throw e;}
 finally{await browser.close();server.close();host.stdin.end();await new Promise(r=>host.exitCode===null?host.once('exit',r):r());fs.rmSync(work,{recursive:true,force:true,maxRetries:5,retryDelay:200});}
})().catch(e=>{console.error(e);host.stdin.end();process.exit(1);});
