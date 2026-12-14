"""Same-origin production renderer regression tests. No live accounts or OS actions."""
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("personalization", Path(__file__).with_name("verify-personalization.py"))
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)


def exercise(page, port):
    errors = renderer.load_renderer(page, port)
    ev = page.evaluate
    click = page.click
    current = 'Axx.prefs.revision'
    shape = 'getComputedStyle(document.querySelector("#download-diagnostics")).borderRadius'
    settings = "Axx.companion.openFeature('settings')"
    ev(settings)
    page.wait_for_timeout(900)
    ev("window.avatarBefore=Axx.app.renderer; window.toolsBefore=document.querySelector('#mp-toolbar')")
    peer = page.context.new_page()
    other_errors = renderer.load_renderer(peer, port)
    peer.evaluate(settings)
    peer.wait_for_timeout(600)
    page.bring_to_front()

    def open_lab():
        ev('Axx.liveUiBridge.openDesignLab()')
        page.wait_for_selector('#dl-preview-slot #view-settings:not([hidden])')
        assert ev("Number(document.querySelector('#axx-design-lab-modal').dataset.axxRevision)===Axx.prefs.revision")

    def save():
        click('#dl-apply')
        page.wait_for_selector('#axx-design-lab-modal', state='detached')
        peer.wait_for_function('n=>Axx.prefs.revision===n', arg=ev(current))
        page.wait_for_timeout(400)

    def group(value):
        click('[data-scope=group]')
        page.select_option('#dl-family-shape', value)

    before = ev(shape)
    open_lab()
    assert ev("document.querySelector('.dl-rail').scrollTop===0")
    page.screenshot(path=renderer.OUT/'studio.png')
    click('.dl-colors button[aria-label$="Coral"]')
    page.select_option('#dl-controls [data-setting=shape]', 'capsule')
    page.select_option('#dl-controls [data-setting=theme]', 'light')
    assert ev('Axx.interfaceTheme.accent') != '#e2a394'
    page.select_option('#dl-controls [data-setting=theme]', 'dark')
    assert ev('Axx.interfaceTheme.accent') == '#e2a394'
    save()
    print('global', before, ev(shape), peer.evaluate(shape), ev('Axx.interfaceTheme.accent'), flush=True)
    for tab in (page, peer):
        tab.wait_for_function('()=>'+shape+"==='999px'")
        assert tab.evaluate('Axx.interfaceTheme.accent') == '#e2a394'
        assert tab.evaluate("getComputedStyle(document.querySelector('#view-chat button')).borderRadius") == '999px'
    open_lab()
    group('circle')
    page.screenshot(path=renderer.OUT/'group.png')
    save()
    for tab in (page, peer):
        tab.wait_for_function('()=>'+shape+"==='50%'")
    print('shared group', ev(current), flush=True)
    ev("""()=>{Axx.prefs.set('surfaces.view-settings.components',{
        '#download-diagnostics':{shape:'capsule',color:'#daa5de'},
        '#reset-layout':{shape:'capsule'}})}""")
    open_lab()
    group('squircle')
    save()
    assert ev("Axx.prefs.get('surfaces.view-settings.components')['#download-diagnostics'].shape") == 'capsule'
    open_lab()
    group('circle')
    click('#dl-review summary')
    choice = page.locator('#dl-exceptions input')
    page.wait_for_selector('#dl-exceptions p')
    assert choice.count()==2, page.locator('#dl-exceptions').inner_text()
    choice.nth(1).uncheck()
    click('#dl-exceptions button')
    path = "Axx.prefs.get('surfaces.view-settings.components')"
    result = ev(path)
    assert result['#download-diagnostics']=={'color':'#daa5de'} and result['#reset-layout']['shape']=='capsule', result
    click('#dl-undo')
    assert ev(path)['#download-diagnostics']['shape']=='capsule'
    click('#dl-redo')
    save()
    assert ev(shape)=='50%', ev(shape)
    open_lab()
    click('[data-scope=group]')
    page.locator('.dl-control:has(#dl-family-shape) .dl-reset').click()
    save()
    assert ev(shape)=='999px', ev(shape)
    print('exceptions and inheritance', ev(current), flush=True)
    open_lab()
    preview_buttons = page.locator('#dl-preview-slot #view-settings button:visible')
    preview_buttons.first.click()
    preview_buttons.nth(1).click(modifiers=['Control'])
    assert page.locator('#dl-selected-title').inner_text() == '2 elementos'
    page.select_option('#dl-field-shape','circle')
    assert ev("Object.values("+path+").filter(v=>v.shape==='circle').length") == 2
    click('.dl-control:has(#dl-field-shape) .dl-reset')
    assert ev("Object.values("+path+").every(v=>v.shape!=='circle')")
    click('#dl-cancel')
    assert ev(path)==result
    print('multi-select and reset', flush=True)
    open_lab()
    group('circle')
    click('.dl-bulk summary')
    for view in ['view-settings', 'view-chat']:
        page.check('[data-group-view='+view+']')
    page.select_option('#dl-family-shape','capsule')
    for view in ['view-settings','view-chat']:
        assert ev("Axx.prefs.get('surfaces."+view+".groups.buttons.shape')")=='capsule'
    click('#dl-cancel')
    assert ev(shape)=='999px'
    open_lab()
    group('circle')
    peer.evaluate("Axx.prefs.set('appearance.illumination',63)")
    page.wait_for_function("()=>Axx.prefs.revision==="+str(peer.evaluate(current)))
    click('#dl-apply')
    assert ev('Axx.prefs.hasTransaction')
    click('#dl-cancel')
    assert ev("Axx.prefs.get('appearance.illumination')")==63
    peer.close()
    late = page.context.new_page()
    late_errors = renderer.load_renderer(late,port)
    late.evaluate(settings)
    late.wait_for_function('()=>'+shape+"==='999px'")
    late.reload()
    late.wait_for_function('()=>window.Axx?.phase7 && Axx.prefs.revision==='+str(ev(current)))
    assert late.evaluate(path)==result
    late.close()
    print('conflict and reload',ev(current),flush=True)
    action_ids = """()=>Array.from(document.querySelectorAll('#view-settings [data-action],#mp-toolbar button'),
        e=>[e.id,e.dataset.action,e.dataset.permission])"""
    original = ev(action_ids)
    assert original
    recipes = ev('Axx.liveUiBridge.getRecipes()')
    for recipe in recipes:
        assert ev("id=>Axx.liveUiBridge.applyRecipe(id)", recipe['id'])
        assert ev(action_ids)==original
        assert ev("Axx.app.renderer===avatarBefore && document.querySelector('#mp-toolbar')===toolsBefore")
        assert ev("document.body.style.getPropertyValue('--surface')")==recipe['background']
        assert ev(path)==result
        assert ev("JSON.parse(Axx.prefs.exportConfig()).data.appearance.presetId") == recipe['id']
        assert ev("Number(document.querySelector('#view-personalize').dataset.axxRevision)===Axx.prefs.revision")
    assert not (errors or other_errors or late_errors), (errors,other_errors,late_errors)
    return dict(recipes=len(recipes),revision=ev(current),actions=len(original),errors=errors)


if __name__ == '__main__':
    report = renderer.run_browser(exercise)
    (renderer.OUT / 'universal.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    print(report)
