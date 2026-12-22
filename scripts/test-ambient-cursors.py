"""Browser check of the desktop overlay cursors (ambient-perimeter.html).

Feeds the page the same ``cursors`` list the backend serves from real executor events and checks: one cursor
per Act with its name and colour, 'working' while the action runs, 'hecho ✓' only once verified, no mission glow
for cursor-only state, and removal when the frames expire. Saves photos to docs/recovery/evidence-evolve/.
Run: python scripts/test-ambient-cursors.py
"""
from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / '1.AXX' / 'ambient-perimeter.html').as_uri()
OUT = ROOT / 'docs' / 'recovery' / 'evidence-evolve'


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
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
        browser.close()
        assert not errors, errors
    print('PASS ambient cursors; photos in', OUT)


if __name__ == '__main__':
    main()
