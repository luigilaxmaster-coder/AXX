/** Windows only gives AXX the clicks that fall inside its registered regions; a page test clicks from the inside and never notices.
 *  Every access of the catalog is opened, free and from the Notch, and what is drawn must be inside those regions. */
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const {createRequire}=require('node:module');
const {chromium}=createRequire(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'))('playwright');
const {rendererPath}=require('./test-static-assets.cjs');
const harness=fs.readFileSync(path.join(__dirname,'phase7-ui-harness.cjs'),'utf8');
const fakeNative=eval('('+harness.slice(harness.indexOf('const fakeNative = ')+19,harness.indexOf('// Every control')).trim().replace(/;$/,'')+')');
const types={'.html':'text/html','.js':'application/javascript','.mjs':'application/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml'};
const server=http.createServer((req,res)=>{try{const file=req.url==='/'?path.join(__dirname,'..','Axx.html'):rendererPath(req.url);res.setHeader('Content-Type',types[path.extname(file)]||'application/octet-stream');fs.createReadStream(file).on('error',()=>{res.statusCode=404;res.end();}).pipe(res);}catch{res.statusCode=404;res.end();}});
const SHOTS=process.env.AXX_SHOTS;
(async()=>{
 await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const browser=await chromium.launch({headless:true,executablePath:process.env.AXX_TEST_CHROMIUM||undefined});
 try{
  const page=await browser.newPage({reducedMotion:'reduce',viewport:{width:1536,height:816}});page.setDefaultTimeout(15000);await page.addInitScript(fakeNative);
  await page.goto(`http://127.0.0.1:${server.address().port}`);await page.waitForFunction(()=>window.Axx?.chatWorkspace?.ready&&Axx.spacesStudio&&Axx.resident&&Axx.notch);
  await page.evaluate(()=>{
   const original=Axx.backendRequest,ids=['FORGE','MUSE','SCOUT','ATLAS'];
   const spaces=ids.map((id,i)=>({space_id:'s'+i,owner_act_id:id,member_act_ids:[id],display_name:id,space_type:'LIGHT',lifecycle_state:'READY',active_missions:[],resource_refs:[],last_activity:Date.now(),revision:1,occupancy:{active_runs:0}}));
   Axx.backendRequest=async(method,p,body,...rest)=>{
    if(p.endsWith('/workspaces/v1/spaces'))return{spaces,remote_hosts:[]};
    if(p.includes('/spaces/screens'))return{screens:[]};
    const one=p.match(/\/spaces\/(s\d)$/);if(one)return{space:spaces.find(s=>s.space_id===one[1]),events:[],resources:[],missions:[],transfers:[]};
    return original(method,p,body,...rest);};
   // Points of what is drawn on top, that Windows would hand to the program behind AXX.
   window.__lost=()=>{const regions=Axx.resident.interactiveRegions(),lost=new Map();
    for(let y=4;y<innerHeight;y+=12)for(let x=4;x<innerWidth;x+=12){const n=document.elementFromPoint(x,y);if(!n||n===document.body||n===document.documentElement||n.closest('#stage'))continue;
     if(regions.some(r=>x>=r.x&&x<r.x+r.width&&y>=r.y&&y<r.y+r.height))continue;
     let top=n;while(top.parentElement&&top.parentElement!==document.body)top=top.parentElement;const key='#'+(top.id||top.className)+' > '+(n.id?'#'+n.id:n.tagName+'.'+n.className);lost.set(key,(lost.get(key)||0)+1);}
    return[...lost].filter(([,n])=>n>4).sort((a,b)=>b[1]-a[1]).slice(0,4);};
  });
  const settle=()=>page.waitForTimeout(260);
  const bad=[],features=await page.evaluate(()=>Axx.FEATURES.map(f=>f.id));
  const visit=async(mode,id)=>{
   await page.evaluate(id=>{Axx.spacesStudio.close();Axx.app.closePanel?.();Axx.companion.openFeature(id);},id).catch(e=>bad.push([mode,id,String(e).slice(0,120)]));await settle();
   const lost=await page.evaluate(()=>__lost());if(lost.length)bad.push([mode,id,JSON.stringify(lost)]);
   if(SHOTS&&lost.length)await page.screenshot({path:`${SHOTS}/${mode}-${id}.png`});
  };
  for(const id of features)await visit('libre',id);
  await page.evaluate(()=>{Axx.spacesStudio.close();Axx.app.closePanel?.();Axx.notch.openSpaces();});await page.waitForFunction(()=>Axx.notch.isDocked());await settle();
  for(const id of features)await visit('notch',id);
  for(const row of bad)console.log('FUERA DE ALCANCE',...row);
  assert.equal(bad.length,0,`${bad.length} surfaces draw what cannot be clicked`);
  console.log(`Clickable surfaces: OK (${features.length} accesses, free and docked)`);
 }finally{await browser.close();server.close();}
})().catch(error=>{console.error(error.message);process.exitCode=1;});
