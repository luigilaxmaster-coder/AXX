'use strict';
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict'),{createRequire}=require('node:module');
const {chromium}=(()=>{try{return require('playwright');}catch(error){if(error.code!=='MODULE_NOT_FOUND')throw error;return createRequire(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'))('playwright');}})();
const root=path.resolve(__dirname,'..'),out=path.join(root,'build/notch-docking-0.23.9');fs.mkdirSync(out,{recursive:true});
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
const receipt={result:'FAIL',checks:[]};let browser;
(async()=>{try{
 await new Promise(r=>server.listen(0,'127.0.0.1',r));browser=await chromium.launch({headless:true,executablePath:process.env.AXX_TEST_CHROMIUM||undefined});const page=await browser.newPage({viewport:{width:1200,height:800}});page.setDefaultTimeout(10000);
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await page.route('**/*',r=>r.request().url().startsWith(`http://127.0.0.1:${server.address().port}`)?r.continue():r.abort());
 async function prepare(){await page.goto(`http://127.0.0.1:${server.address().port}`);await page.waitForFunction(()=>Axx.notch&&Axx.app?.renderer);await page.evaluate(()=>{
  window.calls=[];Axx.nativeInvoke=async(cmd,args)=>cmd==='desktop_layout'?{...args,displayId:'fixture'}:null;
  Axx.backendRequest=async(method,url,body)=>{calls.push({method,url,body});const provider=new URL('http://local'+url).searchParams.get('provider')||body?.provider||'codex';
   if(url.includes('/sessions')){if(provider==='codex')await new Promise(r=>setTimeout(r,120));return{available:true,sessions:[{id:provider+'-one',project:'C:/Example/'+provider,title:'First '+provider},{id:provider+'-two',project:'C:/Example/'+provider,title:'Second '+provider}]};}
   if(url.includes('/subscriptions/setup'))return{configured:true,instructions:'Estado conectado; esperando el próximo informe.'};
   if(url.includes('/subscriptions'))return window.quotaOverride||{provider,connection:provider==='antigravity'?'reachable':'connected',plan:provider==='claude'?'Pro':null,available:false,reason:'Cuota no informada por el cliente.'};
   if(url.includes('/usage'))throw Error('No numeric usage from this provider');
   if(url.includes('/client/login')||url.endsWith('/login'))return{state:'authenticating'};
   if(url.endsWith('/session/start')){if(body.mode==='project')return window.pendingProject={request_id:body.request_id,state:'waiting_intervention',response:'',pending_approvals:['test-approval'],approval_details:[{approval_id:'test-approval',description:'Read-only test command: pwd',can_accept:true}]};return{request_id:body.request_id,state:'completed',response:'Reply from '+body.provider};}
   if(url.includes('/run?'))return window.pendingProject;
   if(url.endsWith('/cancel'))return{request_id:body.request_id,state:'cancelled',admitted:false,pending_approvals:[],approval_details:[]};
   if(url.endsWith('/approval'))return window.pendingProject={request_id:body.request_id,state:'completed',response:'Reviewed tool done',pending_approvals:[],approval_details:[]};
   return{};
  };
  Axx.notch.setPreferences({enabled:true,motionIntensity:'reduced',idleFadeEnabled:false,rememberStableMode:false});Axx.notch.dockNow();
 });await page.waitForFunction(()=>Axx.notch.getState().physical==='docked');}
 async function chat(){await page.evaluate(()=>Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:'chat',size:'expanded'}));await page.waitForFunction(()=>document.querySelector('.notch-chat-surface')?.dataset.state!=='loading');}
 async function select(id){await page.evaluate(id=>{const button=document.querySelector(`.notch-chat-provider[data-provider="${id}"]`);button.click();},id);await page.waitForFunction(id=>document.querySelector(`.notch-chat-provider[data-provider="${id}"]`).getAttribute('aria-pressed')==='true'&&document.querySelector('.notch-chat-surface').dataset.state==='ready',id);}
 async function check(name,fn){await fn();receipt.checks.push(name);console.log('PASS:',name);}
 await prepare();await chat();
 await check('Provider changes during metadata loading retain the requested destination',async()=>{await select('claude');assert.match(await page.locator('.notch-plan-heading').textContent(),/Pro/);});
 await check('Connection state and plan survive a missing usage endpoint',async()=>{assert.match(await page.locator('.notch-chat-connection-row').textContent(),/conectada|disponible/);assert.match(await page.locator('.notch-chat-quota').textContent(),/Cuota no informada/);});
 await check('Amount-only quota never becomes a fabricated percentage and expired data stays marked',async()=>{
  await page.evaluate(()=>window.quotaOverride={provider:'claude',plan:'Pro',connection:'connected',available:true,stale:true,source:'fixture official statusLine',checked_at:Date.now()/1000,windows:[{label:'ai-credits',remaining_amount:42,expired:true,disabled:true}]});
  await page.locator('.notch-plan-heading button').click();await page.waitForFunction(()=>document.querySelector('.notch-chat-quota').textContent.includes('42'));
  const text=await page.locator('.notch-chat-quota').textContent();assert(!text.includes('%'));assert.match(text,/Ventana finalizada/);assert.match(text,/deshabilitada/);assert.match(text,/Último dato/);assert.equal(await page.locator('.notch-chat-quota meter').count(),0);
  await page.evaluate(()=>window.quotaOverride=null);
 });
 await check('All three providers receive the selected conversation and literal prompt',async()=>{
  for(const id of ['codex','claude','antigravity']){await select(id);await page.locator('#notch-chat-input').fill('literal $(nothing) `text` '+id);await page.locator('#notch-chat-input').press('Enter');await page.waitForFunction(id=>document.querySelector('.notch-chat-response').textContent==='Reply from '+id,id);const sent=await page.evaluate(()=>calls.filter(c=>c.url.endsWith('/session/start')).at(-1));assert.equal(sent.body.provider,id);assert.equal(sent.body.session_id,id+'-one');assert.equal(sent.body.message,'literal $(nothing) `text` '+id);}
 });
 await check('Back stays reachable and preserves the unsent draft',async()=>{
  await page.locator('#notch-chat-input').fill('Keep this unsent draft');await page.locator('#notch-back-btn').click();assert.equal(await page.evaluate(()=>Axx.notch.getState().content),'home');await chat();assert.equal(await page.inputValue('#notch-chat-input'),'Keep this unsent draft');
 });
 await check('Activity updates preserve composer focus and the selected text',async()=>{
  const selection=await page.evaluate(()=>{const input=document.getElementById('notch-chat-input');input.focus();input.setSelectionRange(2,8);Axx.notch.dispatch({type:'SYNC_PROJECTIONS',projections:[{id:'typing-progress',status:'running',revision:1}],backendOffline:false});return{focused:document.activeElement===input,start:input.selectionStart,end:input.selectionEnd};});
  assert.deepEqual(selection,{focused:true,start:2,end:8});
 });
 await check('Project work exposes a single-use tool decision and its configured deadline',async()=>{
  await page.getByRole('combobox',{name:'Modo del agente'}).selectOption('project');await page.getByRole('combobox',{name:'Plazo del trabajo'}).selectOption('180');await page.locator('#notch-chat-input').fill('Review the pwd command');await page.locator('#notch-chat-input').press('Enter');await page.getByRole('button',{name:'Aprobar una vez',exact:true}).waitFor();
  const sent=await page.evaluate(()=>calls.filter(c=>c.url.endsWith('/session/start')).at(-1));assert.equal(sent.body.mode,'project');assert.equal(sent.body.deadline_seconds,180);
  await page.getByRole('button',{name:'Aprobar una vez',exact:true}).click();await page.waitForFunction(()=>document.querySelector('.notch-chat-response').textContent==='Reviewed tool done');assert.equal(await page.evaluate(()=>calls.filter(c=>c.url.endsWith('/approval')).length),1);
  await page.locator('#notch-chat-input').fill('Keep this unsent draft');
 });
 await check('Draft, provider and destination survive a WebView reload',async()=>{
  await page.locator('#notch-back-btn').click();await prepare();await chat();assert.equal(await page.inputValue('#notch-chat-input'),'Keep this unsent draft');assert.equal(await page.locator('.notch-chat-provider[aria-pressed="true"]').getAttribute('data-provider'),'antigravity');
 });
 await check('Authentication and plan setup require their explicit buttons',async()=>{
  assert.equal(await page.evaluate(()=>calls.filter(c=>c.method==='POST').length),0);await page.getByRole('button',{name:'Conectar',exact:true}).click();await page.getByRole('button',{name:'Conectar estado del plan',exact:true}).click();assert.equal(await page.evaluate(()=>calls.filter(c=>c.method==='POST'&&c.url.endsWith('/subscriptions/setup')).length),1);await page.getByRole('button',{name:'Iniciar sesión',exact:true}).click();assert.equal(await page.evaluate(()=>calls.filter(c=>c.url.endsWith('/client/login')).length),1);
 });
 await check('Back and navigation remain in view at the smallest configured panel',async()=>{
  await page.evaluate(()=>Axx.notch.setPreferences({expandedScalePercent:60,expandedMaxHeightPx:240}));const b=await page.locator('#notch-back-btn').boundingBox();assert(b&&b.y>=0&&b.y+b.height<=800);await page.locator('#notch-back-btn').click();assert.equal(await page.evaluate(()=>Axx.notch.getState().content),'home');
 });
 await check('Reload reconciles the saved request ID and cancellation blocks late admission',async()=>{
  await chat();await page.evaluate(()=>Axx.notch.setPreferences({expandedScalePercent:90,expandedMaxHeightPx:0}));
  await page.getByRole('combobox',{name:'Modo del agente'}).selectOption('project');await page.locator('#notch-chat-input').fill('Keep this unsent draft');await page.locator('#notch-chat-input').press('Enter');await page.getByRole('button',{name:'Aprobar una vez',exact:true}).waitFor();
  const pendingId=await page.evaluate(()=>calls.filter(c=>c.url.endsWith('/session/start')).at(-1).body.request_id);
  await prepare();await chat();await page.waitForFunction(()=>document.querySelector('.notch-chat-status').textContent.includes('No se pudo consultar'));
  assert.equal(await page.evaluate(()=>calls.filter(c=>c.method==='POST').length),0);
  assert(await page.locator('.notch-chat-send-btn').isDisabled());
  const queries=await page.evaluate(()=>calls.filter(c=>c.url.includes('/run?')).map(c=>c.url));assert(queries.length&&queries.every(url=>url.includes(pendingId)));
  await page.evaluate(()=>Axx.notch.setPreferences({expandedScalePercent:90,expandedMaxHeightPx:0}));await page.getByRole('button',{name:'Detener',exact:true}).click();
  const stop=await page.evaluate(()=>calls.filter(c=>c.url.endsWith('/cancel')).at(-1));assert.equal(stop.body.request_id,pendingId);assert.equal(stop.body.prevent_late_admission,true);
  assert.equal(await page.inputValue('#notch-chat-input'),'Keep this unsent draft');assert.equal(await page.locator('.notch-chat-send-btn').isDisabled(),false);
 });
 await check('Dragging the actual character control detaches instead of expanding',async()=>{
  const box=await page.locator('#notch-spine-btn').boundingBox();await page.mouse.move(box.x+box.width/2,box.y+box.height/2);await page.mouse.down();await page.mouse.move(box.x+box.width/2,box.y+90,{steps:8});await page.mouse.up();await page.waitForFunction(()=>Axx.notch.getState().physical==='free');
 });
 assert.deepEqual(errors,[]);receipt.result='PASS';
}catch(e){receipt.error=String(e.stack||e);throw e;}finally{fs.writeFileSync(path.join(out,'chat-navigation.json'),JSON.stringify(receipt,null,2));await browser?.close();await new Promise(r=>server.close(r));}})().catch(e=>{console.error(e);process.exitCode=1;});
