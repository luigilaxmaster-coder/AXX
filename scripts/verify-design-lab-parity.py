"""Compare the real canvas, live controls, navigation and a fresh renderer."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location('personalization', Path(__file__).with_name('verify-personalization.py'))
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)


def exercise(page, port):
    errors = renderer.load_renderer(page, port)
    ev = page.evaluate
    settings = '#view-personalize'
    card = settings + ' .axx-live-studio-card'
    tabs = settings + ' .p7-tabs'
    panel = page.locator('#panel')
    snapshots = renderer.ROOT / 'build' / 'lab-parity'
    snapshots.mkdir(parents=True, exist_ok=True)

    def show():
        ev("Axx.companion.openFeature('personalize')")
        page.wait_for_selector(card)
        page.wait_for_timeout(500)

    def state():
        page.mouse.move(4, 4)
        page.wait_for_timeout(1150)
        return ev("""() => {
          const css = selector => getComputedStyle(document.querySelector(selector));
          const p=css('#panel'), h=css('#view-personalize .axx-live-studio-card h3');
          const button=css('#view-personalize .axx-live-lab-cta');
          return {radius:p.borderRadius, surface:p.backgroundColor, blur:p.backdropFilter,
            title:h.color, text:h.fontSize, tab:css('#view-personalize .p7-tabs button').color,
            accent:p.getPropertyValue('--accent').trim(), material:button.backgroundColor,
            glow:button.boxShadow, font:h.fontFamily};
        }""")

    def edit():
        page.locator(card + ' .axx-live-lab-cta').click()
        page.wait_for_selector('#dl-preview-slot #view-personalize')
        page.wait_for_selector('#dl-controls [data-setting=shape]')

    def field(key):
        return page.locator('#dl-controls [data-setting=' + key + ']')

    def pick(selector):
        ev('selector=>Axx.designLab.selectElement(document.querySelector(selector))', selector)
        page.wait_for_selector('#dl-field-color')

    show()
    ev("Axx.liveUiBridge.applyRecipe('obsidian-signature')")
    before = state()
    revision = ev('Axx.prefs.revision')
    edit()
    field('radius').select_option('xs')
    field('material').select_option('crystal')
    field('font').select_option('serif')
    page.click('[data-scope=surface]')
    field('accent').fill('#8855cc')
    pick(tabs)
    field('color').fill('#ebbbee')
    pick(card)
    field('color').fill('#bad6fc')
    field('fontSize').fill('18')
    pick(card + ' .axx-live-lab-cta')
    field('material').select_option('metallic')
    field('light').fill('90')
    preview = state()
    print('preview',preview,flush=True)
    assert preview['radius']=='8px' and preview['accent']=='#8855cc'
    assert preview['title']=='rgb(186, 214, 252)' and preview['tab']=='rgb(235, 187, 238)'
    assert preview['text']=='18px' and 'Georgia' in preview['font']
    assert preview['material']!=before['material'] and preview['glow']!='none'
    page.click('#dl-close')
    assert ev("Axx.prefs.transactionDirty && !!Axx.designLab")
    page.click('#dl-apply')
    page.wait_for_selector('#axx-design-lab-modal',state='detached')
    after = state()
    print('saved',after,flush=True)
    assert after == preview
    assert 'ql-content' not in ev("JSON.stringify(Axx.prefs.get('surfaces.view-personalize.components'))")
    assert ev("""() => Axx.contextualProfiles.componentTarget(document.querySelector('#view-personalize'),
      '#view-personalize div:nth-of-type(1) > section.axx-live-studio-card:nth-of-type(1) > div.ql-content:nth-of-type(5) > div.axx-live-studio-head:nth-of-type(1) > button.axx-chip.axx-live-lab-cta') === document.querySelector('#view-personalize .axx-live-lab-cta')""")
    assert ev("JSON.parse(localStorage.getItem(Axx.prefs.KEY)).revision")==revision+1
    panel.screenshot(path=snapshots/'saved.png')
    ev("Axx.companion.openFeature('chat')")
    page.wait_for_selector('#view-chat')
    assert panel.evaluate("n=>getComputedStyle(n).borderRadius")=='8px'
    show()
    assert state()==after
    edit()
    field('radius').select_option('pill')
    page.keyboard.press('Control+s')
    page.wait_for_selector('#axx-design-lab-modal',state='detached')
    after['radius']='40px'
    assert state()==after
    page.reload(wait_until='domcontentloaded')
    page.wait_for_function('()=>window.Axx?.phase7 && Axx.liveUiBridge?.openDesignLab')
    show()
    restarted=state()
    print('reloaded',restarted,flush=True)
    assert restarted==after and not errors, errors
    panel.screenshot(path=snapshots/'reloaded.png')
    return {'errors':errors,'persisted':after}


if __name__ == '__main__':
    print(renderer.run_browser(exercise))
