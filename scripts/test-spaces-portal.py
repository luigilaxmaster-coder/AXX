"""Browser contract checks for the production Spaces portal. Backend responses are fixtures."""
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.set_content('<main id="portal"></main>')
    page.evaluate("""() => {
      window.calls = [];
      const space = {space_id:'s1', owner_act_id:'FORGE', display_name:'FORGE', lifecycle_state:'READY', revision:1};
      window.Axx = {backendRequest: async (method, path, body) => {
        calls.push({method,path,body});
        if (path.endsWith('/profiles')) return {profiles:[]};
        if (path.endsWith('/resources')) return {space:{...space,revision:2},resource:{resource_id:'r1'}};
        if (path.endsWith('/prepare-resource')) return {space:{...space,revision:3},resource:{path:'C:/space/copy.txt',prepared:true}};
        if (path.endsWith('/run')) return {mission:{mission_id:'m1'}};
        if (path.endsWith('/spaces')) return {spaces:[space]};
        throw Error('Unexpected request');
      }};
    }""")
    page.add_script_tag(path=str(ROOT / '1.AXX/scripts/notch/spaces-portal.js'))
    page.evaluate("""() => Axx.spacesPortal.render(document.querySelector('#portal'), [{name:'file.txt',path:'C:/file.txt'}])""")
    page.get_by_role('button', name='Spaces · Galería').click()
    page.get_by_label('Objetivo de la misión').fill('Revisar archivo')
    assert page.evaluate('calls.every(c => c.method === "GET")')
    page.get_by_role('button', name='Iniciar misión').click()
    page.get_by_role('status').get_by_text('Misión · m1').wait_for()
    calls = page.evaluate('calls')
    assert [c['path'].split('/')[-1] for c in calls if c['method'] == 'POST'] == ['resources','prepare-resource','run']
    assert calls[-3]['body']['revision'] == 3
    assert 'C:/space/copy.txt' in calls[-3]['body']['instruction']
    browser.close()
print('PASS: portal browser contract with fixture backend')
