"""Real browser QA for AXX — Optical Spatial Intelligence & QuickLiquid 0.2.0 integration."""
from __future__ import annotations
import functools
import http.server
import json
import os
import socketserver
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
AXX_DIR = ROOT / '1.AXX'
OUT_DIR = ROOT / 'build' / 'optical-qa'
OUT_DIR.mkdir(parents=True, exist_ok=True)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_server():
    handler = functools.partial(QuietHandler, directory=str(AXX_DIR))
    httpd = socketserver.TCPServer(('127.0.0.1', 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, port


def main():
    httpd, port = start_server()
    url = f'http://127.0.0.1:{port}/Axx.html'
    page_errors: list[str] = []
    external_requests: list[str] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
            page = context.new_page()
            page.on('pageerror', lambda err: page_errors.append(str(err)))
            page.on('request', lambda req: external_requests.append(req.url) if not req.url.startswith(('http://127.0.0.1', 'data:', 'blob:')) else None)

            page.goto(url, wait_until='domcontentloaded', timeout=30000)
            page.wait_for_function('() => Boolean(window.QuickLiquid && window.Axx && window.Axx.opticalUI)', timeout=15000)
            page.wait_for_timeout(800)

            # Mount a real test optical surface & verify live LiquidGlassEngine + displacement map generation
            page.evaluate("""() => {
                const pill = document.createElement('div');
                pill.id = 'osi-qa-command-pill';
                pill.className = 'axx-command-bar';
                pill.style.cssText = 'position:fixed;bottom:32px;left:50%;transform:translateX(-50%);width:360px;height:56px;z-index:50;display:flex;align-items:center;padding:0 18px;';
                pill.textContent = 'AXX Optical Spatial Command Bar';
                document.body.appendChild(pill);
                window.Axx.opticalUI.registerSurface(pill, 'commandbar');
            }""")
            page.wait_for_timeout(400)

            # 1. Verify QuickLiquid exports & Axx.opticalUI status
            report = page.evaluate("""() => {
                const ql = window.QuickLiquid;
                const ui = window.Axx.opticalUI;
                const rootStyle = getComputedStyle(document.documentElement);
                const statusInitial = ui.getStatus();
                const metricsInitial = ui.getMetrics();

                // Test all 5 graphic quality profiles
                const profileResults = {};
                for (const prof of ['efficiency', 'balanced', 'quality', 'ultra', 'automatic']) {
                    ui.setQualityProfile(prof);
                    profileResults[prof] = {
                        selected: ui.getQualityProfile(),
                        effective: ui.getEffectiveBudget().id,
                        activeLenses: ui.getStatus().activeLenses
                    };
                }

                // Test suspend/resume resource release
                ui.setQualityProfile('quality');
                const beforeSuspend = ui.getStatus().activeLenses;
                ui.suspend();
                const duringSuspend = ui.getStatus().activeLenses;
                ui.resume();
                const afterResume = ui.getStatus().activeLenses;

                // Test palette sync across 9 canonical palettes
                const paletteAccents = [];
                for (let i = 0; i < 9; i++) {
                    document.documentElement.setAttribute('data-axx-palette', String(i));
                    paletteAccents.push(getComputedStyle(document.documentElement).getPropertyValue('--osi-accent').trim());
                }
                document.documentElement.setAttribute('data-axx-palette', '0');

                // Test exclusion of distortion-sensitive surfaces
                const codeProbe = document.createElement('div');
                codeProbe.className = 'axx-code-studio';
                document.body.appendChild(codeProbe);
                const rejected = ui.registerSurface(codeProbe, 'widget') === null;
                codeProbe.remove();

                return {
                    quickLiquidExports: {
                        LiquidGlassEngine: typeof ql.LiquidGlassEngine,
                        LiquidInteractive: typeof ql.LiquidInteractive,
                        LiquidTabBar: typeof ql.LiquidTabBar,
                        LiquidSwitch: typeof ql.LiquidSwitch,
                        LiquidPopover: typeof ql.LiquidPopover,
                        LiquidMorphModal: typeof ql.LiquidMorphModal,
                        AnimationScheduler: typeof ql.AnimationScheduler,
                    },
                    cssTokens: {
                        osiAccent: rootStyle.getPropertyValue('--osi-accent').trim(),
                        osiGlassRegular: rootStyle.getPropertyValue('--osi-glass-regular').trim(),
                        osiFontText: rootStyle.getPropertyValue('--osi-font-text').trim(),
                    },
                    statusInitial,
                    metricsInitial,
                    profileResults,
                    suspendCheck: { beforeSuspend, duringSuspend, afterResume },
                    uniquePaletteAccents: new Set(paletteAccents).size,
                    distortionExclusionWorks: rejected,
                };
            }""")

            page.screenshot(path=str(OUT_DIR / 'desktop-dark.png'))

            # Test light theme visual state
            page.evaluate("() => { document.body.dataset.uiTheme = 'light'; window.Axx.opticalUI.refresh(); }")
            page.wait_for_timeout(300)
            page.screenshot(path=str(OUT_DIR / 'desktop-light.png'))

            # Restore dark theme
            page.evaluate("() => { document.body.dataset.uiTheme = 'dark'; window.Axx.opticalUI.refresh(); }")
            browser.close()

        summary = {
            'ok': (
                len(page_errors) == 0
                and len(external_requests) == 0
                and report['quickLiquidExports']['LiquidGlassEngine'] == 'function'
                and report['quickLiquidExports']['LiquidInteractive'] == 'function'
                and report['quickLiquidExports']['LiquidTabBar'] == 'function'
                and report['suspendCheck']['beforeSuspend'] >= 1
                and report['suspendCheck']['duringSuspend'] == 0
                and report['suspendCheck']['afterResume'] >= 1
                and report['uniquePaletteAccents'] == 9
                and report['distortionExclusionWorks'] is True
                and bool(report['cssTokens']['osiAccent'])
            ),
            'pageErrors': page_errors,
            'externalRequests': external_requests,
            'report': report,
            'screenshots': [
                str(OUT_DIR / 'desktop-dark.png'),
                str(OUT_DIR / 'desktop-light.png'),
            ],
        }
        (OUT_DIR / 'optical-qa-result.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print(json.dumps({
            'ok': summary['ok'],
            'pageErrors': len(page_errors),
            'externalRequests': len(external_requests),
            'strategy': report['statusInitial']['probe']['strategy'],
            'activeLenses': report['suspendCheck'],
            'uniquePaletteAccents': report['uniquePaletteAccents'],
            'distortionExclusionWorks': report['distortionExclusionWorks'],
            'profiles': report['profileResults'],
        }, indent=2))
        if not summary['ok']:
            raise SystemExit(1)
    finally:
        httpd.shutdown()


if __name__ == '__main__':
    main()
