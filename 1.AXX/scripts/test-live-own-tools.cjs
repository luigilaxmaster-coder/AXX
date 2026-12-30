/** «avísame en diez minutos», «anota…» and «recuérdame…» said to LIVE are really kept by the page. Real renderer, fake native host. */
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const {createRequire}=require('node:module');
const {chromium}=createRequire(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'))('playwright');
const {rendererPath}=require('./test-static-assets.cjs');
const harness=fs.readFileSync(path.join(__dirname,'phase7-ui-harness.cjs'),'utf8');
const fakeNative=eval('('+harness.slice(harness.indexOf('const fakeNative = ')+19,harness.indexOf('// Every control')).trim().replace(/;$/,'')+')');
const types={'.html':'text/html','.js':'application/javascript','.mjs':'application/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml'};
const server=http.createServer((req,res)=>{try{const file=req.url==='/'?path.join(__dirname,'..','Axx.html'):rendererPath(req.url);res.setHeader('Content-Type',types[path.extname(file)]||'application/octet-stream');res.end(fs.readFileSync(file));}catch{res.writeHead(404);res.end();}});
(async()=>{
 await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const browser=await chromium.launch({headless:true,executablePath:process.env.AXX_TEST_CHROMIUM||undefined});
 try{
  const page=await browser.newPage({reducedMotion:'reduce',timezoneId:'America/Santo_Domingo'});page.setDefaultTimeout(15000);await page.addInitScript(fakeNative);
  await page.goto(`http://127.0.0.1:${server.address().port}`);await page.waitForFunction(()=>window.Axx?.chatWorkspace?.ready&&Axx.localReminders);
  await page.evaluate(()=>{
   window.__saved=[];window.__said=[];const original=Axx.backendRequest;
   Axx.backendRequest=async(method,p,body,...rest)=>p.includes('/nexus/reminders/')?(__saved.push([p.split('/').pop(),body]),p.endsWith('create')?{state:'succeeded'}:{reminders:[]}):original(method,p,body,...rest);
   Axx.companion.speakReply=text=>{__said.push(text);};
  });
  const tell=async(text,local)=>{const n=await page.evaluate(()=>__said.length);await page.evaluate(([text,local])=>Axx.companion.send(text,{source:'voice',local}),[text,local]);await page.waitForFunction(n=>__said.length>n,n);return page.evaluate(()=>__said.at(-1));};
  await tell('avísame en diez minutos',{type:'timer',ms:600000,kind:'timer'});
  assert.equal(await page.evaluate(()=>Axx.companion.app.store.data.timer.status),'running');
  await tell('anota que Pedro debe mil',{type:'note',text:'Pedro debe mil'});
  assert.match(await page.evaluate(()=>JSON.stringify(Axx.companion.app.store.data)),/Pedro debe mil/);
  assert.match(await tell('recuérdame el dos de enero a las siete sacar la basura',{type:'remind',text:'Sacar la basura',at:'2099-01-02T19:00'}),/Te lo recuerdo .*2 de enero.*7:00.*Sacar la basura/);
  const made=await page.evaluate(()=>__saved.find(row=>row[0]==='create')[1]);
  assert.deepEqual([made.title,made.due_iso,made.timezone,made.approved],['Sacar la basura','2099-01-02T19:00:00-04:00','America/Santo_Domingo',true]);
  assert.match(await tell('recuérdame ayer comprar pan',{type:'remind',text:'Comprar pan',at:'2020-01-02T19:00'}),/ya pasó/);
  assert.equal(await page.evaluate(()=>__saved.filter(row=>row[0]==='create').length),1);
  console.log('LIVE own tools: OK');
 }finally{await browser.close();server.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
