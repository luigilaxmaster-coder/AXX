"""Real expanded catalog; isolated browser/IPC fixture, never installed acceptance."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location('renderer', Path(__file__).with_name('verify-personalization.py'))
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)
ROOT = renderer.ROOT
OUT = ROOT / 'build' / 'apex-catalog'


def exercise(page, port):
    errors = renderer.load_renderer(page, port)
    page.wait_for_function('() => !!Axx.flow && Axx.FEATURES.length > 20')
    identity = page.evaluate('JSON.stringify(Axx.app.store.data.settings)')
    favorites = page.evaluate('localStorage.getItem("axx.flow.favorites")')
    appearance = page.evaluate('() => ({form: Axx.app.renderer.form, palette: Axx.app.renderer.palette})')
    rows = []
    cases = [(1366, 768, 1), (390, 844, 1)]
    if ARGS.stage == 'after':
        cases += [(320, 568, 1), (360, 800, 1), (412, 915, 1), (1024, 768, 1.25),
                  (1920, 1080, 1.5), (1366, 768, 2), (390, 844, 2)]
    original_page = page
    for width, height, scale in cases:
        extra_context = None
        if scale != 1:
            extra_context = original_page.context.browser.new_context(
                viewport={'width': width, 'height': height}, device_scale_factor=scale, reduced_motion='reduce')
            page = extra_context.new_page()
            errors += renderer.load_renderer(page, port)
            page.wait_for_function('() => !!Axx.flow')
        else:
            page = original_page
        page.set_viewport_size({'width': width, 'height': height})
        for theme in ('dark', 'light'):
            page.evaluate('t => Axx.interfaceTheme.apply(t)', theme)
            page.evaluate("() => { Axx.flow.nav.catalog(); Axx.flow.render(); }")
            page.wait_for_selector('#flow-library:visible')
            page.wait_for_timeout(350)
            assert page.evaluate('Axx.interfaceTheme.value') == theme
            assert page.evaluate('document.body.dataset.uiTheme') == theme
            filename = f'{ARGS.stage}-{theme}-{width}' + (f'-dpr{scale}' if scale != 1 else '') + '.png'
            page.screenshot(path=str(OUT / filename))
            inventory = page.evaluate("""() => ({
              registered: Axx.FEATURES.map(f=>({id:f.id,title:f.title,view:f.view})),
              shown:[...document.querySelectorAll('#flow-grid [data-tool]')].map(b=>b.dataset.tool),
              tabs:[...document.querySelectorAll('#flow-tabs [role=tab]')].map(b=>b.textContent.trim()),
              tabColors:[...document.querySelectorAll('#flow-tabs [role=tab]')].map(b=>({text:b.textContent.trim(),
                button:getComputedStyle(b).color,label:getComputedStyle(b.querySelector('span')).color,
                background:getComputedStyle(b).backgroundColor})),
              placement:['flow-sheet','flow-library'].map(id=>({id,inline:document.getElementById(id).style.cssText,
                position:getComputedStyle(document.getElementById(id)).position,parent:document.getElementById(id).parentElement.id})),
              box:(()=>{const r=document.querySelector('#flow-library').getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height};})()
            })""")
            if ARGS.stage == 'after':
                assert set(inventory['shown']) == {f['id'] for f in inventory['registered']}
                assert len(inventory['shown']) == len(set(inventory['shown']))
                if width <= 600:
                    assert inventory['box']['width'] >= width-26, inventory
                checks = page.evaluate("""() => {
                  const root=document.querySelector('#flow-library');
                  const overflow=[root,...root.querySelectorAll('button,strong,.flow-tool-description,.flow-tool-availability')]
                    .filter(n=>n.scrollWidth>n.clientWidth+2).map(n=>n.textContent.trim());
                  const tabs=[...document.querySelectorAll('#flow-tabs button')];
                  const targets=[...tabs,document.querySelector('#flow-back'),document.querySelector('#flow-collapse'),
                    ...document.querySelectorAll('#flow-grid button')];
                  const small=targets.filter(n=>{const r=n.getBoundingClientRect();return r.width<43.5||r.height<43.5;}).map(n=>n.getAttribute('aria-label'));
                  const rgba=s=>(s.match(/[\\d.]+/g)||[]).map(Number);
                  const over=(a,b)=>[0,1,2].map(i=>a[i]*(a[3]??1)+b[i]*(1-(a[3]??1)));
                  const background=n=>{const colors=[];for(let p=n;p;p=p.parentElement)colors.unshift(rgba(getComputedStyle(p).backgroundColor));
                    return colors.reduce((b,a)=>a.length>=3?over(a,b):b,[255,255,255]);};
                  const lum=a=>a.slice(0,3).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4)
                    .reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0);
                  const badContrast=[...root.querySelectorAll('h2,.flow-catalog-intro,.flow-catalog-summary,.flow-library-foot,#flow-tabs span,.flow-tool strong,.flow-tool-description,.flow-tool-availability')]
                    .map(n=>{const a=lum(rgba(getComputedStyle(n).color)),b=lum(background(n));return {text:n.textContent.trim(),ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};})
                    .filter(x=>x.ratio<4.5);
                  const badIconContrast=[...root.querySelectorAll('#flow-grid .flow-tool > [data-tool] > svg')]
                    .map(n=>{const fg=rgba(getComputedStyle(n).color);const bg=background(n.parentElement);
                      const a=lum([fg[0]*(fg[3]??1)+bg[0]*(1-(fg[3]??1)),fg[1]*(fg[3]??1)+bg[1]*(1-(fg[3]??1)),fg[2]*(fg[3]??1)+bg[2]*(1-(fg[3]??1))]),b=lum(bg);
                      return {text:n.closest('[data-tool]')?.getAttribute('aria-label')||'',ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};})
                    .filter(x=>x.ratio<3);
                  const availability=[...root.querySelectorAll('#flow-grid .flow-tool-availability')].map(n=>n.textContent.trim());
                  const clipped=[...root.querySelectorAll('#flow-grid .flow-tool')].filter(card=>card.scrollHeight>card.clientHeight+2)
                    .map(card=>card.querySelector('[data-tool]')?.getAttribute('aria-label')||'');
                  return {overflow,small,badContrast,badIconContrast,missingAvailability:availability.filter(x=>!x).length,clipped};
                }""")
                assert not checks['overflow'], checks
                assert not checks['small'], checks
                assert not checks['badContrast'], checks
                assert not checks['badIconContrast'], checks
                assert checks['missingAvailability'] == 0, checks
                assert not checks['clipped'], checks
                inventory['legibility_checks'] = checks
            rows.append({'width': width, 'height': height, 'scale': scale, 'theme': theme, **inventory})
        if extra_context:
            extra_context.close()
    page = original_page
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.evaluate('JSON.stringify(Axx.app.store.data.settings)') == identity, 'Avatar settings changed'
    assert page.evaluate('localStorage.getItem("axx.flow.favorites")') == favorites, 'Quick access changed'
    assert page.evaluate('() => ({form: Axx.app.renderer.form, palette: Axx.app.renderer.palette})') == appearance, 'Avatar renderer changed'
    if ARGS.stage == 'after':
        check_interactions(page)
    assert not errors, errors
    return {'rows': rows, 'page_errors': errors, 'avatar_settings_preserved': True,
            'radial_favorites_preserved': True, 'scope': 'BROWSER_FIXTURE',
            'motion': 'reduced', 'dpi': 'emulated device_scale_factor, not physical Windows DPI',
            'interaction_checks': ['search', 'escape_clear', 'title_aliases', 'search_tab_clears',
                'keyboard_tabs', 'empty_search', 'clear_refocus', 'failed_write_preserves_accesses',
                'save_restart', 'empty_restart', 'five_new_access_limit', 'category_coverage',
                'availability_labels', 'icon_contrast', 'avatar_renderer_preserved',
                'existing_notes_route'] if ARGS.stage == 'after' else []}


def check_catalog_coverage(page):
    page.evaluate("() => { Axx.flow.openCatalogGroup('all'); }")
    all_ids = set(page.locator('#flow-grid [data-tool]').evaluate_all('(nodes)=>nodes.map(n=>n.dataset.tool)'))
    assert all_ids, 'Todo must show registered functions'
    meta = page.locator('#flow-grid .flow-tool-availability').evaluate_all('(nodes)=>nodes.map(n=>n.textContent.trim())')
    assert len(meta) == len(all_ids) and all(meta), 'Every card needs a real availability label'
    unresolved = page.evaluate("""() => Axx.FEATURES.filter(f => !document.getElementById('view-' + f.view)
        && !['reach','focusNow','tour','magicpen','dictation'].includes(f.id)).map(f => f.id)""")
    assert not unresolved, f'Tools without a real navigation target: {unresolved}'
    assert page.locator('#flow-tabs [aria-label]').count() >= 4
    grouped = set()
    for group in ('create', 'work', 'assist'):
        page.locator(f'#flow-tabs [data-group="{group}"]').click()
        assert page.locator('#flow-tabs [aria-selected="true"]').get_attribute('data-group') == group
        ids = set(page.locator('#flow-grid [data-tool]').evaluate_all('(nodes)=>nodes.map(n=>n.dataset.tool)'))
        assert ids, f'{group} must show functions'
        grouped |= ids
    page.locator('#flow-tabs [data-group="all"]').click()
    assert grouped == all_ids, f'Category coverage differs: {sorted(all_ids - grouped)}'


def check_interactions(page):
    page.locator('#flow-search').fill('Code Studio')
    assert page.locator('#flow-grid [data-tool="codestudio"]').count() == 1
    assert page.locator('#flow-grid [data-tool="codestudio"] strong').inner_text() == 'Code Studio'
    page.screenshot(path=str(OUT / 'after-mobile-code-studio.png'))
    page.locator('#flow-search').press('Escape')
    assert page.locator('#flow-search').input_value() == ''
    assert page.locator('#flow-library').is_visible()
    for query, target in (('Taller de texto', 'textstudio'), ('Preparar imágenes', 'images'),
                          ('Conversación', 'chat'), ('transcribir subtítulos', 'transcript')):
        page.locator('#flow-search').fill(query)
        assert page.locator(f'#flow-grid [data-tool="{target}"]').count() == 1, (query, target)
        page.locator('#flow-search').press('Escape')
    page.locator('#flow-tabs [data-group="all"]').focus()
    page.keyboard.press('End')
    assert page.locator('#flow-tabs [aria-selected="true"]').get_attribute('data-group') == 'assist'
    page.keyboard.press('Home')
    assert page.locator('#flow-tabs [aria-selected="true"]').get_attribute('data-group') == 'all'
    page.locator('#flow-search').fill('Code Studio')
    page.locator('#flow-tabs [data-group="work"]').click()
    assert page.locator('#flow-search').input_value() == ''
    assert page.locator('#flow-tabs [aria-selected="true"]').get_attribute('data-group') == 'work'
    assert page.locator('#flow-grid [data-tool="codestudio"]').count() == 0
    page.locator('#flow-tabs [data-group="all"]').click()
    page.locator('#flow-search').fill('zzzz-no-such-feature')
    assert page.locator('#flow-grid [data-tool]').count() == 0
    assert page.locator('#flow-grid .flow-empty').is_visible()
    page.locator('#flow-search-clear').click()
    assert page.locator('#flow-search').evaluate('(n)=>n===document.activeElement')
    # Storage failure cannot claim to have saved or replace the existing radial.
    page.evaluate("""() => {
      window.__oldFavoriteWrite=Storage.prototype.setItem;
      Storage.prototype.setItem=function(k,v){if(k==='axx.flow.favorites')throw Error('fixture storage failure');return window.__oldFavoriteWrite.call(this,k,v);};
      window.__oldFavorites=[...Axx.flow.favorites];
    }""")
    try:
        target = page.locator('#flow-grid .flow-favorite[aria-pressed="true"]').first
        if not target.count():
            target = page.locator('#flow-grid .flow-favorite').first
        target.scroll_into_view_if_needed()
        target.click()
        assert page.evaluate('JSON.stringify(Axx.flow.favorites)===JSON.stringify(window.__oldFavorites)')
    finally:
        page.evaluate('() => { Storage.prototype.setItem=window.__oldFavoriteWrite; }')
    target = page.locator('#flow-grid .flow-favorite[aria-pressed="true"]').first
    target.scroll_into_view_if_needed()
    target.click()
    saved = page.evaluate('localStorage.getItem("axx.flow.favorites")')
    assert page.evaluate('JSON.stringify(Axx.flow.favorites)') == saved
    page.reload(wait_until='domcontentloaded')
    page.wait_for_function('() => !!Axx.flow')
    assert page.evaluate('JSON.stringify(Axx.flow.favorites)') == saved
    page.evaluate('() => { Axx.flow.nav.catalog(); Axx.flow.render(); }')
    while page.locator('#flow-grid .flow-favorite[aria-pressed="true"]').count():
        target = page.locator('#flow-grid .flow-favorite[aria-pressed="true"]').first
        target.scroll_into_view_if_needed()
        target.click()
    page.reload(wait_until='domcontentloaded')
    page.wait_for_function('() => !!Axx.flow')
    assert page.evaluate('Axx.flow.favorites') == [], 'Empty choice was overwritten on restart'
    page.evaluate('() => { Axx.flow.nav.catalog(); Axx.flow.render(); }')
    for _ in range(5):
        target = page.locator('#flow-grid .flow-favorite[aria-pressed="false"]').first
        target.scroll_into_view_if_needed()
        target.click()
    target = page.locator('#flow-grid .flow-favorite[aria-pressed="false"]').first
    target.scroll_into_view_if_needed()
    target.click()
    assert len(page.evaluate('Axx.flow.favorites')) == 5
    check_catalog_coverage(page)
    # Navigation goes to the actual existing Notes view, not a copied mock panel.
    page.locator('#flow-search').fill('Notas')
    page.locator('#flow-grid [data-tool="notes"]').click()
    page.wait_for_selector('#view-notes:visible')
    assert page.evaluate("Axx.flow.nav.tool") == 'notes'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=('before', 'after'), default='after')
    ARGS = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    result = renderer.run_browser(exercise)
    result['source_sha256'] = hashlib.sha256((ROOT / '1.AXX/Axx.html').read_bytes()).hexdigest()
    result['inputs'] = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in
                        ('1.AXX/Axx.html', '1.AXX/scripts/feature-catalog.css',
                         '1.AXX/scripts/transfer.js', 'scripts/test-apex-catalog.py') if (ROOT / name).exists()}
    (OUT / f'{ARGS.stage}.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({'stage': ARGS.stage, 'cases': len(result['rows']), 'page_errors': result['page_errors']}))
