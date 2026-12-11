"""Comprehensive Playwright verification for AXX Graphics Evolution F5–F14 + Design Lab GUI."""
from __future__ import annotations
import functools
import hashlib
import http.server
import json
import socketserver
import threading
from datetime import datetime, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
AXX_DIR = ROOT / '1.AXX'
EV_DIR = ROOT / 'docs' / 'design-system' / 'evidence' / 'F7'
EV_DIR.mkdir(parents=True, exist_ok=True)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_server():
    handler = functools.partial(QuietHandler, directory=str(AXX_DIR))
    httpd = socketserver.TCPServer(('127.0.0.1', 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    httpd, port = start_server()
    page_errors: list[str] = []
    external_requests: list[str] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 1366, 'height': 840}, device_scale_factor=1.25)
            page = context.new_page()
            page.on('pageerror', lambda e: page_errors.append(str(e)))
            page.on('request', lambda r: external_requests.append(r.url) if not r.url.startswith(('http://127.0.0.1', 'data:', 'blob:')) else None)

            # 1. Verify production Axx.html (F2-F14 authorities)
            page.goto(f'http://127.0.0.1:{port}/Axx.html', wait_until='domcontentloaded', timeout=30000)
            page.wait_for_function(
                '() => Boolean(window.Axx && window.Axx.materials && window.Axx.motion && window.Axx.appearance && window.Axx.prefs && window.Axx.icons && window.Axx.radialDesigner && window.Axx.buttonStudio && window.Axx.motionStudio && window.Axx.contextualProfiles)',
                timeout=15000,
            )
            page.wait_for_timeout(400)

            axx_report = page.evaluate("""async () => {
                const A = window.Axx;
                // F9: Axx.prefs v1 persistence, corrupt JSON recovery, secret-free export, undo/redo
                A.prefs.set('appearance.density', 'compact');
                const densitySet = A.prefs.get('appearance.density') === 'compact';
                A.prefs.undo();
                const undoOk = A.prefs.get('appearance.density') === 'comfortable';
                A.prefs.redo();
                const redoOk = A.prefs.get('appearance.density') === 'compact';
                const exp = A.prefs.exportConfig();
                const noSecrets = !/(token|secret|password|apikey)/i.test(exp);

                // F10: iconId != actionId, on-demand lucide pack, 3 sanitizer rejections
                const startupPacks = A.icons.getLoadedPacks();
                await A.icons.loadPack('lucide');
                const afterPack = A.icons.getLoadedPacks();
                A.icons.bindAction('chat', 'lucide:sparkles');
                const indirectionOk = A.icons.resolveIconId('chat') === 'lucide:sparkles';
                let rejScript = false, rejOnload = false, rejExt = false;
                try { A.icons.sanitizeSvg('<svg><script>alert(1)</script></svg>'); } catch (_) { rejScript = true; }
                try { A.icons.sanitizeSvg('<svg onload="x()"><circle cx="12" cy="12" r="5"/></svg>'); } catch (_) { rejOnload = true; }
                try { A.icons.sanitizeSvg('<svg><use href="https://bad.invalid/a.svg#x"/></svg>'); } catch (_) { rejExt = true; }
                const userId = A.icons.importCustomSvg('<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/></svg>');

                // F11: Radial anti-overlap & min hit target
                const radLayout = A.radialDesigner.computeLayout(['chat', 'magicpen', 'code', 'acts', 'voice', 'music'], { radius: 84, anchorX: 120, anchorY: 120, viewportWidth: 1366, viewportHeight: 840 });
                const radialOk = !A.radialDesigner.hasOverlap(radLayout) && radLayout.every((x) => x.hitPx >= 44);

                // F12: Button Studio shapes & WCAG AA
                const shapesOk = A.buttonStudio.SHAPES.length === 5 && A.buttonStudio.meetsAA('#eef3fb', '#070a11');

                // F13: Motion Studio reduced motion & zero idle loops
                A.motionStudio.applyPreset('reduced');
                const motionReduced = A.motion.getReducedMotion() === true;
                A.motionStudio.applyPreset('spring');
                const idleZero = A.motionStudio.getActiveCount() === 0;

                // F14: Contextual profiles hysteresis (20 focus switches / 3s -> <= 2 switches total, max 1 per 1200ms)
                A.contextualProfiles.clearManualOverride();
                let switches = 0;
                const seq = ['coding', 'creative', 'focus', 'presentation'];
                for (let i = 0; i < 20; i++) {
                    if (A.contextualProfiles.requestContextSwitch(seq[i % 4], 200000 + i * 100).switched) switches++;
                }
                const manualLocked = A.contextualProfiles.setManualProfile('coding') === 'coding' && !A.contextualProfiles.requestContextSwitch('focus', 210000).switched;
                const inherited = A.contextualProfiles.resolveSurface('chat');

                return {
                    F9_prefs: densitySet && undoOk && redoOk && noSecrets,
                    F10_icons: startupPacks.length === 1 && afterPack.includes('lucide') && indirectionOk && rejScript && rejOnload && rejExt && userId.startsWith('user:'),
                    F11_radial: radialOk,
                    F12_buttonStudio: shapesOk,
                    F13_motionStudio: motionReduced && idleZero,
                    F14_profiles: switches <= 2 && manualLocked && Boolean(inherited.material),
                    hysteresisSwitches: switches,
                };
            }""")

            # 2. Verify real Design Lab GUI (F7)
            page.goto(f'http://127.0.0.1:{port}/design-lab.html', wait_until='domcontentloaded', timeout=30000)
            page.wait_for_function('() => Boolean(window.AxxDesignLab && window.AxxDesignLab.runAutomatedGates)', timeout=15000)
            page.wait_for_timeout(400)
            lab_report = page.evaluate('() => window.AxxDesignLab.runAutomatedGates()')
            lab_png = EV_DIR / 'design-lab.png'
            page.screenshot(path=str(lab_png))

            browser.close()

        ok = (
            len(page_errors) == 0
            and len(external_requests) == 0
            and all(axx_report[k] is True for k in ['F9_prefs', 'F10_icons', 'F11_radial', 'F12_buttonStudio', 'F13_motionStudio', 'F14_profiles'])
            and all(lab_report[k] is True for k in ['GUI', 'MAT', 'MOT', 'PER', 'ACC', 'F10_sanitizer', 'F11_radial_no_overlap', 'F14_hysteresis_max1'])
        )

        stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
        evidence = {
            'surface_id': 'axx-desktop+design-lab',
            'timestamp': stamp,
            'status': 'PASS' if ok else 'FAIL',
            'pageErrors': page_errors,
            'externalRequests': external_requests,
            'axx_report': axx_report,
            'design_lab_report': lab_report,
            'artifacts': {
                'design_lab_png': str(lab_png.relative_to(ROOT)),
                'design_lab_png_sha256': sha256_file(lab_png),
            },
        }
        ev_file = EV_DIR / f'GUI-F5-F14-{stamp}.json'
        ev_file.write_text(json.dumps(evidence, indent=2), encoding='utf-8')
        print(json.dumps({'ok': ok, 'evidence': str(ev_file.relative_to(ROOT)), 'axx_report': axx_report, 'design_lab_report': lab_report}, indent=2))
        if not ok:
            raise SystemExit(1)
    finally:
        httpd.shutdown()


if __name__ == '__main__':
    main()
