"""SPACES 2.0 studio on the real renderer (BROWSER_FIXTURE): views, keyboard, drag/drop effects and captures.

The backend is a recorded fixture so every asserted effect is the exact request the studio sends; no native,
installed or physical acceptance is claimed. Run: python scripts/test-spaces-studio-ui.py [--out DIR]
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import socketserver
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
INIT = ("window.Axx=window.Axx||{};window.__TAURI__={core:{invoke:async(n,a)=>{const d={workWidth:1440,workHeight:900,spaceLeft:900,spaceRight:540,spaceAbove:500,spaceBelow:400};"
        "if(n==='native_status')return{native:true,backendReady:false,desktop:d};if(n==='desktop_layout')return{...d,...a};return null;}},event:{listen:async()=>()=>{}}};"
        "window.chrome={webview:{postMessage(){},addEventListener(){},removeEventListener(){}}};")
FIXTURE = r"""() => {
  window.__ss = {posts: []};
  const spaces = [
    {space_id:'sp-forge', display_name:'FORGE · API de pagos', owner_act_id:'FORGE', member_act_ids:['FORGE'], space_type:'LIGHT', lifecycle_state:'READY', revision:3, active_missions:['m1'], last_activity:Date.now()-120000, occupancy:{browser_bound:false,desktop_bound:false,active_runs:1}},
    {space_id:'sp-scout', display_name:'SCOUT · Fuentes', owner_act_id:'SCOUT', member_act_ids:['SCOUT'], space_type:'BROWSER', lifecycle_state:'PAUSED', revision:1, active_missions:[], last_activity:0, occupancy:{browser_bound:false,desktop_bound:false,active_runs:0}},
    {space_id:'sp-prism', display_name:'PRISM · Interfaz', owner_act_id:'PRISM', member_act_ids:['PRISM'], space_type:'TEAM', lifecycle_state:'READY', revision:2, active_missions:[], last_activity:Date.now()-3600000, occupancy:{browser_bound:false,desktop_bound:false,active_runs:0}}];
  const detail = {space: spaces[0], events:[{seq:2,kind:'space.lifecycle',at_ms:Date.now()-60000,data:{}}], resources:[{path:'C:/ensayo/spec.md',sha256:'ab12cd34ef'}],
    missions:[{mission_id:'m1',status:'RUNNING',instruction:'Implementa el cobro recurrente',team_ids:['FORGE','SENTINEL'],artifacts:[{title:'diff'}],activity:[{act_id:'FORGE',event_type:'task.started',ts_utc:new Date().toISOString()}]},
      {mission_id:'m0',status:'COMPLETED',instruction:'Revisa el contrato',team_ids:['FORGE'],artifacts:[],activity:[]}], transfers:[]};
  Axx.backendRequest = async (method, path, body) => {
    if (method === 'POST') { window.__ss.posts.push({path, body: structuredClone(body)}); }
    if (path === '/axx-api/workspaces/v1/spaces' && method === 'GET') return {spaces};
    if (path.startsWith('/axx-api/agents/v1/profiles')) return {profiles:['FORGE','SCOUT','PRISM','SENTINEL'].map(n=>({agent_id:'syndicate-'+n.toLowerCase(),name:n,role:'Especialista',enabled:true}))};
    if (path.endsWith('/members')) { const s = spaces.find(x => path.includes(x.space_id)); s.member_act_ids = body.member_act_ids; s.revision++; return {space:s}; }
    if (path.endsWith('/run')) return {mission:{mission_id:'m2'}};
    if (path.endsWith('/run-control')) return {ok:true};
    if (/\/spaces\/[^/]+$/.test(path)) return {...detail, space: spaces.find(x => path.endsWith(x.space_id)) || spaces[0]};
    return {};
  };
}"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=ROOT / 'build' / 'spaces-studio')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    srv = socketserver.ThreadingTCPServer(('127.0.0.1', 0), functools.partial(type('Q', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None}), directory=str(ROOT / '1.AXX')))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    rows, errors = [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for width, height in ((1366, 768), (390, 844)):
                for theme in ('dark', 'light'):
                    page = browser.new_page(viewport={'width': width, 'height': height}, reduced_motion='reduce')
                    page.add_init_script(INIT)
                    page.on('pageerror', lambda e: errors.append(str(e)))
                    page.goto(f'http://127.0.0.1:{srv.server_address[1]}/Axx.html', wait_until='domcontentloaded')
                    page.wait_for_function('() => Boolean(window.Axx?.FEATURES?.length && window.Axx?.interfaceTheme)', timeout=30000)
                    if not page.evaluate("() => Boolean(window.Axx.spacesStudio)"):
                        page.add_script_tag(path=str(ROOT / '1.AXX/scripts/spaces/spaces-studio.js'))
                    page.evaluate('t => Axx.interfaceTheme.apply(t)', theme)
                    page.evaluate(FIXTURE)
                    page.evaluate('() => Axx.spacesStudio.open()')
                    page.wait_for_selector('#axx-spaces-studio .ss-tile')
                    assert page.locator('#axx-spaces-studio .ss-tile').count() == 3
                    assert page.get_by_role('dialog', name='Spaces').is_visible()
                    page.screenshot(path=str(args.out / f'overview-{theme}-{width}.png'))
                    # Drag an Act onto a Space: the fenced members request carries the current revision.
                    page.drag_and_drop('#axx-spaces-studio .ss-act[data-act="SENTINEL"]', '#axx-spaces-studio .ss-tile[data-space-id="sp-prism"]')
                    page.wait_for_function("() => __ss.posts.some(p => p.path.endsWith('/sp-prism/members'))")
                    post = page.evaluate("() => __ss.posts.find(p => p.path.endsWith('/sp-prism/members')).body")
                    assert post == {'member_act_ids': ['PRISM', 'SENTINEL'], 'revision': 2}, post
                    page.wait_for_function("() => document.querySelector('.ss-tile[data-space-id=\"sp-prism\"] .ss-members').textContent.includes('SENTINEL')")
                    # Keyboard: arrows move between the four views; each renders real data.
                    page.locator('#axx-spaces-studio .ss-tab[aria-selected="true"]').focus()
                    page.keyboard.press('ArrowRight')
                    assert page.locator('#axx-spaces-studio .ss-tab[aria-selected="true"]').inner_text() == 'Live'
                    page.wait_for_selector('#axx-spaces-studio .ss-activity li')
                    assert 'Aislamiento: lógico' in page.locator('#axx-spaces-studio .ss-facts').inner_text()
                    page.screenshot(path=str(args.out / f'live-{theme}-{width}.png'))
                    page.keyboard.press('ArrowRight')
                    page.wait_for_selector('#axx-spaces-studio .ss-card')
                    assert page.locator('#axx-spaces-studio .ss-lane[aria-label="En curso"] .ss-card').count() == 1
                    assert page.locator('#axx-spaces-studio .ss-lane[aria-label="Completadas"] .ss-card').count() == 1
                    page.locator('#axx-spaces-studio .ss-lane[aria-label="En curso"]').get_by_role('button', name='Pausar').click()
                    page.wait_for_function("() => __ss.posts.some(p => p.path.endsWith('/run-control') && p.body.action === 'pause' && p.body.mission_id === 'm1')")
                    page.screenshot(path=str(args.out / f'flow-{theme}-{width}.png'))
                    page.locator('#axx-spaces-studio .ss-tab[data-view="focus"]').click()
                    page.get_by_role('textbox', name='Objetivo de la misión').fill('Añade pruebas al cobro recurrente')
                    page.keyboard.press('Control+Enter')
                    page.wait_for_function("() => __ss.posts.some(p => p.path.endsWith('/sp-forge/run'))")
                    run = page.evaluate("() => __ss.posts.find(p => p.path.endsWith('/sp-forge/run')).body")
                    assert run['instruction'] == 'Añade pruebas al cobro recurrente' and run['revision'] == 3, run
                    page.wait_for_function("() => document.querySelector('#axx-spaces-studio .ss-status').textContent.includes('Misión iniciada')")
                    page.screenshot(path=str(args.out / f'focus-{theme}-{width}.png'))
                    overflow = page.evaluate("() => document.querySelector('#axx-spaces-studio').scrollWidth - innerWidth")
                    assert overflow <= 1, f'horizontal overflow {overflow}px at {width}'
                    page.keyboard.press('Escape')
                    assert page.locator('#axx-spaces-studio').is_hidden()
                    rows.append({'width': width, 'theme': theme, 'status': 'PASS'})
                    page.close()
            browser.close()
    finally:
        srv.shutdown(); srv.server_close()
    assert not errors, errors
    receipt = {'level': 'BROWSER_FIXTURE', 'native': False, 'rows': rows, 'page_errors': errors,
               'checks': ['four_views', 'keyboard_tabs', 'act_drag_members_fenced', 'mission_flow_lanes', 'run_control', 'focus_run_ctrl_enter', 'no_horizontal_overflow', 'escape_closes']}
    (args.out / 'receipt.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    print(json.dumps(receipt))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
