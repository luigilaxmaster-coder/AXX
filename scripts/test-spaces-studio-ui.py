"""SPACES 2.0 studio on the real renderer (BROWSER_FIXTURE): views, keyboard, drag/drop effects and captures.

The backend is a recorded fixture so every asserted effect is the exact request the studio sends; no native,
installed or physical acceptance is claimed. Run: python scripts/test-spaces-studio-ui.py [--out DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import functools
import http.server
import json
import os
import socketserver
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
INIT = ("window.Axx=window.Axx||{};window.__TAURI__={core:{invoke:async(n,a)=>{const d={workWidth:innerWidth,workHeight:innerHeight,spaceLeft:900,spaceRight:540,spaceAbove:500,spaceBelow:400};"
        "if(n==='native_status')return{native:true,backendReady:false,desktop:d};if(n==='desktop_layout')return{...d,...a};return null;}},event:{listen:async()=>()=>{}}};"
        "window.chrome={webview:{postMessage(){},addEventListener(){},removeEventListener(){}}};")
FIXTURE = r"""() => {
  window.__ss = {posts: []};
  const spaces = [
    {space_id:'sp-forge', display_name:'FORGE · API de pagos', owner_act_id:'FORGE', member_act_ids:['FORGE'], space_type:'LIGHT', lifecycle_state:'READY', revision:3, active_missions:['m1'], last_activity:Date.now()-120000, occupancy:{browser_bound:false,desktop_bound:false,active_runs:1}},
    {space_id:'sp-scout', display_name:'SCOUT · Fuentes', owner_act_id:'SCOUT', member_act_ids:['SCOUT'], space_type:'BROWSER', lifecycle_state:'PAUSED', revision:1, active_missions:[], last_activity:0, occupancy:{browser_bound:false,desktop_bound:false,active_runs:0}},
    {space_id:'sp-prism', display_name:'PRISM · Interfaz', owner_act_id:'PRISM', member_act_ids:['PRISM'], space_type:'TEAM', lifecycle_state:'READY', revision:2, active_missions:[], last_activity:Date.now()-3600000, occupancy:{browser_bound:false,desktop_bound:false,active_runs:0,last_run_status:'FAILED'}}];
  window.__ss.spaces = spaces;
  const detail = {space: spaces[0], events:[{seq:2,kind:'space.lifecycle',at_ms:Date.now()-60000,data:{}},{seq:3,kind:'mission.dispatched',at_ms:Date.now()-50000,data:{}},{seq:4,kind:'mission.finished',at_ms:Date.now()-40000,data:{status:'FAILED'}}], resources:[{resource_id:'res-1',path:'C:/ensayo/spec.md',sha256:'ab12cd34ef'}],
    missions:[{mission_id:'m1',status:'RUNNING',instruction:'Implementa el cobro recurrente',team_ids:['FORGE','SENTINEL'],graph:[{task_id:'spec',act:'ATLAS',goal:'Define',depends_on:[],state:'done'},{task_id:'build',act:'FORGE',goal:'Construye',depends_on:['spec'],state:'running'},{task_id:'review',act:'SENTINEL',goal:'Revisa',depends_on:['build'],state:'waiting'},{task_id:'docs',act:'MUSE',goal:'Documenta',depends_on:['spec'],state:'running'}],artifacts:[{title:'diff'}],activity:[{act_id:'FORGE',event_type:'task.started',ts_utc:new Date().toISOString()},{act_id:'FORGE',event_type:'act.tool',verification_status:'CONFIRMED',ts_utc:new Date().toISOString()},{act_id:'FORGE',event_type:'act.tool',verification_status:'CONTRADICTED',ts_utc:new Date().toISOString()}]},
      {mission_id:'m0',status:'COMPLETED',instruction:'Revisa el contrato',team_ids:['FORGE'],artifacts:[],activity:[]}], transfers:[]};
  Axx.backendRequest = async (method, path, body) => {
    if (method === 'POST') { window.__ss.posts.push({path, body: structuredClone(body)}); }
    if (path === '/axx-api/workspaces/v1/spaces' && method === 'GET') return {spaces};
    if (path.startsWith('/axx-api/agents/v1/profiles')) return {profiles:['FORGE','SCOUT','PRISM','SENTINEL'].map(n=>({agent_id:'syndicate-'+n.toLowerCase(),name:n,role:'Especialista',enabled:true}))};
    if (path.endsWith('/members')) { const s = spaces.find(x => path.includes(x.space_id)); s.member_act_ids = body.member_act_ids; s.revision++; return {space:s}; }
    if (path === '/axx-api/workspaces/v1/spaces' && method === 'POST') { const s = {...structuredClone(spaces.find(x => x.owner_act_id === body.owner_act_id)), ...body,
      space_id:'sp-copy-' + spaces.length, lifecycle_state:'READY', revision:1, active_missions:[], occupancy:{browser_bound:false,desktop_bound:false,active_runs:0}}; spaces.push(s); return {space:s}; }
    if (path.endsWith('/lifecycle')) { const s = spaces.find(x => path.includes('/' + x.space_id + '/'));
      if (s.space_id === 'sp-forge' && body.state === 'SUSPENDED') throw Error('Control or reconcile active missions before suspending the space');
      if (body.revision !== s.revision) throw Error('Space revision conflict'); s.lifecycle_state = body.state; s.revision++; return {space:s}; }
    if (path.endsWith('/handoff')) return {resource:{resource_id:'res-2', space_id:body.target_space_id, verified_sha256:'ab12cd34ef'}};
    if (path.endsWith('/run')) return {mission:{mission_id:'m2'}};
    if (path.endsWith('/run-control')) return {ok:true};
    if (path.endsWith('/desktop-preview')) return {frame_sha256:'a'.repeat(64), png_base64:'iVBORw0KGgo='};
    if (path.endsWith('/run-correct')) return {mission_id:body.mission_id, corrected:true, receipt:{}};
    if (path === '/axx-api/chat') return {choices:[{message:{role:'assistant', content:'Vamos por las pruebas del cobro recurrente.'}}]};
    if (path.startsWith('/axx-api/workspaces/v1/cursors/frames')) return {next_seq:3, latest_seq:3, dropped:0, backpressure:false, frames:[
      {seq:1, cursor_id:'forge-run1', correlating_event_id:'exec:op1', event_type:'tool.dispatched', run_id:'r1', agent_id:'FORGE', workspace_id:'space:sp-forge', surface_type:'desktop', x:412.4, y:300, action_state:'click', ts_ms:Date.now()},
      {seq:2, cursor_id:'scout-run2', correlating_event_id:'exec:op2', event_type:'tool.dispatched', run_id:'r2', agent_id:'SCOUT', workspace_id:'space:sp-scout', surface_type:'browser', x:5, y:5, action_state:'type', ts_ms:Date.now()},
      {seq:3, cursor_id:'ghost', correlating_event_id:'', agent_id:'FORGE', workspace_id:'space:sp-forge', surface_type:'desktop', x:1, y:1, action_state:'move', ts_ms:Date.now()},
      {seq:4, cursor_id:'forge-stale', correlating_event_id:'exec:op0', event_type:'tool.dispatched', run_id:'r0', agent_id:'FORGE', workspace_id:'space:sp-forge', surface_type:'desktop', x:9, y:9, action_state:'click', ts_ms:Date.now()-120000},
      {seq:5, cursor_id:'prism-old-lease', correlating_event_id:'exec:op4', event_type:'tool.dispatched', run_id:'r4', agent_id:'PRISM', workspace_id:'space:sp-prism', fencing_token:4, surface_type:'desktop', x:10, y:10, surface_width:1024, surface_height:768, action_state:'click', ts_ms:Date.now()},
      {seq:6, cursor_id:'prism-now', correlating_event_id:'exec:op5', event_type:'tool.dispatched', run_id:'r5', agent_id:'PRISM', workspace_id:'space:sp-prism', fencing_token:5, observation_id:'a'.repeat(64), surface_type:'desktop', x:512, y:192, surface_width:1024, surface_height:768, action_state:'click', ts_ms:Date.now()}]};
    if (/\/spaces\/[^/]+$/.test(path)) return {...detail, space: spaces.find(x => path.endsWith(x.space_id)) || spaces[0]};
    return {};
  };
}"""


def check_accessibility(page):
    result = page.evaluate('''() => {
      const root=document.querySelector('#axx-spaces-studio'), canvas=document.createElement('canvas');
      canvas.width=canvas.height=1;const ctx=canvas.getContext('2d',{willReadFrequently:true});
      const rgb=s=>{ctx.clearRect(0,0,1,1);ctx.fillStyle=s;ctx.fillRect(0,0,1,1);return [...ctx.getImageData(0,0,1,1).data];};
      const blend=(f,b)=>f.slice(0,3).map((v,i)=>v*f[3]/255+b[i]*(1-f[3]/255));
      const lum=c=>c.map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4}).reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0);
      const visible=e=>e.getClientRects().length&&!e.closest('[hidden]')&&getComputedStyle(e).visibility!=='hidden';
      const targets=[...root.querySelectorAll('button')].filter(visible).map(e=>{
        const r=e.getBoundingClientRect();return {text:e.textContent.trim(),width:r.width,height:r.height};});
      const text=[...root.querySelectorAll('h1,h2,h3,.ss-sub,.ss-tab,.ss-btn,.ss-state,.ss-chip,.ss-field,.ss-status')]
        .filter(e=>visible(e)&&e.textContent.trim()&&!e.closest('button:disabled')).map(e=>{
          const ancestors=[];for(let n=e;n;n=n.parentElement)ancestors.push(n);
          let bg=[255,255,255];for(const n of ancestors.reverse())bg=blend(rgb(getComputedStyle(n).backgroundColor),bg);
          const a=lum(blend(rgb(getComputedStyle(e).color),bg)),b=lum(bg);
          return {text:e.textContent.trim().slice(0,70),ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};});
      return {targets,text};
    }''')
    assert all(t['width'] >= 44 and t['height'] >= 44 for t in result['targets']), result['targets']
    failures = [t for t in result['text'] if t['ratio'] < 4.5]
    assert not failures, failures
    return {'text_samples': len(result['text']), 'minimum_text_contrast': min(t['ratio'] for t in result['text'])}


def check_manage(page, out):
    """Card states, pin, hibernate/wake, two-step archive, duplicate and handoff all go through the real Space routes."""
    page.evaluate('() => { localStorage.removeItem("axx.spaces.pinned"); return Axx.spacesStudio.open("overview"); }')
    page.wait_for_selector('#axx-spaces-studio .ss-tile[data-space-id="sp-prism"]')
    work = page.locator('#axx-spaces-studio .ss-tile').evaluate_all('els => Object.fromEntries(els.map(e => [e.dataset.spaceId, e.dataset.work]))')
    assert work == {'sp-forge': 'active', 'sp-scout': 'paused', 'sp-prism': 'error'}, work
    assert page.locator('.ss-tile[data-space-id="sp-prism"] .ss-state').inner_text() == 'Requiere atención'
    # The fixture frame is a truncated PNG: an undecodable frame shows the Act glyph, never a broken-image icon.
    page.wait_for_selector('.ss-tile[data-space-id="sp-prism"] .ss-shot .ss-glyph')
    assert page.locator('.ss-tile[data-space-id="sp-prism"] .ss-shot > img').count() == 0
    before = page.evaluate('() => Axx.spacesStudio.state.selected')
    page.locator('.ss-tile[data-space-id="sp-prism"] .ss-pin').click()
    assert page.evaluate('() => Axx.spacesStudio.state.selected') == before, 'pinning must not open the Space'
    assert page.locator('#axx-spaces-studio .ss-tile').first.get_attribute('data-space-id') == 'sp-prism'
    assert page.locator('.ss-tile[data-space-id="sp-prism"] .ss-pin').get_attribute('aria-pressed') == 'true'
    assert page.evaluate('() => JSON.parse(localStorage.getItem("axx.spaces.pinned"))') == ['sp-prism']
    page.screenshot(path=str(out / 'overview-states-pinned-1366.png'))
    page.locator('.ss-tile[data-space-id="sp-prism"] .ss-pin').click()
    assert page.evaluate('() => JSON.parse(localStorage.getItem("axx.spaces.pinned"))') == []
    page.locator('.ss-tile[data-space-id="sp-prism"]').click()  # one tap on a Space goes into it
    assert page.evaluate('() => Axx.spacesStudio.state.view') == 'desk'
    win = page.locator('#axx-spaces-studio .axx-win[aria-label="Ventana de PRISM"]')
    win.wait_for()
    for pane in ('Chat', 'Consola', 'Archivos', 'Control', 'Escritorio', 'Actividad', 'Chat'):
        choice = win.get_by_role('button', name=pane, exact=True)
        choice.click()
        assert choice.get_attribute('aria-pressed') == 'true'
        if pane == 'Chat':
            field = win.get_by_label('Pregunta para PRISM')
            if field.input_value():
                assert field.input_value() == 'borrador'
            else:
                field.fill('borrador')
        elif pane == 'Escritorio':
            win.get_by_text('La captura no se pudo leer.', exact=True).wait_for()
            assert win.locator('img.axx-win-frame').count() == 0
            assert 'Escritorio vinculado' in win.inner_text()
    assert field.input_value() == 'borrador'
    page.screenshot(path=str(out / 'workstation-prism-1366.png'))
    page.locator('#axx-spaces-studio .ss-tab[data-view=focus]').click()
    manage = page.locator('#axx-spaces-studio .ss-manage')
    r = page.evaluate('() => __ss.spaces.find(s => s.space_id === "sp-prism").revision')
    manage.get_by_role('button', name='Hibernar').click()
    manage.get_by_role('button', name='Despertar').wait_for()
    last = page.evaluate('(k) => __ss.posts.filter(p => p.path.endsWith(k)).at(-1)', '/lifecycle')
    assert last == {'path': '/axx-api/workspaces/v1/spaces/sp-prism/lifecycle', 'body': {'state': 'SUSPENDED', 'revision': r}}, last
    manage.get_by_role('button', name='Despertar').click()
    manage.get_by_role('button', name='Hibernar').wait_for()
    assert page.evaluate('(k) => __ss.posts.filter(p => p.path.endsWith(k)).at(-1)', '/lifecycle')['body'] == {'state': 'READY', 'revision': r + 1}
    manage.get_by_role('button', name='Archivar').click()
    archived = lambda: page.evaluate('() => __ss.posts.filter(p => p.path.endsWith("/lifecycle") && p.body.state === "ARCHIVED").length')
    assert archived() == 0, 'archive must not post before confirmation'
    assert 'restaurarlo en Archivados' in page.locator('#axx-spaces-studio .ss-status').inner_text()
    manage.get_by_role('button', name='Confirmar archivo').click()
    page.wait_for_function('() => __ss.spaces.find(s => s.space_id === "sp-prism").lifecycle_state === "ARCHIVED"')
    assert page.evaluate('(k) => __ss.posts.filter(p => p.path.endsWith(k)).at(-1)', '/lifecycle')['body'] == {'state': 'ARCHIVED', 'revision': r + 2}
    page.wait_for_function('() => !document.querySelector("#axx-spaces-studio .ss-manage button")?.textContent.includes("Archivar")')
    # Restore the fixture Space so later checks see it as before.
    page.evaluate('() => { const s = __ss.spaces.find(x => x.space_id === "sp-prism"); s.lifecycle_state = "READY"; }')
    page.locator('.ss-tab[data-view=overview]').click()
    page.locator('.ss-tile[data-space-id="sp-forge"]').click()
    page.locator('.ss-tab[data-view=focus]').click()
    page.locator('#axx-spaces-studio .ss-manage').get_by_role('button', name='Hibernar').click()
    page.wait_for_function('() => document.querySelector("#axx-spaces-studio .ss-status")?.textContent.includes("Detén o concilia")')
    assert page.evaluate('() => __ss.spaces.find(s => s.space_id === "sp-forge").lifecycle_state') == 'READY'
    assert 'Trabajando' in page.locator('#axx-spaces-studio .ss-focus-title .ss-line').inner_text()  # Focus and card say the same state
    fr = page.evaluate('() => __ss.spaces.find(s => s.space_id === "sp-forge").revision')
    pick = page.get_by_role('combobox', name='Pasar spec.md a otro Space')
    assert pick.locator('option').evaluate_all('o => o.map(x => x.value)') == ['', 'sp-prism']  # only other READY Spaces
    pick.select_option('sp-prism')
    page.wait_for_function('() => document.querySelector("#axx-spaces-studio .ss-status")?.textContent.includes("huella verificada")')
    assert page.evaluate('(k) => __ss.posts.filter(p => p.path.endsWith(k)).at(-1)', '/handoff') == {'path': '/axx-api/workspaces/v1/spaces/sp-forge/handoff',
                                                       'body': {'target_space_id': 'sp-prism', 'resource_id': 'res-1', 'revision': fr}}
    page.screenshot(path=str(out / 'focus-manage-1366.png'))
    page.locator('#axx-spaces-studio .ss-manage').get_by_role('button', name='Duplicar').click()
    page.wait_for_function('() => Axx.spacesStudio.state.selected === "sp-copy-3"')
    body = page.evaluate('(k) => __ss.posts.filter(p => p.path.endsWith(k)).at(-1)', '/spaces')
    assert body['path'] == '/axx-api/workspaces/v1/spaces' and body['body']['display_name'] == 'FORGE · API de pagos · copia', body
    assert body['body']['idempotency_key'] == 'dup-sp-forge-%d' % fr and body['body']['member_act_ids'] == ['FORGE'], body
    page.evaluate('() => { __ss.spaces.pop(); return Axx.spacesStudio.open("overview"); }')
    page.keyboard.press('Escape')


def check_forms(page, out):
    """Every Act shows its own AXX form, archived Spaces go last, and a refresh keeps the reader's scroll and caret."""
    page.evaluate('''() => { Axx.spacesStudio.close(); return Axx.spacesStudio.open('overview').then(() => {
      const S = Axx.spacesStudio.state;
      // The figures belong to the answer of the backend: a refresh in the middle keeps them.
      const looks = S.acts.map((a, i) => ({...a, appearance: {form_id: [1, 3, 7, 10][i % 4], palette_id: i % 9, material_preset: 'optical_glass'}})), ask = Axx.backendRequest;
      Axx.backendRequest = async (...args) => { const r = await ask(...args); return r?.profiles ? {...r, profiles: looks} : r; };
      S.acts = looks;
      Axx.spacesStudio.render();
    }); }''')
    page.wait_for_function('''() => { const f = [...document.querySelectorAll('.ss-tile .ss-glyph > img')];
      return f.length && f.every(i => i.src.startsWith('data:image/png') && i.naturalWidth); }''')
    page.wait_for_selector('.ss-tile[data-selected="true"] canvas.axx-act-live')
    forms = page.locator('.ss-tile .ss-glyph > img').evaluate_all('els => new Set(els.map(e => e.src)).size')
    assert forms > 1, 'each Act must show a different form'
    page.screenshot(path=str(out / 'spaces-forms.png'))
    kept = page.evaluate('''() => { const S = Axx.spacesStudio.state; S.view = 'focus'; Axx.spacesStudio.render();
      const root = document.getElementById('axx-spaces-studio'), view = root.querySelector('.ss-view'), box = view.querySelector('textarea');
      box.value = 'Una misión larga'; box.dispatchEvent(new Event('input')); box.focus(); box.setSelectionRange(4, 4);
      view.style.maxHeight = '120px'; view.scrollTop = 60; const was = view.scrollTop;
      const style = document.createElement('style'); style.textContent = '#axx-spaces-studio .ss-view{max-height:120px}'; document.head.append(style);
      Axx.spacesStudio.render();
      const out = [was, root.querySelector('.ss-view').scrollTop, document.activeElement.selectionStart]; style.remove(); return out; }''')
    assert kept[0] > 0 and kept[1] == kept[0] and kept[2] == 4, kept
    page.evaluate('() => Axx.spacesStudio.close()')
    assert page.evaluate('() => Axx.actAvatar.liveHost === null'), 'closing Spaces must stop the animated Act'


def check_lifecycle(page):
    """Delayed fixture replies must not cross Space or window lifetimes."""
    page.evaluate('() => Axx.spacesStudio.open("overview")')
    page.evaluate('''() => {
      const original=Axx.backendRequest, base='/axx-api/workspaces/v1/spaces';
      window.__ssRace={original};
      Axx.backendRequest=async(m,p,b)=>{
        if(m==='GET'&&p===base+'/sp-forge') return new Promise(r=>__ssRace.resolveA=r);
        if(m==='GET'&&p===base+'/sp-scout') return {space:Axx.spacesStudio.state.spaces.find(s=>s.space_id==='sp-scout'),
          resources:[{path:'Space-B-only'}],missions:[],events:[],transfers:[]};
        if(m==='GET'&&p.endsWith('/browser-preview')) return new Promise(r=>__ssRace.resolvePreview=r);
        return original(m,p,b);
      };
    }''')
    page.wait_for_selector('#axx-spaces-studio .ss-tile')
    page.locator('.ss-tile[data-space-id="sp-forge"]').click()
    page.wait_for_function('() => typeof __ssRace.resolveA === "function"')
    page.locator('.ss-tab[data-view=overview]').click()
    page.locator('.ss-tile[data-space-id="sp-scout"]').click()
    page.wait_for_function('() => Axx.spacesStudio.state.detail?.space?.space_id === "sp-scout"')
    page.evaluate('''async () => {
      __ssRace.resolveA({space:Axx.spacesStudio.state.spaces.find(s=>s.space_id==='sp-forge'),
        resources:[{path:'Space-A-only'}],missions:[],events:[],transfers:[]});
      await Promise.resolve();await Promise.resolve();
    }''')
    assert page.evaluate('() => Axx.spacesStudio.state.detail.space.space_id') == 'sp-scout'
    assert page.evaluate('() => Axx.spacesStudio.state.detail.resources[0].path') == 'Space-B-only'
    page.locator('.ss-tab[data-view=overview]').click()
    page.evaluate('''() => {
      Axx.spacesStudio.state.spaces.find(s=>s.space_id==='sp-scout').occupancy.browser_bound=true;
      Axx.spacesStudio.render();
    }''')
    page.wait_for_function('() => typeof __ssRace.resolvePreview === "function"')
    page.evaluate('''async () => {
      Axx.spacesStudio.close(); __ssRace.resolvePreview({jpeg_base64:'fixture-not-a-real-frame'});
      await Promise.resolve();await Promise.resolve();
    }''')
    assert page.evaluate('() => Axx.spacesStudio.state.thumbs.size===0 && Axx.spacesStudio.state.detail===null')
    assert page.locator('#axx-spaces-studio img').count() == 0
    page.evaluate('''() => {
      Axx.backendRequest=async(m,p,b)=>m==='GET'&&p==='/axx-api/workspaces/v1/spaces'
        ? new Promise(r=>__ssRace.resolveList=r) : __ssRace.original(m,p,b);
      void Axx.spacesStudio.open('overview');
    }''')
    page.wait_for_function('() => typeof __ssRace.resolveList === "function"')
    page.evaluate('''async () => {
      Axx.spacesStudio.close();__ssRace.resolveList({spaces:[]});
      await Promise.resolve();await Promise.resolve();await Promise.resolve();
      Axx.backendRequest=__ssRace.original;
    }''')
    assert page.evaluate('() => !Axx.spacesStudio.state.open && Axx.spacesStudio.state.timer===0')
    assert page.locator('#axx-spaces-studio').is_hidden()


def check_design_integration(page, out):
    """The original studio DOM is inert in the Lab; saved styles survive reopening."""
    ev = page.evaluate
    ev('''async () => {
      await Axx.spacesStudio.open('overview');
      window.__ssDesign={original:Axx.backendRequest,calls:[],
        root:document.getElementById('axx-spaces-studio'),
        avatar:localStorage.getItem('axx-studio-v2'),posts:__ss.posts.length};
      Axx.backendRequest=async(m,p,b)=>{const stack=new Error().stack;if(stack.includes('spaces-studio.js'))__ssDesign.calls.push({method:m,path:p});return __ssDesign.original(m,p,b);};
      await Axx.liveUiBridge.openDesignLab();
    }''')
    page.wait_for_selector('#dl-preview-slot #view-spaces #axx-spaces-studio')
    assert ev('document.getElementById("axx-spaces-studio")===__ssDesign.root && Axx.spacesStudio.state.timer===0')
    assert page.locator('#dl-surface-list [data-feature=spaces][aria-current=page]').count() == 1
    page.locator('#axx-spaces-studio [data-view=focus]').click()
    assert ev('Axx.spacesStudio.state.view') == 'overview', 'Preview must not execute tab actions'
    page.wait_for_timeout(5100)
    assert ev('__ssDesign.calls.length===0'), ev('__ssDesign.calls')
    page.click('[data-scope=surface]')
    page.select_option('#dl-controls [data-setting=fontFamily]', 'serif')
    ev('() => Axx.designLab.selectElement(document.querySelector("#axx-spaces-studio [data-view=overview]"))')
    page.locator('#dl-controls [data-setting=fontSize]').fill('18')
    page.locator('#dl-controls [data-setting=fontSize]').dispatch_event('input')
    expected = ev('''() => ({font:getComputedStyle(__ssDesign.root).fontFamily,
      tab:getComputedStyle(__ssDesign.root.querySelector('[data-view=overview]')).fontSize})''')
    assert 'Georgia' in expected['font'] and expected['tab'] == '18px', expected
    page.screenshot(path=str(out / 'spaces-design-preview.png'))
    # Switching previews parks the same inert DOM until the Lab releases it.
    page.click('#dl-surface-list [data-feature=settings]')
    assert ev('__ssDesign.root.closest("#view-spaces")!==null && Axx.spacesStudio.state.timer===0')
    page.click('#dl-surface-list [data-feature=spaces]')
    page.click('#dl-apply')
    page.wait_for_selector('#axx-design-lab-modal', state='detached')
    assert ev('__ssDesign.root.parentElement===document.body && Axx.spacesStudio.state.timer!==0')
    assert ev('localStorage.getItem("axx-studio-v2")===__ssDesign.avatar')
    for reopen in (False, True):
        if reopen:
            ev('''() => { Axx.spacesStudio.close(); return Axx.spacesStudio.open('overview'); }''')
        actual = ev('''() => ({font:getComputedStyle(__ssDesign.root).fontFamily,
          tab:getComputedStyle(__ssDesign.root.querySelector('[data-view=overview]')).fontSize})''')
        assert actual == expected, (reopen, actual, expected)
    # A fresh renderer reads the same preference authority, not a UI cache.
    ev('() => { Axx.spacesStudio.close(); Axx.backendRequest=__ssDesign.original; }')
    page.reload(wait_until='domcontentloaded')
    page.wait_for_function('() => !!Axx.spacesStudio && !!Axx.prefs')
    ev(FIXTURE)
    ev('() => Axx.spacesStudio.open("overview")')
    page.wait_for_selector('#axx-spaces-studio .ss-tile')
    actual = ev('''() => ({font:getComputedStyle(document.getElementById('axx-spaces-studio')).fontFamily,
      tab:getComputedStyle(document.querySelector('#axx-spaces-studio [data-view=overview]')).fontSize})''')
    assert actual == expected, (actual, expected)
    page.screenshot(path=str(out / 'spaces-design-restored.png'))
    ev('() => Axx.spacesStudio.close()')


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=ROOT / 'build' / 'spaces-studio')
    parser.add_argument('--widths', type=int, nargs='+', default=[320, 360, 390, 412, 1024, 1080, 1366, 1920])
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    srv = socketserver.ThreadingTCPServer(('127.0.0.1', 0), functools.partial(type('Q', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None}), directory=str(ROOT / '1.AXX')))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    rows, errors = [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get('AXX_TEST_CHROMIUM') or None, headless=True)
            for width in args.widths:
                height = 844 if width <= 412 else 1080 if width >= 1920 else 768
                for theme in ('dark', 'light'):
                    page = browser.new_page(viewport={'width': width, 'height': height}, reduced_motion='reduce')
                    page.add_init_script(INIT)
                    page.on('pageerror', lambda e: errors.append(str(e)))
                    page.goto(f'http://127.0.0.1:{srv.server_address[1]}/Axx.html', wait_until='domcontentloaded')
                    page.wait_for_function('() => Boolean(window.Axx?.FEATURES?.length && window.Axx?.interfaceTheme)', timeout=30000)
                    if not page.evaluate("() => Boolean(window.Axx.spacesStudio)"):
                        page.add_script_tag(path=str(ROOT / '1.AXX/scripts/spaces/spaces-studio.js'))
                    page.evaluate('t => Axx.interfaceTheme.apply(t)', theme)
                    assert page.evaluate('() => document.body.dataset.uiTheme') == theme
                    assert page.evaluate('() => Axx.interfaceTheme.value') == theme
                    page.evaluate(FIXTURE)
                    page.evaluate('() => { Axx.flow.openCatalogGroup("all"); Axx.flow.render(); }')
                    assert page.locator('#flow-grid [data-tool=spaces]').count() == 1
                    # The catalog opens beside the avatar in its own native window; these widths only apply to the studio.
                    page.locator('#flow-grid [data-tool=spaces]').dispatch_event('click')
                    page.wait_for_selector('#axx-spaces-studio .ss-tile')
                    assert page.locator('#axx-spaces-studio .ss-tile').count() == 3
                    accessibility = [check_accessibility(page)]
                    targets = page.locator('#axx-spaces-studio .ss-tab, #axx-spaces-studio .ss-btn').evaluate_all('''els => els.filter(e=>e.getClientRects().length).map(e=>{
                      const r=e.getBoundingClientRect();return {text:e.textContent.trim(),width:r.width,height:r.height};})''')
                    assert all(t['width'] >= 44 and t['height'] >= 44 for t in targets), targets
                    assert page.get_by_role('dialog', name='Spaces').is_visible()
                    # The floating tabs never sit on a header action or on the title.
                    covered = page.evaluate('''() => { const t=document.querySelector('.ss-tabs').getBoundingClientRect();
                      return [...document.querySelectorAll('.ss-head-actions > *, .ss-title > *')].filter(e => { const r=e.getBoundingClientRect(); return r.right>t.left&&r.left<t.right&&r.bottom>t.top&&r.top<t.bottom; }).map(e => e.className || e.textContent); }''')
                    assert covered == [], covered
                    # Two Spaces with one name: a refresh keeps the focus on the card it was on.
                    assert page.evaluate('''() => { const [a,b]=__ss.spaces, name=b.display_name; b.display_name=a.display_name; Axx.spacesStudio.render();
                      const open=() => document.querySelector(`.ss-tile[data-space-id="${b.space_id}"] .ss-open`); open().focus(); Axx.spacesStudio.render();
                      const kept=document.activeElement===open(); b.display_name=name; Axx.spacesStudio.render(); document.activeElement.blur(); return kept; }''')
                    page.screenshot(path=str(args.out / f'overview-{theme}-{width}.png'))
                    # Drag an Act onto a Space: the fenced members request carries the current revision.
                    page.drag_and_drop('#axx-spaces-studio .ss-act[data-act="SENTINEL"]', '#axx-spaces-studio .ss-tile[data-space-id="sp-prism"]')
                    page.wait_for_function("() => __ss.posts.some(p => p.path.endsWith('/sp-prism/members'))")
                    post = page.evaluate("() => __ss.posts.find(p => p.path.endsWith('/sp-prism/members')).body")
                    assert post == {'member_act_ids': ['PRISM', 'SENTINEL'], 'revision': 2}, post
                    page.wait_for_function("() => document.querySelector('.ss-tile[data-space-id=\"sp-prism\"] .ss-members').textContent.includes('SENTINEL')")
                    page.wait_for_function('() => !Axx.spacesStudio.state.busy')
                    # Dropping who is already there says so, and a drop while another ends waits its turn instead of being lost.
                    page.drag_and_drop('#axx-spaces-studio .ss-act[data-act="SENTINEL"]', '#axx-spaces-studio .ss-tile[data-space-id="sp-prism"]')
                    page.wait_for_function("() => /SENTINEL ya está en/.test(document.querySelector('.ss-status').textContent)")
                    page.evaluate('() => { Axx.spacesStudio.state.busy = true; }')
                    page.drag_and_drop('#axx-spaces-studio .ss-act[data-act="FORGE"]', '#axx-spaces-studio .ss-tile[data-space-id="sp-prism"]')
                    page.wait_for_timeout(300)
                    assert page.evaluate("() => __ss.posts.filter(p => p.path.endsWith('/members')).length") == 1
                    page.evaluate('() => { Axx.spacesStudio.state.busy = false; }')
                    page.wait_for_function("() => __ss.posts.filter(p => p.path.endsWith('/members')).length === 2")
                    assert page.evaluate("() => __ss.posts.filter(p => p.path.endsWith('/members'))[1].body") == {'member_act_ids': ['PRISM', 'SENTINEL', 'FORGE'], 'revision': 3}
                    page.wait_for_function('() => !Axx.spacesStudio.state.busy')
                    # Keyboard: arrows move between the five views; each renders real data.
                    page.locator('#axx-spaces-studio .ss-tab[aria-selected="true"]').focus()
                    page.keyboard.press('ArrowRight')
                    assert page.locator('#axx-spaces-studio .ss-tab[aria-selected="true"]').inner_text() == 'Escritorio'
                    page.keyboard.press('ArrowRight')
                    assert page.locator('#axx-spaces-studio .ss-tab[aria-selected="true"]').inner_text() == 'En vivo'
                    page.wait_for_selector('#axx-spaces-studio .ss-activity li')
                    said = page.wait_for_function('''() => document.querySelector('#axx-spaces-studio [aria-label="Actividad real"]')?.textContent''').json_value()
                    assert all(t in said for t in ('Misión enviada al equipo', 'FORGE · Usó una herramienta', 'FORGE · Una herramienta falló', 'La misión falló')) and 'CONFIRMED' not in said and 'dispatched' not in said, said
                    assert 'Aislamiento: lógico' in page.locator('#axx-spaces-studio .ss-facts').inner_text()
                    # Only frames of this Space bound to a real tool event are shown (backend I-10 correlation).
                    page.wait_for_selector('#axx-spaces-studio .ss-cursors li[data-cursor]')
                    cursors = page.locator('#axx-spaces-studio .ss-cursors li[data-cursor]').evaluate_all('els => els.map(e => e.dataset.cursor + "|" + e.textContent)')
                    assert len(cursors) == 1 and cursors[0].startswith('forge-run1|') and 'FORGE · Clic · escritorio' in cursors[0], cursors
                    # Refresh adapts: Live with work in progress is fastest, quiet views slower, a slow backend stretches it.
                    delays = page.evaluate('''() => { const S = Axx.spacesStudio.state, d = Axx.spacesStudio.refreshDelay, view = S.view, ms = S.loadMs;
                      const out = [d()]; S.view = 'overview'; out.push(d()); S.view = view; S.loadMs = 4000; out.push(d()); S.loadMs = 9000; out.push(d()); S.loadMs = ms; return out; }''')
                    assert delays == [2000, 6000, 12000, 15000], delays
                    accessibility.append(check_accessibility(page))
                    page.screenshot(path=str(args.out / f'live-{theme}-{width}.png'))
                    page.keyboard.press('ArrowRight')
                    page.wait_for_selector('#axx-spaces-studio .ss-card')
                    assert page.locator('#axx-spaces-studio .ss-lane[aria-label="En curso"] .ss-card').count() == 1
                    assert page.locator('#axx-spaces-studio .ss-lane[aria-label="Completadas"] .ss-card').count() == 1
                    # The running card shows its real TaskGraph: waves, parallel nodes, owners, states and dependencies.
                    plan = page.locator('#axx-spaces-studio .ss-lane[aria-label="En curso"] .ss-plan .ss-wave').evaluate_all(
                        'ws => ws.map(w => [...w.querySelectorAll(".ss-node")].map(n => n.dataset.task + ":" + n.dataset.state + ":" + (n.querySelector("small")?.textContent || "")))')
                    assert plan == [['spec:done:'], ['build:running:tras ATLAS', 'docs:running:tras ATLAS'], ['review:waiting:espera a FORGE']], plan
                    assert 'en paralelo' in page.locator('#axx-spaces-studio .ss-plan .ss-wave').nth(1).inner_text()
                    assert page.locator('#axx-spaces-studio .ss-lane[aria-label="Completadas"] .ss-plan').count() == 0, 'no graph is invented for a mission without one'
                    page.locator('#axx-spaces-studio .ss-lane[aria-label="En curso"]').get_by_role('button', name='Pausar').click()
                    page.wait_for_function("() => __ss.posts.some(p => p.path.endsWith('/run-control') && p.body.action === 'pause' && p.body.mission_id === 'm1')")
                    # A running mission offers Pausar, not a no-op Reanudar; once paused it offers Reanudar.
                    assert page.locator('#axx-spaces-studio .ss-lane[aria-label="En curso"]').get_by_role('button', name='Reanudar').count() == 0
                    page.evaluate("() => { const m = Axx.spacesStudio.state.detail.missions.find(x => x.mission_id === 'm1'); m.control_request = 'pause'; Axx.spacesStudio.open('flow'); }")
                    page.wait_for_function("() => document.querySelector('#axx-spaces-studio .ss-lane[aria-label=\"En curso\"]')?.textContent.includes('Pausa solicitada')")
                    lane = page.locator('#axx-spaces-studio .ss-lane[aria-label="En curso"]')
                    assert lane.get_by_role('button', name='Reanudar').count() == 1 and lane.get_by_role('button', name='Pausar').count() == 0
                    page.evaluate("() => { delete Axx.spacesStudio.state.detail.missions.find(x => x.mission_id === 'm1').control_request; }")
                    page.screenshot(path=str(args.out / f'flow-{theme}-{width}.png'))
                    accessibility.append(check_accessibility(page))
                    page.locator('#axx-spaces-studio .ss-tab[data-view="focus"]').click()
                    # A question is a conversation with the owner Act: Space context as data, no tools, mission untouched.
                    page.get_by_role('textbox', name='Mensaje para el equipo').fill('¿Cómo va el cobro?')
                    page.keyboard.press('Control+Enter')
                    page.wait_for_selector('#axx-spaces-studio .ss-thread .ss-msg[data-role="assistant"]')
                    chat = page.evaluate("() => __ss.posts.filter(p => p.path === '/axx-api/chat').at(-1).body")
                    assert chat['act_id'] == 'syndicate-forge' and 'axx_tools' not in chat and 'tools' not in chat, chat
                    assert chat['messages'][0]['role'] == 'system' and 'Implementa el cobro recurrente' in chat['messages'][0]['content'] and 'spec.md' in chat['messages'][0]['content'], chat['messages'][0]
                    assert chat['messages'][-1] == {'role': 'user', 'content': '¿Cómo va el cobro?'}, chat['messages'][-1]
                    assert not page.evaluate("() => __ss.posts.some(p => p.path.endsWith('/run-correct'))"), 'a question must not correct the mission'
                    assert 'Vamos por las pruebas' in page.locator('#axx-spaces-studio .ss-thread').inner_text()
                    # Correcting the running mission is a separate, explicit action through the fenced endpoint.
                    page.get_by_role('textbox', name='Mensaje para el equipo').fill('Usa la API v2 del proveedor')
                    page.get_by_role('button', name='Corregir misión').click()
                    page.wait_for_function("() => __ss.posts.some(p => p.path.endsWith('/sp-forge/run-correct'))")
                    steer = page.evaluate("() => __ss.posts.find(p => p.path.endsWith('/sp-forge/run-correct')).body")
                    assert steer == {'mission_id': 'm1', 'instruction': 'Usa la API v2 del proveedor'}, steer
                    page.wait_for_function("() => document.querySelector('#axx-spaces-studio .ss-status').textContent.includes('Corrección entregada')")
                    if width == 1366 and theme == 'dark':
                        page.screenshot(path=str(args.out / 'focus-conversation-1366.png'))
                    page.get_by_role('textbox', name='Objetivo de la misión').fill('Añade pruebas al cobro recurrente')
                    page.keyboard.press('Control+Enter')
                    page.wait_for_function("() => __ss.posts.some(p => p.path.endsWith('/sp-forge/run'))")
                    run = page.evaluate("() => __ss.posts.find(p => p.path.endsWith('/sp-forge/run')).body")
                    assert run['instruction'] == 'Añade pruebas al cobro recurrente' and run['revision'] == 3, run
                    page.wait_for_function("() => document.querySelector('#axx-spaces-studio .ss-status').textContent.includes('Misión iniciada')")
                    page.screenshot(path=str(args.out / f'focus-{theme}-{width}.png'))
                    accessibility.append(check_accessibility(page))
                    overflow = page.evaluate("() => document.querySelector('#axx-spaces-studio').scrollWidth - innerWidth")
                    assert overflow <= 1, f'horizontal overflow {overflow}px at {width}'
                    page.keyboard.press('Escape')
                    assert page.locator('#axx-spaces-studio').is_hidden()
                    if width == 1366 and theme == 'dark':
                        # A bound desktop shows its real frame in Live; an unbound one never draws a fake screen.
                        page.evaluate('''() => { const s=Axx.spacesStudio.state.spaces.find(x=>x.space_id==='sp-prism');
                          s.space_type='DESKTOP'; s.occupancy.desktop_bound=true; return Axx.spacesStudio.open('live'); }''')
                        page.locator('.ss-tab[data-view=overview]').click()
                        page.locator('.ss-tile[data-space-id="sp-prism"]').click()
                        page.locator('.ss-tab[data-view=live]').click()
                        page.wait_for_selector('#axx-spaces-studio .ss-stage img[src^="data:image/png;base64,"]')
                        # Only the current lease generation is drawn, at its position in the 1024x768 guest frame.
                        page.wait_for_selector('#axx-spaces-studio .ss-frame .ss-cursor')
                        marks = page.locator('#axx-spaces-studio .ss-frame .ss-cursor').evaluate_all('els => els.map(e => [e.dataset.cursor, e.style.left, e.style.top])')
                        assert marks == [['prism-now', '50%', '25%']], marks
                        # The host overlay never redraws a Space's guest click over the AXX window.
                        assert page.locator('.axx-virtual-cursor').count() == 0, 'space frames leaked onto the host overlay'
                        # Evidence capture: a drawn 1024x768 test frame (grid + target at 512,192) shows where the mark lands.
                        page.evaluate('''() => { const c=document.createElement('canvas'); c.width=1024; c.height=768; const g=c.getContext('2d');
                          g.fillStyle='#2b3440'; g.fillRect(0,0,1024,768); g.strokeStyle='#56606e'; for(let x=0;x<=1024;x+=128){g.beginPath();g.moveTo(x,0);g.lineTo(x,768);g.stroke();}
                          for(let y=0;y<=768;y+=96){g.beginPath();g.moveTo(0,y);g.lineTo(1024,y);g.stroke();} g.strokeStyle='#ffcc00'; g.lineWidth=3; g.beginPath(); g.arc(512,192,22,0,7); g.stroke();
                          document.querySelector('#axx-spaces-studio .ss-frame img').src=c.toDataURL(); }''')
                        page.wait_for_function("() => document.querySelector('#axx-spaces-studio .ss-frame img').naturalWidth === 1024")
                        page.screenshot(path=str(args.out / 'live-desktop-cursor-1366.png'))
                        page.keyboard.press('Escape')
                        check_manage(page, args.out)
                        check_lifecycle(page)
                        check_forms(page, args.out)
                        check_design_integration(page, args.out)
                        page.evaluate('() => Axx.spacesStudio.open("focus")')
                        selected = page.evaluate('() => Axx.spacesStudio.state.selected')
                        page.get_by_role('button', name='Abrir entorno', exact=True).click()
                        try:
                            page.wait_for_function("() => Axx.notch?.getState?.().physical==='docked' && Axx.notch.getState().content==='spaces'")
                        except Exception:
                            diagnostics = page.evaluate('''() => ({notch:Axx.notch?.getState?.(),native:Axx.isNative(),
                              status:document.querySelector('#axx-spaces-studio .ss-status')?.textContent,
                              open:Axx.spacesStudio.state.open,selected:Axx.spacesStudio.state.selected,
                              portal:Axx.spacesPortal?.getState?.(),visibility:document.visibilityState})''')
                            (args.out / 'handoff-failure.json').write_text(json.dumps({**diagnostics, 'page_errors': errors}, indent=2), encoding='utf-8')
                            raise
                        assert page.locator('#axx-spaces-studio').is_hidden()
                        page.wait_for_selector('.axx-space-portal select[aria-label="Espacio y especialista"]')
                        assert page.locator('.axx-space-portal select[aria-label="Espacio y especialista"]').input_value() == selected
                    rows.append({'width': width, 'height': height, 'dpr': page.evaluate('devicePixelRatio'),
                                 'theme': theme, 'status': 'PASS', 'targets_44px': targets, 'accessibility': accessibility})
                    page.close()
            browser.close()
    finally:
        srv.shutdown(); srv.server_close()
    assert not errors, errors
    receipt = {'level': 'BROWSER_FIXTURE', 'native': False, 'rows': rows, 'page_errors': errors,
               'checks': ['four_views', 'keyboard_tabs', 'act_drag_members_fenced', 'mission_flow_lanes', 'run_control', 'focus_run_ctrl_enter', 'no_horizontal_overflow', 'escape_closes',
                          'late_reply_cannot_cross_spaces', 'closed_window_discards_preview_and_cache', 'closed_open_request_cannot_restart_polling',
                          'environment_handoff_preserves_real_space_id', 'all_button_targets_44px', 'text_contrast_4_5', 'confirmed_theme',
                          'existing_catalogue_entry', 'design_lab_original_dom_inert_no_requests', 'design_lab_releases_root_and_polling',
                          'window_and_component_preferences_survive_fresh_renderer', 'avatar_preferences_preserved', 'cursor_frames_scoped_and_event_bound', 'running_mission_steering_fenced', 'bound_desktop_real_frame',
                          'work_state_from_backend_facts', 'pin_first_local_only', 'hibernate_wake_fenced', 'archive_two_step', 'duplicate_idempotent', 'resource_handoff_verified', 'refusal_explained', 'undecodable_frame_falls_back', 'focus_matches_card_state']}
    receipt['inputs'] = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in
                        (ROOT/'1.AXX/scripts/spaces/spaces-studio.js', ROOT/'1.AXX/scripts/spaces/spaces-studio.css',
                         ROOT/'1.AXX/scripts/notch/spaces-portal.js', ROOT/'1.AXX/scripts/notch/notch-coordinator.js',
                         ROOT/'1.AXX/scripts/interface-theme.js',
                         ROOT/'1.AXX/scripts/design-lab.js', ROOT/'1.AXX/scripts/axx-live-ui-bridge.js',
                         ROOT/'1.AXX/Axx.html', Path(__file__).resolve())}
    (args.out / 'receipt.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    print(json.dumps(receipt))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
