"""Companion browser review. Run from the repository after node mobile/build.mjs."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from mobile.tests.test_screen_contract import open_page
from mobile.tests.test_widgets_ui import FIXTURE as WIDGETS
from mobile.tests.test_transfer_ui import FIXTURE as FILES
from mobile.tests.test_ui import ROOT as WWW


def render(browser, theme, out, width, height, rows, errors):
    def open_fixture(fixture):
        page = browser.new_page(viewport=dict(width=width, height=height), reduced_motion="reduce")
        page.set_default_timeout(7000)
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.route("https://axx.test/**", lambda route: route.fulfill(path=str(
            WWW / (route.request.url.split("https://axx.test/", 1)[1] or "index.html"))))
        page.add_init_script(fixture + """
          localStorage.setItem('axx.mobile.display', JSON.stringify({theme:'%s',accent:'#2864df'}));
        """ % theme)
        page.goto("https://axx.test/")
        return page

    def snap(name, selector):
        page.locator(selector).first.wait_for(state="visible")
        assert page.locator("html").get_attribute("data-theme") == theme
        page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
        filename = f"{theme}-{width}x{height}-{name}.png"
        details = page.evaluate("""() => {
          const root=document.querySelector('dialog[open]') || document.querySelector('.live-pane:not([hidden])');
          const overflow = [...root.querySelectorAll('button,summary,select,textarea,section,div,form')].filter(el =>
              el.clientWidth && el.scrollWidth > el.clientWidth+1 && getComputedStyle(el).overflowX!=='hidden' &&
              !el.matches('textarea,select')).map(el => el.id || el.className || el.tagName);
          return {root:root.id, widthExcess:root.scrollWidth-root.clientWidth, overflow};
        }""")
        page.screenshot(path=out / filename, animations="disabled")
        rows.append(dict(capture=filename, **details))

    page = open_fixture(WIDGETS)
    page.locator('#sync-status[data-state=complete]').wait_for()
    snap('home', '#open-chat')
    page.locator('#character-options').click()
    snap('preferences', '#character-dialog')
    page.locator('#character-close').click()
    page.locator('[data-pane=chat]').click()
    snap('chat', '.message')
    page.locator('[data-pane=work]').click()
    snap('work', '#work-health')
    page.locator('[data-pane=pc]').click()
    snap('widgets', '.widgets-board meter')
    page.locator('#widgets-edit').click()
    snap('customize', '.widget-pick')
    page.context.close()

    page = open_page(browser, theme=theme)
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.set_viewport_size(dict(width=width, height=height))
    page.locator('[data-pane=pc]').click()
    page.locator('#control-open-pad').click()
    snap('pad', '#control-pad')
    page.locator('[data-control-mode=keyboard]').click()
    snap('keyboard', '#control-keys')
    if out.name != 'before':
        page.locator('#control-acquire').click()
        snap('connected', '#control-stop')
    page.context.close()

    if out.name != 'before':
        page = open_fixture(WIDGETS + """
          localStorage.setItem('axx.mobile.widgets.v1', JSON.stringify(['lyrics']));
          localStorage.setItem('axx.mobile.widgets.lyrics','true');
          localStorage.setItem('axx.mobile.widgets.lyrics.auto','false');
          lyricsData={state:'disabled'};
        """)
        page.locator('#sync-status[data-state=complete]').wait_for()
        page.locator('[data-pane=pc]').click()
        page.get_by_role('button', name='Abrir Motion Studio: letra animada').click()
        snap('studio', '.ms-canvas')
        page.context.close()

    page = open_fixture(FILES)
    page.locator('#sync-status[data-state=complete]').wait_for()
    page.locator('#tfm-launch').click()
    snap('files', '.tf-folder')
    page.context.close()


if __name__ == '__main__':
    kind = sys.argv[1]
    assert kind in ('before', 'after', 'iteration')
    output = Path(__file__).parent / kind
    output.mkdir(exist_ok=True)
    captures, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for t in ['light', 'dark']:
            for w,h in [(390,844),(320,640)]:
                render(browser, t, output, w, h, captures, errors)
        browser.close()
        result = dict(environment=f'Chromium {browser.version}, reduced motion, DPR 1, Capacitor fixtures',
                      base=subprocess.check_output(['git','rev-parse','HEAD'], cwd=ROOT, text=True).strip(),
                      native=False, css_sha256_lf={p.name:hashlib.sha256(p.read_text(encoding='utf8').encode()).hexdigest()
                          for p in sorted((WWW/'css').glob('*.css'))}, captures=captures, errors=errors)
    (output/'manifest.json').write_text(json.dumps(result,indent=2)+'\n', encoding='utf8')
    print('captures',len(captures),'errors',errors)
    print([r for r in captures if r['widthExcess'] > 1 or r['overflow']])
    if errors or (kind == 'after' and any(r['widthExcess'] > 1 or r['overflow'] for r in captures)):
        raise SystemExit(1)
