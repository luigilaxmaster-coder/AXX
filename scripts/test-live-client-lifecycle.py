"""Adversarial browser fixtures for LIVE lifecycle; no provider or physical capture."""
from pathlib import Path
import json
import os
import runpy
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
fixture = runpy.run_path(str(ROOT / 'scripts/test-one-touch-live-ui.py'))
OUT = ROOT / 'build/apex-phase2-liveclient'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    server, port = fixture['start_static']()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get('AXX_TEST_CHROMIUM') or None, headless=True)
            page = browser.new_page(viewport={'width': 1360, 'height': 900}, reduced_motion='reduce')
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.add_init_script(fixture['INIT_SCRIPT'])
            page.goto(f'http://127.0.0.1:{port}/Axx.html')
            page.wait_for_function('() => Axx.freefallLive && Axx.oneTouchLive')
            page.evaluate('() => window.__installOtTransport()')
            page.evaluate('() => { void Axx.freefallLive.start(); }')
            page.wait_for_function('() => Axx.freefallLive.active && Axx.freefallLive.sessionId')
            results = page.evaluate('''async () => {
              const live = Axx.freefallLive, t = window.__axxLiveTransport, st = live._state;
              const original = t.request;
              const check = (v, label) => { if (!v) throw Error(label); return label; };
              const results = [], textCalls = [];
              let resolveFirst;
              t.request = async (m,p,b) => {
                if (p.endsWith('/session/text')) {
                  textCalls.push(b.text);
                  if (b.text === 'primero') return new Promise(r => { resolveFirst = r; });
                  if (b.text === 'incierto') return {};
                  return {ok:true, live_session_id:b.live_session_id};
                }
                return original(m,p,b);
              };
              const first = live.sendText('primero'), second = live.sendText('segundo');
              await Promise.resolve(); await Promise.resolve();
              check(textCalls.join() === 'primero', 'text_serial_order_before_ack');
              resolveFirst({ok:true,live_session_id:live.sessionId});
              check(await first && await second, 'text_explicit_ack');
              results.push(check(textCalls.join() === 'primero,segundo', 'text_serial_order'));
              results.push(check(await live.sendText('incierto') === false, 'uncertain_not_success'));
              const pending = live.sendText('primero'), cancelled = live.sendText('cancelado');
              await Promise.resolve(); await Promise.resolve();
              live.interrupt();
              resolveFirst({ok:true,live_session_id:live.sessionId});
              results.push(check(await pending === false && await cancelled === false && !textCalls.includes('cancelado'), 'interrupt_fences_queue_and_ack'));
              let stopped = 0, played = 0;
              st.native.ctx = {currentTime:0,state:'running',destination:{},
                createBuffer:(_,n,rate) => ({duration:n/rate,getChannelData:()=>new Float32Array(n)}),
                createBufferSource:() => ({connect(){},start(){played++},stop(){stopped++}}),close(){return Promise.resolve()}};
              st.native.sources.add({stop(){stopped++}});
              const reader = Axx.symbiosis.reader;
              const oldStop = reader.stop.bind(reader); let stopCalls=0;
              reader.stop = () => {stopCalls++; oldStop();};
              live.setReplyMuted(true);
              const pcm = btoa(String.fromCharCode(...new Uint8Array(960)));
              window.__ot.socket.emit({type:'native.audio.append',data:pcm,output_generation:999});
              window.__ot.socket.emit({type:'assistant_reply',text:'No audible',tts_generation:100,tts_active:true});
              results.push(check(stopped > 0 && stopCalls > 0 && played === 0 && st.native.sources.size === 0, 'mute_stops_sources_pending_reader_and_late_pcm'));
              live.setReplyMuted(false);
              window.__ot.socket.emit({type:'action_verified',verified:true,operation_id:'bad',receipt:{state:'succeeded',pointing:{point:{x:2,y:3}}}});
              results.push(check(st.native.lastPointing === null, 'missing_target_metadata_rejected'));
              t.request = original;
              return results;
            }''')
            # Composer uncertain ACK preserves the exact draft.
            page.evaluate('''() => { const t=Axx.freefallLive._state.transport, old=t.request; t.request=async(m,p,b)=>p.endsWith('/session/text')?{}:old(m,p,b); }''')
            page.fill('#ffl-text-input', 'Conservar borrador')
            page.click('#ffl-text-send')
            page.wait_for_function("() => !document.querySelector('#ffl-text-send').disabled")
            assert page.input_value('#ffl-text-input') == 'Conservar borrador'
            results.append('uncertain_composer_preserves_draft')
            # Restore fixture transport; socket loss reconnects only with a fresh ticket.
            page.evaluate('() => window.__installOtTransport()')
            before = page.evaluate('() => ({starts:__ot.requests.filter(r=>r.path.endsWith("/session/start")).length, controls:__ot.controls.length, frames:__ot.frames.length})')
            page.evaluate('() => { window.__oldSocket=__ot.socket; window.__stale=__ot.socket.onmessage; __ot.socket.drop(); }')
            page.wait_for_function('() => Axx.freefallLive.active && __ot.socket !== window.__oldSocket', timeout=8000)
            after = page.evaluate('() => ({starts:__ot.requests.filter(r=>r.path.endsWith("/session/start")).length, controls:__ot.controls.length, frames:__ot.frames.length})')
            assert before == after, (before, after)
            assert page.evaluate('() => !Axx.freefallLive.capturing && Axx.freefallLive._state.stream === null')
            page.wait_for_function("() => document.querySelector('#ffl-mic-toggle').textContent === 'Abrir micrófono'")
            assert page.get_attribute('#ffl-mic-toggle', 'aria-pressed') == 'false'
            assert page.evaluate('() => Axx.freefallLive.state') != 'listening'
            page.evaluate('() => __stale({data:JSON.stringify({type:"assistant_reply",text:"viejo",tts_generation:900})})')
            assert page.evaluate('() => !Axx.freefallLive.metrics.events.some(e=>e.data?.text === "viejo")')
            results.append('reconnect_fresh_ticket_no_capture_or_replay_stale_socket_fenced')
            results.append('reconnect_disconnected_microphone_has_no_false_listening_or_toggle')
            # Stop while a reconnection ticket is in flight must prevent attaching its socket.
            page.evaluate('''() => { const t=Axx.freefallLive._state.transport, old=t.request;
              t.request=async(m,p,b)=>p.endsWith('/ticket')?new Promise(r=>window.__ticketResolve=r):old(m,p,b);
              __ot.socket.drop(); }''')
            page.wait_for_function('() => typeof window.__ticketResolve === "function"', timeout=8000)
            page.evaluate('() => Axx.freefallLive.stop()')
            page.evaluate('() => window.__ticketResolve({ticket:"late"})')
            page.wait_for_timeout(100)
            assert page.evaluate('() => !Axx.freefallLive.active && Axx.freefallLive._state.ws === null && Axx.freefallLive._state.reconnect.timer === null')
            results.append('stop_fences_inflight_ticket')
            # The production native reader must recheck generation after async context.resume.
            page.evaluate('() => window.__installOtTransport()')
            page.evaluate('() => { void Axx.freefallLive.start(); }')
            page.wait_for_function('() => Axx.freefallLive.sessionId && Axx.freefallLive.active')
            page.evaluate("""() => {
              const reader=Axx.symbiosis.reader;
              window.__originalVoice={Audio:window.Audio, backend:Axx.backendRequest, attach:Axx.voiceAudio.attach, apply:Axx.voiceAudio.applyContext, voices:Axx.nativeVoice.refreshVoices};
              window.__playCalls=0;
              window.Audio=class {pause(){} removeAttribute(){} load(){} play(){__playCalls++;return Promise.resolve();}};
              Axx.nativeVoice.refreshVoices=async()=>[{name:'piper:fixture',engine:'piper-onnx',language:'es'}];
              Axx.backendRequest=async(m,p)=>p.endsWith('/speech/synthesize')?{mime:'audio/wav',audio_base64:'AAAA',engine:'piper-onnx'}:{};
              Axx.voiceAudio.applyContext=()=>{};
              Axx.voiceAudio.attach=()=>({context:{resume:()=>new Promise(r=>window.__resumeResolve=r)},dispose(){}});
              reader.voiceURI='piper:fixture'; reader.lang='es'; reader.rate=1;
              Axx.freefallLive.setReplyMuted(false);
              reader.setText('Sólo fixture', 'fixture'); reader.speakCurrent();
            }""")
            page.wait_for_function('() => typeof __resumeResolve === "function"')
            page.evaluate('() => { Axx.freefallLive.setReplyMuted(true); __resumeResolve(); }')
            page.wait_for_timeout(100)
            assert page.evaluate('() => __playCalls') == 0
            results.append('native_reader_mute_during_context_resume_discards_old_audio')
            page.evaluate('() => {window.Audio=__originalVoice.Audio;Axx.backendRequest=__originalVoice.backend;Axx.voiceAudio.attach=__originalVoice.attach;Axx.voiceAudio.applyContext=__originalVoice.apply;Axx.nativeVoice.refreshVoices=__originalVoice.voices;}')
            # A repeated failure consumes a bounded exponential retry budget without replay.
            page.evaluate('() => Axx.freefallLive.stop()')
            page.evaluate('() => window.__installOtTransport()')
            page.evaluate('() => { void Axx.freefallLive.start(); }')
            page.wait_for_function('() => Axx.freefallLive.sessionId && Axx.freefallLive.active')
            page.evaluate("""() => { const t=Axx.freefallLive._state.transport, old=t.request;
              window.__failedTickets=0;
              t.request=async(m,p,b)=>{ if(p.endsWith('/ticket')){__failedTickets++;throw Error('fixture network down');}return old(m,p,b);};
              __ot.socket.drop(); }""")
            page.wait_for_function('() => __failedTickets === 3 && Axx.freefallLive._state.reconnect.timer === null', timeout=10000)
            assert page.evaluate('() => !Axx.freefallLive.active && !Axx.freefallLive.capturing')
            results.append('network_failure_retries_bounded_without_capture_or_replay')
            page.evaluate('() => Axx.freefallLive.stop()')
            # Second start in the same chat: it must hear the new numbering and must not show the last start's mute or share.
            page.evaluate('() => window.__installOtTransport()')
            page.evaluate('() => { void Axx.freefallLive.start(); }')
            page.wait_for_function('() => Axx.freefallLive.sessionId && Axx.freefallLive.active')
            page.evaluate("""() => { const s=Axx.freefallLive._state; window.__sid=s.sessionId;
              s.eventCursor={sessionId:s.sessionId,seq:900,generation:9}; s.micMuted=true; s.screenShared=true; Axx.freefallLive.stop(); }""")
            page.wait_for_function('() => !Axx.freefallLive.active')
            page.evaluate('() => window.__installOtTransport()')
            page.evaluate('() => { void Axx.freefallLive.start({resume:true}); }')
            page.wait_for_function('() => Axx.freefallLive.sessionId && Axx.freefallLive.active')
            assert page.evaluate("""() => { const s=Axx.freefallLive._state; let heard=0;
              window.addEventListener('axx-live-event',()=>heard++,{once:true});
              __ot.socket.emit({type:'fixture.first',event_seq:1,generation:2,live_session_id:s.sessionId});
              return s.sessionId===__sid && heard===1 && !s.micMuted && !s.screenShared; }""")
            results.append('second_start_hears_and_shows_its_own_state')
            page.evaluate('() => Axx.freefallLive.stop()')
            assert not errors, errors
            (OUT / 'lifecycle-results.json').write_text(json.dumps({'fixture_only': True, 'checks': results, 'page_errors': errors}, indent=2), encoding='utf-8')
            print(json.dumps({'checks': results, 'page_errors': errors}))
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
