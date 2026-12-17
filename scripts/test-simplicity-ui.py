"""Browser contract for the PROJECT SIMPLICITY unified hub (fixture backend)."""
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.set_content('''<section id="view-ai">
      <p class="panel-description">Elige dónde...</p>
      <div class="ai-current">Modelo en uso</div>
      <div class="ai-mode-selector"></div>
      <div class="ai-subpanel" id="subpanel-local"></div>
      <div class="ai-subpanel" id="subpanel-chatgpt"></div>
      <div class="ai-subpanel" id="subpanel-api"></div>
      <button id="tab-mode-api" type="button">Por API</button>
      <details id="provider-advanced"><summary>Conexión</summary><input id="provider-name"></details>
    </section>''')
    page.evaluate("""() => {
      window.calls = [];
      const profile = {
        profile: {preference:'balanced', primary_provider:'Ollama Cloud', primary_model:'deepseek-v4.1-flash:1214',
          allowed_providers:['Ollama Cloud','Respaldo'], budget_mode:'authorized', onboarding_completed:true},
        preference: 'balanced', preference_label: 'Equilibrado',
        primary_provider: 'Ollama Cloud', primary_model: 'deepseek-v4.1-flash:1214',
        allowed_providers: ['Ollama Cloud','Respaldo'], budget_mode: 'authorized', onboarding_completed: true,
        effective_primary: {provider_name:'Ollama Cloud', model:'deepseek-v4.1-flash:1214', kind:'ollama_cloud'},
        connected: true,
        connections: [
          {name:'Ollama Cloud', kind:'ollama_cloud', model:'deepseek-v4.1-flash:1214', enabled:true, ready:true, capabilities:['text','vision','tools'], tasks:['chat','vision']},
          {name:'Respaldo', kind:'ollama_cloud', model:'kimi-k2.7-code', enabled:true, ready:true, capabilities:['text','tools'], tasks:['chat']}
        ],
        preferences: [{id:'fast',label:'Rápido'},{id:'balanced',label:'Equilibrado'},{id:'max',label:'Máxima inteligencia'},{id:'manual',label:'Manual'}],
        budget_modes: [{id:'free_only',label:'Solo rutas gratuitas o locales'},{id:'authorized',label:'También conexiones con cuota ya autorizadas'}]
      };
      let permission = {conversation_id:'c1', mode:'conversation', mode_label:'Conversación', active:false,
        scope:{scope:'conversation'}, destination:{}, pending_intent:null, capabilities:['conversación'],
        expires_at:null, expires_in:null, stop_available:false,
        modes:['conversation','assistant','autonomous']};
      const overview = () => ({profile, permissions:permission,
        acts:{total:12,enabled:12,inherited:12,overrides:0,items:[]},
        global_status:{intelligence:'Conectada'}, connected:true, onboarding_needed:false, diagnostics:[]});
      const ranking = {note:'Evidencia separada.', categories:[
        {id:'conversation',label:'Mejor para conversación',best:{provider:'Ollama Cloud',model:'deepseek-v4.1-flash:1214',reason:'tarea chat declarada',evidence_kind:'declared'}},
        {id:'magic_pen',label:'Mejor para Magic Pen',best:{provider:'Ollama Cloud',model:'deepseek-v4.1-flash:1214',reason:'3D verificado en este equipo',evidence_kind:'measured'}}
      ], entries:[{provider:'Ollama Cloud',model:'deepseek-v4.1-flash:1214',kind:'ollama_cloud',
        connection:{configured:true,enabled:true,kind:'ollama_cloud'},availability:{state:'ready_locally',ready:true},
        declared_capabilities:{input_modalities:['text','vision','tools'],tasks:['chat','vision']},
        verified_capabilities:{values:{scene_3d:'verificado'},has_verified:true},
        performance:{samples:5,avg_ms:1800,success_rate:0.8,measured:true},
        quality:{available:true,passed:15,total:15,security_gate:'PASS',measured:true},
        cost:{free_confirmed:false,billing_allowed:true,cost_evidence:'unknown'},
        recommendations:{magic_pen:{eligible:true,score:3,evidence_kind:'measured'}}}],
        evidence_sources:{model_arena:{available:true},router_performance:{available:true},capability_table:{available:true},provider_configuration:{connections:2}}};
      window.Axx = {
        isNative: () => true,
        companion: {openChat(){ window.chatOpened = true; }},
        chatWorkspace: {active:{id:'c1'}, refresh:async()=>{}, select:async()=>{}},
        backendRequest: async (method, path, body) => {
          calls.push({method,path,body});
          if (path.startsWith('/axx-api/intelligence/overview')) return overview();
          if (path === '/axx-api/intelligence/profile' && method === 'GET') return profile;
          if (path === '/axx-api/intelligence/profile' && method === 'POST') {
            Object.assign(profile, body, {profile:{...profile.profile,...body}});
            if (body.onboarding_completed) profile.onboarding_completed = true;
            return profile;
          }
          if (path === '/axx-api/intelligence/ranking') return ranking;
          if (path === '/axx-api/permission/authorize') {
            permission = {conversation_id:'c1', mode:body.mode, mode_label:body.mode==='assistant'?'Asistente activo':'Conversación',
              active:body.mode!=='conversation', scope:{scope:body.scope, applications:body.applications||[]},
              destination:body.destination||{}, pending_intent:null, capabilities:['observar aplicaciones','controlar ventanas'],
              expires_at: Math.floor(Date.now()/1000)+3600, expires_in:3600, stop_available:body.mode!=='conversation'};
            return {permission, resumed:null};
          }
          if (path === '/axx-api/permission/revoke') {
            permission = {conversation_id:'c1', mode:'conversation', mode_label:'Conversación', active:false,
              scope:{scope:'conversation'}, destination:{}, pending_intent:null, capabilities:['conversación'],
              expires_at:null, expires_in:null, stop_available:false};
            return {permission, revoked:true};
          }
          throw Error('Unexpected request ' + method + ' ' + path);
        }
      };
    }""")
    page.add_script_tag(path=str(ROOT / '1.AXX/scripts/simplicity.js'))
    page.locator('#simplicity-hub').wait_for()
    page.get_by_text('Inteligencia y asistencia').first.wait_for()
    # Legacy technical panels moved into Avanzado but still present.
    assert page.locator('#sp-advanced #subpanel-api').count() == 1
    assert page.locator('#sp-advanced #provider-name').count() == 1
    # Preference propagates through the persisted global profile.
    page.locator('[data-preference="max"]').click()
    page.wait_for_function("calls.some(c => c.path === '/axx-api/intelligence/profile' && c.body?.preference === 'max')")
    # Grouped acceptance: one click authorizes the selected assistance mode and scope.
    page.locator('[data-mode="assistant"]').click()
    page.locator('#sp-apps').fill('chrome, spotify')
    page.locator('#sp-duration').select_option('60')
    page.locator('#sp-authorize').click()
    page.wait_for_function("calls.some(c => c.path === '/axx-api/permission/authorize' && c.body?.mode === 'assistant')")
    authorize = next(c['body'] for c in page.evaluate('calls') if c['path'] == '/axx-api/permission/authorize')
    assert authorize['conversation_id'] == 'c1' and authorize['scope'] == 'desktop'
    assert authorize['applications'] == ['chrome', 'spotify'] and authorize['duration_minutes'] == 60
    assert authorize['destination']['provider_name'] == 'Ollama Cloud'
    page.get_by_role('button', name='Detener ahora').first.wait_for()
    # Revocation is one click and returns to conversation mode.
    page.get_by_role('button', name='Detener ahora').first.click()
    page.wait_for_function("calls.some(c => c.path === '/axx-api/permission/revoke')")
    page.get_by_text('Permisos revocados').wait_for()
    # Ranking is loaded on demand and separates measured vs declared evidence.
    page.locator('#sp-ranking summary').click()
    page.get_by_text('3D verificado en este equipo').wait_for()
    page.locator('.sp-ranked-entry summary').first.click()
    page.get_by_text('scene_3d: verificado').wait_for()
    page.get_by_text('3D verificado en este equipo').wait_for()
    assert page.locator('.sp-ranked-entry .sp-badge[data-kind="measured"]').count() >= 1
    browser.close()
print('PASS: PROJECT SIMPLICITY unified hub browser contract')
