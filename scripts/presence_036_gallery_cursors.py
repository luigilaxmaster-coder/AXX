"""Source-renderer receipts for Spaces Gallery and VirtualCursorOverlay (isolated fixture, no install)."""
from __future__ import annotations

import json
from pathlib import Path
import time
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/presence-0.36.0-gallery-cursors'
OUT.mkdir(parents=True, exist_ok=True)

CHECK_JS = """() => {
  const cards = Array.from(document.querySelectorAll('.axx-space-card'));
  const gallery = document.querySelector('.axx-space-gallery');
  return {
    cards: cards.length,
    mode: gallery?.dataset.mode || '',
    labels: gallery?.getAttribute('aria-label') || '',
    role: gallery?.getAttribute('role') || '',
    ids: cards.map(c => c.dataset.spaceId),
    selected: cards.filter(c => c.dataset.selected === 'true').map(c => c.dataset.spaceId),
    empty: !!gallery?.querySelector('.axx-space-empty') && /filtros/.test(gallery.textContent)
  };
}"""

CURSOR_JS = """() => {
  const overlay = new window.AxxVirtualCursors.VirtualCursorOverlay({ window, document });
  const frame = {
    cursor_id: 'cua-1', agent_id: 'CUA', workspace_id: 'ws-1', run_id: 'run-1',
    correlating_event_id: 'evt-1', event_type: 'tool.dispatched', fencing_token: 7,
    lease_id: 'lease-1', observation_id: 'obs-1', surface_type: 'desktop',
    surface_width: 1920, surface_height: 1080, seq: 1, x: 960, y: 540, action_state: 'clicking'
  };
  const rejects = [];
  for (const bad of [
    { ...frame, correlating_event_id: '' },
    { ...frame, correlating_event_id: 'decorative', event_type: 'decorative.pulse' },
    { ...frame, cursor_id: '  ' }
  ]) {
    try { overlay.applyTelemetryFrame(bad); rejects.push(false); } catch (e) { rejects.push(/I-10/.test(String(e.message))); }
  }
  overlay.applyTelemetryFrame(frame);
  const node = document.querySelector('.axx-virtual-cursor');
  const first = {
    rejects, rejected: overlay.rejected, accepted: overlay.accepted,
    node: !!node, agent: node?.dataset.agentId, eventId: node?.dataset.correlatingEventId,
    eventType: node?.dataset.eventType, fencing: node?.dataset.fencingToken,
    lease: node?.dataset.leaseId, observation: node?.dataset.observationId,
    dpr: node?.dataset.dpr, transform: node?.style.transform,
    tag: node?.querySelector('.axx-virtual-cursor-tag')?.textContent,
    title: node?.title, layerPointerEvents: getComputedStyle(document.querySelector('.axx-virtual-cursor-layer')).pointerEvents
  };
  overlay.applyTelemetryFrame({ ...frame, event_type: 'tool.completed', action_state: 'confirmed', seq: 2 });
  const completed = document.querySelector('.axx-virtual-cursor')?.dataset.eventType;
  const batchFrames = Array.from({ length: 70 }, (_, i) => ({
    ...frame, cursor_id: 'batch-' + i, correlating_event_id: 'evt-batch-' + i, x: 100 + i, y: 200 + i
  }));
  const batch = overlay.applyTelemetryBatch(batchFrames);
  const afterBatch = { size: overlay.cursors.size, nodes: document.querySelectorAll('.axx-virtual-cursor').length };
  overlay.applyTelemetryFrame({ ...frame, cursor_id: 'batch-extra', correlating_event_id: 'evt-extra' });
  const afterEvict = { size: overlay.cursors.size, nodes: document.querySelectorAll('.axx-virtual-cursor').length,
                       oldestPresent: !!document.querySelector('.axx-virtual-cursor[data-cursor-id="batch-0"]') };
  overlay.clear();
  const afterClear = { size: overlay.cursors.size, nodes: document.querySelectorAll('.axx-virtual-cursor').length,
                       layer: !!document.querySelector('.axx-virtual-cursor-layer') };
  return { first, completed, batch, afterBatch, afterEvict, afterClear };
}"""

DPR_JS = """() => {
  const overlay = new window.AxxVirtualCursors.VirtualCursorOverlay({ window, document });
  overlay.applyTelemetryFrame({
    cursor_id: 'dpr-1', agent_id: 'CUA', correlating_event_id: 'evt-dpr', event_type: 'tool.dispatched',
    fencing_token: 1, lease_id: 'lease-dpr', observation_id: 'obs-dpr', surface_type: 'screen',
    x: 960, y: 540, action_state: 'moving'
  });
  const node = document.querySelector('.axx-virtual-cursor');
  return { dpr: node?.dataset.dpr, transform: node?.style.transform, devicePixelRatio: window.devicePixelRatio };
}"""


def main():
    checks, errors = [], []

    def check(name, ok, detail=None):
        checks.append({'name': name, 'pass': bool(ok), 'detail': detail})
        print(('PASS: ' if ok else 'FAIL: ') + name + ('' if detail is None else ' :: ' + str(detail)[:240]))

    spaces = []
    types = ['LIGHT', 'BROWSER', 'WINDOW', 'DESKTOP', 'TEAM', 'REMOTE']
    states = ['READY', 'READY', 'PAUSED', 'READY', 'SUSPENDED', 'ARCHIVED']
    owners = ['FORGE', 'SCOUT', 'PRISM', 'CUA', 'ATLAS', 'PULSE', 'LEDGER', 'MUSE', 'SENTINEL']
    for i in range(15):
        spaces.append({
            'space_id': f'space-{i+1:02d}', 'owner_act_id': owners[i % len(owners)],
            'display_name': f'Space {i+1:02d} {owners[i % len(owners)]}', 'space_type': types[i % len(types)],
            'lifecycle_state': states[i % len(states)], 'revision': 1,
            'last_activity': '2026-12-18T10:00:00Z', 'active_missions': [] if i % 3 else [{'mission_id': f'm{i}'}]
        })
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={'width': 1536, 'height': 816})
        page = context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.set_content('<main id="portal"></main>')
        page.evaluate("""(spaces) => {
          window.calls = [];
          const base = '/axx-api/workspaces/v1/spaces';
          window.Axx = { backendRequest: async (method, path) => {
            window.calls.push({ method, path });
            if (path.endsWith('/profiles')) return { profiles: [] };
            if (path === base || method === 'GET' && path.endsWith('/spaces')) return { spaces };
            if (method === 'GET' && path.startsWith(base + '/')) {
              const id = path.split('/').pop();
              const space = spaces.find(s => s.space_id === id) || spaces[0];
              return { space, missions: [] };
            }
            return {};
          }};
        }""", spaces)
        page.add_script_tag(path=str(ROOT / '1.AXX/scripts/notch/spaces-portal.js'))
        page.add_script_tag(path=str(ROOT / '1.AXX/scripts/workspaces/virtual-cursors.js'))
        page.evaluate("() => Axx.spacesPortal.render(document.querySelector('#portal'), [{name:'file.txt',path:'C:/file.txt'}])")
        page.get_by_role('button', name='Spaces · Galería').click()
        page.wait_for_selector('.axx-space-gallery')
        base_state = page.evaluate(CHECK_JS)
        check('Gallery renders 15 production cards with list semantics',
              base_state['cards'] == 15 and base_state['role'] == 'list' and base_state['labels'] == 'Galería de Spaces'
              and len(set(base_state['ids'])) == 15 and base_state['mode'] == 'grid', base_state)
        page.get_by_role('button', name='Vista lista').click()
        list_state = page.evaluate(CHECK_JS)
        check('Gallery switches grid to list mode', list_state['mode'] == 'list' and list_state['cards'] == 15, list_state['mode'])
        page.get_by_role('button', name='Vista cuadrícula').click()
        page.get_by_label('Buscar Spaces').fill('FORGE')
        page.wait_for_timeout(150)
        search_state = page.evaluate(CHECK_JS)
        forge_expected = sum(1 for s in spaces if 'forge' in (s['display_name'] + ' ' + s['owner_act_id'] + ' ' + s['space_type']).lower())
        check('Gallery search filters by name/owner/type',
              search_state['cards'] == forge_expected and 0 < forge_expected < 15
              and all('space-' in sid for sid in search_state['ids']), search_state)
        page.get_by_label('Buscar Spaces').fill('zzz-no-match')
        page.wait_for_timeout(150)
        empty_state = page.evaluate(CHECK_JS)
        check('Gallery shows honest empty state for unmatched filter', empty_state['cards'] == 0 and empty_state['empty'], empty_state)
        page.get_by_label('Buscar Spaces').fill('')
        page.wait_for_timeout(150)
        page.get_by_label('Filtrar Spaces por tipo').select_option('BROWSER')
        page.wait_for_timeout(150)
        type_state = page.evaluate(CHECK_JS)
        check('Gallery type filter restricts to BROWSER spaces',
              type_state['cards'] == 3 and all(i in ('space-02', 'space-08', 'space-14') for i in type_state['ids']), type_state)
        page.get_by_label('Filtrar Spaces por estado').select_option('READY')
        page.wait_for_timeout(150)
        combined_state = page.evaluate(CHECK_JS)
        check('Gallery combined type+state filter', len(combined_state['ids']) >= 1 and all(i in ('space-02', 'space-08', 'space-14') for i in combined_state['ids']), combined_state)
        page.get_by_label('Filtrar Spaces por tipo').select_option('')
        page.get_by_label('Filtrar Spaces por estado').select_option('')
        page.wait_for_timeout(150)
        page.locator('.axx-space-card[data-space-id="space-04"]').click()
        page.wait_for_timeout(200)
        selected_state = page.evaluate(CHECK_JS)
        check('Gallery card selection persists and updates selector',
              selected_state['selected'] == ['space-04']
              and page.get_by_label('Espacio y especialista').input_value() == 'space-04', selected_state)
        check('Gallery exposes accessible search/filter labels',
              page.get_by_label('Buscar Spaces').count() == 1
              and page.get_by_label('Filtrar Spaces por tipo').count() == 1
              and page.get_by_label('Filtrar Spaces por estado').count() == 1)
        cursor_state = page.evaluate(CURSOR_JS)
        first = cursor_state['first']
        check('VirtualCursorOverlay rejects frames without real correlating tool event',
              all(first['rejects']) and first['rejected'] == 3 and first['accepted'] == 1, first['rejects'])
        check('VirtualCursorOverlay renders event-correlated node with act/lease/fencing/observation',
              first['node'] and first['agent'] == 'CUA' and first['eventId'] == 'evt-1'
              and first['eventType'] == 'tool.dispatched' and first['fencing'] == '7'
              and first['lease'] == 'lease-1' and first['observation'] == 'obs-1' and first['dpr'] == '1'
              and first['layerPointerEvents'] == 'none' and 'CUA' in (first['tag'] or '')
              and 'lease-1' in (first['title'] or ''), first)
        check('VirtualCursorOverlay projects surface coordinates into viewport',
              bool(__import__('re').search(r'translate3d\(\s*768(?:\.00)?px,\s*408(?:\.00)?px,\s*0(?:\.00)?px\)', first['transform'] or '')), first['transform'])
        check('VirtualCursorOverlay marks completed frame and auto-removes after settle window',
              cursor_state['completed'] == 'tool.completed' and cursor_state['afterBatch']['size'] == 64
              and cursor_state['afterBatch']['nodes'] == 64 and cursor_state['afterEvict']['size'] == 64
              and cursor_state['afterEvict']['nodes'] == 64 and not cursor_state['afterEvict']['oldestPresent']
              and cursor_state['afterClear'] == {'size': 0, 'nodes': 0, 'layer': False}, cursor_state)
        batch = cursor_state['batch']
        check('VirtualCursorOverlay batch is bounded to 64 and evicts oldest', batch == {'applied': 64, 'rejected': 0}, batch)
        dpr_context = browser.new_context(viewport={'width': 1536, 'height': 816}, device_scale_factor=2)
        dpr_page = dpr_context.new_page()
        dpr_page.set_content('<main></main>')
        dpr_page.add_script_tag(path=str(ROOT / '1.AXX/scripts/workspaces/virtual-cursors.js'))
        dpr = dpr_page.evaluate(DPR_JS)
        check('VirtualCursorOverlay honors DPR for screen coordinates',
              dpr['dpr'] == '2' and bool(__import__('re').search(r'translate3d\(\s*480(?:\.00)?px,\s*270(?:\.00)?px,\s*0(?:\.00)?px\)', dpr['transform'] or '')), dpr)
        dpr_context.close()

        # Completion auto-removal with handle retained.
        page.set_content('<main></main>')
        page.add_script_tag(path=str(ROOT / '1.AXX/scripts/workspaces/virtual-cursors.js'))
        page.evaluate("""() => {
          window.__ov = new window.AxxVirtualCursors.VirtualCursorOverlay({ window, document });
          window.__ov.applyTelemetryFrame({ cursor_id:'done-1', agent_id:'CUA', correlating_event_id:'evt-done',
            event_type:'tool.completed', fencing_token:3, lease_id:'l', observation_id:'o', surface_width:1000,
            surface_height:500, x:100, y:100, action_state:'confirmed' });
        }""")
        before_complete_remove = page.locator('.axx-virtual-cursor').count()
        page.wait_for_timeout(1600)
        after_complete_remove = page.evaluate("() => ({ nodes: document.querySelectorAll('.axx-virtual-cursor').length, size: window.__ov.cursors.size })")
        check('VirtualCursorOverlay auto-removes completed cursor after settle window',
              before_complete_remove == 1 and after_complete_remove == {'nodes': 0, 'size': 0}, after_complete_remove)
        check('No page errors during gallery/cursor flow', not errors, errors[:3])
        browser.close()
    result = 'PASS' if checks and all(c['pass'] for c in checks) else 'FAIL'
    receipt = {'kind': 'SOURCE_GALLERY_CURSOR_036', 'version': '0.36.0', 'result': result,
               'scope': 'Local Chromium source renderer with fixture backend and synthetic telemetry; not installed physical cursor overlay acceptance.',
               'executed_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'checks': checks, 'page_errors': errors}
    (OUT / 'GALLERY_CURSORS.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'result': result, 'checks': len(checks), 'passed': sum(1 for c in checks if c['pass'])}))
    return 0 if result == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
