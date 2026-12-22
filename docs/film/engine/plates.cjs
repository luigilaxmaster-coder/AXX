/* AXX_VENDOR may point to a prepared 1.AXX/scripts/vendor folder when this checkout has no Monaco build. */
/* Captures the real Axx interface (isolated Chromium, no profile, no network, example data) as 2x plates.
 * AXX_LANG=en labels the photographed panels in English with en.json (the product ships in Spanish) and uses English example data.
 * Usage: node docs/film/engine/plates.cjs [outDir] [uso|featureId,featureId] [shard/shards] [estado,estado] */
const fs=require('node:fs'),path=require('node:path'),http=require('node:http');
const {browserType,root,film}=require('./server.cjs');
const EN=process.env.AXX_LANG==='en',L=(es,en)=>EN?en:es,labels=EN?JSON.parse(fs.readFileSync(path.join(film,'en.json'),'utf8')):{},missing=new Set();
const out=path.resolve(process.argv[2]||path.join(film,'plates')),only=(process.argv[3]||'').split(',').filter(Boolean),[shard,shards]=(process.argv[4]||'0/1').split('/').map(Number);
const {rendererPath}=require(path.join(root,'1.AXX/scripts/test-static-assets.cjs'));
const mime={'.js':'application/javascript','.css':'text/css','.png':'image/png','.html':'text/html'};
const server=http.createServer((q,r)=>{const u=q.url.split('?')[0];let f=rendererPath(u==='/'?'/Axx.html':u);if(!fs.existsSync(f)&&process.env.AXX_VENDOR&&u.startsWith('/scripts/vendor/'))f=path.join(process.env.AXX_VENDOR,path.relative(rendererPath('/scripts/vendor'),f));if(!fs.existsSync(f))return r.writeHead(404).end();r.setHeader('Content-Type',mime[path.extname(f)]||'application/octet-stream');fs.createReadStream(f).pipe(r);});
function host(EN){
  const L=(es,en)=>EN?en:es;
  const code=EN?'from pathlib import Path\n\n\ndef summary(folder: Path) -> str:\n    """Count the Python files in a project."""\n    files = sorted(folder.glob("*.py"))\n    return f"{len(files)} files"\n\n\nif __name__ == "__main__":\n    print(summary(Path.cwd()))\n':'from pathlib import Path\n\n\ndef resumen(carpeta: Path) -> str:\n    """Cuenta los archivos Python de un proyecto."""\n    archivos = sorted(carpeta.glob("*.py"))\n    return f"{len(archivos)} archivos"\n\n\nif __name__ == "__main__":\n    print(resumen(Path.cwd()))\n';
  window.filmMedia={available:true,audioAvailable:true,currentId:'t',sessions:[]};
  const d={width:1920,height:1080,workWidth:1920,workHeight:1080,spaceLeft:960,spaceRight:960,spaceAbove:0,spaceBelow:1080,displayId:'d',scaleFactor:1};
  window.__TAURI__={core:{invoke:async(c,a={})=>{
    if(c==='native_status')return{native:true,backendReady:true,alwaysOnTop:true,desktop:d};
    if(c==='desktop_layout')return{...d,...a,ready:true};
    if(c==='hit_map')return{accepted:true,epoch:a.map?.epoch,revision:a.map?.revision};
    if(c==='notch_monitors')return[{id:'d',primary:true,workWidth:1920,workHeight:1080,workX:0,workY:0,scaleFactor:1}];
    if(c==='system_media_status')return structuredClone({...filmMedia,updatedAt:Date.now()});
    if(c!=='backend_request')return null;
    const p=a.path,has=s=>p.includes(s);
    if(has('/session/start'))throw Error('La captura nunca envía mensajes');
    if(has('/agents/v1/flags'))return{flags:[{flag_id:'code_studio_v1',enabled:true,revision:1}]};
    if(has('/code/v1/projects/register'))return window.filmProject={project_id:a.body.project_id,project_root:L('C:/Ejemplo/Proyecto','C:/Example/Project'),project_root_ref:L('C:/Ejemplo/Proyecto','C:/Example/Project')};
    if(has('/code/v1/projects'))return{projects:window.filmProject?[filmProject]:[]};
    if(has('/code/v1/directory'))return{entries:[{name:L('resumen.py','summary.py'),path:L('resumen.py','summary.py'),directory:false},{name:'README.md',path:'README.md',directory:false}]};
    if(has('/code/v1/drafts'))return{drafts:[],content:null,revision:0};
    if(has('/code/v1/file-transactions'))return{transactions:[]};
    if(has('/code/v1/documents/read')){const h=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(code));return{project_id:filmProject.project_id,path:a.body.path,content:code,sha256:[...new Uint8Array(h)].map(n=>n.toString(16).padStart(2,'0')).join(''),encoding:'utf-8',line_ending:'LF',read_only_degraded:false};}
    if(has('/sessions'))return{available:true,sessions:[{id:'c1',project:L('C:/Ejemplo/Proyecto','C:/Example/Project'),title:L('Pulir la interfaz · Ejemplo','Interface polish · Example'),active:false}]};
    if(has('/subscriptions'))return{available:false,windows:[],plan:null,reason:L('El uso aparece cuando tu proveedor lo publica.','Usage appears when your provider exposes it.')};
    if(has('/ui/claim'))return{tasks:[]};
    if(has('/agents/v1/'))return{profiles:[],agents:[],models:[],events:[],capabilities:[],items:[]};
    return{};
  }},event:{listen:async()=>()=>{}}};
}
(async()=>{
  fs.mkdirSync(out,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));const base=`http://127.0.0.1:${server.address().port}`;
  const b=await browserType().launch({headless:true,channel:'chrome'});
  try{
    const p=await b.newPage({viewport:{width:1920,height:1080},deviceScaleFactor:2});
    await p.route('**/*',r=>r.request().url().startsWith(base)?r.continue():r.abort());await p.addInitScript(host,EN);await p.goto(base);await p.waitForFunction(()=>window.Axx?.notch&&Axx.companion);
    await p.evaluate(()=>{Axx.interfaceTheme?.apply('dark');Axx.notch.setPreferences({enabled:false});Axx.companion.app.renderer.setHidden(true);});
    // Only the surface being photographed may paint; everything behind it stays transparent.
    await p.addStyleTag({content:'html,body{background:transparent!important}body>*:not(#panel):not(#flow-sheet):not(script):not(style){visibility:hidden!important}*{caret-color:transparent!important;animation:none!important;transition:none!important}#panel{position:fixed!important;left:60px!important;top:40px!important;right:auto!important;bottom:auto!important;transform:none!important;translate:none!important;scale:1!important;visibility:visible!important}'});
    // English labels exist only while the shutter is open; the original text goes back afterwards.
    const label=async()=>{if(EN)for(const s of await p.evaluate(m=>{const un=[],back=window.filmBack=[],tr=(v,q)=>{const k=v.trim();if(!k)return null;if(typeof m[k]==='string')return v.replace(k,()=>m[k]);for(const[a,b]of m['~'])if(new RegExp(a).test(k))return v.replace(k,k.replace(new RegExp(a),b));if(/[a-záéíóúñ]{3}/i.test(k)&&!Object.values(m).includes(k)&&q!==false)un.push(k);return null;};
      const run=()=>{const vis=n=>n&&getComputedStyle(n).visibility!=='hidden'&&n.getClientRects().length;const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);for(let n;n=w.nextNode();){const e=n.parentElement;if(!e||/SCRIPT|STYLE|TEXTAREA/.test(e.tagName)||e.closest('.monaco-editor')||!vis(e.tagName==='OPTION'?e.parentElement:e))continue;const b=e.getBoundingClientRect(),c=(e.closest('#panel')||document.body).getBoundingClientRect(),v=tr(n.data,b.top<Math.min(c.bottom,1040)&&b.bottom>0&&b.left<1920);if(v!=null){back.push([n,'data',n.data]);n.data=v;}}
      for(const e of document.querySelectorAll('[placeholder]'))if(vis(e)){const v=tr(e.placeholder);if(v!=null){back.push([e,'placeholder',e.placeholder]);e.placeholder=v;}}};run();(window.filmWatch=new MutationObserver(run)).observe(document.body,{childList:true,subtree:true,characterData:true});return un;},labels))missing.add(s);};
    const unlabel=()=>EN?p.evaluate(()=>{filmWatch.disconnect();for(const[n,k,v]of window.filmBack.reverse())n[k]=v;}):0;
    const shoot=async(name,sel='#panel',pad=0)=>{await label();const q=await p.evaluate(s=>{const r=document.querySelector(s).getBoundingClientRect();return[r.x,r.y,r.width,r.height]},sel);await p.screenshot({path:path.join(out,name+'.png'),clip:{x:q[0]-pad,y:q[1]-pad,width:q[2]+pad*2,height:Math.min(q[3]+pad*2,1040)},omitBackground:true,timeout:9000});await unlabel();console.log(name,q.slice(2).map(Math.round).join('x'));};
    const show=async id=>{await p.evaluate(i=>Axx.companion.openFeature(i),id);await p.waitForTimeout(350);};
    const press=(sel,text)=>p.evaluate(([s,t])=>{const n=[...document.querySelectorAll(s)].find(n=>!t||n.textContent.trim().startsWith(t));if(!n)throw new Error('Falta '+s+' '+(t||''));n.click()},[sel,text]);
    const type=(sel,v)=>p.evaluate(([s,v])=>{const n=document.querySelector(s);n.value=v;n.dispatchEvent(new Event('input',{bubbles:true}));n.dispatchEvent(new Event('change',{bubbles:true}))},[sel,v]);
    /* Panels in use. Every result shown is computed by Axx's own local functions. */
    const live={
      async notas(){await show('notes');await type('#note-title',L('Idea para el sábado','Idea for Saturday'));await type('#note-text',L('Grabar el amanecer desde la azotea.\nLlevar el trípode pequeño y dos baterías.\n\nMúsica: solo el viento.','Film the sunrise from the rooftop.\nBring the small tripod and two batteries.\n\nMusic: just the wind.'));await shoot('u-notas');},
      async tareas(){await show('todos');for(const x of L(['Cargar las baterías','Revisar el guion','Subir el corte final'],['Charge the batteries','Review the script','Upload the final cut'])){await type('#todo-input',x);await press('#view-todos .primary','Añadir');await p.waitForTimeout(120);}await shoot('u-tareas-0');for(const i of [0,1]){await p.evaluate(i=>{const n=document.querySelectorAll('#view-todos input[type=checkbox]')[i];n?.click()},i);await p.waitForTimeout(150);await shoot('u-tareas-'+(i+1));}},
      async calculadora(){await show('calculator');await type('#calc-input','(1250 * 18%) + 340');await press('#view-calculator .primary','Calcular');await p.waitForTimeout(150);await shoot('u-calculadora');},
      async temporizador(){await show('timer');await press('#t19-primary');await p.waitForTimeout(1300);await shoot('u-temporizador');await p.evaluate(()=>Axx.companion.app.store.data.timer=null);},
      async texto(){await show('textstudio');await type('#textstudio-input',L('naranja\nmanzana\nuva\nmanzana\ncereza\nuva','orange\napple\ngrape\napple\ncherry\ngrape'));await shoot('u-texto-0');await press('#view-textstudio button','Quitar líneas');await p.waitForTimeout(120);await press('#view-textstudio button','Ordenar líneas');await p.waitForTimeout(150);await shoot('u-texto-1');},
      async dictado(){await show('dictation');if(EN)await p.evaluate(()=>{for(const s of document.querySelectorAll('#view-dictation select')){const o=[...s.options].find(o=>o.text==='English');if(o){s.value=o.value;s.dispatchEvent(new Event('change',{bubbles:true}));}}});const x=L('Recuérdame llamar a Marta mañana, y dile que el corte final ya está listo.','Remind me to call Marta tomorrow, and tell her the final cut is already done.').split(' ');for(const[i,n]of[3,6,10,x.length].entries()){await type('#dictation-pad',x.slice(0,n).join(' '));await shoot('u-dictado-'+i);}},
      async lector(){await show('reader');await type('#reader-source',L('El mar estaba en calma. A lo lejos, una luz encendía y apagaba la costa, como si alguien respirara allí.','The sea was calm. Far away, a light switched the coast on and off, as if someone were breathing there.'));await shoot('u-lector');},
      async traductor(){await show('translation');if(EN)await press('#view-translation button','⇄');await type('#translation-source',L('Nos vemos al amanecer.','See you at sunrise.'));await shoot('u-traductor');},
      async chat(){await show('chat');await p.waitForTimeout(500);await shoot('u-chat-0');await type('#chat-input',L('Ordena mis notas del viaje y prepárame una lista','Sort my travel notes and make me a list'));await shoot('u-chat-1');},
      async codigo(){await show('codestudio');await p.waitForSelector('.monaco-editor',{timeout:20000});await p.evaluate(v=>{document.querySelector('[data-code="root"]').value=v;document.querySelector('[data-code="project-form"]').requestSubmit()},L('C:/Ejemplo/Proyecto','C:/Example/Project'));await p.waitForTimeout(700);await p.evaluate(f=>Axx.codeStudio.openFile(f),L('resumen.py','summary.py'));await p.waitForTimeout(1200);await shoot('u-codigo');},
      async catalogo(){await p.addStyleTag({content:'#flow-sheet{visibility:visible!important}#panel{display:none!important}'});for(const f of ['create','work','connect']){await p.evaluate(f=>{Axx.flow.nav.catalog(f);Axx.flow.render()},f);await p.waitForTimeout(350);await shoot('u-catalogo-'+f,'#flow-sheet');}},
      async lapiz(){await p.evaluate(()=>document.getElementById('panel').style.setProperty('display','none','important'));await p.addStyleTag({content:'#mp-toolbar,#mp-toolbar *{visibility:visible!important}#mp-toolbar{width:max-content!important;opacity:1!important;position:fixed!important;left:80px!important;top:80px!important;transform:none!important;display:block!important}'});await p.evaluate(()=>{const n=document.getElementById('mp-toolbar');n.hidden=false;document.getElementById('mp-desktop')?.remove();const d=document.createElement('div');d.id='mp-desktop';d.style.cssText='visibility:visible;position:fixed;inset:0;background:none';d.innerHTML='<section id="view-magicpen"></section>';d.firstChild.append(n);document.body.append(d)});await p.waitForTimeout(250);await shoot('u-lapiz','#mp-toolbar',6);},
      async notch(){await p.evaluate(()=>document.getElementById('panel').style.setProperty('display','none','important'));await p.addStyleTag({content:'#axx-notch-root,#axx-notch-root *{visibility:visible!important}'});await p.evaluate(EN=>{const L=(es,en)=>EN?en:es;filmMedia.sessions=[{id:'t',app:L('Reproductor de ejemplo','Example player'),title:L('Luz de costa','Coastal light'),artist:L('Ejemplo','Example'),playing:true,canPlay:true,canPause:true,canPrevious:true,canNext:true,canSeek:true,time:74,duration:240}];Axx.notch.setPreferences({enabled:true,idleFadeEnabled:false,motionIntensity:'none',material:'solid',surfaceTheme:'graphite',expandedScalePercent:100});Axx.notch.dockNow();},EN);await p.waitForTimeout(900);await p.evaluate(()=>Axx.nativeMusic?.refresh());await p.waitForTimeout(400);
        await p.waitForFunction(()=>Axx.notch.getState().physical==='docked');await p.waitForTimeout(500);const snap=async n=>{await label();await p.screenshot({path:path.join(out,n+'.png'),clip:{x:510,y:0,width:900,height:800},omitBackground:true});await unlabel();};await snap('u-notch-0');
        await p.mouse.move(960,14);await p.waitForTimeout(900);await snap('u-notch-1');await p.locator('#notch-expand-btn').click({timeout:4000});await p.waitForTimeout(1300);await snap('u-notch-2');for(const [c,n] of [['media','u-musica'],['chat','u-directo']]){await p.evaluate(c=>Axx.notch.dispatch({type:'SET_CONTENT_MODE',content:c,size:'expanded'}),c);await p.waitForTimeout(900);if(c==='chat')await p.locator('#notch-chat-input').fill(L('Añade navegación por teclado a la vista de resultados.','Add keyboard navigation to the results view.'));await snap(n);}console.log('notch',JSON.stringify(await p.evaluate(()=>Axx.notch.getState())).slice(0,300));},
    };
    if(process.argv[3]==='uso'){const names=process.argv[5]?process.argv[5].split(','):Object.keys(live).filter((_,n)=>n%shards===shard);for(const n of names)try{await live[n]();}catch(e){console.log(n,'FALLO',e.message.split('\n')[0]);}}
    else{const ids=(await p.evaluate(()=>[...new Set(Axx.FEATURES.map(f=>f.id))])).filter((i,n)=>(!only.length||only.includes(i))&&n%shards===shard);for(const id of ids)try{await show(id);await shoot(id);}catch(e){console.log(id,'FALLO',e.message.split('\n')[0]);}}
  if(missing.size)console.log('SIN TRADUCIR '+JSON.stringify([...missing]));}finally{await b.close();server.close();}
})().catch(e=>{console.error(e);process.exit(1)});
