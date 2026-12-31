"""Real expanded catalog; isolated browser/IPC fixture, never installed acceptance."""
import argparse
import hashlib
import importlib.util
import json
import functools
import os
import socketserver
import threading
import subprocess
from playwright.sync_api import sync_playwright
from pathlib import Path

spec = importlib.util.spec_from_file_location('renderer', Path(__file__).with_name('verify-personalization.py'))
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)
ROOT = renderer.ROOT
OUT = ROOT / 'build' / 'apex-catalog'


def exercise(page, port):
    errors = renderer.load_renderer(page, port)
    page.wait_for_function('() => !!Axx.flow && Axx.FEATURES.length > 20')
    if ARGS.gate not in ('all', 'visual'):
        page.evaluate('() => { Axx.flow.openCatalogGroup("all"); Axx.flow.render(); }')
        result={'rows':[], 'page_errors':errors, 'scope':'BROWSER_FIXTURE',
                'acceptance_layers':{'navigation':'BROWSER_FIXTURE','backend_effects':'NOT_RUN','native':'NOT_RUN'}}
        if ARGS.gate=='launchers': result['launchers']=check_launchers(page)
        elif ARGS.gate=='availability': result['availability_cache']=check_availability_cache(page)
        elif ARGS.gate=='fallback': result['browser_fallback']=check_browser_fallback(page.context.browser,port)
        elif ARGS.gate=='interactions': check_interactions(page)
        assert not errors, errors
        return result
    identity = page.evaluate('JSON.stringify(Axx.app.store.data.settings)')
    favorites = page.evaluate('localStorage.getItem("axx.flow.favorites")')
    appearance = page.evaluate('() => ({form: Axx.app.renderer.form, palette: Axx.app.renderer.palette})')
    protected = protected_snapshot(page)
    rows = []
    cases = [(320, 568, 1), (390, 844, 1), (1536, 864, 1)] if ARGS.baseline_head else [(1366, 768, 1), (390, 844, 1)]
    if ARGS.stage == 'after':
        cases += [(320, 568, 1), (360, 800, 1), (412, 915, 1), (1024, 768, 1.25),
                  (1920, 1080, 1.5), (1366, 768, 2), (390, 844, 2), (1536, 864, 1), (1536, 864, 1.75)]
    original_page = page
    for width, height, scale in cases:
        extra_context = None
        if scale != 1:
            extra_context = original_page.context.browser.new_context(
                viewport={'width': width, 'height': height}, device_scale_factor=scale, reduced_motion='reduce')
            page = extra_context.new_page()
            isolate_network(extra_context, port)
            errors += renderer.load_renderer(page, port)
            page.wait_for_function('() => !!Axx.flow')
        else:
            page = original_page
        page.set_viewport_size({'width': width, 'height': height})
        for theme in ('dark', 'light'):
            page.evaluate('t => Axx.interfaceTheme.apply(t)', theme)
            page.evaluate("() => { Axx.flow.nav.catalog(); Axx.flow.render(); }")
            page.wait_for_selector('#flow-library:visible')
            page.wait_for_timeout(350)
            assert page.evaluate('Axx.interfaceTheme.value') == theme
            assert page.evaluate('document.body.dataset.uiTheme') == theme
            filename = f'{ARGS.stage}-{theme}-{width}' + (f'-dpr{scale}' if scale != 1 else '') + '.png'
            page.screenshot(path=str(OUT / filename))
            inventory = page.evaluate("""() => ({
              registered: Axx.FEATURES.map(f=>({id:f.id,title:f.title,view:f.view})),
              shown:[...document.querySelectorAll('#flow-grid [data-tool]')].map(b=>b.dataset.tool),
              tabs:[...document.querySelectorAll('#flow-tabs [role=tab]')].map(b=>b.textContent.trim()),
              tabColors:[...document.querySelectorAll('#flow-tabs [role=tab]')].map(b=>({text:b.textContent.trim(),
                button:getComputedStyle(b).color,label:getComputedStyle(b.querySelector('span')).color,
                background:getComputedStyle(b).backgroundColor})),
              placement:['flow-sheet','flow-library'].map(id=>({id,inline:document.getElementById(id).style.cssText,
                position:getComputedStyle(document.getElementById(id)).position,parent:document.getElementById(id).parentElement.id})),
              box:(()=>{const r=document.querySelector('#flow-library').getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height};})()
            })""")
            if ARGS.stage == 'after':
                assert set(inventory['shown']) == {f['id'] for f in inventory['registered']}
                assert len(inventory['shown']) == len(set(inventory['shown']))
                if width <= 600:
                    assert inventory['box']['width'] >= width-26, inventory
                page.locator('#flow-back').focus()
                page.keyboard.press('Tab')
                page.keyboard.press('Shift+Tab')
                checks = page.evaluate("""() => {
                  const root=document.querySelector('#flow-library');
                  const overflow=[root,...root.querySelectorAll('button,strong,.flow-tool-description,.flow-tool-availability')]
                    .filter(n=>n.scrollWidth>n.clientWidth+2).map(n=>n.textContent.trim());
                  const tabs=[...document.querySelectorAll('#flow-tabs button')];
                  const targets=[...tabs,document.querySelector('#flow-back'),document.querySelector('#flow-collapse'),
                    ...document.querySelectorAll('#flow-grid button')];
                  const small=targets.filter(n=>{const r=n.getBoundingClientRect();return r.width<43.5||r.height<43.5;}).map(n=>n.getAttribute('aria-label'));
                  const rgba=s=>(s.match(/[\\d.]+/g)||[]).map(Number);
                  const over=(a,b)=>[0,1,2].map(i=>a[i]*(a[3]??1)+b[i]*(1-(a[3]??1)));
                  const background=n=>{const colors=[];for(let p=n;p;p=p.parentElement)colors.unshift(rgba(getComputedStyle(p).backgroundColor));
                    return colors.reduce((b,a)=>a.length>=3?over(a,b):b,[255,255,255]);};
                  const lum=a=>a.slice(0,3).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4)
                    .reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0);
                  const badContrast=[...root.querySelectorAll('h2,.flow-catalog-intro,.flow-catalog-summary,.flow-library-foot,#flow-tabs span,.flow-tool strong,.flow-tool-description,.flow-tool-availability')]
                    .filter(n=>n.checkVisibility() && n.textContent.trim()).map(n=>{const a=lum(rgba(getComputedStyle(n).color)),b=lum(background(n));return {text:n.textContent.trim(),ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};})
                    .filter(x=>x.ratio<4.5);
                  const badIconContrast=[...root.querySelectorAll('#flow-grid .flow-tool > [data-tool] > svg')]
                    .map(n=>{const fg=rgba(getComputedStyle(n).color);const bg=background(n.parentElement);
                      const a=lum([fg[0]*(fg[3]??1)+bg[0]*(1-(fg[3]??1)),fg[1]*(fg[3]??1)+bg[1]*(1-(fg[3]??1)),fg[2]*(fg[3]??1)+bg[2]*(1-(fg[3]??1))]),b=lum(bg);
                      return {text:n.closest('[data-tool]')?.getAttribute('aria-label')||'',ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};})
                    .filter(x=>x.ratio<3);
                  const availability=[...root.querySelectorAll('#flow-grid .flow-tool-availability')].map(n=>n.textContent.trim());
                  const overlaps=[...root.querySelectorAll('#flow-grid [data-tool]')].flatMap(card=>{const parts=[...card.querySelectorAll('strong,.flow-tool-description,.flow-tool-availability')].filter(n=>n.checkVisibility()&&n.textContent.trim());return parts.slice(1).filter((n,i)=>n.getBoundingClientRect().top<parts[i].getBoundingClientRect().bottom-.5).map(n=>({tool:card.dataset.tool,part:n.className,text:n.textContent.trim()}));});
                  const clipped=[...root.querySelectorAll('#flow-grid .flow-tool')].filter(card=>card.scrollHeight>card.clientHeight+2)
                    .map(card=>card.querySelector('[data-tool]')?.getAttribute('aria-label')||'');
                  const focus=document.activeElement, fc=getComputedStyle(focus), fa=lum(rgba(fc.outlineColor)),fb=lum(background(focus));
                  const focusContrast={style:fc.outlineStyle,width:parseFloat(fc.outlineWidth),ratio:(Math.max(fa,fb)+.05)/(Math.min(fa,fb)+.05)};
                  return {overflow,small,badContrast,badIconContrast,focusContrast,overlaps,missingAvailability:availability.filter(x=>!x).length,clipped};
                }""")
                assert not checks['overflow'], checks
                assert not checks['small'], checks
                assert not checks['badContrast'], checks
                assert not checks['badIconContrast'], checks
                assert checks['focusContrast']['width'] > 0 and checks['focusContrast']['style'] != 'none' and checks['focusContrast']['ratio'] >= 3, checks
                assert_availability(page)
                assert not checks['clipped'], checks
                assert not checks['overlaps'], checks
                inventory['legibility_checks'] = checks
            rows.append({'width': width, 'height': height, 'scale': scale, 'theme': theme, **inventory})
        if extra_context:
            extra_context.close()
    page = original_page
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.evaluate('JSON.stringify(Axx.app.store.data.settings)') == identity, 'Avatar settings changed'
    assert page.evaluate('localStorage.getItem("axx.flow.favorites")') == favorites, 'Quick access changed'
    assert page.evaluate('() => ({form: Axx.app.renderer.form, palette: Axx.app.renderer.palette})') == appearance, 'Avatar renderer changed'
    page.set_viewport_size({'width': 1440, 'height': 900})
    assert protected_snapshot(page) == protected, 'Avatar/radial geometry or DOM identity changed'
    (OUT / 'after-visual-progress.json').write_text(json.dumps({'rows':rows,'scope':'BROWSER_FIXTURE','avatar_radial_preserved':True}, ensure_ascii=False, indent=2), encoding='utf-8')
    launches, availability, fallback = [], {}, {}
    if ARGS.stage == 'after' and ARGS.gate == 'all':
        check_interactions(page)
        availability = check_availability_cache(page)
        launches = check_launchers(page)
        fallback = check_browser_fallback(page.context.browser, port)
    assert not errors, errors
    return {'rows': rows, 'page_errors': errors, 'avatar_settings_preserved': True,
            'radial_favorites_preserved': True, 'protected_dom_geometry': protected,
            'launchers': launches, 'availability_cache': availability, 'browser_fallback': fallback,
            'acceptance_layers': {'navigation':'BROWSER_FIXTURE', 'backend_effects':'NOT_RUN', 'native':'NOT_RUN', 'physical_dpi':'NOT_RUN'}, 'scope': 'BROWSER_FIXTURE',
            'motion': 'reduced', 'dpi': 'emulated device_scale_factor, not physical Windows DPI',
            'interaction_checks': ['search', 'escape_clear', 'title_aliases', 'search_within_category_preserves_text',
                'keyboard_tabs', 'empty_search', 'clear_refocus', 'failed_write_preserves_accesses',
                'save_restart', 'empty_restart', 'five_new_access_limit', 'category_coverage',
                'availability_labels', 'icon_contrast', 'avatar_renderer_preserved',
                'existing_notes_route'] if ARGS.stage == 'after' else []}


def check_catalog_coverage(page):
    page.evaluate("() => { Axx.flow.openCatalogGroup('all'); }")
    all_ids = set(page.locator('#flow-grid [data-tool]').evaluate_all('(nodes)=>nodes.map(n=>n.dataset.tool)'))
    assert all_ids, 'Todo must show registered functions'
    assert_availability(page)
    unresolved = page.evaluate("""() => Axx.FEATURES.filter(f => !document.getElementById('view-' + f.view)
        && !['reach','focusNow','tour','magicpen','dictation'].includes(f.id)).map(f => f.id)""")
    assert not unresolved, f'Tools without a real navigation target: {unresolved}'
    assert page.locator('#flow-tabs [aria-label]').count() >= 4
    grouped = set()
    occurrences = []
    for group in ('create', 'work', 'assist'):
        page.locator(f'#flow-tabs [data-group="{group}"]').click()
        assert page.locator('#flow-tabs [aria-selected="true"]').get_attribute('data-group') == group
        ids = set(page.locator('#flow-grid [data-tool]').evaluate_all('(nodes)=>nodes.map(n=>n.dataset.tool)'))
        assert ids, f'{group} must show functions'
        grouped |= ids
        occurrences.extend(ids)
    page.locator('#flow-tabs [data-group="all"]').click()
    assert len(occurrences) == len(set(occurrences)), 'Feature repeated across categories'
    assert grouped == all_ids, f'Category coverage differs: {sorted(all_ids - grouped)}'


def check_interactions(page):
    page.evaluate('() => { Axx.flow.openCatalogGroup("all"); Axx.flow.render(); }')
    page.locator('#flow-search').fill('Code Studio')
    assert page.locator('#flow-grid [data-tool="codestudio"]').count() == 1
    assert page.locator('#flow-grid [data-tool="codestudio"] strong').inner_text() == 'Code Studio'
    page.screenshot(path=str(OUT / 'after-mobile-code-studio.png'))
    page.locator('#flow-search').press('Escape')
    assert page.locator('#flow-search').input_value() == ''
    assert page.locator('#flow-library').is_visible()
    for query, target in (('Taller de texto', 'textstudio'), ('Preparar imágenes', 'images'),
                          ('Conversación', 'chat'), ('transcribir subtítulos', 'transcript')):
        page.locator('#flow-search').fill(query)
        assert page.locator(f'#flow-grid [data-tool="{target}"]').count() == 1, (query, target)
        page.locator('#flow-search').press('Escape')
    page.locator('#flow-tabs [data-group="all"]').focus()
    page.keyboard.press('End')
    assert page.locator('#flow-tabs [aria-selected="true"]').get_attribute('data-group') == 'assist'
    page.keyboard.press('Home')
    assert page.locator('#flow-tabs [aria-selected="true"]').get_attribute('data-group') == 'all'
    page.locator('#flow-search').fill('Code Studio')
    page.locator('#flow-tabs [data-group="work"]').click()
    assert page.locator('#flow-search').input_value() == 'Code Studio'
    assert page.locator('#flow-tabs [aria-selected="true"]').get_attribute('data-group') == 'work'
    assert page.locator('#flow-grid [data-tool="codestudio"]').count() == 0
    page.locator('#flow-tabs [data-group="all"]').click()
    assert page.locator('#flow-search').input_value() == 'Code Studio'
    assert page.locator('#flow-grid [data-tool="codestudio"]').count() == 1
    page.locator('#flow-search').fill('Live')
    assert page.locator('#flow-grid [data-tool="chat"]').count() == 1
    page.locator('#flow-search').fill('zzzz-no-such-feature')
    assert page.locator('#flow-grid [data-tool]').count() == 0
    assert page.locator('#flow-grid .flow-empty').is_visible()
    page.locator('#flow-search-clear').click()
    assert page.locator('#flow-search').evaluate('(n)=>n===document.activeElement')
    # Storage failure cannot claim to have saved or replace the existing radial.
    page.evaluate("""() => {
      window.__oldFavoriteWrite=Storage.prototype.setItem;
      Storage.prototype.setItem=function(k,v){if(k==='axx.flow.favorites')throw Error('fixture storage failure');return window.__oldFavoriteWrite.call(this,k,v);};
      window.__oldFavorites=[...Axx.flow.favorites];
    }""")
    try:
        target = page.locator('#flow-grid .flow-favorite[aria-pressed="true"]').first
        if not target.count():
            target = page.locator('#flow-grid .flow-favorite').first
        target.scroll_into_view_if_needed()
        target.click()
        assert page.evaluate('JSON.stringify(Axx.flow.favorites)===JSON.stringify(window.__oldFavorites)')
    finally:
        page.evaluate('() => { Storage.prototype.setItem=window.__oldFavoriteWrite; }')
    target = page.locator('#flow-grid .flow-favorite[aria-pressed="true"]').first
    target.scroll_into_view_if_needed()
    target.click()
    saved = page.evaluate('localStorage.getItem("axx.flow.favorites")')
    assert page.evaluate('JSON.stringify(Axx.flow.favorites)') == saved
    page.reload(wait_until='domcontentloaded')
    page.wait_for_function('() => !!Axx.flow')
    assert page.evaluate('JSON.stringify(Axx.flow.favorites)') == saved
    page.evaluate('() => { Axx.flow.nav.catalog(); Axx.flow.render(); }')
    while page.locator('#flow-grid .flow-favorite[aria-pressed="true"]').count():
        target = page.locator('#flow-grid .flow-favorite[aria-pressed="true"]').first
        target.scroll_into_view_if_needed()
        target.click()
    page.reload(wait_until='domcontentloaded')
    page.wait_for_function('() => !!Axx.flow')
    assert page.evaluate('Axx.flow.favorites') == [], 'Empty choice was overwritten on restart'
    page.evaluate('() => { Axx.flow.nav.catalog(); Axx.flow.render(); }')
    for _ in range(5):
        target = page.locator('#flow-grid .flow-favorite[aria-pressed="false"]').first
        target.scroll_into_view_if_needed()
        target.click()
    target = page.locator('#flow-grid .flow-favorite[aria-pressed="false"]').first
    target.scroll_into_view_if_needed()
    target.click()
    assert len(page.evaluate('Axx.flow.favorites')) == 5
    check_catalog_coverage(page)
    # Navigation goes to the actual existing Notes view, not a copied mock panel.
    page.locator('#flow-search').fill('Notas')
    page.locator('#flow-grid [data-tool="notes"]').click()
    page.wait_for_selector('#view-notes:visible')
    assert page.evaluate("Axx.flow.nav.tool") == 'notes'



def protected_snapshot(page):
    page.set_viewport_size({'width': 1440, 'height': 900})
    page.evaluate('() => { Axx.flow.nav.expand(); Axx.flow.render(); }')
    page.wait_for_timeout(250)
    return page.evaluate("""() => {
      const avatar=document.getElementById('avatar');
      window.__catalogAvatarNode ||= avatar;
      const describe=n=>{const r=n.getBoundingClientRect(), c=getComputedStyle(n);return {
        id:n.id, action:n.dataset.tool||n.dataset.action||null,
        box:[r.x,r.y,r.width,r.height].map(v=>Math.round(v*10)/10), transform:c.transform,
        children:[...n.children].map(x=>[x.tagName,x.id,x.className?.baseVal??x.className])};};
      return {avatarNodePreserved:window.__catalogAvatarNode===avatar,
        settings:JSON.stringify(Axx.app.store.data.settings),
        renderer:{form:Axx.app.renderer.form,palette:Axx.app.renderer.palette},
        nodes:[avatar,...document.querySelectorAll('.orbit-node')].map(describe),
        quick:[...document.querySelectorAll('#flow-fan button')].map(describe)};
    }""")


def assert_availability(page):
    rows = page.locator('#flow-grid [data-tool]').evaluate_all("""nodes=>nodes.map(n=>({
      id:n.dataset.tool,state:n.dataset.availabilityState,
      text:n.querySelector('.flow-tool-availability')?.textContent.trim(),
      visible:n.querySelector('.flow-tool-availability')?.checkVisibility()}))""")
    states = {'available','connection_required','configuration_required','permission_required',
              'windows_only','browser_only','temporarily_unavailable'}
    assert rows
    for row in rows:
        assert row['state'] in states, row
        if row['state'] == 'available':
            assert not row['visible'], row
        else:
            assert row['text'] and row['visible'], row
    return rows


def check_availability_cache(page):
    result = page.evaluate("""async () => {
      const original=Axx.backendRequest;
      let calls=0, resolve;
      Axx.backendRequest=(m,p,b)=>p==='/axx-api/agents/v1/nexus/activation/overview'
        ? (++calls,new Promise(r=>{resolve=r;})):original(m,p,b);
      try {
        const forced=Axx.phase7.loadCapabilityOverview(true);
        await Promise.resolve();
        const all=Array.from({length:47},()=>Axx.phase7.loadCapabilityOverview());
        await Promise.resolve();
        if(calls!==1)throw Error('Overview is not single-flight: '+calls);
        resolve({capabilities:[],fixture:true});
        await Promise.all([forced,...all]);
        await Promise.all(Array.from({length:47},()=>Axx.phase7.loadCapabilityOverview()));
        if(calls!==1 || !Axx.phase7.capabilityOverviewFresh)throw Error('15s cache missed');
        let rejectFailure;
        Axx.backendRequest=(m,p,b)=>p==='/axx-api/agents/v1/nexus/activation/overview'
          ? (++calls,new Promise((_,reject)=>{rejectFailure=reject;})):original(m,p,b);
        const failing=Axx.phase7.loadCapabilityOverview(true);
        await Promise.resolve();
        const waiting=Array.from({length:47},()=>Axx.phase7.loadCapabilityOverview());
        rejectFailure(Error('explicit fixture offline'));
        const settled=await Promise.allSettled([failing,...waiting]);
        if(settled.some(r=>r.status!=='fulfilled'||r.value!==null))throw Error('Concurrent cache failure leaks rejection');
        const failed=settled[0].value;
        await Promise.all(Array.from({length:47},()=>Axx.phase7.loadCapabilityOverview()));
        if(calls!==2 || failed!==null || Axx.phase7.capabilityOverview!==null)throw Error('Failure cache retried or claimed readiness');
        return {concurrent_readers:47,successful_http:1,failed_http:1,cache_ms:15000,source:'EXPLICIT_HTTP_FIXTURE'};
      } finally { Axx.backendRequest=original; }
    }""")
    page.evaluate('() => { Axx.flow.openCatalogGroup("all"); Axx.flow.render(); }')
    result['rendered'] = assert_availability(page)
    result['state_matrix'] = []
    for server_state, enabled, expected in (
        ('AVAILABLE', True, 'available'), ('CONNECT_REQUIRED', True, 'connection_required'),
        ('CONSENT_REQUIRED', True, 'permission_required'), ('ERROR', True, 'temporarily_unavailable'),
        ('NOT_CONFIGURED', True, 'configuration_required'), ('AVAILABLE', False, 'configuration_required')):
        page.evaluate('''async data => {
          const original=Axx.backendRequest;
          Axx.backendRequest=async(m,p,b)=>p==='/axx-api/agents/v1/nexus/activation/overview'
            ? {capabilities:[{id:'local_automation',state:data.state,enabled:data.enabled}]}:original(m,p,b);
          try{await Axx.phase7.loadCapabilityOverview(true);}finally{Axx.backendRequest=original;}
          // A search kept from the previous step must not hide cards from a whole-catalog availability check.
          const search=document.querySelector('#flow-search'); if(search&&search.value){search.value='';search.dispatchEvent(new Event('input',{bubbles:true}));}
          Axx.flow.openCatalogGroup('all'); Axx.flow.render();
        }''', {'state':server_state,'enabled':enabled})
        rows = assert_availability(page)
        command = next(r for r in rows if r['id']=='commands')
        assert command['state']==expected, command
        result['state_matrix'].append({'server':server_state,'enabled':enabled,'ui':command})
    result['browser_only']='NOT_APPLICABLE: no registered feature is exclusive to browser'
    return result


def prepare_launcher_fixtures(page):
    page.evaluate("""() => {
      window.__catalogEvidence={toasts:[],dialogs:[],ipc:[],backend:[],mediaAttempts:0};
      Axx.backendRequest=async(method,path,body)=>{
        __catalogEvidence.backend.push({method,path,body,fixture:true});
        if(method!=='GET')throw Error('EXPLICIT_FIXTURE: effect unavailable; no backend action performed');
        return {fixture:true,profiles:[],providers:[],flags:[],teams:[],routines:[],voices:[],items:[],capabilities:[],connections:{groups:[]}};
      };
      const toast=Axx.app.toast.bind(Axx.app);
      Axx.app.toast=(message,...args)=>{__catalogEvidence.toasts.push(String(message));return toast(message,...args);};
      const invoke=window.__TAURI__.core.invoke;
      window.__TAURI__.core.invoke=async(name,args)=>{__catalogEvidence.ipc.push({name,args});return invoke(name,args);};
      if(navigator.mediaDevices) navigator.mediaDevices.getUserMedia=async()=>{
        __catalogEvidence.mediaAttempts++;throw new DOMException('EXPLICIT_FIXTURE: microphone denied','NotAllowedError');};
      window.confirm=message=>{__catalogEvidence.dialogs.push(String(message));return false;};
    }""")


def check_launchers(page):
    page.set_viewport_size({'width': 1440, 'height': 900})
    prepare_launcher_fixtures(page)
    features = page.evaluate('() => Axx.FEATURES.map(f=>({id:f.id,title:f.title,view:f.view,availability:f.availability}))')
    # 50: Dive (the visible desktop mode of AXX LIVE) and Atmósfera each joined the catalogue as an access of their own.
    assert len(features) == len({f['id'] for f in features}) == 50, features
    assert any(f['id'] == 'spaces' and f['view'] == 'spaces' for f in features), features
    assert any(f['id'] == 'dive' and f['view'] == 'dive' for f in features), features
    if ARGS.feature:
        features=[f for f in features if f['id']==ARGS.feature]
        assert features, ARGS.feature
    results = []
    browser = page.context.browser
    port = int(page.url.split(':')[2].split('/')[0])
    for feature in features:
        context = browser.new_context(viewport={'width':1440,'height':900}, reduced_motion='reduce')
        isolate_network(context, port)
        page = context.new_page()
        route_errors = renderer.load_renderer(page, port)
        prepare_launcher_fixtures(page)
        page.evaluate("""() => {
          Axx.flow.openCatalogGroup('all'); document.getElementById('flow-search').value=''; Axx.flow.render();
          __catalogEvidence.toasts=[]; __catalogEvidence.dialogs=[];
        }""")
        target = page.locator(f'#flow-grid [data-tool="{feature["id"]}"]')
        try:
            page.wait_for_selector('#flow-library:visible')
        except Exception:
            diagnostics=page.evaluate('() => ({body:document.body.className,data:{...document.body.dataset},nav:{...Axx.flow.nav},notch:Axx.notch?.getState?.(),sheet:document.getElementById("flow-sheet").outerHTML.slice(0,700)})')
            (OUT/'launcher-setup-failure.json').write_text(json.dumps(diagnostics,default=str,indent=2),encoding='utf-8')
            page.screenshot(path=str(OUT/'launcher-setup-failure.png'))
            raise
        target.scroll_into_view_if_needed()
        state = target.get_attribute('data-availability-state')
        target.click()
        page.wait_for_timeout(250)
        observed = page.evaluate("""f => {
          const visible=s=>{const n=document.querySelector(s);return !!n&&n.checkVisibility();};
          const ordinary=visible('#view-'+f.view) && visible('#panel');
          let opened=ordinary, destination='#view-'+f.view;
          if(f.id==='acts'){opened=visible('#view-agent .axx-acts-studio');destination='#view-agent .axx-acts-studio';}
          if(f.id==='spaces'){opened=visible('#axx-spaces-studio');destination='#axx-spaces-studio';}
          if(f.id==='codestudio'){opened=visible('#view-agent .axx-code-studio');destination='#view-agent .axx-code-studio';}
          if(f.id==='magicpen'){opened=visible('#mp-desktop')&&Axx.magicPen?.isOpen?.()===true;destination='#mp-desktop + isOpen';}
          if(f.id==='music'){opened=visible('#axx-notch-shell')&&Axx.notch?.getState?.().content==='media';destination='#axx-notch-shell content=media';}
          if(f.id==='reach'){opened=visible('#reach-tray');destination='#reach-tray';}
          if(f.id==='focusNow'){opened=Axx.app.store.data.timer?.status==='running';destination='timer.status=running';}
          if(f.id==='tour'){opened=Axx.flow.nav.step===2 && visible('#flow-quick');destination='flow.nav.step=2 + #flow-quick';}
          if(f.id==='dictation'){opened=visible('#ink-review')||visible('#v13-dock')||visible('#v13-pad');destination='dictation existing controller';}
          return {opened,destination,visible_views:[...document.querySelectorAll('.panel-view')].filter(n=>n.checkVisibility()).map(n=>n.id),
            messages:[...__catalogEvidence.toasts,...__catalogEvidence.dialogs],media_attempts:__catalogEvidence.mediaAttempts,
            controller:{voiceEntered:Axx.voice13?.entered,voiceStatus:Axx.voice13?.status,selected:Axx.actions?.selected},
            dock:(()=>{const n=document.getElementById('v13-dock'),c=getComputedStyle(n),r=n.getBoundingClientRect();return {hidden:n.hidden,display:c.display,visibility:c.visibility,rect:[r.x,r.y,r.width,r.height]};})()};
        }""", feature)
        legitimate = [m for m in observed['messages'] if any(word in m.lower() for word in
                      ('requiere','permiso','autoriza','activar','habilitar','disponible','micrófono','microfono','cuenta atrás activa','conectar'))]
        verdict = 'OPENED' if observed['opened'] else 'EXPLICIT_REJECTION' if legitimate else 'FAILED'
        row = {**feature, **observed, 'availability_state':state, 'navigation':verdict,
               'backend_effect':'NOT_RUN', 'native':'NOT_RUN', 'page_errors':route_errors, 'fixture':'FAKE_IPC_HTTP_PERMISSION_DENIED'}
        results.append(row)
        # Keep the concrete partial evidence even if a real destination is missing.
        progress_name='launcher-'+ARGS.feature+'-progress.json' if ARGS.feature else 'launcher-progress.json'
        (OUT / progress_name).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
        if verdict=='FAILED': page.screenshot(path=str(OUT/f'launcher-failed-{feature["id"]}.png'))
        context.close()
    failures = [r for r in results if r['navigation']=='FAILED']
    assert not failures, json.dumps(failures, ensure_ascii=False)
    assert len(results)==(1 if ARGS.feature else 50)
    return results


def check_browser_fallback(browser, port):
    context=browser.new_context(viewport={'width':390,'height':844},reduced_motion='reduce')
    try:
        isolate_network(context, port)
        page=context.new_page()
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        # No renderer.load_renderer and no Tauri/Windows init script on this page.
        page.goto(f'http://127.0.0.1:{port}/Axx.html',wait_until='domcontentloaded')
        page.wait_for_function('() => !!window.Axx?.flow')
        assert page.evaluate('() => !window.__TAURI__ && !Axx.isNative()')
        page.evaluate('() => { Axx.flow.openCatalogGroup("all"); Axx.flow.render(); }')
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT/'fallback-probe.png'))
        diagnostics=page.evaluate('''() => ({body:document.body.className,data:{...document.body.dataset},nav:{...Axx.flow.nav},
          geometry:['flow-sheet','flow-library','flow-grid','flow-quick','flow-pill'].map(id=>{const n=document.getElementById(id),c=getComputedStyle(n),r=n.getBoundingClientRect();return {id,hidden:n.hidden,display:c.display,visibility:c.visibility,opacity:c.opacity,position:c.position,overflow:c.overflow,transform:c.transform,rect:{x:r.x,y:r.y,width:r.width,height:r.height},ancestors:[...function*(x){while(x){const c=getComputedStyle(x);yield {tag:x.tagName,id:x.id,hidden:x.hidden,display:c.display,visibility:c.visibility,opacity:c.opacity,transform:c.transform};x=x.parentElement;}}(n.parentElement)]};})})''')
        (OUT/'fallback-probe.json').write_text(json.dumps(diagnostics,default=str,indent=2),encoding='utf-8')
        page.wait_for_selector('#flow-library:visible')
        states=assert_availability(page)
        windows=[r for r in states if r['state']=='windows_only']
        assert windows, 'Browser fallback must explain Windows-only features'
        assert not errors, errors
        page.screenshot(path=str(OUT / 'after-browser-fallback-390.png'))
        return {'mode':'REAL_BROWSER_WITHOUT_NATIVE_BRIDGE','native':False,'availability':states,'page_errors':errors}
    finally:
        context.close()



def isolate_network(context, port):
    def route(request_route):
        url=request_route.request.url
        if url.startswith(f'http://127.0.0.1:{port}/axx-api/'):
            request_route.fulfill(status=200, content_type='application/json', body=json.dumps({'fixture':True,'items':[],'providers':[],'profiles':[]}))
        elif url.startswith(f'http://127.0.0.1:{port}/') or url.startswith(('data:','blob:')):
            request_route.continue_()
        else:
            request_route.abort('blockedbyclient')
    context.route('**/*', route)

def run_browser(test):
    overrides={}
    if ARGS.baseline_head:
        for name in ('Axx.html','scripts/feature-catalog.css','scripts/phase7-ui.js'):
            overrides['/'+name]=subprocess.run(['git','show',f'{ARGS.baseline_head}:1.AXX/{name}'],cwd=ROOT,check=True,capture_output=True).stdout
    class SourceBoundHandler(renderer.QuietHandler):
        def do_GET(self):
            path=self.path.split('?',1)[0]
            if path in overrides:
                payload=overrides[path]
                self.send_response(200)
                self.send_header('Content-Type',self.guess_type(path))
                self.send_header('Content-Length',str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            else:
                super().do_GET()
    handler=functools.partial(SourceBoundHandler,directory=str(ROOT/'1.AXX'))
    # The renderer requests ~100 scripts at once; the default listen backlog (5) makes Windows refuse some.
    server_class = type('Server', (socketserver.ThreadingTCPServer,), {'request_queue_size': 128})
    with server_class(('127.0.0.1',0),handler) as server:
        server.daemon_threads=True
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get('AXX_TEST_CHROMIUM') or None,headless=True)
            try:
                context=browser.new_context(viewport={'width':1440,'height':900},reduced_motion='reduce')
                isolate_network(context, server.server_address[1])
                result=test(context.new_page(),server.server_address[1])
                result.update(chromium=browser.version,native=False, baseline_head=ARGS.baseline_head,
                              baseline_blob_sha256={k:hashlib.sha256(v).hexdigest() for k,v in overrides.items()})
                return result
            finally:
                browser.close()
                server.shutdown()

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=('before', 'after'), default='after')
    parser.add_argument('--feature', help='One launcher probe; default exercises all 50')
    parser.add_argument('--gate', choices=('all','visual','launchers','availability','fallback','interactions'), default='all')
    parser.add_argument('--baseline-head', help='Serve HTML/CSS/phase7 from this Git revision; before captures only')
    ARGS = parser.parse_args()
    if ARGS.baseline_head:
        assert ARGS.stage == 'before'
        OUT = OUT / ('baseline-' + ARGS.baseline_head)
    OUT.mkdir(parents=True, exist_ok=True)
    result = run_browser(exercise)
    result['source_sha256'] = result['baseline_blob_sha256'].get('/Axx.html') or hashlib.sha256((ROOT / '1.AXX/Axx.html').read_bytes()).hexdigest()
    result['inputs'] = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in
                        ('1.AXX/Axx.html', '1.AXX/scripts/feature-catalog.css',
                         '1.AXX/scripts/transfer.js', '1.AXX/scripts/phase7-ui.js', 'scripts/test-apex-catalog.py') if (ROOT / name).exists()}
    for name in ('1.AXX/scripts/spaces/spaces-studio.js', '1.AXX/scripts/spaces/spaces-studio.css'):
        result['inputs'][name] = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
    receipt_name=f'{ARGS.stage}' + (f'-{ARGS.gate}' if ARGS.gate!='all' else '')
    (OUT / f'{receipt_name}.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({'stage': ARGS.stage, 'cases': len(result['rows']), 'page_errors': result['page_errors']}))
