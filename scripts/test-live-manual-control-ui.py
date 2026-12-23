"""Manual-control UI against inert IPC/media fixtures, never physical control."""
from pathlib import Path
import hashlib
import json
import os
import runpy

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = runpy.run_path(str(ROOT / 'scripts/test-one-touch-live-ui.py'))
OUT = ROOT / 'build/apex-phase2-liveclient/manual-control-ui.json'


def main():
    server, port = FIXTURE['start_static']()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get('AXX_TEST_CHROMIUM') or None, headless=True)
            page = browser.new_page(viewport={'width': 1360, 'height': 900}, reduced_motion='reduce')
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.add_init_script(FIXTURE['INIT_SCRIPT'])
            page.goto(f'http://127.0.0.1:{port}/Axx.html')
            page.wait_for_function('() => Axx.freefallLive && Axx.oneTouchLive')
            page.evaluate('() => window.__installOtTransport()')
            page.evaluate('() => { void Axx.freefallLive.start(); }')
            page.wait_for_function('() => Axx.freefallLive.active && Axx.freefallLive._state.stream')
            page.evaluate('''() => {
              const t=__axxLiveTransport, original=t.request;
              window.__manual={mode:'success',calls:[],stops:0};
              Axx.freefallLive._state.stream.getAudioTracks()[0].stop=()=>__manual.stops++;
              t.request=async(m,p,b)=>{
                if(p!=='/axx-api/live/control') return original(m,p,b);
                __manual.calls.push(structuredClone(b));
                if(__manual.mode==='network') throw Error('Fixture: conexión no confirmada');
                if(__manual.mode==='late') return new Promise(r=>__manual.resolve=r);
                const s=Axx.freefallLive._state.session, release=b.message.type==='control.release';
                const attention=__manual.mode==='uncertain';
                return {ok:!attention,result:{state:release?'waiting_approval':attention?'attention_required':'manual'},
                  session:{...s,live_session_id:b.live_session_id,generation:(s.generation||0)+1,
                    manual_mode:!release,control_owner:release?'waiting_approval':attention?'unknown':'user',
                    control:{epoch:release?s.control.epoch:(s.control?.epoch||0)+1,
                      state:release?'waiting_approval':attention?'attention_required':'manual',
                      cancellation_pending:attention,physical_control:'NOT_VERIFIED'}}};
              };
            }''')
            starts = page.evaluate('() => __ot.requests.filter(r=>r.path.endsWith("/session/start")).length')
            page.click('#ffl-more')  # the key lives behind «Más» since the minimal HUD
            page.click('#ffl-takeover')
            page.wait_for_function('() => Axx.freefallLive._state.session.control?.state === "manual" && !Axx.oneTouchLive.state.controlPending')
            assert page.evaluate('() => __manual.stops>0 && Axx.freefallLive._state.stream===null && !Axx.freefallLive.capturing')
            assert not page.is_enabled('#ffl-share-screen')
            assert page.is_visible('#ffl-release-control') and page.is_enabled('#ffl-release-control')
            assert page.evaluate('''() => {const n=__ot.frames.length;__ot.emitFrame(.1);return n===__ot.frames.length;}''')
            assert page.evaluate('''async () => {
              const original=Axx.companion.send; let calls=0;
              Axx.companion.send=async()=>{calls++};
              __ot.socket.emit({type:'followup_requested',text:'No ejecutar',intent_revision:500,routing:{available:true}});
              await Promise.resolve();
              Axx.companion.send=original;
              return calls===0;
            }''')
            page.click('#ffl-release-control')
            page.wait_for_function('() => Axx.freefallLive._state.session.manual_mode === false && !Axx.oneTouchLive.state.controlPending')
            release = page.evaluate('() => __manual.calls.find(c=>c.message.type==="control.release").message')
            assert release == {'type': 'control.release', 'owner_confirmed': True, 'takeover_epoch': 1, 'generation': 1}, release
            assert page.evaluate('() => Axx.freefallLive._state.stream===null && !Axx.freefallLive.capturing && !Axx.freefallLive._state.localControlHold')
            assert page.evaluate('() => __ot.requests.filter(r=>r.path.endsWith("/session/start")).length') == starts
            checks = ['takeover_stops_local_capture_and_fences_late_frames', 'manual_hold_drops_late_inference_followup', 'owner_release_uses_current_epoch_and_generation',
                      'release_never_restarts_capture_actions_or_native_session']
            page.evaluate('() => __manual.mode="uncertain"')
            page.click('#ffl-takeover')
            page.wait_for_function('() => Axx.freefallLive._state.session.control?.state === "attention_required" && !Axx.oneTouchLive.state.controlPending')
            assert not page.is_enabled('#ffl-release-control')
            assert page.evaluate('() => Axx.freefallLive._state.session.control_owner === "unknown" && Axx.freefallLive._state.localControlHold')
            checks.append('uncertain_cancellation_retains_hold_and_blocks_release')
            page.evaluate('() => __manual.mode="network"')
            page.click('#ffl-takeover')
            page.wait_for_function('() => !Axx.oneTouchLive.state.controlPending')
            assert page.evaluate('() => Axx.freefallLive._state.localControlHold && Axx.freefallLive._state.stream===null')
            assert 'no confirmada' in page.inner_text('#ffl-detail')
            checks.append('network_error_preserves_local_hold_without_fake_receipt')
            page.evaluate('() => __manual.mode="late"')
            page.click('#ffl-takeover')
            page.wait_for_function('() => typeof __manual.resolve === "function"')
            old = page.evaluate('() => Axx.freefallLive.sessionId')
            page.evaluate('() => Axx.freefallLive.stop()')
            page.evaluate('''old => __manual.resolve({ok:true,result:{state:'manual'},session:{live_session_id:old,
              manual_mode:true,generation:999,control:{epoch:999,state:'manual'}}})''', old)
            page.wait_for_function('() => !Axx.oneTouchLive.state.controlPending')
            assert page.evaluate('() => !Axx.freefallLive.active && Axx.freefallLive._state.session === null && !Axx.freefallLive._state.localControlHold')
            checks.append('stop_rejects_late_takeover_response')
            # Pressing LIVE after a takeover gives a session that listens: no resume of the held one, and the paused grant is authorized again.
            page.evaluate('''() => {
              const t=__axxLiveTransport, original=t.request;
              t.request=async(m,p,b)=>{
                if(p.startsWith('/axx-api/authorization/center')) return {profiles:[],active_profile:{profile_id:'pol-1',name:'Personal',preset:'P4',limits:{duration:'until_revoked'}},
                  effective:{active:true,paused:true,persistent:true,level:'P4',profile_id:'pol-1'}};
                if(p.startsWith('/axx-api/authorization/')) (window.__auth=window.__auth||[]).push(p);
                return original(m,p,b);
              };
            }''')
            page.evaluate('() => { void Axx.freefallLive.toggle(); }')
            page.wait_for_function('() => Axx.freefallLive.active && Axx.freefallLive._state.stream')
            body = page.evaluate('() => __ot.requests.filter(r=>r.path.endsWith("/session/start")).pop().body')
            assert 'resume_session_id' not in body, body
            assert page.evaluate('() => __auth') == ['/axx-api/authorization/authorize']
            assert page.evaluate('() => {const n=__ot.frames.length;__ot.emitFrame(.1);return __ot.frames.length===n+1;}')
            checks.append('live_after_takeover_starts_clean_and_listens')
            assert not errors, errors
            OUT.parent.mkdir(parents=True, exist_ok=True)
            paths = ['1.AXX/scripts/live/freefall-live.js', '1.AXX/scripts/live/one-touch-live.js',
                     'scripts/test-live-manual-control-ui.py']
            result = {'fixture_only': True, 'physical_control': 'NOT_RUN', 'checks': checks, 'page_errors': errors,
                      'source_sha256': {f: hashlib.sha256((ROOT / f).read_bytes()).hexdigest() for f in paths}}
            OUT.write_text(json.dumps(result, indent=2), encoding='utf-8')
            print(json.dumps(result))
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
