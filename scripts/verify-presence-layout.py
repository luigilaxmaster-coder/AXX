"""Capture production authorization UI with isolated data and an inert transport.

Browser evidence only. Never opens a microphone or invokes the installed app.
Run with --output build/presence-layout-before, then repeat after a scoped edit.
"""
from __future__ import annotations

import argparse
import json
import runpy
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.permission_broker import UnifiedPermissionBroker
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    helper = runpy.run_path(str(ROOT / 'scripts/test-freefall-live-ui.py'))
    with tempfile.TemporaryDirectory() as data:
        broker = UnifiedPermissionBroker(str(Path(data) / 'state.db'))
        try:
            center = broker.authorization_center('layout-fixture')
            profiles = broker.public_profiles()
        finally:
            broker.close()
    server, port = helper['start_static']()
    results = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                for width, height in ((320, 568), (390, 844), (1366, 768), (1920, 1080)):
                    for theme in ('dark', 'light'):
                        context = browser.new_context(viewport={'width': width, 'height': height}, reduced_motion='reduce')
                        context.add_init_script(helper['INIT_SCRIPT'])
                        page = context.new_page()
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        page.goto(f'http://127.0.0.1:{port}/Axx.html', wait_until='domcontentloaded')
                        page.wait_for_function('() => !!window.Axx?.freefallLive')
                        page.evaluate('''({center, profiles, theme}) => {
                            Axx.interfaceTheme.apply(theme);
                            window.__axxLiveTransport = {request: async (method, path) => {
                                if (method !== 'GET') throw Error('Layout fixture prohibits effects');
                                return path.includes('/profiles') ? profiles : center;
                            }};
                        }''', {'center': center, 'profiles': profiles, 'theme': theme})
                        page.evaluate('''() => {
                            Axx.companion.openChat(false);
                            const panel = document.getElementById('panel');
                            panel.hidden = false;
                            panel.dataset.view = 'chat';
                            document.getElementById('chat-workspace').hidden = false;
                            Axx.freefallLive.show();
                            document.getElementById('ffl-auth-center-btn').focus();
                            return Axx.freefallLive.openAuthorizationCenter();
                        }''')
                        panel = page.locator('#freefall-auth-center')
                        panel.wait_for(state='visible')
                        page.wait_for_timeout(200)
                        panel.screenshot(path=str(args.output / f'{width}-{theme}-profiles.png'))
                        metrics = panel.evaluate('''el => {
                            const box=el.getBoundingClientRect();
                            const buttons=[...el.querySelectorAll('button')].filter(b=>b.getClientRects().length);
                            return {x:box.x, y:box.y, width:box.width, height:box.height,
                                overflow:el.scrollWidth-el.clientWidth,
                                button_min:Math.min(...buttons.map(b=>b.getBoundingClientRect().height)),
                                profile_count:el.querySelectorAll('.ffl-auth-profile').length};
                        }''')
                        for summary in panel.locator('details:not([hidden]) > summary').all():
                            summary.click()
                        panel.evaluate('(el) => el.scrollTop = el.scrollHeight')
                        panel.screenshot(path=str(args.output / f'{width}-{theme}-sections.png'))
                        page.keyboard.press('Escape')
                        results.append({'viewport': [width, height], 'theme': theme, **metrics,
                                        'escape_closed': panel.is_hidden(),
                                        'focus_restored': page.evaluate("() => document.activeElement.id === 'ffl-auth-center-btn'"),
                                        'errors': errors})
                        context.close()
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
    (args.output / 'result.json').write_text(json.dumps({'environment': 'Chromium, isolated data, inert bridge',
        'native_acceptance': 'NOT_RUN_SECURITY_INCIDENT', 'results': results}, indent=2), encoding='utf-8')
    print(json.dumps(results, indent=2))
    assert all(r['overflow'] <= 1 and r['x'] >= 0 and r['y'] >= 0 and
               r['x'] + r['width'] <= r['viewport'][0] + 1 and
               r['y'] + r['height'] <= r['viewport'][1] + 1 and r['escape_closed'] and
               r['focus_restored'] and not r['errors'] for r in results)


if __name__ == '__main__':
    main()
