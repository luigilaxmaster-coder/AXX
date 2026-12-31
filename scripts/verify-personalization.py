"""Exercise all real customization tabs and interchangeable styles in an isolated renderer."""
from __future__ import annotations
from collections import Counter
import functools
import http.server
import json
import socketserver
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build' / 'personalization'


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def load_renderer(page, port):
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.set_default_timeout(10000)
    page.add_init_script("window.Axx=window.Axx||{};window.__TAURI__={core:{invoke:async(name,args)=>{const desktop={workWidth:innerWidth,workHeight:innerHeight,spaceLeft:innerWidth/2,spaceRight:innerWidth/2,spaceAbove:innerHeight/2,spaceBelow:innerHeight/2};if(name==='native_status')return{native:true,backendReady:false,shortcut:'Alt+Shift+A',desktop};if(name==='desktop_layout')return{...desktop,...args};return null;}},event:{listen:async()=>()=>{}}};window.chrome={webview:{postMessage(){},addEventListener(){},removeEventListener(){}}};")
    page.goto(f'http://127.0.0.1:{port}/Axx.html', wait_until='domcontentloaded')
    page.wait_for_function('() => !!window.Axx?.liveUiBridge?.openDesignLab && !!Axx.interfaceTheme && !!Axx.phase7')
    return errors


def exercise(page, port):
    requested = set()
    page.on('request', lambda req: requested.add(req.url) if '/assets/presets/' in req.url else None)
    errors = load_renderer(page, port)
    ev = page.evaluate
    click = page.click

    page.set_default_timeout(18000)
    assert not requested, 'Loading thumbnails before opening Personalizar'
    ev("Axx.companion.openFeature('personalize')")
    page.wait_for_selector('#view-personalize .p7-tabs')
    panel = page.locator('#panel')
    before = ev("localStorage.getItem('axx-studio-v2')")
    recipes = ev("Axx.liveUiBridge.getRecipes()")
    assert len({r['id'] for r in recipes}) == len(recipes) == 24
    families = ['luxury','industrial','expressive','minimal']
    assert Counter(r['familyId'] for r in recipes) == {key:6 for key in families}
    assert all(r['schemaVersion']==1 for r in recipes)
    assert len({tuple(r[k] for k in ('shape','radius','density','surface','button','fontFamily','motion'))
                for r in recipes}) == 24, 'Styles differ only in pigment'
    assert ev('''() => Axx.liveUiBridge.getRecipes().every(r =>
        Axx.buttonStudio.meetsAA(r.ink, r.background) &&
        Axx.buttonStudio.meetsAA(r.accent, r.background))''')
    assert ev('''() => ['obsidian-liquid','apple-minimal','visionos-crystal','linen','omox-industrial',
              'camellia','amethyst-prism','glacier','abyss','clay','performance-focus','lilac'].every(
                 id => Axx.liveUiBridge.getRecipe(id)?.legacy)''')
    assert not ev("Axx.liveUiBridge.applyRecipe('unknown-recipe')")
    selector = page.locator('#view-personalize [data-recipe-family]')
    page.wait_for_selector('#view-personalize .axx-recipe-sample.is-loaded')
    assert len(requested) <= 6, 'Loaded a hidden family'
    first = page.locator('#view-personalize [data-live-recipe]').first
    saved = ev('localStorage.getItem(Axx.prefs.KEY)')
    first.hover()
    assert ev('localStorage.getItem(Axx.prefs.KEY)') == saved
    for family in families:
        selector.select_option(family)
        assert page.locator('#view-personalize [data-live-recipe]').count() == 6
    selector.select_option('all')
    assert page.locator('#view-personalize [data-live-recipe]').count() == 24
    old_colors = {}
    assert len({(r['theme'],r['background'],r['shape']) for r in recipes}) == len(recipes)
    for r in recipes:
        button = page.locator('#view-personalize [data-live-recipe="' + r['id'] + '"]')
        revision = ev('Axx.prefs.revision')
        button.click()
        page.wait_for_function('pack => Axx.icons.getPack() === pack',arg=r['iconPack'])
        page.wait_for_function('''id => document.querySelector(
            '#view-personalize [data-live-recipe="'+id+'"] img')?.naturalWidth > 0''',arg=r['id'])
        assert ev('Axx.prefs.revision') == revision + 1, (r['id'],'not one commit')
        assert ev('Axx.interfaceTheme.value') == r['theme']
        assert ev('document.documentElement.dataset.axxScrollWidth') == r['scrollbar']
        assert ev('document.documentElement.getBoundingClientRect().width === innerWidth')
        assert ev('''() => Axx.buttonStudio.meetsAA('#ffffff',
                document.body.style.getPropertyValue('--accent-fill'))''')
        profile = ev('JSON.parse(Axx.prefs.exportConfig()).data')
        appearance = profile['appearance']
        assert appearance['presetId']==r['id'] and profile['icons']['pack']==r['iconPack']
        for key in ('fontScale','iconScale','iconWeight','opacity','illumination','spacing','shadow','scrollbar'):
            assert appearance[key] == r[key], (r['id'],key)
        old_colors[r['theme']] = {'background':r['background'],'text':r['ink'],'icons':r['accent']}
        assert appearance['colors'] == old_colors, (r['id'],'opposite theme changed')
        state = ev("""() => {
          const root = document.documentElement;
          return [document.body.dataset.uiTheme,document.body.style.getPropertyValue('--surface'),
            Axx.interfaceTheme.accent, Axx.prefs.get('materials.buttonShape'),
            Axx.prefs.get('motion.preset'),root.dataset.axxDensity,root.dataset.axxRadius,
            document.getElementById('axx-interface-font').value,
            document.querySelector('#view-personalize [data-live-recipe][aria-pressed=true]')?.dataset.liveRecipe];
        }""")
        expected = [r[k] for k in ('theme','background','accent','shape','motion','density','radius','fontFamily','id')]
        assert state == expected, (state,expected)
        if r['id'] in ('obsidian-signature','omox-racing','lavender-flow','pure-mono'):
            panel.screenshot(path=OUT / (r['id']+'.png'))
    assert ev("localStorage.getItem('axx-studio-v2')") == before
    assert len(requested)==24
    assert ev('Axx.liveUiBridge.applyRecipe("linen")') and ev("Axx.interfaceTheme.value")=='light'
    ev("Axx.prefs.set('appearance',{...Axx.prefs.get('appearance'),textScale:'large',fontScale:1.15})")
    assert ev('Axx.liveUiBridge.applyRecipe("zero-essential")')
    assert ev("Axx.prefs.get('appearance').textScale")=='normal'  # otherwise «Amplio» stays shown and cannot be chosen again
    for width, height in [(390,844),(820,620),(1440,900)]:
        page.set_viewport_size({'width':width,'height':height})
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function('() => !!window.Axx?.liveUiBridge && !!Axx.phase7')
        ev("Axx.companion.openFeature('personalize')")
        page.wait_for_selector('#view-personalize .p7-tabs')
        print(width, panel.bounding_box(), flush=True)
        for key in ('interface','motion','shape','agent','sound'):
            tab = page.locator('.p7-tabs [data-p7-tab='+key+']')
            tab.click()
            view = page.locator('#panel [data-p7-page='+key+']:visible')
            view.wait_for()
            page.wait_for_timeout(300)
            assert view.evaluate("e=>e.scrollTop < 2"), (key,width,'offset')
            if key=='interface':
                selector.select_option('luxury')
                page.wait_for_selector('#view-personalize .axx-recipe-sample.is-loaded')
                panel.screenshot(path=OUT / ('interface-'+str(width)+'.png'))
            metrics = "e=>[e.clientWidth,e.scrollWidth,e.clientHeight,e.scrollHeight,e.scrollTop]"
            w,sw,h,sh,_ = view.evaluate(metrics)
            assert sw<=w+2, (key,width,w,sw)
            assert tab.evaluate('e=>e.scrollWidth <= e.clientWidth+1'),(width,key,'clipped caption')
            assert h>100,(key,width,h)
            if sh>h+2:
                box = view.bounding_box()
                page.mouse.move(box['x']+box['width']*.55,box['y']+min(h*.7, height-box['y']-10))
                page.mouse.wheel(0, 800)
                page.wait_for_function("key=>document.querySelector('#panel [data-p7-page='+key+']').scrollTop>1",arg=key)
                tab.focus()
                page.keyboard.press("End")
                page.wait_for_function("""key=>{
                    const page=document.querySelector('#panel [data-p7-page='+key+']');
                    return page.scrollHeight-page.clientHeight-page.scrollTop<3;
                }""",arg=key,timeout=2500)
                w,sw,h,sh,y=view.evaluate(metrics)
                assert sh-h-y<3,(key,width,h,sh,y)
                if key=='interface':
                    gap = view.locator('.p7-stack:has(#reset-layout) .p7-copy').evaluate(
                        'e=>e.offsetHeight - Array.from(e.children).reduce((n,c)=>n+c.offsetHeight,0)')
                    assert gap < 12, (width,'recovery caption gap',gap)
                    actions = view.locator('.p7-stack:has(#reset-layout) button:visible')
                    widths = actions.evaluate_all('buttons=>buttons.map(b=>b.offsetWidth)')
                    assert len(widths)==3 and max(widths)-min(widths)<=1, (width,widths)
                    panel.screenshot(path=OUT / ('bottom-'+str(width)+'.png'))
                page.keyboard.press("Home")
                if key=='interface':
                    page.keyboard.press("End")
    page.set_viewport_size({'width':1440,'height':900})
    page.reload(wait_until='domcontentloaded')
    page.wait_for_function('() => !!window.Axx?.liveUiBridge && !!Axx.phase7')
    ev("Axx.companion.openFeature('settings')")
    ev("Axx.liveUiBridge.openDesignLab()")
    page.wait_for_selector('#dl-recipe-list [data-live-recipe]')
    assert page.locator('#dl-recipe-list [data-live-recipe]').count()==6
    page.select_option('#dl-recipe-list [data-recipe-family]', 'all')
    assert page.locator('#dl-recipe-list [data-live-recipe]').count()==24
    revision = ev('Axx.prefs.revision')
    stored = ev("localStorage.getItem('axx.interface.customization')")
    click('#dl-recipe-list [data-live-recipe=aurora-glass]')
    assert ev('Axx.prefs.revision') == revision
    assert ev('Axx.interfaceTheme.value') == 'dark'
    assert ev("document.body.style.getPropertyValue('--surface')") == recipes[1]['background']
    page.screenshot(path=OUT / 'gallery-lab.png')
    click('#dl-undo')
    assert ev('Axx.interfaceTheme.value')=='light'
    click('#dl-redo')
    assert ev('Axx.interfaceTheme.value')=='dark'
    click('#dl-cancel')
    assert ev("localStorage.getItem('axx.interface.customization')")==stored
    assert ev('Axx.prefs.revision') == revision
    assert ev("Axx.prefs.get('appearance.presetId')") == 'zero-essential'
    assert not errors, errors
    return {'recipes':len(recipes),'families':len(families),'thumbnails':len(requested),'tabs':5,'sizes':3,'errors':errors}


def run_browser(test):
    OUT.mkdir(exist_ok=True, parents=True)
    handler = functools.partial(QuietHandler, directory=str(ROOT / '1.AXX'))
    # The renderer requests ~100 scripts at once; the default listen backlog (5) makes Windows refuse some.
    server_class = type('Server', (socketserver.ThreadingTCPServer,), {'request_queue_size': 128})
    with server_class(('127.0.0.1', 0), handler) as server:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                result = test(browser.new_context(viewport={'width': 1440, 'height': 900},
                                                   reduced_motion='reduce').new_page(), server.server_address[1])
                result.update(chromium=browser.version, native=False)
                return result
            finally:
                browser.close()
                server.shutdown()


if __name__ == '__main__':
    result = run_browser(exercise)
    (OUT / 'result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf8')
    print(result)
