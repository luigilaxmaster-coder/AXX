const fs=require('node:fs'), path=require('node:path'), http=require('node:http'), assert=require('node:assert/strict');
const {requirePlaywright}=require('./test-browser-runtime.cjs');
const {chromium}=requirePlaywright();
(async()=>{
  const server=http.createServer((req,res)=>{
    let file;
    try { file = require('./test-static-assets.cjs').rendererPath(req.url === '/' ? '/Axx.html' : req.url); }
    catch { res.writeHead(400); return res.end(); }
    if (!fs.existsSync(file) || !fs.statSync(file).isFile()) { res.writeHead(404); return res.end(); }
    const mime = { '.js': 'application/javascript', '.mjs': 'application/javascript', '.css': 'text/css', '.html': 'text/html', '.json': 'application/json', '.svg': 'image/svg+xml', '.woff2': 'font/woff2' };
    res.setHeader('Content-Type', mime[path.extname(file)] || 'application/octet-stream');
    res.end(fs.readFileSync(file));
  });
  await new Promise(r=>server.listen(0,'127.0.0.1',r));
  const browser=await chromium.launch({headless:true,executablePath:process.env.AXX_TEST_CHROMIUM});
  try{
    const page=await browser.newPage({viewport:{width:1200,height:1000}}), errors=[];
    page.setDefaultTimeout(20000);
    page.on('pageerror',e=>errors.push(e.message));
    await page.addInitScript(()=>{
      window.testProviders=[];window.savedCalls=[];window.discoverCalls=[];window.candidateCalls=[];window.modelCommandRequests=[];window.probeCalls=[];
      window.__TAURI__={core:{invoke:async(name,args)=>{
        const desktop={workWidth:1920,workHeight:1080,spaceLeft:1000,spaceRight:920,spaceAbove:540,spaceBelow:540};
        if(name==='native_status')return {native:true,backendReady:false,shortcut:'Alt+Shift+A',desktop};
        if(name==='desktop_layout')return {...desktop,...args};
        if(name==='backend_request'){
          const chat={id:'providers-fixture',title:'Provider reconnection',mode:'ask',group_id:null,
            connect_id:'providers-fixture-context',memory_context_id:'providers-fixture-context',
            memory_scope:{task_id:'providers-fixture',generation:0},messages:[],context:[],links:[],draft:''};
          if(window.testChatGPT && args.path.startsWith('/axx-api/connect/')) {
            if(args.path.includes('/status'))return {executor:'ready',engine:{authenticated:true,local_connection_enabled:true,model:'fixture-chatgpt',models:['fixture-chatgpt'],inference_verified:true,state:'connected'}};
            if(args.path.endsWith('/history'))return {runs:[]};
            if(args.path.endsWith('/start')){window.connectRequests.push(args.body);return {state:'accepted'};}
            if(args.path.includes('/run?'))return {state:'completed',response:'AXX_CONNECT_OK',model:'fixture-chatgpt',events:[]};
            return {};
          }
          if(window.testChatGPT)chat.context=[{text:'SYNTHETIC_GROUP_AFTER_MODEL_CHANGE'}];
          if(args.path.startsWith('/axx-api/chat/conversations'))return args.path.includes('?')?chat:{conversations:[chat],groups:[],default_mode:'ask'};
          if(args.path==='/axx-api/chat/migrate')return {id:chat.id,created:false};
          if(args.path==='/axx-api/chat/create')return chat;
          if(args.path==='/axx-api/chat/save')return {ok:true};
          if(args.path==='/axx-api/chat/operations')return {operations:[]};
          if(window.recordModelCommands)window.modelCommandRequests.push(args.path);
          if(args.path.startsWith('/axx-api/keyless/'))return {state:'waiting',tasks:{},message:'No anonymous fixture routes'};
          if(args.path==='/axx-api/model-candidates')return window.modelCatalog || {candidates:[
            {id:'pending',provider:'gemini',model_id:'gemini-3.8-flash',tasks:['plan'],status:'pending',matched_routes:[]},
            {id:'ready',provider:'groq',model_id:'openai/gpt-oss-120b',tasks:['parameters'],status:'discovered',matched_routes:[{name:'Free fixture',gateway_model_id:'auto:fixture'}]}
          ]};
          if(args.path==='/axx-api/model-candidates/evaluate'){window.candidateCalls.push(args.body);return {passed:true,proof_mode:window.candidateProof||'simulated',latency_ms:12};}
          if(args.path==='/axx-api/model-candidates/apply'){window.candidateCalls.push({apply:args.body});return {applied:true};}
          if(args.path==='/axx-api/providers')return {providers:window.testProviders};
          if(args.path==='/axx-api/providers/discover'){window.discoverCalls.push(args.body);return {models:window.testModels || ['fixture-model','second-model']};}
          // The probe is an isolated backend route (commit cd0f681): the frontend sends only {model, provider_name}; the fixed prompt lives in the backend (backend/tests/test_memory_http.py asserts it).
          if(args.path==='/axx-api/providers/probe'){window.probeCalls.push(args.body);return {text:'AXX_API_OK',axx_router:{provider:window.wrongProbeRoute?'other':args.body.provider_name,configured_model:args.body.model}};}
          if(args.path==='/axx-api/providers/save'){
            window.savedCalls.push(args.body);
            window.testProviders=[{...args.body,kind:args.body.provider,has_key:!!args.body.api_key}];
            return {ok:true};
          }
          if(args.path==='/axx-api/status')return {provider:'fixture',details:{providers:window.testProviders.map(p=>({...p,state:p.enabled?'ready_locally':'disabled'}))}};
          if(args.path==='/axx-api/models')return {models:window.testProviders.map(p=>p.model)};
        } return null;
      }},event:{listen:async()=>()=>{}}};
    });
    await page.goto(`http://127.0.0.1:${server.address().port}`);
    await page.waitForFunction(()=>window.Axx?.resident?.firstFrame);
    await page.waitForFunction(()=>Axx.chatWorkspace?.ready);
    assert.equal(await page.evaluate(()=>Axx.emptyCompanion().prefs.selection_mode),'automatic_free');
    assert.equal(await page.evaluate(()=>Axx.decodeCompanion(JSON.stringify({version:4,prefs:{provider:'chatgpt'}})).prefs.selection_mode),'manual');
    assert.equal(await page.evaluate(()=>Axx.decodeCompanion(JSON.stringify({version:4,prefs:{provider:'none',selection_mode:'manual'}})).prefs.provider),'none');
    await page.evaluate(()=>Axx.flow.select('ai'));
    await page.locator('#sp-advanced > summary').click();
    const beforeTabs=await page.evaluate(()=>({provider:Axx.companion.data.prefs.provider,model:Axx.companion.data.prefs.model}));
    await page.locator('#tab-mode-chatgpt').click();
    await page.locator('#tab-mode-local').click();
    assert.deepEqual(await page.evaluate(()=>({provider:Axx.companion.data.prefs.provider,model:Axx.companion.data.prefs.model})),beforeTabs);
    await page.locator('#ollama-quick-find').scrollIntoViewIfNeeded();
    assert.equal(await page.locator('.provider-actions').evaluate(el=>getComputedStyle(el).position),'static');
    fs.mkdirSync('build/model-quick-start',{recursive:true});
    await page.locator('#panel').screenshot({path:'build/model-quick-start/local-dark.png'});
    const originalTheme=await page.evaluate(()=>Axx.interfaceTheme.value);
    await page.evaluate(()=>Axx.interfaceTheme.apply('light'));
    await page.locator('#panel').screenshot({path:'build/model-quick-start/local-light.png'});
    await page.evaluate(theme=>Axx.interfaceTheme.apply(theme),originalTheme);
    await page.locator('#ollama-quick-find').click();
    await page.waitForFunction(()=>document.getElementById('ollama-quick-model').options.length===3);
    await page.locator('#ollama-quick-model').selectOption('second-model');
    await page.locator('#ollama-quick-use').click();
    await page.waitForFunction(()=>document.getElementById('ollama-quick-status').textContent.includes('Modelo seleccionado'));
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.model),'second-model');
    assert.equal(await page.evaluate(()=>savedCalls.at(-1).provider),'ollama');
    await page.locator('#tab-mode-chatgpt').click();
    assert.equal(await page.locator('#subpanel-chatgpt').isVisible(),true);
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.model),'second-model');
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.provider),'bridge');
    assert.equal(await page.evaluate(()=>Axx.companion.brain.connected),true);
    await page.locator('#panel').screenshot({path:'build/model-quick-start/chatgpt-dark.png'});
    await page.locator('#tab-mode-api').click();
    assert.equal(await page.locator('#view-ai .ai-current').isVisible(),false);
    assert.equal(await page.locator('.provider-overview').evaluate(el=>el.getBoundingClientRect().height<150),true);
    assert.equal(await page.locator('#provider-saved').evaluate(el=>el.getBoundingClientRect().top<document.getElementById('panel').getBoundingClientRect().bottom),true);
    await page.locator('#panel').screenshot({path:'build/model-quick-start/other-dark.png'});
    assert.equal(await page.locator('#provider-advanced').evaluate(el=>el.open),true);
    await page.locator('#provider-kind').selectOption('groq');
    assert.equal(await page.locator('#provider-url').inputValue(),'https://api.groq.com/openai/v1');
    // Name, URL, route and sensitivity live under «Más opciones» since the simpler API panel; open it like a user would.
    await page.locator('#provider-more > summary').click();
    assert.equal(await page.locator('#provider-more').evaluate(el=>el.open),true);
    await page.locator('#provider-name').fill('My Groq');
    await page.locator('#provider-key').fill('FIXTURE-ONLY-KEY');
    await page.locator('#provider-discover').click();
    await page.waitForFunction(()=>document.getElementById('provider-model').value==='fixture-model');
    assert.equal(await page.evaluate(()=>discoverCalls.some(call=>Object.hasOwn(call,'allow_sensitive'))),false,'No discovery caller carries a sensitive-content decision');
    assert.equal(await page.locator('#provider-key').inputValue(),'FIXTURE-ONLY-KEY');
    assert.equal(await page.locator('#provider-model').evaluate(el=>el.tagName),'SELECT');
    await page.locator('#provider-model').selectOption('second-model');
    await page.locator('#provider-model').selectOption('fixture-model');
    await page.locator('#provider-billing').check();
    assert.equal(await page.locator('#provider-sensitive').isChecked(),false,'Connections start without sensitive-content permission');
    await page.locator('#provider-save').click();
    await page.waitForFunction(()=>document.getElementById('provider-status').textContent.includes('Modelo seleccionado'));
    assert.equal(await page.locator('#provider-key').inputValue(),'');
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.model),'fixture-model');
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.apiConnection),'My Groq');
    assert.equal(await page.evaluate(()=>JSON.stringify({...localStorage}).includes('FIXTURE-ONLY-KEY')),false);
    assert.equal(await page.evaluate(()=>savedCalls.at(-1).allow_sensitive),false,'Default saves explicitly deny sensitive content');
    const saveSensitive=async expected=>{const before=await page.evaluate(()=>savedCalls.length);await page.locator('#provider-save').click();await page.waitForFunction(count=>savedCalls.length>count,before);await page.waitForFunction(()=>!document.getElementById('provider-save').disabled);assert.equal(await page.evaluate(()=>savedCalls.at(-1).allow_sensitive),expected);};
    await page.evaluate(()=>{const input=document.getElementById('provider-sensitive');input.checked=true;input.dispatchEvent(new Event('change'));});
    assert.equal(await page.locator('#provider-sensitive').isChecked(),false,'Synthetic events cannot create a sensitive-content decision');
    await page.locator('#provider-sensitive').check();
    await saveSensitive(true);
    await page.locator('#provider-saved').selectOption('My Groq');
    assert.equal(await page.locator('#provider-sensitive').isChecked(),true,'An existing permission is displayed for the same saved identity');
    await page.locator('#provider-model').selectOption('__manual__');
    assert.equal(await page.locator('#provider-sensitive').isChecked(),false,'Changing model identity immediately clears inherited permission');
    await page.locator('#provider-model-manual').fill('new-fixture-model');
    await saveSensitive(false);
    await page.locator('#provider-sensitive').check();
    await saveSensitive(true);
    await page.evaluate(()=>{window.testModels=['discovered-fixture'];});
    await page.locator('#provider-discover').click();
    await page.waitForFunction(()=>document.getElementById('provider-model').value==='discovered-fixture');
    assert.equal(await page.locator('#provider-sensitive').isChecked(),false,'Discovering a replacement model immediately clears the visible old permission');
    await page.evaluate(()=>{delete window.testModels;});
    await page.locator('#provider-sensitive').check();
    await page.locator('#provider-route').evaluate(el=>{for(let node=el;node;node=node.parentElement)if(node.tagName==='DETAILS')node.open=true;});
    await page.locator('#provider-route').selectOption('direct');
    assert.equal(await page.locator('#provider-sensitive').isChecked(),false,'Route identity changes clear permission');
    await page.locator('#provider-sensitive').check();
    await page.locator('#provider-name').fill('Renamed fixture');
    assert.equal(await page.locator('#provider-sensitive').isChecked(),false,'Connection name identity changes clear permission');
    await page.locator('#provider-name').fill('My Groq');
    await page.locator('#provider-model').selectOption('__manual__');
    await page.locator('#provider-model-manual').fill('fixture-model');
    await page.locator('#provider-sensitive').check();
    await page.locator('#provider-url').fill('https://other.example/v1');
    assert.equal(await page.locator('#provider-sensitive').isChecked(),false,'Endpoint changes clear permission');
    await page.locator('#provider-url').fill('https://api.groq.com/openai/v1');
    await page.locator('#provider-sensitive').check();
    await page.evaluate(()=>{const input=document.getElementById('provider-protocol');input.value='anthropic';input.dispatchEvent(new Event('change'));});
    assert.equal(await page.locator('#provider-sensitive').isChecked(),false,'Protocol changes clear permission');
    await page.evaluate(()=>{const input=document.getElementById('provider-protocol');input.value='openai';input.dispatchEvent(new Event('change'));});
    await saveSensitive(false);
    await page.locator('#provider-probe').click();
    await page.waitForFunction(()=>document.getElementById('provider-probe-result').textContent.includes('Respuesta recibida'));
    assert.equal(await page.locator('#provider-active-state').textContent(),'Respuesta comprobada');
    const checkedModel=await page.evaluate(()=>Axx.companion.data.prefs.model);
    await page.evaluate(()=>{Axx.companion.data.prefs.model='unverified-model';document.getElementById('view-ai').dispatchEvent(new Event('change'));});
    assert.equal(await page.locator('#p7-ai-state').getAttribute('data-state'),'off','Connection evidence belongs only to the selected route signature');
    await page.evaluate(model=>{Axx.companion.data.prefs.model=model;document.getElementById('view-ai').dispatchEvent(new Event('change'));},checkedModel);
    assert.deepEqual(await page.evaluate(()=>Object.keys(probeCalls.at(-1)).sort()),['model','provider_name'],'the frontend sends no prompt: the backend owns it');
    assert.equal(await page.evaluate(()=>probeCalls.at(-1).provider_name),'My Groq');
    await page.evaluate(()=>{window.wrongProbeRoute=true;});
    await page.locator('#provider-probe').click();
    await page.waitForFunction(()=>document.getElementById('provider-probe-result').textContent.includes('no confirmó'));
    assert.equal(await page.evaluate(()=>Axx.companion.brain.inferenceVerified),false);
    await page.evaluate(()=>{window.wrongProbeRoute=false;});
    const reconnected=await page.evaluate(async()=>{
      const c=Axx.companion,chat=c.brain.chat,prefs={...c.data.prefs};c.brain.reset();
      // Exercise the supported local connection path. Native bridge requests
      // resolve their route in the backend and intentionally skip connect().
      Object.assign(c.data.prefs,{provider:'ollama',model:'fixture-model',endpoint:'http://127.0.0.1:11434',voiceRead:false});
      c.brain.chat=async()=>({text:'Respuesta tras reconectar',reason:'stop'});
      try{await Axx.Companion.prototype.send.call(c,'Explica una idea breve.');return {connected:c.brain.connected,last:c.data.messages.at(-1).text};}
      finally{c.brain.chat=chat;Object.assign(c.data.prefs,prefs);}
    });
    assert.equal(reconnected.connected,true);assert.equal(reconnected.last,'Respuesta tras reconectar');
    const cancelled=await page.evaluate(async()=>{
      const c=Axx.companion,connect=c.brain.connect,chat=c.brain.chat,prefs={...c.data.prefs};let generated=false;
      c.brain.reset();
      Object.assign(c.data.prefs,{provider:'ollama',model:'fixture-model',endpoint:'http://127.0.0.1:11434'});
      c.brain.connect=async(p,signal)=>new Promise((resolve,reject)=>signal.addEventListener('abort',()=>reject(new DOMException('Cancelado','AbortError')),{once:true}));
      c.brain.chat=async()=>{generated=true;return {text:'late'};};
      try{const pending=Axx.Companion.prototype.send.call(c,'Explica otra idea breve.');await new Promise(r=>setTimeout(r,10));c.cancelRequest();await pending;return generated;}
      finally{c.brain.connect=connect;c.brain.chat=chat;Object.assign(c.data.prefs,prefs);}
    });
    assert.equal(cancelled,false);
    const clarification=await page.evaluate(async()=>{
      const c=Axx.companion,original=Axx.backendRequest,prefs={...c.data.prefs};let captured;
      c.data.prefs.provider='chatgpt';c.data.prefs.apiConnection='old-api';
      Axx.commandLibrary.operation=null;
      Axx.backendRequest=async(method,route,body)=>{if(route==='/axx-api/learning/repair'){captured=body;return {operation_id:body.operation_id,state:'failed',steps:[],message:'Fixture only'};}return original(method,route,body);};
      try{await Axx.skillLibrary.continueTask('clarification-test','Usa esos datos');return captured;}
      finally{Axx.backendRequest=original;Object.assign(c.data.prefs,prefs);}
    });
    assert.equal(clarification.provider_name,'@codex');
    await page.locator('#provider-saved').selectOption('My Groq');
    assert.equal(await page.locator('#provider-model').inputValue(),'fixture-model');
    await page.locator('#provider-enabled').uncheck();
    await page.locator('#provider-save').click();
    await page.waitForFunction(()=>document.getElementById('provider-status').textContent.includes('Revisa'));
    assert.equal(await page.evaluate(()=>Axx.companion.brain.connected),false);
    await page.locator('#provider-kind').selectOption('anthropic');
    assert.equal(await page.locator('#provider-url').inputValue(),'https://api.anthropic.com/v1');
    assert.equal(await page.locator('#provider-billing').isChecked(),false);
    await page.locator('#provider-kind').selectOption('custom');
    assert.equal(await page.locator('#provider-protocol-row').isVisible(),true);
    await page.locator('#provider-kind').selectOption('ollama_cloud');
    assert.equal(await page.locator('#provider-url').inputValue(),'https://ollama.com/v1');
    await page.locator('#provider-discover').click();
    await page.locator('#provider-model').selectOption('second-model');
    await page.evaluate(()=>window.testModels=[]);
    await page.locator('#tab-mode-local').click();
    await page.locator('#local-advanced > summary').click();
    await page.locator('#ai-test').click();
    await page.waitForFunction(()=>document.getElementById('provider-catalog-status').textContent.includes('no tiene modelos instalados'));
    assert.equal(await page.locator('#provider-model').inputValue(),'');
    await page.locator('#model-candidates-panel summary').click();
    await page.locator('#model-candidates-refresh').click();
    const candidateCards=page.locator('#model-candidates-list article');
    await candidateCards.first().waitFor();
    assert.equal(await candidateCards.first().locator('button').isDisabled(),true);
    assert.match(await candidateCards.nth(1).textContent(),/auto:fixture/);
    await candidateCards.nth(1).locator('button').click();
    await page.waitForFunction(()=>window.candidateCalls.length===1);
    assert.equal(await candidateCards.first().locator('button').isDisabled(),true);
    assert.equal(await page.evaluate(()=>window.candidateCalls.some(c=>c.apply)),false);
    await page.evaluate(()=>window.candidateProof='actual');
    await candidateCards.nth(1).locator('button').click();
    await page.waitForFunction(()=>window.candidateCalls.some(c=>c.apply));
    assert.equal(await page.evaluate(()=>window.candidateCalls.at(-1).apply.task),'parameters');
    await page.evaluate(()=>{
      window.testProviders=[{name:'Modelo A',model:'fixture-a',enabled:true,capabilities:['text'],tasks:['chat']},{name:'Modelo B',model:'fixture-b',enabled:true,capabilities:['text'],tasks:['chat']},
        {name:'Pendiente',model:'unverified',enabled:true,candidate_only:true},{name:'Apagado',model:'disabled',enabled:false}];
      window.modelNotices=[];
      window.recordModelCommands=true;
      Axx.companion.localNotice=text=>modelNotices.push(text);
      Axx.commandLibrary.operation={operation_id:'keep-task',steps:[{state:'succeeded'}]};
      Axx.commandLibrary.learningQuestion={operation_id:'keep-task',question:'keep'};
    });
    const switchResult=await page.evaluate(()=>Axx.modelSelection.run({target:'fixture-b'}));
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.model),'fixture-b',switchResult);
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.selection_mode),'manual');
    assert.match(switchResult,/Modelo seleccionado/);
    assert.equal(await page.evaluate(()=>Axx.commandLibrary.operation.steps[0].state),'succeeded');
    assert.equal(await page.evaluate(()=>Axx.commandLibrary.learningQuestion.question),'keep');
    const listed=await page.evaluate(()=>Axx.modelSelection.run({list:true}));
    assert.match(listed,/Modelo A/);
    assert.doesNotMatch(listed,/unverified|disabled/);
    await page.evaluate(()=>Axx.modelSelection.run({target:'inexistente'}));
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.model),'fixture-b');
    await page.evaluate(()=>testProviders.push({name:'Duplicado',model:'fixture-a',enabled:true}));
    assert.match(await page.evaluate(()=>Axx.modelSelection.run({target:'fixture-a'})),/varias conexiones/);
    await page.evaluate(()=>{Axx.companion.pending=new AbortController();});
    await page.evaluate(()=>Axx.modelSelection.run({target:'Modelo A'}));
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.model),'fixture-b');
    await page.evaluate(()=>{Axx.companion.pending=null;});
    await page.evaluate(()=>Axx.modelSelection.run({target:'Modelo A'}));
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.apiConnection),'Modelo A');
    await page.evaluate(()=>{window.modelCatalog={candidates:[{model_id:'native/model',matched_routes:[{name:'Modelo B'}]}]};});
    await page.evaluate(()=>Axx.modelSelection.run({target:'native/model'}));
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.apiConnection),'Modelo B');
    await page.evaluate(()=>Axx.modelSelection.run({target:'automatico'}));
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.selection_mode),'automatic_free');
    assert.equal(await page.evaluate(()=>Axx.modelSelection.parse('explica cómo cambiar el modelo')),null);
    assert.equal(await page.evaluate(()=>modelCommandRequests.some(p=>/\/chat$|\/learning\/propose$|\/commands\/resolve$/.test(p))),false);
    await page.reload();
    await page.waitForFunction(()=>window.Axx?.resident?.firstFrame);
    assert.equal(await page.evaluate(()=>Axx.companion.data.prefs.selection_mode),'automatic_free');
    await page.evaluate(()=>Axx.flow.select('ai'));
    await page.locator('#sp-advanced > summary').click();
    await page.locator('#tab-mode-api').click();
    assert.equal(await page.locator('#provider-advanced').evaluate(el=>el.open),true);
    assert.deepEqual(errors,[]);
    await page.locator('#provider-kind').selectOption('ollama');
    // After the reload «Más opciones» starts closed again.
    await page.locator('#provider-more > summary').click();
    await page.locator('#provider-name').fill('Ollama en mi equipo');
    await page.locator('#provider-model').selectOption('__manual__');
    await page.locator('#provider-model-manual').fill('qwen3:4b');
    await page.evaluate(()=>{window.testChatGPT=true;window.connectRequests=[];window.beforeBrain=Axx.companion.brain;window.beforeChat=Axx.companion.brain.chat;});
    await page.locator('#tab-mode-chatgpt').click();
    await page.evaluate(()=>Axx.connect.refresh());
    await page.locator('#axx-connect-model').selectOption('fixture-chatgpt');
    await page.locator('#axx-connect-verify').click();
    await page.waitForFunction(()=>document.getElementById('axx-connect-status').textContent.includes('Respuesta comprobada'));
    assert.equal(await page.evaluate(()=>Axx.companion.brain===window.beforeBrain),true,'Selecting ChatGPT preserves the decorated BrainClient');
    assert.equal(await page.evaluate(()=>Axx.companion.brain.chat===window.beforeChat),true,'Memory/prompt wrappers survive model activation');
    await page.evaluate(()=>Axx.companion.brain.chat({...Axx.companion.data.prefs},[{role:'user',content:'context-preservation-check'}],undefined,()=>{}));
    assert.match(await page.evaluate(()=>window.connectRequests.at(-1).message),/SYNTHETIC_GROUP_AFTER_MODEL_CHANGE/,'Group context still reaches the selected provider');
    console.log('PASS: provider presets, discovery, explicit sensitive permission, identity changes without inherited consent, save, protected credentials, edit/disable, candidate pending states and real-only evaluation activation');
  }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
