"""LIVE honors explicit ChatGPT selection; inert IPC/audio, no real microphone."""
import json
import os
from pathlib import Path
import runpy
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = runpy.run_path(str(ROOT / 'scripts/test-one-touch-live-ui.py'))


def main():
    server, port = FIXTURE['start_static']()
    checks = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get('AXX_TEST_CHROMIUM') or None, headless=True)
            try:
                page = browser.new_page(viewport={'width': 1360, 'height': 900}, reduced_motion='reduce')
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.add_init_script(FIXTURE['INIT_SCRIPT'])
                page.goto(f'http://127.0.0.1:{port}/Axx.html')
                page.wait_for_function('() => Axx.freefallLive && Axx.oneTouchLive')
                page.evaluate('() => { __installOtTransport(); void Axx.freefallLive.start(); }')
                page.wait_for_function('() => Axx.freefallLive.active && Axx.freefallLive.sessionId')
                page.evaluate('''() => {
                  delete window.__axxLiveTest.onFollowup;
                  window.__connectVoiceCalls=[];
                  Axx.companion.send=async(text,options)=>__connectVoiceCalls.push({text,options});
                  Object.assign(Axx.companion.data.prefs,{provider:'chatgpt',selection_mode:'manual',model:'fixture-connect'});
                  __ot.socket.emit({type:'followup_requested',text:'Pregunta Connect',intent_revision:1,
                    routing:{available:false,route:'R1',provider_name:null,model:'unavailable-ollama'}});
                }''')
                page.wait_for_function('() => __connectVoiceCalls.length === 1')
                call = page.evaluate('() => __connectVoiceCalls[0]')
                assert call['text'] == 'Pregunta Connect' and call['options']['source'] == 'voice', call
                assert 'liveRoute' not in call['options'] and call['options']['liveSessionId'] == 'live-ot-1', call
                checks.append('explicit_connect_uses_existing_chat_transport_even_without_ollama')
                page.evaluate('''() => {
                  Object.assign(Axx.companion.data.prefs,{provider:'bridge',selection_mode:'manual',model:'saved-chat-model'});
                  __ot.socket.emit({type:'followup_requested',text:'Pregunta Hybrid',intent_revision:2,
                    routing:{available:true,route:'R2',provider_name:'saved-ollama',model:'saved-live-model'}});
                }''')
                page.wait_for_function('() => __connectVoiceCalls.length === 2')
                call = page.evaluate('() => __connectVoiceCalls[1]')
                assert call['options']['liveRoute']['provider_name'] == 'saved-ollama', call
                assert page.evaluate('() => Axx.companion.data.prefs.model') == 'saved-chat-model'
                checks.append('hybrid_route_and_saved_chat_model_are_preserved')
                page.evaluate('''() => {
                  Object.assign(Axx.companion.data.prefs,{provider:'chatgpt',selection_mode:'automatic_free'});
                  __ot.socket.emit({type:'followup_requested',text:'Automático bloqueado',intent_revision:3,
                    routing:{available:false,route:'R1',provider_name:null,model:'unavailable'}});
                }''')
                page.wait_for_function("() => document.getElementById('ffl-detail').textContent.includes('No hay un modelo listo para LIVE')")
                assert page.evaluate('() => __connectVoiceCalls.length') == 2
                checks.append('automatic_selection_does_not_silently_switch_to_connect')
                page.evaluate('''() => __ot.socket.emit({type:'followup_requested',text:'avísame en diez minutos',intent_revision:4,source:'own_tool',
                  local:{type:'timer',ms:600000,kind:'timer'},routing:{available:false,route:'R1',provider_name:null,model:'unavailable'}})''')
                page.wait_for_function('() => __connectVoiceCalls.length === 3')
                assert page.evaluate('() => __connectVoiceCalls[2].options.local') == {'type': 'timer', 'ms': 600000, 'kind': 'timer'}
                checks.append('own_timer_needs_no_model')
                before = page.evaluate('() => JSON.stringify(Axx.freefallLive.getProfile())')
                page.evaluate("() => { Axx.freefallLive._state.native.effectiveMode='native'; __ot.socket.emit({type:'native.blocked',reason:'NATIVE_DISABLED',fallback:'hybrid'}); }")
                assert page.evaluate('() => Axx.freefallLive.effectiveMode') == 'hybrid'
                assert page.evaluate('() => JSON.stringify(Axx.freefallLive.getProfile())') == before
                checks.append('blocked_native_reports_actual_hybrid_without_rewriting_profile')
                assert page.evaluate("() => document.getElementById('ffl-unblock-gemini').hidden")
                page.evaluate("() => __ot.socket.emit({type:'native.blocked',reason:'METER_UNAVAILABLE',fallback:'hybrid'})")
                assert not page.evaluate("() => document.getElementById('ffl-unblock-gemini').hidden")
                assert 'Volver a usar Gemini' in page.evaluate("() => document.getElementById('ffl-detail').textContent")
                checks.append('blocked_meter_offers_one_owner_button')
                page.evaluate('() => Axx.freefallLive.stop()')
                assert not errors, errors
                report = {'scope': 'INERT_BROWSER_IPC_AUDIO', 'checks': checks, 'page_errors': errors}
                out = ROOT / 'build/functional/live-connect-routing.json'
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(json.dumps(report, indent=2), encoding='utf-8')
                print(json.dumps(report))
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
