"""Exercise the production Lab on an isolated, local Chromium renderer."""
from __future__ import annotations
import functools
import http.server
import json
import socketserver
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build' / 'v5-editing'


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def exercise(page, port):
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.set_default_timeout(10000)
    page.add_init_script("window.Axx=window.Axx||{};window.__TAURI__={core:{invoke:async(name,args)=>{const desktop={workWidth:1440,workHeight:900,spaceLeft:900,spaceRight:540,spaceAbove:500,spaceBelow:400};if(name==='native_status')return{native:true,backendReady:false,shortcut:'Alt+Shift+A',desktop};if(name==='desktop_layout')return{...desktop,...args};return null;}},event:{listen:async()=>()=>{}}};window.chrome={webview:{postMessage(){},addEventListener(){},removeEventListener(){}}};")
    page.goto(f'http://127.0.0.1:{port}/Axx.html', wait_until='domcontentloaded')
    page.wait_for_function('() => !!window.Axx?.liveUiBridge?.openDesignLab && !!Axx.interfaceTheme && !!Axx.phase7')
    ev = page.evaluate
    click = page.click

    def open_lab():
        ev("() => Axx.companion.openFeature('settings')")
        ev("() => Axx.liveUiBridge.openDesignLab()")
        page.wait_for_selector('#dl-preview-slot #view-settings:not([hidden])')

    def change(key, value):
        page.locator(f'#dl-controls [data-setting="{key}"]').evaluate(
            "(el,v) => {el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}))}", value)

    def snap(name):
        page.screenshot(path=str(OUT / (name + '.png')), animations='disabled')

    storage = """() => ['axx.prefs.v1','axx.appearance.v1','axx.interface.theme','axx.interface.customization']
      .map(k=>localStorage.getItem(k))"""
    ev("() => Axx.interfaceTheme.apply('dark')")
    before = ev(storage)
    cycles = []
    for _ in range(3):
        open_lab()
        page.fill('#dl-filter', 'conversacion')
        assert page.locator('#dl-surface-list [data-view=chat]').count() == 1
        page.fill('#dl-filter', '')
        assert page.locator('#dl-surface-list [aria-current=page]').count() == 1
        original = ev('Axx.prefs.get()')
        snap('dark-open')
        page.locator('.dl-recipe-item', has_text='Titanium Pearl').click()
        assert ev('Axx.interfaceTheme.value') == 'light'
        assert before == ev(storage)
        click('#dl-undo')
        assert ev('Axx.prefs.get()') == original
        assert ev('Axx.interfaceTheme.value') == 'dark'
        click('#dl-redo')
        assert ev('Axx.interfaceTheme.value') == 'light'
        click('#dl-compare')
        assert ev('Axx.interfaceTheme.value') == 'dark'
        click('#dl-compare')
        assert ev('Axx.interfaceTheme.value') == 'light'
        if not cycles:
            snap('light-recipe')
        click('#dl-cancel')
        assert ev(storage) == before
        assert ev('!Axx.prefs.hasTransaction && !Axx.designLab && !Axx.designLabPreview')
        cycles.append(ev('Axx.materials.stats().live'))
    assert len(set(cycles)) == 1, cycles
    open_lab()
    assert page.locator('.dl-colors button').count() == 11
    click('.dl-colors button[aria-label$="Coral"]')
    assert ev('Axx.interfaceTheme.accent') == '#e2a394'
    click('#dl-undo')
    ev('''() => {
      window.originalToolbar = document.querySelector('#mp-toolbar');
      window.penOwner = document.querySelector('#mp-desktop').parentNode;
      window.penClicked = false;
      originalToolbar.addEventListener('click', () => { window.penClicked = true; }, {once:true});
    }''')
    click('#dl-surface-list [data-feature=magicpen]')
    page.wait_for_selector('#dl-preview-slot #view-magicpen #mp-toolbar')
    assert ev("document.querySelector('#mp-toolbar') === originalToolbar && !Axx.magicPen.isOpen()")
    click('#dl-preview-slot #mp-interact')
    assert ev("!window.penClicked && !Axx.magicPen.isOpen() && document.querySelector('[data-scope=component]').getAttribute('aria-pressed') === 'true'")
    snap('pen-toolbar')
    for feature, cls in [('acts', 'acts'), ('codestudio', 'code')]:
        page.locator(f'#dl-surface-list [data-feature={feature}]').click()
        page.wait_for_selector(f'#view-agent .axx-{cls}-studio:not([hidden])')
        assert ev("document.getElementById('mp-desktop').parentNode === penOwner && document.getElementById('mp-desktop').hidden")
        assert not page.is_visible('#appearance-apply')
        snap(feature)
        for width, height in [(390,844), (1440,900)]:
            page.set_viewport_size({'width': width, 'height':height})
            page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
            panel = page.locator(f'#view-agent .axx-{cls}-studio')
            assert panel.evaluate('n=>n.clientWidth>0 && n.scrollWidth<=n.clientWidth+1'), feature
            if feature == 'codestudio':
                editor = panel.locator('.axx-code-main')
                assert editor.evaluate('n=>n.clientWidth >= n.parentNode.clientWidth * .8'), width
            if width == 390:
                snap(feature+'-compact')
    page.locator('#dl-surface-list [data-feature=settings]').click()
    assert not page.is_visible('#appearance-apply')
    click('[data-scope=surface]')
    page.select_option('#dl-field-fontFamily', 'serif')
    page.select_option('#dl-field-motion', 'reduced')
    change('light', 0)
    ev("""() => {
      const button = document.getElementById('download-diagnostics');
      button.scrollIntoView({block:'center',behavior:'instant'});
      Axx.designLab.selectElement(button);
    }""")
    assert page.input_value('#dl-field-fontFamily') == 'serif'
    assert page.input_value('#dl-field-motion') == '0'
    assert page.input_value('#dl-field-light') == '0'
    page.select_option('#dl-field-shape', 'circle')
    change('fontSize', 18)
    change('color', '#dfa8ed')
    style = """() => {
        const el=document.querySelector('#download-diagnostics');
        const css=getComputedStyle(el);
        return [css.fontSize,css.color,css.borderTopLeftRadius,el.dataset.shape];
    }"""
    assert ev('''() => {
      const panel=document.querySelector('#panel').getBoundingClientRect();
      const canvas=document.querySelector('#dl-preview-area').getBoundingClientRect();
      return panel.left>=canvas.left && panel.top>=canvas.top && panel.right<=canvas.right && panel.bottom<=canvas.bottom;
    }''')
    draft = ev(style)
    assert draft == ['18px','rgb(223, 168, 237)','50%','circle'], draft
    snap('dark-element')
    # Use real Tab navigation across the sticky action row, with no scroll helper.
    page.focus('#dl-field-shape')
    for _ in range(60):
        page.keyboard.press('Tab')
        if ev("document.activeElement.closest('.dl-inspector-actions') !== null"):
            break
        assert ev("""() => {
          const box=document.activeElement.getBoundingClientRect();
          const top=document.querySelector('.dl-inspector').getBoundingClientRect().top;
          const end=document.querySelector('.dl-inspector-actions').getBoundingClientRect().top;
          return box.top>=top-1 && box.bottom<=end+1;
        }"""), ev('document.activeElement.outerHTML.slice(0,120)')
    else:
        raise AssertionError('Inspector actions unreachable via keyboard')
    assert ev("""() => {
      const node=document.createElement('div');
      const h=Axx.materials.create({element:node, ownerId:'qa-reset',material:'smoked-glass',level:'solid',patch:{tint:'1, 2, 3',blur:13}});
      try {
        Axx.materials.update(h,{replacePatch:true,patch:{blur:10}});
        if (h.patch.tint || h.patch.blur!==10) return false;
        Axx.materials.update(h,{replacePatch:true,patch:null});
        return h.patch===null;
      } finally { Axx.materials.destroy(h); }
    }""")
    click('.dl-control:has(#dl-field-fontSize) .dl-reset')
    assert ev(style)[0] != '18px'
    assert ev(style)[1:] == draft[1:]
    click('#dl-undo')
    assert ev(style) == draft
    click('[data-scope=surface]')
    click('#dl-rollback')
    assert ev(style) == draft and not ev("Axx.prefs.get('surfaces.view-settings.fontFamily')")
    click('#dl-undo')
    assert ev("Axx.prefs.get('surfaces.view-settings.fontFamily')") == 'serif'
    safety = ev("""() => {
      const p=Axx.prefs, base=JSON.stringify(p.get());
      const bad=['{', 'null', '{"schema":"axx.prefs.v1","data":null}',
        JSON.stringify({schema:'axx.prefs.v1',data:{appearance:{theme:'dark',accent:'x'}}}),
        JSON.stringify({schema:'axx.prefs.v1',data:{icons:{custom:{'user:deadbeef':'<image/>'}}}}),
        JSON.stringify({schema:'axx.prefs.v1',data:{surfaces:{'view-settings':{components:{'body *':{color:'#111111'}}}}}}),
        JSON.stringify({schema:'axx.prefs.v1',data:{motion:{preset:'spring'},extra:'ñ'.repeat(34000)}})];
      const rejected=bad.filter(s=>{try{p.importConfig(s);return false}catch{return true}}).length;
      p.set('__proto__.modified', true);
      return rejected===bad.length&&!({}).modified&&base===JSON.stringify(p.get());
    }""")
    assert safety
    custom = ev("""() => Axx.icons.importCustomSvg('<svg xmlns="http://www.w3.org/2000/svg"><circle cx="12" cy="12" r="5"/></svg>')""")
    config = ev('Axx.prefs.exportConfig()')
    assert custom in json.loads(config)['data']['icons']['custom']
    click('#dl-undo')
    assert custom not in ev("Axx.icons.listLoaded()")
    page.set_input_files('#dl-file', dict(name='valid.json', mimeType='application/json', buffer=config.encode()))
    page.wait_for_function("() => document.querySelector('#dl-output').textContent.includes('Preferencias en vista previa')")
    assert custom in ev("Axx.icons.listLoaded()")
    assert json.loads(config)['data'] == json.loads(ev('Axx.prefs.exportConfig()'))['data']
    assert before == ev(storage)
    ev("""() => {
      window.writeBackup = Storage.prototype.setItem;
      Storage.prototype.setItem = function(key,v) {
        if (key === Axx.prefs.KEY) throw new DOMException('Sin espacio', 'QuotaExceededError');
        return window.writeBackup.call(this,key,v);
      };
    }""")
    click('#dl-apply')
    assert ev('Axx.prefs.hasTransaction') and before == ev(storage)
    assert 'Sin espacio' in page.inner_text('#dl-output')
    ev('() => {Storage.prototype.setItem=window.writeBackup}')
    click('#dl-apply')
    assert not ev('Axx.prefs.hasTransaction')
    assert ev(style) == draft, ev(style)
    page.reload(wait_until='domcontentloaded')
    page.wait_for_function('() => !!window.Axx?.liveUiBridge?.openDesignLab && !!Axx.interfaceTheme && !!Axx.phase7')
    ev("() => Axx.companion.openFeature('settings')")
    page.wait_for_selector('#download-diagnostics[data-axx-customized]', state='attached')
    assert ev(style) == draft, ev(style)
    assert custom in ev('Axx.icons.listLoaded()')
    assert not errors, errors
    return dict(material_counts_after_close=cycles, saved_style_after_restart=draft,
                rejected_imports=7, quota_failure_keeps_draft=True, errors=errors)


if __name__ == '__main__':
    OUT.mkdir(exist_ok=True, parents=True)
    handler = functools.partial(QuietHandler, directory=str(ROOT / '1.AXX'))
    with socketserver.ThreadingTCPServer(('127.0.0.1', 0), handler) as server:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                result = exercise(browser.new_page(viewport={'width': 1440, 'height': 900},
                                                   reduced_motion='reduce'), server.server_address[1])
                result.update(chromium=browser.version, native=False)
                (OUT / 'result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf8')
                print(result)
            finally:
                browser.close()
                server.shutdown()
