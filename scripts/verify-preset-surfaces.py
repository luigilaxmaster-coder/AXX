"""Apply each style to each eligible production view inside the inert editor."""
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location('personalization', Path(__file__).with_name('verify-personalization.py'))
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)


def exercise(page, port):
    errors = renderer.load_renderer(page, port)
    ev = page.evaluate
    ev("Axx.companion.openFeature('settings')")
    page.wait_for_timeout(900)
    ev('Axx.liveUiBridge.openDesignLab()')
    page.wait_for_selector('#dl-preview-slot #view-settings:not([hidden])')
    start = ev("Axx.prefs.revision")
    ev("window.avatar = Axx.app.renderer")
    entries = ev("""()=>Array.from(document.querySelectorAll('#dl-surface-list [data-feature]'),
        b=>[b.dataset.feature,b.dataset.view,b.textContent])""")
    assert {'settings','magicpen','codestudio','acts'}.issubset({e[0] for e in entries})
    page.select_option('#dl-recipe-list [data-recipe-family]', 'all')
    recipes = ev("Axx.liveUiBridge.getRecipes()")
    assert len(recipes) == 24
    for index, (feature, view, label) in enumerate(entries):
        ev("id=>document.querySelector('#dl-surface-list [data-feature='+id+']').click()",feature)
        page.wait_for_function("title=>document.querySelector('#dl-surface-title').textContent===title",arg=label)
        results = ev("""async view=>{
          const panel = document.querySelector('#dl-preview-slot #panel');
          const target = panel.querySelector('#view-'+view);
          const out = [];
          for (const r of Axx.liveUiBridge.getRecipes()) {
            document.querySelector('#dl-recipe-list [data-live-recipe="'+r.id+'"]').click();
            await new Promise(resolve=>requestAnimationFrame(resolve));
            const style=getComputedStyle(target);
            if (!target.getClientRects().length || document.body.dataset.uiTheme!==r.theme ||
                style.getPropertyValue('--surface').trim().toLowerCase()!==r.background.toLowerCase() ||
                Axx.prefs.get('materials.buttonShape')!==r.shape || Axx.magicPen.isOpen() ||
                !panel.classList.contains('dl-preview-inert') || Axx.app.renderer!==avatar)
              out.push([r.id, target.hidden, style.getPropertyValue('--surface'),document.body.dataset.uiTheme]);
          }
          return out;
        }""",view)
        print(index+1, feature, len(recipes), results[:1], flush=True)
        assert not results and not errors, (feature,results[:2],errors[:2])
    page.click('#dl-cancel')
    assert ev("Axx.prefs.revision")==start
    return dict(views=[e[0] for e in entries],recipes=len(recipes),checks=len(entries)*len(recipes),errors=errors)


if __name__ == '__main__':
    report=renderer.run_browser(exercise)
    (renderer.OUT / 'surfaces.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(report)
