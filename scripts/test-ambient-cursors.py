"""Browser check of the desktop overlay cursors (ambient-perimeter.html).

Feeds the page the same ``cursors`` list the backend serves from real executor events and checks: one cursor
per Act with its name and colour, 'working' while the action runs, 'hecho ✓' only once verified, no mission glow
for cursor-only state, and removal when the frames expire. It also checks where a cursor starts, monitors with their own
origin and scale, and how often acts-studio.js asks. Saves photos to docs/recovery/evidence-evolve/.
Run: python scripts/test-ambient-cursors.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / '1.AXX' / 'ambient-perimeter.html').as_uri()
OUT = ROOT / 'docs' / 'recovery' / 'evidence-evolve'
APPLY = 'p => window.__AXX_AMBIENT_APPLY(p)'
# Where a cursor is drawn right now, transition included.
DRAWN = "() => { const m = new DOMMatrix(getComputedStyle(document.querySelector('.vc')).transform); return [m.e, m.f, +getComputedStyle(document.querySelector('.vc')).opacity]; }"


def cursor(x, y, monitor=None, agent='AXX'):
    return {'state': 'cursor', 'visual_mode': 'ambient', 'monitor': monitor or {'x': 0, 'y': 0},
            'cursors': [{'agent_id': agent, 'x': x, 'y': y, 'action': 'click', 'state': 'working'}]}


def check_movement(browser) -> None:
    page = browser.new_page(viewport={'width': 960, 'height': 540}, device_scale_factor=1.5)
    # The first state is already there when the page loads, as the native window leaves it.
    page.add_init_script('window.__AXX_AMBIENT_FIRST = ' + json.dumps(cursor(300, 150)))
    page.goto(PAGE)
    page.wait_for_function("document.querySelector('.vc')")
    x, y, _ = page.evaluate(DRAWN)
    assert (x, y) == (200, 100), 'the first time it appears on its target, in CSS pixels of a 150% screen'
    page.wait_for_timeout(400)
    assert page.evaluate(DRAWN)[2] == 1
    # Gone and back: it starts where it really was and travels.
    page.evaluate(APPLY, {'state': 'idle', 'cursors': []})
    page.wait_for_timeout(400)
    assert page.locator('.vc').count() == 0
    x, y, _ = page.evaluate('p => { window.__AXX_AMBIENT_APPLY(p); return (' + DRAWN + ')(); }', cursor(900, 600))
    assert (x, y) == (200, 100), (x, y)
    page.wait_for_timeout(150)
    assert 200 < page.evaluate(DRAWN)[0] < 600
    page.wait_for_timeout(500)
    assert page.evaluate(DRAWN) == [600, 400, 1]
    # The overlay went to the monitor on the right: the same desktop point is now left of it, and the target is inside.
    x, _, _ = page.evaluate('p => { window.__AXX_AMBIENT_APPLY(p); return (' + DRAWN + ')(); }', cursor(2070, 300, {'x': 1920, 'y': 0}))
    assert x == -680, x
    page.wait_for_timeout(600)
    assert page.evaluate(DRAWN) == [100, 200, 1]
    assert page.locator('.vc').get_attribute('data-shown') == 'true'
    # Reduced motion: no travel.
    page.emulate_media(reduced_motion='reduce')
    page.evaluate(APPLY, cursor(2220, 300, {'x': 1920, 'y': 0}))
    page.wait_for_timeout(40)
    assert page.evaluate(DRAWN)[0] == 200
    page.close()


def check_polling(browser) -> None:
    page = browser.new_page()
    page.set_content('<div id="view-agent"></div>')
    page.evaluate("""() => {
      const any = () => new Proxy(function () {}, {get: (_, k) => k === Symbol.toPrimitive ? () => '' : k === 'then' ? undefined : any(), apply: () => any()});
      window.asked = []; window.sent = []; window.snap = {state: 'idle', cursors: []}; window.slow = 0;
      window.__TAURI__ = {core: {invoke: async (name, args) => { if (name === 'ambient_perimeter_sync') sent.push(JSON.parse(args.stateJson)); }}};
      window.Axx = {isNative: () => true, companion: any(), backendRequest: async (method, path) => {
        if (!path.endsWith('ambient/state')) return {};
        asked.push(performance.now());
        const now = structuredClone(snap);
        if (slow) await new Promise(done => setTimeout(done, slow));
        return now;
      }};
    }""")
    page.add_script_tag(path=str(ROOT / '1.AXX' / 'scripts' / 'agents' / 'acts-studio.js'))
    assert page.evaluate('typeof Axx.ambient?.pollNow') == 'function'
    page.evaluate('asked.length = 0')
    page.wait_for_timeout(1500)
    assert page.evaluate('asked.length') <= 1, 'at rest it asks every two seconds'
    page.evaluate("Axx.freefallLive = {active: true}; dispatchEvent(new CustomEvent('axx-live-state')); asked.length = 0")
    page.wait_for_timeout(1500)
    assert 2 <= page.evaluate('asked.length') <= 4, page.evaluate('asked')
    # An answer on its way when AXX acts was written before: it asks again right after, once.
    page.evaluate("""async () => { slow = 200; while (true) { asked.length = 0; void Axx.ambient.pollNow(); if (asked.length) break; await new Promise(r => setTimeout(r, 20)); }
      snap = {state: 'idle', cursors: [{agent_id: 'AXX', x: 2500, y: 40}, {agent_id: 'FORGE', x: 5, y: 5}]}; sent.length = 0;
      void Axx.ambient.pollNow(); void Axx.ambient.pollNow(); }""")
    page.wait_for_timeout(430)
    asked, sent = page.evaluate('[asked, sent]')
    assert len(asked) == 2 and 190 < asked[1] - asked[0] < 330, asked
    assert (sent[-1]['state'], sent[-1]['spatial_anchor']) == ('cursor', {'x': 2500, 'y': 40}), sent
    page.evaluate("slow = 0; snap = {state: 'idle', cursors: []}; Axx.freefallLive.active = false")
    page.wait_for_timeout(1000)
    page.evaluate('asked.length = 0')
    page.wait_for_timeout(1500)
    assert page.evaluate('asked.length') <= 1, 'LIVE ended: back to rest'
    page.close()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get('AXX_TEST_CHROMIUM') or r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
        page = browser.new_page(viewport={'width': 960, 'height': 540}, device_scale_factor=1)
        page.goto(PAGE)
        # A plain desktop-like backdrop so the transparent overlay is visible in the photo.
        page.add_style_tag(content='body{background:linear-gradient(135deg,#d9dee6,#eef1f5)!important}')
        apply = 'p => window.__AXX_AMBIENT_APPLY(p)'
        page.evaluate(apply, {'state': 'cursor', 'visual_mode': 'ambient', 'cursors': [
            {'agent_id': 'FORGE', 'x': 300, 'y': 200, 'action': 'click', 'state': 'working'},
            {'agent_id': 'PRISM', 'x': 640, 'y': 330, 'action': 'type', 'state': 'working'}]})
        page.wait_for_timeout(500)
        assert page.evaluate("document.documentElement.dataset.active") == 'false', 'cursor-only state must not glow'
        cards = page.evaluate("[...document.querySelectorAll('.vc')].map(n => [n.querySelector('.pill').textContent, n.dataset.state, n.dataset.shown, getComputedStyle(n).getPropertyValue('--c').trim()])")
        assert cards == [['FORGEclic', 'working', 'true', '#34d399'], ['PRISMescribiendo', 'working', 'true', '#a78bfa']], cards
        page.screenshot(path=str(OUT / 'cursors-working.png'))
        # FORGE's click is verified at its target; PRISM moved to a new real target.
        page.evaluate(apply, {'state': 'cursor', 'visual_mode': 'ambient', 'cursors': [
            {'agent_id': 'FORGE', 'x': 300, 'y': 200, 'action': 'click', 'state': 'verified'},
            {'agent_id': 'PRISM', 'x': 760, 'y': 120, 'action': 'click', 'state': 'working'}]})
        page.wait_for_timeout(600)
        forge = page.locator('.vc').nth(0)
        assert forge.get_attribute('data-state') == 'verified'
        ring = page.locator('.vc').nth(1).locator('.ring').bounding_box()  # ring centre = the real target
        sx, sy = page.evaluate('[screenX, screenY]')  # the overlay window's own origin on the desktop
        assert abs(ring['x'] + ring['width'] / 2 - (760 - sx)) < 2 and abs(ring['y'] + ring['height'] / 2 - (120 - sy)) < 2, (ring, sx, sy)
        page.screenshot(path=str(OUT / 'cursors-verified.png'))
        # Off-monitor targets are not drawn; expired frames remove the cursor.
        page.evaluate(apply, {'state': 'cursor', 'cursors': [{'agent_id': 'SCOUT', 'x': 5000, 'y': 10, 'action': 'click', 'state': 'working'}]})
        page.wait_for_timeout(400)
        assert page.evaluate("[...document.querySelectorAll('.vc')].map(n => n.dataset.shown)") == ['false']
        page.evaluate(apply, {'state': 'idle', 'cursors': []})
        page.wait_for_timeout(400)
        assert page.locator('.vc').count() == 0
        # Minimal mode hides cursors as it hides the glow.
        page.evaluate(apply, {'state': 'cursor', 'visual_mode': 'minimal', 'cursors': [{'agent_id': 'AXX', 'x': 10, 'y': 10, 'action': 'click', 'state': 'working'}]})
        assert page.locator('.vc').count() == 0
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        check_movement(browser)
        check_polling(browser)
        browser.close()
        assert not errors, errors
    print('PASS ambient cursors; photos in', OUT)


if __name__ == '__main__':
    main()
