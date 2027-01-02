"""Integration test of the resident LIVE surface. No provider calls or physical audio."""
import os
import runpy
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/live'
FIXTURE = runpy.run_path(str(ROOT / 'scripts/test-one-touch-live-ui.py'))


def check(page, port):
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.add_init_script(FIXTURE['INIT_SCRIPT'])
    page.goto(f'http://127.0.0.1:{port}/Axx.html')
    page.wait_for_function('() => Axx.oneTouchLive && Axx.freefallLive && Axx.resident')
    page.evaluate("""async () => {
      __installOtTransport();
      __ot.setupCompleted = true;
      const transport = window.__axxLiveTransport, orig = transport.request;
      transport.getUserMedia = async () => {throw new DOMException('Denegado', 'NotAllowedError')};
      transport.request = async (m, path, b) => {
        if (path === '/axx-api/live/providers') return {api_probe:{ok:true,models:['fast-model','new-model']}};
        if (path === '/axx-api/ollama/models') return {available:true,models:[{name:'on-device'},{name:'proxy',remote:true}]};
        return orig(m,path,b);
      };
      document.getElementById('panel').hidden = true;
      window.beforeLive = JSON.stringify(Axx.app.store.data.settings);
      await Axx.freefallLive.start();
    }""")
    page.wait_for_function("() => Axx.freefallLive.active && document.getElementById('ffl-state-label').textContent==='Por texto'")
    for width, height in [(1366, 768), (390, 700), (1024, 640)]:
        page.set_viewport_size({'width': width, 'height': height})
        page.wait_for_timeout(550)
        stage = page.locator('#avatar').bounding_box()
        panel = page.locator('#freefall-live-panel').bounding_box()
        print(width, stage, panel, flush=True)
        for rect in (stage, panel):
            assert abs(rect['x'] + rect['width'] / 2 - width / 2) < 2
            assert rect['y'] >= 0 and rect['y'] + rect['height'] <= height and rect['width'] <= width
        assert stage['y'] < 60 and stage['y'] < panel['y']
        assert page.evaluate("""() => {
          const p=document.getElementById('freefall-live-panel').getBoundingClientRect();
          return Axx.resident.interactiveRegions().some(r=>Math.abs(r.x-p.x)<1 && Math.abs(r.width-p.width)<1);
        }""")
        page.screenshot(path=OUT / f'live-{width}.png', clip={'x':max(0, width/2-260), 'y':0,'width':min(width,520),'height':min(530,height)})
    page.fill('#ffl-text-input', 'Prueba de escritura')
    page.press('#ffl-text-input', 'Enter')
    page.wait_for_function("() => !document.querySelector('#ffl-text-input').value")
    assert page.evaluate("() => __ot.requests.filter(r=>r.path.endsWith('/session/text')).length") == 1
    page.click('#ffl-close')
    page.click('#freefall-live-chip')
    page.click('#ffl-route')
    page.select_option('#ffl-model-source', 'local')
    page.screenshot(path=OUT / 'models.png')
    assert page.locator('#ffl-live-model option', has_text='proxy').evaluate('o=>o.disabled')
    page.select_option('#ffl-model-source', 'cloud')
    page.fill('#ffl-model-search', 'new-model')
    assert page.inner_text('#ffl-model-count') == '1 opción'
    page.select_option('#ffl-live-model', label='new-model · cloud-a')
    page.click('#ffl-settings-save')
    page.wait_for_function("() => __ot.requests.some(r=>r.body?.patch?.provider?.manual_model==='new-model')")
    page.click('.ffl-dialog-close[data-settings-action=close]')
    page.evaluate("""() => {
      delete window.__axxLiveTest.onFollowup;
      Object.assign(Axx.companion.data.prefs,{provider:'chatgpt',selection_mode:'manual',model:'personal'});
      Axx.freefallLive._state.profile.provider = {auto_model:false,connection:'cloud-a',manual_model:'new-model'};
      Axx.companion.send = async (_, opts) => {if(opts.liveRoute?.model==='new-model') opts.onLiveReply('Respuesta <b>recibida</b>');};
      __ot.socket.emit({type:'followup_requested',text:'Prueba',intent_revision:1,
        routing:{available:true,route:'R1',provider_name:'cloud-a',model:'new-model'}});
    }""")
    page.wait_for_function("() => !document.querySelector('#ffl-answer').hidden")
    assert page.inner_text('#ffl-answer') == 'Respuesta <b>recibida</b>'
    assert not page.locator('#ffl-answer b').count()
    page.click('#ffl-more')
    page.click('#ffl-subtitles')
    page.select_option('#ffl-caption-position', 'right')
    page.fill('#ffl-caption-color', '#ffc477')
    page.select_option('#ffl-caption-size', '26')
    page.screenshot(path=OUT / 'caption-settings.png')
    page.click('.ffl-dialog-close[data-settings-action=close]')
    page.click('#ffl-more')
    page.evaluate("""() => {
      __ot.socket.emit({type:'speech_started'});
      __ot.socket.emit({type:'transcript_partial',stable_prefix:'¿Cuál es la',provisional_suffix:'capital de Japón?'});
      __ot.socket.emit({type:'transcript_final',text:'¿Cuál es la capital de Japón?'});
      __ot.socket.emit({type:'assistant_message',text:'La capital de Japón es Tokio.',silent:true});
      __ot.socket.emit({type:'assistant_message',text:'No debe aparecer',live_session_id:'stale'});
    }""")
    assert page.inner_text('#ffl-answer') == 'La capital de Japón es Tokio.'
    assert page.inner_text('#ffl-transcript') == '¿Cuál es la capital de Japón?'
    assert page.evaluate("() => getComputedStyle(document.querySelector('#ffl-answer')).color") == 'rgb(255, 196, 119)'
    assert page.evaluate("() => JSON.parse(localStorage.getItem('axx.live.captions.v1')).position") == 'right'
    assert page.evaluate("() => document.getElementById('ffl-answer').getBoundingClientRect().right > innerWidth*.95")
    page.screenshot(path=OUT / 'subtitles.png')
    page.evaluate("""() => {
      __ot.socket.emit({type:'native.transcript_delta',source:'model',text:'Primer ',transcript_id:'a'});
      __ot.socket.emit({type:'native.transcript_delta',source:'model',text:'fragmento',transcript_id:'a'});
    }""")
    assert page.inner_text('#ffl-answer') == 'Primer fragmento'
    page.evaluate('() => Axx.notch.dockNow()')
    page.wait_for_function('() => Axx.notch.isDocked()')
    page.wait_for_timeout(500)
    page.screenshot(path=OUT / 'docked.png')
    assert page.evaluate("() => getComputedStyle(document.getElementById('stage')).opacity === '1'")
    assert page.locator('#avatar').is_visible()
    assert page.evaluate("() => !Axx.app.renderer.hidden")
    page.click('#ffl-stop')
    page.wait_for_function('() => !Axx.freefallLive.presenting')
    assert page.evaluate("() => beforeLive===JSON.stringify(Axx.app.store.data.settings) && !document.querySelector('#ffl-answer').textContent")
    assert not errors, errors


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    server, port = FIXTURE['start_static']()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.getenv('AXX_TEST_CHROMIUM'), headless=True)
            check(browser.new_page(reduced_motion='reduce'), port)
            browser.close()
    finally:
        server.shutdown()
