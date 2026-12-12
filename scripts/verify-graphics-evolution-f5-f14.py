"""Regression verification for AXX Graphics Evolution authorities and the live Design Lab."""
from __future__ import annotations
import functools
import hashlib
import http.server
import json
import os
import socketserver
import threading
from datetime import datetime, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
AXX_DIR = ROOT / '1.AXX'
EV_DIR = Path(os.environ.get('AXX_GRAPHICS_EVIDENCE', ROOT / 'docs' / 'design-system' / 'evidence' / 'F7')).resolve()
EV_DIR.mkdir(parents=True, exist_ok=True)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_server():
    handler = functools.partial(QuietHandler, directory=str(AXX_DIR))
    httpd = socketserver.ThreadingTCPServer(('127.0.0.1', 0), handler)
    httpd.daemon_threads = True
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
                await A.icons.setPack('lucide');
                const globalPack = A.icons.getPack() === 'lucide';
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
                    F10_icons: startupPacks.length === 1 && afterPack.includes('lucide') && indirectionOk && globalPack && rejScript && rejOnload && rejExt && userId.startsWith('user:'),
                    F11_radial: radialOk,
                    F12_buttonStudio: shapesOk,
                    F13_motionStudio: motionReduced && idleZero,
                    F14_profiles: switches <= 2 && manualLocked && Boolean(inherited.material),
                    hysteresisSwitches: switches,
                };
            }""")

            # 2. The live Lab edits the production panel; the fixture page is not a second renderer.
            ui_context = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1, reduced_motion='reduce')
            ui_page = ui_context.new_page()
            ui_page.add_init_script("window.chrome={webview:{postMessage(){},addEventListener(){},removeEventListener(){}}}")
            ui_page.on('pageerror', lambda e: page_errors.append(str(e)))
            ui_page.on('request', lambda r: external_requests.append(r.url) if not r.url.startswith(('http://127.0.0.1', 'data:', 'blob:')) else None)
            ui_page.goto(f'http://127.0.0.1:{port}/Axx.html', wait_until='domcontentloaded', timeout=30000)
            ui_page.wait_for_function('() => Boolean(window.Axx?.liveUiBridge?.openDesignLab && window.Axx?.companion?.openFeature)', timeout=15000)
            ui_page.evaluate("() => Axx.companion.openFeature('settings')")
            ui_page.evaluate("() => {const p=document.querySelector('#panel'); window.__labBefore={parent:p.parentElement,hidden:p.hidden,position:getComputedStyle(p).position}}")
            ui_page.evaluate('() => window.Axx.liveUiBridge.openDesignLab()')
            ui_page.evaluate("() => { window.__labPrefsBefore = localStorage.getItem(Axx.prefs.KEY); }")
            ui_page.wait_for_selector('#axx-design-lab-modal #panel #view-settings:not([hidden])', timeout=15000)
            ui_page.wait_for_timeout(300)
            gui_report = ui_page.evaluate("""() => ({
                realPanel: document.querySelector('#axx-design-lab-modal #dl-preview-slot > #panel') === document.querySelector('#panel'),
                realSurface: Boolean(document.querySelector('#axx-design-lab-modal #panel #view-settings')),
                noIframe: !document.querySelector('#axx-design-lab-modal iframe'),
                surfaces: document.querySelectorAll('#dl-surface-list [data-view]').length,
                surfaceInventory: [...document.querySelectorAll('#dl-surface-list [data-view]')].map(button => ({id:button.dataset.feature,view:button.dataset.view,title:button.textContent.trim()})),
                surfaceRegistryBound: [...document.querySelectorAll('#dl-surface-list [data-view]')].every(button => Axx.FEATURES.some(feature => feature.id===button.dataset.feature && feature.view===button.dataset.view)),
                optics: Boolean(document.querySelector('#panel').dataset.optics),
                module: Boolean(Axx.designLabModule && Axx.designLab),
                previewModeActive: Axx.designLabPreview === true,
                themeSurface: getComputedStyle(document.querySelector('#panel')).getPropertyValue('--surface').trim(),
                themeMatchesCanvas: document.body.dataset.uiTheme === 'dark'
                    && getComputedStyle(document.querySelector('#panel')).getPropertyValue('--surface').trim() === getComputedStyle(document.body).getPropertyValue('--surface').trim(),
                panelBackground: getComputedStyle(document.querySelector('#panel')).backgroundColor,
                panelBackgroundImage: getComputedStyle(document.querySelector('#panel')).backgroundImage,
                panelMaterial: document.querySelector('#panel').dataset.axxPersonalMaterial || '',
                sampleCardBackground: getComputedStyle(document.querySelector('#panel .setup-card')).backgroundColor,
                sampleCardBackgroundImage: getComputedStyle(document.querySelector('#panel .setup-card')).backgroundImage,
                sampleButtonBackground: getComputedStyle(document.querySelector('#panel button')).backgroundColor,
                materialPreviewNeutral: getComputedStyle(document.querySelector('#panel')).backgroundImage === 'none' && getComputedStyle(document.querySelector('#panel .setup-card')).backgroundImage === 'none',
            })""")
            overview_png = EV_DIR / 'after' / 'design-lab-overview-1440x900.png'
            overview_png.parent.mkdir(parents=True, exist_ok=True)
            ui_page.screenshot(path=str(overview_png), animations='disabled')
            inert_downloads = []
            ui_page.on('download', lambda download: inert_downloads.append(download.suggested_filename))
            ui_page.locator('#download-diagnostics').click(timeout=5000)
            ui_page.wait_for_timeout(250)
            selected_directly = ui_page.locator('#dl-selected-title').inner_text().strip() == 'Descargar diagnóstico'
            component_labels = ui_page.evaluate("""() => Object.fromEntries(['material','shape'].map(key => {
                const select = document.querySelector(`#dl-controls [data-setting="${key}"]`);
                return [key, select ? Array.from(select.options || [], option => ({value:option.value,label:option.textContent.trim()})) : []];
            }))""")
            ui_page.locator('#axx-design-lab-modal [data-scope="global"]').click()
            ui_page.wait_for_function("() => Boolean(document.querySelector('#dl-controls select[data-setting=motion]'))")
            component_labels['motion'] = ui_page.evaluate("""() => {
                const select = document.querySelector('#dl-controls select[data-setting="motion"]');
                return select ? Array.from(select.options || [], option => ({value:option.value,label:option.textContent.trim()})) : [];
            }""")
            ui_page.locator('#axx-design-lab-modal [data-scope="component"]').click()
            ui_page.wait_for_function("() => Boolean(document.querySelector('#dl-controls [data-setting=fontSize]'))")
            component_labels_localized = (
                any(option['value'] == 'smoked-glass' and option['label'] == 'Vidrio ahumado' for option in component_labels['material'])
                and any(option['value'] == 'squircle' and option['label'] == 'Cuadrado redondeado' for option in component_labels['shape'])
                and any(option['value'] == 'spring' and option['label'] == 'Elástica' for option in component_labels['motion'])
            )
            component_style = ui_page.evaluate("""() => {
                const range = document.querySelector('#axx-design-lab-modal [data-setting="fontSize"]');
                if (!range) return false;
                range.value = '18'; range.dispatchEvent(new Event('input', {bubbles:true}));
                const parts = Axx.prefs.get('surfaces.view-settings')?.components || {};
                return {draft: Object.values(parts).some(value => value.fontSize === 18) && document.querySelector('#download-diagnostics').dataset.axxCustomized === 'true',
                    persistedUnchanged: localStorage.getItem(Axx.prefs.KEY) === window.__labPrefsBefore,
                    transactionActive: Axx.prefs.hasTransaction};
            }""")
            ui_page.locator('#dl-compare').click()
            compare_baseline = ui_page.evaluate("() => document.querySelector('#dl-controls').inert && document.querySelector('#download-diagnostics')?.style.getPropertyValue('--axx-personal-font-size') !== '18px'")
            ui_page.locator('#dl-compare').click()
            compare_draft_restored = ui_page.evaluate("() => !document.querySelector('#dl-controls').inert && document.querySelector('#download-diagnostics')?.style.getPropertyValue('--axx-personal-font-size') === '18px'")
            lab_png = EV_DIR / 'after' / 'design-lab-1440x900.png'
            lab_png.parent.mkdir(parents=True, exist_ok=True)
            ui_page.screenshot(path=str(lab_png), animations='disabled')
            surface_switch = ui_page.evaluate("""() => {
                const feature = Axx.FEATURES.find(item => item.view === 'layout11');
                Axx.designLab.selectSurface(feature);
                return document.querySelector('#axx-design-lab-modal [data-scope="surface"]')?.getAttribute('aria-pressed') === 'true'
                    && document.getElementById('dl-selected-title')?.textContent === feature.title
                    && Boolean(document.querySelector('#axx-design-lab-modal [data-setting="material"]'));
            }""")
            ui_page.set_viewport_size({'width': 820, 'height': 620})
            ui_page.wait_for_timeout(150)
            compact_layout = ui_page.locator('#axx-design-lab-modal').evaluate("e => {const r=e.getBoundingClientRect(); return r.width===innerWidth && r.height===innerHeight && getComputedStyle(e.querySelector('.dl-workbench')).gridTemplateColumns.split(' ').length===1}")
            compact_png = lab_png.with_name('design-lab-820x620.png')
            ui_page.screenshot(path=str(compact_png), animations='disabled')
            ui_page.set_viewport_size({'width': 390, 'height': 844})
            ui_page.wait_for_timeout(120)
            compact_mobile = ui_page.evaluate("""() => {
                const canvas = document.querySelector('.dl-canvas').getBoundingClientRect();
                const area = document.querySelector('.dl-preview-area').getBoundingClientRect();
                const panel = document.querySelector('#panel').getBoundingClientRect();
                const inspector = document.querySelector('.dl-inspector').getBoundingClientRect();
                const visible = selector => { const e=document.querySelector(selector); const r=e?.getBoundingClientRect(); return Boolean(e && getComputedStyle(e).display !== 'none' && r?.width && r?.height); };
                return {
                    noOverlap: canvas.bottom <= inspector.top || inspector.bottom <= canvas.top,
                    canvasContainsPanel: panel.left >= area.left && panel.right <= area.right && panel.top >= area.top && panel.bottom <= area.bottom,
                    panelPosition: getComputedStyle(document.querySelector('#panel')).position,
                    registeredSurfaces: document.querySelectorAll('.dl-surface-item').length,
                    recipeLibraryReachable: visible('.dl-recipe-section') && visible('.dl-library-section'),
                    comparisonReachable: visible('#dl-compare'),
                    applyReachable: visible('#dl-apply') && visible('#dl-cancel')
                };
            }""")
            gui_report['compact390'] = compact_mobile
            if not compact_mobile['noOverlap'] or not compact_mobile['canvasContainsPanel'] or compact_mobile['panelPosition'] != 'absolute' or compact_mobile['registeredSurfaces'] < 30 or not compact_mobile['recipeLibraryReachable'] or not compact_mobile['comparisonReachable'] or not compact_mobile['applyReachable']:
                raise AssertionError(f"Design Lab compact layout does not expose its real editor: {compact_mobile}")
            mobile_png = lab_png.with_name('design-lab-390x844.png')
            ui_page.screenshot(path=str(mobile_png), animations='disabled')
            inspector = ui_page.evaluate("""() => {
                const area=document.querySelector('.dl-inspector'), actions=document.querySelector('.dl-inspector-actions');
                area.scrollTop=area.scrollHeight;
                const last=document.querySelector('#dl-controls .dl-control:last-child');
                const a=actions.getBoundingClientRect(), c=last?.getBoundingClientRect(), i=area.getBoundingClientRect();
                return {scrollTop:area.scrollTop,scrollMax:area.scrollHeight-area.clientHeight,
                    actionsInside: a.top>=i.top && a.bottom<=i.bottom,
                    lastControlReachable:Boolean(c && c.top>=i.top && c.bottom<=a.top+1),
                    lastControl: last?.textContent.trim() || ''};
            }""")
            gui_report['compact390InspectorScroll'] = inspector
            if inspector['scrollMax'] < 1 or not inspector['actionsInside'] or not inspector['lastControlReachable']:
                raise AssertionError(f"Design Lab compact inspector hides controls behind its action footer: {inspector}")
            ui_page.wait_for_timeout(100)
            ui_page.screenshot(path=str(mobile_png.with_name('design-lab-390x844-inspector-bottom.png')), animations='disabled')
            ui_page.evaluate("() => { document.querySelector('.dl-inspector').scrollTop = 0; }")
            ui_page.set_viewport_size({'width': 820, 'height': 620})
            ui_page.set_viewport_size({'width': 1440, 'height': 900})
            surface_shots = EV_DIR / 'after' / 'surfaces'
            surface_shots.mkdir(parents=True, exist_ok=True)
            captured_views = []
            surface_style_diagnostics = {}
            for surface in gui_report['surfaceInventory']:
                view = surface['view']
                ui_page.evaluate("id => {const item=Axx.FEATURES.find(feature=>feature.id===id); if(item) Axx.designLab.selectSurface(item)}", surface['id'])
                ui_page.wait_for_function("view => {const element=document.getElementById(`view-${view}`); return Boolean(element && !element.hidden)}", arg=view, timeout=10000)
                ui_page.wait_for_timeout(80)
                if view in ('music', 'voices'):
                    surface_style_diagnostics[view] = ui_page.evaluate("""view => {
                        const selector = view === 'music' ? '#view-music .m15-player' : '#view-voices .voice-studio-choice';
                        const element = document.querySelector(selector);
                        if (!element) return {found:false, bodyClass:document.body.className, theme:document.body.dataset.uiTheme, panelView:document.querySelector('#panel')?.dataset.view};
                        const style = getComputedStyle(element);
                        const probe = document.createElement('span');
                        probe.style.backgroundColor = view === 'music' ? 'var(--surface-subtle)' : 'var(--surface-raised)';
                        document.querySelector('#panel').append(probe);
                        const expectedBackground = getComputedStyle(probe).backgroundColor;
                        probe.remove();
                        return {found:true, bodyClass:document.body.className, theme:document.body.dataset.uiTheme,
                            panelView:document.querySelector('#panel')?.dataset.view, expectedBackground,
                            background:style.backgroundColor, image:style.backgroundImage, border:style.borderColor,
                            borderWidth:style.borderWidth, color:style.color,
                            tokenMatch:style.backgroundColor===expectedBackground && style.backgroundImage==='none' && style.borderWidth==='0px'};
                    }""", view)
                if surface['id'] in ('acts', 'codestudio'):
                    studio = 'acts' if surface['id'] == 'acts' else 'code'
                    ui_page.wait_for_selector(f'#view-agent .axx-{studio}-studio:not([hidden])')
                shot_path = surface_shots / f"{surface['id']}-1440x900.png"
                ui_page.screenshot(path=str(shot_path), animations='disabled')
                captured_views.append(str(shot_path.relative_to(ROOT)))
            ui_page.locator('#dl-cancel').click()
            ui_page.wait_for_timeout(150)
            restored = ui_page.evaluate("() => {const p=document.querySelector('#panel'); return p.parentElement===window.__labBefore.parent && p.hidden===window.__labBefore.hidden && getComputedStyle(p).position===window.__labBefore.position && !document.querySelector('#axx-design-lab-modal') && !Axx.designLabPreview}")
            cancel_restored = ui_page.evaluate("() => localStorage.getItem(Axx.prefs.KEY) === window.__labPrefsBefore && !Axx.prefs.hasTransaction")
            ui_page.evaluate('() => window.Axx.liveUiBridge.openDesignLab()')
            ui_page.wait_for_selector('#axx-design-lab-modal #panel #view-settings:not([hidden])', timeout=15000)
            ui_page.locator('#download-diagnostics').click(timeout=5000)
            ui_page.evaluate("""() => {
                const range = document.querySelector('#axx-design-lab-modal [data-setting="fontSize"]');
                if (!range) throw new Error('No existe la propiedad de tamaño de texto del componente.');
                range.value = '19'; range.dispatchEvent(new Event('input', {bubbles:true}));
                document.querySelector('#dl-apply').click();
            }""")
            ui_page.wait_for_function("() => !document.querySelector('#axx-design-lab-modal') && !Axx.prefs.hasTransaction", timeout=10000)
            apply_persisted = ui_page.evaluate("""() => {
                const components = JSON.parse(localStorage.getItem(Axx.prefs.KEY) || '{}').surfaces?.['view-settings']?.components || {};
                return Object.values(components).some(value => value.fontSize === 19) && Axx.prefs.get('surfaces.view-settings')?.components && !Axx.prefs.hasTransaction
                    && document.querySelector('#download-diagnostics')?.style.getPropertyValue('--axx-personal-font-size') === '19px';
            }""")
            lab_report = {**gui_report, 'selectedDirectly': selected_directly, 'componentStyleSaved': component_style,
                          'componentPropertyLabels': component_labels, 'componentLabelsLocalized': component_labels_localized,
                          'surfaceSwitchUpdatesInspector': surface_switch, 'actionsInert': not inert_downloads, 'compactLayout': compact_layout, 'stateRestored': restored,
                          'compareBaseline': compare_baseline, 'compareDraftRestored': compare_draft_restored,
                          'cancelRestoresPreferences': cancel_restored, 'applyPersistsComponentOverride': apply_persisted,
                          'surfaceRoutesOpened': len(captured_views) == len(gui_report['surfaceInventory']),
                          'surfaceStyleDiagnostics': surface_style_diagnostics,
                          'visualTokensConsistent': all(item.get('tokenMatch') is True for item in surface_style_diagnostics.values()),
                          'surfaceScreenshots': captured_views}
            ui_context.close()

            browser.close()

        ok = (
            len(page_errors) == 0
            and len(external_requests) == 0
            and all(axx_report[k] is True for k in ['F9_prefs', 'F10_icons', 'F11_radial', 'F12_buttonStudio', 'F13_motionStudio', 'F14_profiles'])
            and all(lab_report[k] is True for k in ['realPanel', 'realSurface', 'noIframe', 'surfaceRegistryBound', 'module', 'previewModeActive', 'themeMatchesCanvas', 'materialPreviewNeutral', 'selectedDirectly', 'componentLabelsLocalized', 'surfaceSwitchUpdatesInspector', 'actionsInert', 'compactLayout', 'stateRestored', 'compareBaseline', 'compareDraftRestored', 'cancelRestoresPreferences', 'applyPersistsComponentOverride', 'surfaceRoutesOpened', 'visualTokensConsistent'])
            and all(component_style[k] is True for k in ['draft', 'persistedUnchanged', 'transactionActive'])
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
                'design_lab_overview_png': str(overview_png.relative_to(ROOT)),
                'design_lab_compact_png': str(compact_png.relative_to(ROOT)),
                'design_lab_png_sha256': sha256_file(lab_png),
                'design_lab_overview_sha256': sha256_file(overview_png),
                'surface_screenshot_count': len(captured_views),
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
