"""Browser acceptance for AXX LIVE client: fake transport + real AudioWorklet capture.

Run: python scripts/test-freefall-live-ui.py
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import socketserver
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / '1.AXX'


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()


def start_static():
    handler = functools.partial(QuietHandler, directory=str(APP))
    server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


INIT_SCRIPT = r"""
(() => {
  try {
    navigator.mediaDevices.enumerateDevices = async () => [];
  } catch {}
  window.__TAURI__ = {
    core: { invoke: async (name, args) => {
      const desktop = { workWidth: 1920, workHeight: 1080, spaceLeft: 1000, spaceRight: 920, spaceAbove: 540, spaceBelow: 540 };
      if (name === 'native_status') return { native: true, backendReady: false, shortcut: 'Alt+Shift+A', desktop };
      if (name === 'desktop_layout') return { ...desktop, ...(args || {}) };
      if (name === 'dictation_shortcut') return { shortcut: { key: 68, modifiers: 7, activation: 'toggle' }, registered: true };
      if (name === 'dictation_control') return args?.request?.action === 'audio_devices' ? { devices: [] } : { microphone_open: false };
      if (name === 'backend_request') return {};
      if (name === 'live_socket_url') return 'ws://fake.invalid/live';
      return null;
    } },
    event: { listen: async () => () => {} }
  };
  window.__fflTest = {
    requests: [], controls: [], frames: [], sockets: [], ttsEvents: [], followups: [],
    emitFrame: null, ttsHelpers: null, socket: null
  };
  window.__axxLiveTest = {
    speakReply(event, helpers) {
      window.__fflTest.ttsEvents.push({ ...event });
      window.__fflTest.ttsHelpers = helpers;
      helpers.started(82);
      return true;
    },
    onFollowup(event) {
      window.__fflTest.followups.push({ ...event });
    }
  };
  window.__installLiveTransport = async () => {
    const baseProfile = {
      id: 'axx-live-default', name: 'AXX LIVE — DEFAULT', assistant_active: true,
      auto_start_voice_on_session: true,
      audio: { full_duplex: true, sample_rate: 16000, frame_ms: 20, vad: { speculative_ms: 140, endpoint_ms: 300, extended_endpoint_ms: 600 } },
      tts: { silent_mode: false }, authorization: { level: 'P3', auto_grant: false }
    };
    class FakeSocket {
      constructor() { this.readyState = 1; this.bufferedAmount = 0; window.__fflTest.socket = this; }
      send(data) {
        if (typeof data === 'string') {
          const message = JSON.parse(data);
          window.__fflTest.controls.push(message);
        } else {
          const bytes = new Uint8Array(data);
          const view = new DataView(data);
          window.__fflTest.frames.push({
            bytes: bytes.byteLength, magic: String.fromCharCode(bytes[0], bytes[1], bytes[2], bytes[3]),
            version: view.getUint8(5), header: view.getUint16(6, true), seq: view.getUint32(8, true),
            capture: view.getFloat64(12, true), rate: view.getUint16(20, true), samples: view.getUint16(22, true)
          });
        }
      }
      emit(event) { this.onmessage?.({ data: JSON.stringify(event) }); }
      close() { this.readyState = 3; }
    }
    window.__axxLiveTransport = {
      request: async (method, path, body) => {
        window.__fflTest.requests.push({ method, path, body });
        if (method === 'GET' && path === '/axx-api/live/profile') return { profile: baseProfile };
        if (path === '/axx-api/live/session/start') return {
          session: { live_session_id: 'live-test-1', conversation_id: body.conversation_id, duplex_degraded: false, state: 'idle' },
          ticket: 't'.repeat(43), ws_path: '/axx-api/live/socket?ticket=' + 't'.repeat(43), profile: baseProfile
        };
        if (path === '/axx-api/live/session/stop') return { stopped: true };
        return { ok: true };
      },
      socketUrl: async () => 'ws://fake-live.invalid/axx-api/live/socket',
      createSocket: async () => new FakeSocket(),
      getUserMedia: async () => {
        const track = {
          label: 'Micrófono de prueba', readyState: 'live',
          getSettings: () => ({ echoCancellation: true, noiseSuppression: true, autoGainControl: true, sampleRate: 48000 }),
          getCapabilities: () => ({ echoCancellation: [true] }),
          stop() {}, addEventListener() {}
        };
        return { getAudioTracks: () => [track], getTracks: () => [track] };
      },
      aecAvailable: true,
      createAudioPipeline: async ({ onFrame }) => {
        window.__fflTest.emitFrame = rms => {
          const pcm = new Int16Array(320).fill(Math.round((rms || 0) * 32767));
          onFrame({ pcm: pcm.buffer, rms: rms || 0, sampleRate: 16000, monoMs: performance.now() });
        };
        return { stop() {} };
      }
    };
  };
})();
"""

REAL_INIT = r"""
(() => {
  try {
    navigator.mediaDevices.enumerateDevices = async () => [];
  } catch {}
  window.__TAURI__ = {
    core: { invoke: async (name, args) => {
      const desktop = { workWidth: 1920, workHeight: 1080, spaceLeft: 1000, spaceRight: 920, spaceAbove: 540, spaceBelow: 540 };
      if (name === 'native_status') return { native: true, backendReady: false, shortcut: 'Alt+Shift+A', desktop };
      if (name === 'desktop_layout') return { ...desktop, ...(args || {}) };
      if (name === 'dictation_shortcut') return { shortcut: { key: 68, modifiers: 7, activation: 'toggle' }, registered: true };
      if (name === 'dictation_control') return args?.request?.action === 'audio_devices' ? { devices: [] } : { microphone_open: false };
      if (name === 'backend_request') return {};
      if (name === 'live_socket_url') return 'ws://fake.invalid/live';
      return null;
    } },
    event: { listen: async () => () => {} }
  };
  window.__fflReal = { controls: [], frames: [], socket: null };
  class FakeSocket {
    constructor() { this.readyState = 1; this.bufferedAmount = 0; window.__fflReal.socket = this; }
    send(data) {
      if (typeof data === 'string') window.__fflReal.controls.push(JSON.parse(data));
      else window.__fflReal.frames.push(new Uint8Array(data));
    }
    emit(event) { this.onmessage?.({ data: JSON.stringify(event) }); }
    close() { this.readyState = 3; }
  }
  window.__installRealTransport = () => {
    const profile = { id: 'axx-live-default', name: 'AXX LIVE — DEFAULT', auto_start_voice_on_session: true,
      audio: { full_duplex: true }, tts: { silent_mode: false }, authorization: { level: 'P3', auto_grant: false } };
    window.__axxLiveTransport = {
      request: async (method, path, body) => {
        if (path === '/axx-api/live/profile') return { profile };
        if (path === '/axx-api/live/session/start') return {
          session: { live_session_id: 'live-real-1', conversation_id: body.conversation_id, duplex_degraded: false },
          ticket: 'r'.repeat(43), ws_path: '/axx-api/live/socket', profile };
        return { stopped: true, ok: true };
      },
      socketUrl: async () => 'ws://fake-real.invalid/axx-api/live/socket',
      createSocket: async () => new FakeSocket()
    };
  };
})();
"""


def check_main(page, base):
    page.goto(base, wait_until='domcontentloaded')
    page.wait_for_function('() => Axx && Axx.freefallLive && Axx.freefallLive._state && Axx.freefallLive._state.ui && Axx.freefallLive._state.ui.launch', timeout=15000)
    page.evaluate('() => window.__installLiveTransport()')
    page.evaluate("() => { if (Axx.companion?.data?.prefs) Axx.companion.data.prefs.mutedAll = false; Axx.companion?.openChat?.(false); }")
    page.wait_for_timeout(300)
    page.evaluate("() => { const p = document.getElementById('panel'); if (p) { p.hidden = false; p.dataset.view = 'chat'; } const cw = document.getElementById('chat-workspace'); if (cw) cw.hidden = false; Axx.chatWorkspace = { ready: true, active: { id: 'conv-ui' } }; }")
    page.wait_for_function("() => { const b = document.querySelector('#freefall-live-launch'); return b && b.getBoundingClientRect().width > 0 && b.getBoundingClientRect().height > 0; }", timeout=8000)
    page.click('#freefall-live-launch')
    page.wait_for_function("() => Axx.freefallLive.active && Axx.freefallLive.sessionId === 'live-test-1'", timeout=8000)
    assert page.locator('#freefall-live-panel').is_visible()
    # ONE TOUCH: never show "Escuchando" before a real captured frame arrives.
    assert 'Preparando' in page.locator('#ffl-state-label').inner_text()
    assert page.evaluate('() => Axx.freefallLive.capturing') is False
    # The clock answers by itself, even with a window under assistance; anything else about time goes to the model.
    assert page.evaluate("() => ['¿Qué hora es?','Que hora es.','oye, ¿qué hora es ahora?','dime la hora','¿Qué día es hoy?','¿a qué estamos hoy?','¿A qué hora es la reunión?','pon un temporizador de una hora','¿qué hora es en Tokio?','¿Y qué hora es ahí?','¿qué hora es ahí?','¿Y qué día es?'].map(q => Axx.clockIntent(q)?.type || null)") == ['time'] * 4 + ['date'] * 2 + [None] * 6
    assert page.evaluate("() => /^(Son las|Es la) \\d{1,2}:\\d\\d\\s[ap]\\.\\sm\\.$/.test(Axx.companion.runLocal({type: 'time'}))")
    assert not page.locator('#freefall-live-chip').is_visible()  # the open panel already shows the status
    page.click('#ffl-close')
    assert page.locator('#freefall-live-chip').is_visible()  # a hidden panel leaves the chip to reopen it
    page.click('#freefall-live-chip')
    assert page.locator('#freefall-live-panel').is_visible()
    assert page.locator('#ffl-hud-mode').count() == 1
    assert page.locator('#ffl-mic-toggle').count() == 1
    assert page.locator('#ffl-mute-reply').count() == 1
    assert page.locator('#ffl-share-screen').count() == 1
    assert page.locator('#ffl-text-input').count() == 1
    assert page.locator('#ffl-text-send').count() == 1
    assert page.locator('#ffl-takeover').count() == 1
    assert page.locator('#ffl-quick-settings').count() == 1
    assert page.locator('#ffl-setup-open').count() == 1
    # Frames are packed as AXL1 binary 16 kHz/20 ms; first frame transitions to listening.
    page.evaluate("() => window.__fflTest.emitFrame(0.004)")
    page.wait_for_function('() => window.__fflTest.frames.length >= 1')
    page.wait_for_function("() => Axx.freefallLive.capturing && document.querySelector('#ffl-state-label').textContent === 'Escuchando'")
    frame = page.evaluate('() => window.__fflTest.frames[0]')
    assert frame['magic'] == 'AXL1' and frame['version'] == 1 and frame['header'] == 24
    assert frame['rate'] == 16000 and frame['samples'] == 320 and frame['bytes'] == 664, frame
    # Server events update compact states and stable/provisional transcript.
    # A question the service dropped takes its buttons with it.
    asked = page.evaluate("""() => { const ws = window.__fflTest.socket, S = Axx.freefallLive._state;
      ws.emit({type:'action_awaiting_permission', plan_id:'q1', say_yes:true, question:'¿Le doy a Cinco?'}); const before = !!S.ask;
      ws.emit({type:'permission_answered', approved:false, expired:true, plan_id:'q0'}); if (!S.ask) return ['older'];
      ws.emit({type:'permission_answered', approved:false, dropped:true, plan_id:'q1'}); return [before, !!S.ask]; }""")
    assert asked == [True, False], asked
    noise = page.evaluate("""() => { const ws = window.__fflTest.socket, local = Axx.freefallLive._state.local, before = local.noise;
      const at = floor => { ws.emit({type:'vad.ready', threshold: floor * 2, noise_floor: floor}); return local.noise; };
      const out = [at(.04), at(.3)]; local.noise = before; return out; }""")
    assert noise == [.04, .05], noise
    page.evaluate("""() => {
      const ws = window.__fflTest.socket;
      ws.emit({type:'speech_started', during_tts:false});
      ws.emit({type:'transcript_partial', stable_prefix:'Abre', provisional_suffix:'Chrome', intent_revision:1});
    }""")
    page.wait_for_function("() => document.querySelector('#ffl-state-label').textContent === 'Comprendiendo'")
    assert 'Abre' in page.locator('#ffl-transcript').inner_text()
    assert 'Chrome' in page.locator('#ffl-transcript').inner_text()
    page.evaluate("""() => {
      const ws = window.__fflTest.socket;
      ws.emit({type:'action_prepared', plan_id:'p1', action:'open_app', command_id:'axx.app.open', partial:true});
    }""")
    assert page.locator('#ffl-state-label').inner_text() == 'Preparando'
    page.evaluate("""() => {
      const ws = window.__fflTest.socket;
      ws.emit({type:'action_started', plan_id:'p1', action:'open_app', command_id:'axx.app.open'});
    }""")
    assert page.locator('#ffl-state-label').inner_text() == 'Actuando'
    page.evaluate("""() => {
      const ws = window.__fflTest.socket;
      ws.emit({type:'action_verified', plan_id:'p1', operation_id:'op-1', command_id:'axx.app.open', action:'open_app', verified:true});
      ws.emit({type:'assistant_reply', text:'Listo, abrí Chrome.', phrases:['Listo, abrí Chrome.'], tts_generation:1, kind:'action_result', tts_active:true});
    }""")
    page.wait_for_function('() => window.__fflTest.ttsEvents.length === 1')
    assert page.locator('#ffl-state-label').inner_text() == 'Actuando'
    assert len(page.evaluate('() => Axx.freefallLive.receipts')) == 1
    # Local double-talk attenuates immediately (< 50 ms) without waiting for backend.
    page.evaluate('() => { window.__fflTest.emitFrame(0.24); window.__fflTest.emitFrame(0.25); }')
    page.wait_for_function('() => window.__fflTest.controls.some(c => c.type === "barge_in.duck")')
    metrics = page.evaluate('() => Axx.freefallLive.metrics')
    duck = page.evaluate('() => window.__fflTest.controls.find(c => c.type === "barge_in.duck")')
    assert duck['latency_ms'] < 50, duck
    assert metrics['localDuckLatencyMs'] is not None and metrics['localDuckLatencyMs'] < 50
    # Backend TTS stop reaches the client; reader stop is acknowledged within 150 ms.
    page.evaluate("""() => {
      const ws = window.__fflTest.socket;
      ws.emit({type:'barge_in_detected', detection:'vad_double_talk', tts_generation:1});
      ws.emit({type:'tts_stop', tts_generation:1, reason:'barge_in_voice', target_ms:150});
    }""")
    page.wait_for_function('() => window.__fflTest.controls.some(c => c.type === "barge_in.stopped")')
    stopped = page.evaluate('() => window.__fflTest.controls.find(c => c.type === "barge_in.stopped")')
    assert stopped['latency_ms'] <= 150, stopped
    assert page.evaluate('() => Axx.freefallLive.metrics.localStopLatencyMs') <= 150
    assert page.locator('#ffl-state-label').inner_text() == 'Interrumpido'
    page.evaluate("""() => {
      const ws = window.__fflTest.socket;
      ws.emit({type:'interruption_classified', classification:{type:'CANCEL_TASK', reason:'cancel_active_task'}, final:true});
    }""")
    assert 'Detuve mi respuesta' in page.locator('#ffl-detail').inner_text()
    # Backchannel resumes only the un-heard text without cancelling work.
    page.evaluate("""() => {
      const ws = window.__fflTest.socket;
      ws.emit({type:'tts_resume', tts_generation:2, remaining_text:'Queda la segunda parte.', phrases:['Queda la segunda parte.'], reason:'backchannel'});
    }""")
    page.wait_for_function('() => window.__fflTest.ttsEvents.length === 2')
    assert page.locator('#ffl-state-label').inner_text() == 'Actuando'
    page.evaluate('() => window.__fflTest.ttsHelpers.done()')
    page.wait_for_function('() => window.__fflTest.controls.some(c => c.type === "tts.done")')
    assert page.locator('#ffl-state-label').inner_text() == 'Escuchando'
    # Follow-up dedupe: same event delivered twice dispatches once.
    page.evaluate("""() => {
      const ws = window.__fflTest.socket;
      const follow = {type:'followup_requested', text:'busca una referencia', source:'composite_followup', intent_revision:3, live_session_id:'live-test-1'};
      ws.emit(follow); ws.emit(follow);
    }""")
    page.wait_for_function('() => window.__fflTest.followups.length === 1')
    time.sleep(0.15)
    assert len(page.evaluate('() => window.__fflTest.followups')) == 1
    # Exercise the production sender beyond the interception hook.
    page.evaluate("""() => {
      window.__routingHook = window.__axxLiveTest.onFollowup;
      delete window.__axxLiveTest.onFollowup;
      window.__routingSend = Axx.companion.send;
      window.__routingCalls = [];
      Axx.companion.send = async (text, options) => window.__routingCalls.push({text, options});
      window.__fflTest.socket.emit({type:'followup_requested', text:'Analiza estas alternativas',
        intent_revision:30, live_session_id:'live-test-1', routing:{available:true,route:'R2',
          model:'saved-pro',provider_name:'saved-cloud',selection_mode:'manual'}});
    }""")
    page.wait_for_function('() => window.__routingCalls.length === 1')
    call = page.evaluate('() => window.__routingCalls[0]')
    assert call['options']['liveRoute']['model'] == 'saved-pro'
    assert call['options']['source'] == 'voice'
    page.evaluate("""() => window.__fflTest.socket.emit({type:'followup_requested',
      text:'Modelo no disponible', intent_revision:31, live_session_id:'live-test-1',
      routing:{available:false,route:'R2',model:null}})""")
    page.wait_for_function("() => document.querySelector('#ffl-detail').textContent.includes('No hay un modelo listo para LIVE')")
    assert page.evaluate('() => window.__routingCalls.length') == 1
    # A question asked while the previous one is still closing is answered, not dropped; what fails is said aloud.
    page.evaluate("""() => {
      const c = Axx.companion; window.__spoken = []; window.__speakReal = c.speakReply; window.__cancelReal = c.cancelRequest;
      c.speakReply = text => window.__spoken.push(text);
      c.pending = {}; c.cancelRequest = () => setTimeout(() => { c.pending = null; }, 300);
      const ask = (text, n) => window.__fflTest.socket.emit({type:'followup_requested', text, intent_revision:n,
        live_session_id:'live-test-1', routing:{available:true,route:'R1',model:'m',provider_name:'p',selection_mode:'manual'}});
      ask('Pregunta mientras cierra', 32);
      setTimeout(() => { c.send = async () => { throw new Error('sin red'); }; ask('Pregunta que falla', 33); }, 900);
    }""")
    page.wait_for_function("() => window.__routingCalls.some(c => c.text === 'Pregunta mientras cierra')")
    page.wait_for_function("() => window.__spoken.some(t => t.includes('sin red'))")
    # An order that takes a moment gets a short word; one that is already done, or a talking owner, does not.
    page.evaluate("""() => { window.__spoken = []; Axx.symbiosis.reader.state = "ended"; const ws = window.__fflTest.socket;
      ws.emit({type:'speech_ended'}); ws.emit({type:'action_started', action:'Abre Word'}); }""")
    page.wait_for_function("() => window.__spoken.length === 1", timeout=10000)
    # Talking over that word silences it and cancels nothing; talking over an answer does interrupt.
    talked = page.evaluate("""() => { const s = Axx.freefallLive._state, t = window.__fflTest, out = [];
      const barge = () => t.controls.filter(c => c.type === 'barge_in.manual').length;
      const duplex = s.duplexFull, lead = s.leadUntil > performance.now(); s.duplexFull = true;
      for (const until of [s.leadUntil, 0]) { s.leadUntil = until; s.tts.active = false; Axx.symbiosis.reader.state = 'speaking';
        const before = barge(); for (let i = 0; i < 2; i++) t.emitFrame(0.4); out.push(barge() - before); }
      s.duplexFull = duplex; t.controls.length = 0; return {lead, out}; }""")
    assert talked == {'lead': True, 'out': [0, 1]}, talked
    page.evaluate("""() => { window.__spoken = []; Axx.symbiosis.reader.state = "ended"; const ws = window.__fflTest.socket;
      ws.emit({type:'action_started', action:'Abre Word'}); ws.emit({type:'speech_started'}); }""")
    page.wait_for_timeout(1000)
    assert page.evaluate('() => window.__spoken') == []
    page.evaluate("() => window.__fflTest.socket.emit({type:'speech_ended'})")
    page.evaluate("() => { Axx.companion.speakReply = window.__speakReal; Axx.companion.cancelRequest = window.__cancelReal; }")
    page.evaluate("""() => {
      Axx.companion.send = window.__routingSend;
      window.__axxLiveTest.onFollowup = window.__routingHook;
    }""")
    # A cut voice goes on from the same place; a click, a cough or «sigue» never leave him without the answer.
    cut = page.evaluate("""async () => {
      const reader=Axx.symbiosis.reader, keep={chunks:reader.chunks,index:reader.index,offset:reader.offset,state:reader.state,play:reader.play,pause:reader.pause};
      const c=Axx.companion, saved=c.data.messages, send=c.send, hook=window.__axxLiveTest.onFollowup, muted=c.data.prefs.mutedAll;
      const ws=window.__fflTest.socket, wait=ms=>new Promise(r=>setTimeout(r,ms)), out={}, asked=[], live=Axx.freefallLive._state, duplex=live.duplexFull;
      const speaking=()=>{reader.chunks=['Primera parte.','Segunda parte larga.'];reader.index=1;reader.state='speaking';};
      const loud=()=>{live.duplexFull=true;live.tts.active=false;for(let i=0;i<4;i++)window.__fflTest.emitFrame(0.3);};
      try {
        delete window.__axxLiveTest.onFollowup;
        c.data.prefs.mutedAll=false; c.send=async text=>{asked.push(text);};
        reader.pause=()=>{reader.state='paused';}; reader.play=()=>{reader.state='speaking';};
        c.data.messages=[{role:'assistant',text:'Primera parte. Segunda parte larga.',source:'model'}];
        speaking(); loud(); out.held=reader.state; await wait(900); out.click=reader.state;
        await wait(700);
        speaking(); loud(); ws.emit({type:'speech_started'}); await wait(900); out.talking=reader.state;
        ws.emit({type:'speech_ended'}); ws.emit({type:'listening_resumed',reason:'empty_transcript'}); out.cough=reader.state;
        await wait(700);
        speaking(); loud(); ws.emit({type:'speech_started'}); ws.emit({type:'speech_ended'});
        ws.emit({type:'followup_requested',text:'sigue',source:'continue',event_seq:901,intent_revision:90,live_session_id:'live-test-1'});
        await wait(50); out.goOn=reader.state; out.at=reader.index; out.askedByGoOn=asked.length;
        await wait(700);
        speaking(); loud(); ws.emit({type:'speech_started'}); ws.emit({type:'speech_ended'});
        const ask=seq=>ws.emit({type:'followup_requested',text:'¿Y cuándo fue?',source:'voice',event_seq:seq,intent_revision:91,live_session_id:'live-test-1',
          routing:{available:true,route:'R1',model:'m',provider_name:'p'}});
        ask(902); ask(902); await wait(200); ask(903); await wait(200);
        out.repeated=asked.length; out.heard=c.data.messages[0].heard;
        return out;
      } finally {live.duplexFull=duplex;if(hook)window.__axxLiveTest.onFollowup=hook;c.send=send;c.data.messages=saved;c.data.prefs.mutedAll=muted;Object.assign(reader,keep);}
    }""")
    assert cut == {'held': 'paused', 'click': 'speaking', 'talking': 'paused', 'cough': 'speaking', 'goOn': 'speaking',
                   'at': 1, 'askedByGoOn': 0, 'repeated': 2, 'heard': 'Primera parte.'}, cut
    # A question asked while an Act works in the chat is answered, and the Act goes on; «para» does stop it.
    act = page.evaluate("""async () => {
      const c=Axx.companion, live=Axx.freefallLive._state, saved={send:c.send,pending:c.pending}, hook=window.__axxLiveTest.onFollowup;
      const ws=window.__fflTest.socket, wait=ms=>new Promise(r=>setTimeout(r,ms)), work=new AbortController(), asked=[], out={};
      const ask=(text,seq)=>ws.emit({type:'followup_requested',text,source:'voice',event_seq:seq,intent_revision:92,live_session_id:'live-test-1',
        routing:{available:true,route:'R1',model:'m',provider_name:'p'}});
      try {
        delete window.__axxLiveTest.onFollowup; live.tts.active=false;
        c.pending=work; c.pendingKind='act';
        c.send=async text=>{const own=c.pending=new AbortController();
          await new Promise(done=>{own.signal.addEventListener('abort',done);setTimeout(done,500);});
          asked.push([text,own.signal.aborted]);if(c.pending===own)c.pending=null;};
        ask('¿Qué hora es en Madrid?',910); await wait(200); ask('¿Y en Tokio?',911); await wait(1500);
        out.asked=asked; out.alive=c.pending===work&&!work.signal.aborted;
        ws.emit({type:'work_cancelled',reason:'user_pause'}); out.stopped=work.signal.aborted;
        return out;
      } finally {c.pendingKind=null;if(hook)window.__axxLiveTest.onFollowup=hook;Object.assign(c,saved);}
    }""")
    assert act == {'asked': [['¿Qué hora es en Madrid?', True], ['¿Y en Tokio?', False]], 'alive': True, 'stopped': True}, act
    # Intent change cancels preparation and negation never executes.
    page.evaluate("""() => {
      const ws = window.__fflTest.socket;
      ws.emit({type:'preparation_invalidated', reason:'intent_changed', text:'Abre Chrome pero no abras Chrome todavía'});
      ws.emit({type:'intent_blocked', reason:'negation', auto_executed:false});
    }""")
    detail = page.locator('#ffl-detail').inner_text()
    assert 'cambió' in detail.lower() or 'no ejecuto' in detail.lower(), detail
    # Manual interrupt and Stop button.
    page.click('#ffl-interrupt')
    page.wait_for_function('() => window.__fflTest.controls.some(c => c.type === "barge_in.manual")')
    page.click('#ffl-stop')
    page.wait_for_function('() => !Axx.freefallLive.active')
    requests = page.evaluate('() => window.__fflTest.requests')
    assert any(r['path'] == '/axx-api/live/session/stop' for r in requests)
    assert not page.locator('#freefall-live-panel').is_visible()
    assert not page.locator('#freefall-live-chip').is_visible()
    # Hotkeys: Ctrl+Alt+L toggles live with resume_session_id; Ctrl+Alt+I interrupts.
    page.keyboard.press('Control+Alt+KeyL')
    page.wait_for_function('() => Axx.freefallLive.active', timeout=5000)
    starts = [r for r in page.evaluate('() => window.__fflTest.requests') if r['path'] == '/axx-api/live/session/start']
    assert starts and starts[-1]['body'].get('resume_session_id') == 'live-test-1', starts[-1] if starts else None
    page.keyboard.press('Control+Alt+KeyI')
    page.wait_for_function('() => window.__fflTest.controls.filter(c => c.type === "barge_in.manual").length >= 2')
    # Esc twice ends LIVE; a single Esc, or Esc while typing in a field, does not.
    page.evaluate("() => document.activeElement && document.activeElement.blur()")
    page.keyboard.press('Escape')
    page.wait_for_timeout(900)
    page.keyboard.press('Escape')
    assert page.evaluate('() => Axx.freefallLive.active')
    page.evaluate("() => { const f = document.createElement('input'); f.id = 'esc-probe'; document.body.append(f); f.focus(); }")
    page.keyboard.press('Escape'); page.keyboard.press('Escape')
    assert page.evaluate('() => Axx.freefallLive.active')
    page.evaluate("() => document.getElementById('esc-probe').remove()")
    page.wait_for_timeout(900)
    page.keyboard.press('Escape'); page.keyboard.press('Escape')
    page.wait_for_function('() => !Axx.freefallLive.active')
    assert any(r['path'] == '/axx-api/live/session/stop' and r['body'].get('reason') == 'escape_twice' for r in page.evaluate('() => window.__fflTest.requests'))
    # Real companion.send, disconnected global chat, inert inference only.
    routed = page.evaluate("""async () => {
      const c=Axx.companion, keys=['provider','model','apiConnection','voiceModel','selection_mode'];
      const original=Object.fromEntries(keys.map(k=>[k,c.data.prefs[k]]));
      const brain=c.brain.chat, connected=c.brain.connected, speak=c.speakReply;
      const calls=[];
      try {
        Object.assign(c.data.prefs,{provider:'none',model:'original-chat',apiConnection:'original-cloud',
          voiceModel:'not-on-global-catalog',selection_mode:'automatic_free'});
        c.brain.connected=false; c.speakReply=()=>{};
        c.brain.chat=async p=>{calls.push({provider:p.provider,model:p.model,
          apiConnection:p.apiConnection,selection_mode:p.selection_mode,allow_fallback:p.allow_fallback});
          return {text:'Respuesta fixture',route:{model:p.model}};};
        const before=Object.fromEntries(keys.map(k=>[k,c.data.prefs[k]]));
        // The history wrapper is unready in this transport-only harness. Exercise
        // its production Companion method; hand-off metadata was checked above.
        await Object.getPrototypeOf(c).send.call(c, 'Compara dos estrategias de ingeniería para darme una recomendación',
          {source:'voice',liveRoute:{available:true,route:'R2',model:'saved-pro',provider_name:'saved-cloud'}});
        return {calls,before,after:Object.fromEntries(keys.map(k=>[k,c.data.prefs[k]])),
          diagnostics:{native:Axx.isNative(),pending:Boolean(c.pending),connecting:Boolean(c.connecting),
            externalBusy:c.externalBusy,messages:c.data.messages?.slice(-2).map(m=>m.text)}};
      } finally {Object.assign(c.data.prefs,original);c.brain.chat=brain;c.brain.connected=connected;c.speakReply=speak;}
    }""")
    assert len(routed['calls']) == 1, routed
    assert routed['calls'][0] == {'provider': 'bridge', 'model': 'saved-pro', 'apiConnection': 'saved-cloud',
                                  'selection_mode': 'manual', 'allow_fallback': False}, routed
    assert routed['before'] == routed['after'], routed
    # The model takes a second: LIVE says a short word at once, then the answer, once and complete.
    said = page.evaluate("""async () => {
      const c=Axx.companion, brain=c.brain.chat, read=c.read, muted=c.data.prefs.mutedAll, start=performance.now(), said=[];
      const reader=Axx.symbiosis.reader, chunks=reader.chunks, state=reader.state, play=reader.play, jump=reader.jump;
      try {
        c.data.prefs.mutedAll=false; reader.play=()=>{}; reader.jump=()=>{};
        c.read=text=>{said.push([Math.round(performance.now()-start),text]);reader.chunks=[text];reader.state='speaking';};
        c.brain.chat=async (p,m,s,onDelta)=>{await new Promise(r=>setTimeout(r,1000));onDelta('La luna mueve el mar. ');
          return {text:'La luna mueve el mar. Eso son las mareas.',route:{model:p.model}};};
        await Object.getPrototypeOf(c).send.call(c,'Explícame qué son las mareas del mar',
          {source:'voice',liveRoute:{available:true,route:'R1',model:'m',provider_name:'p'}});
        return {said,chunks:reader.chunks.slice(),quick:Axx.voicePhrases.filter(x=>x.context==='why_lead').map(x=>x.text)};
      } finally {c.brain.chat=brain;c.read=read;c.data.prefs.mutedAll=muted;Object.assign(reader,{chunks,state,play,jump});}
    }""")
    assert len(said['said']) == 1 and said['said'][0][0] < 700 and said['said'][0][1] in said['quick'], said
    assert ' '.join(said['chunks'][1:]) == 'La luna mueve el mar. Eso son las mareas.', said
    # The answer fails after that word: he hears it. With LIVE's own mute, nothing sounds at all.
    heard = page.evaluate("""async () => {
      const c=Axx.companion, brain=c.brain.chat, read=c.read, muted=c.data.prefs.mutedAll, live=Axx.freefallLive, out={};
      const reader=Axx.symbiosis.reader, keep={chunks:reader.chunks,state:reader.state,play:reader.play,jump:reader.jump};
      try {
        c.data.prefs.mutedAll=false; reader.play=()=>{}; reader.jump=()=>{};
        for (const quiet of [false,true]) {
          const said=[]; reader.state='ended';
          Object.defineProperty(Axx,'freefallLive',{configurable:true,writable:true,value:Object.create(live,{active:{value:true},repliesMuted:{value:quiet}})});
          c.read=text=>{said.push(text);reader.chunks=[text];reader.state='speaking';};
          c.brain.chat=async()=>{await new Promise(r=>setTimeout(r,500));throw new Error('sin red');};
          c._forceVoiceReplyOnce=true;
          await Object.getPrototypeOf(c).send.call(c,'Explícame qué son las mareas del mar',{source:'voice',liveRoute:{available:true,route:'R1',model:'m',provider_name:'p'}});
          out[quiet?'muted':'loud']=said;
        }
        return out;
      } finally {Object.defineProperty(Axx,'freefallLive',{configurable:true,writable:true,value:live});c._forceVoiceReplyOnce=false;c.brain.chat=brain;c.read=read;c.data.prefs.mutedAll=muted;Object.assign(reader,keep);}
    }""")
    assert len(heard['loud']) == 2 and heard['loud'][1].startswith('No pude responderte'), heard
    assert heard['muted'] == [], heard
    # What he cut, or what failed, reaches the next question marked as unanswered; a half answer is kept.
    history = page.evaluate("""async () => {
      const c=Axx.companion, brain=c.brain.chat, speak=c.speakReply, saved=c.data.messages, sent=[];
      const ask=(text,chat)=>{c.brain.chat=chat;return Object.getPrototypeOf(c).send.call(c,text,
        {source:'voice',liveRoute:{available:true,route:'R1',model:'m',provider_name:'p'}});};
      const cut=words=>(p,m,signal,onDelta)=>new Promise((_,no)=>{if(words)onDelta(words);
        signal.addEventListener('abort',()=>no(new DOMException('x','AbortError')));setTimeout(()=>c.pending.abort(),50);});
      try {
        c.speakReply=()=>{}; c.data.messages=[];
        await ask('Explícame qué son las mareas',cut(''));
        await ask('Explícame qué es la gravedad',cut('La gravedad atrae'));
        await ask('Explícame por qué llueve tanto',async()=>{throw new Error('sin red');});
        await ask('Explícame qué es un eclipse',async(p,m)=>{sent.push(p.max_tokens,...m.slice(1).map(x=>x.content));return {text:'ok',route:{model:'m'}};});
        return sent;
      } finally {c.brain.chat=brain;c.speakReply=speak;c.data.messages=saved;}
    }""")
    assert history[:7] == [1200, 'Explícame qué son las mareas', '(Esto quedó sin contestar.)', 'Explícame qué es la gravedad',
                           'La gravedad atrae', 'Explícame por qué llueve tanto', '(Esto quedó sin contestar.)'], history
    # The model is reminded last that nothing was executed, so it cannot answer «ya lo hice» to a misheard order.
    assert len(history) == 10 and history[7].startswith('Explícame qué es un eclipse') and history[8].startswith('Ahora es ') and 'si una herramienta de este turno lo confirmó' in history[9], history
    return page.evaluate('() => window.__fflTest.requests.length')


def check_real_worklet(page, base):
    page.goto(base, wait_until='domcontentloaded')
    page.wait_for_function('() => Axx && Axx.freefallLive && Axx.freefallLive._state && Axx.freefallLive._state.ui && Axx.freefallLive._state.ui.launch', timeout=15000)
    page.evaluate('() => window.__installRealTransport()')
    page.evaluate("() => { if (Axx.companion?.data?.prefs) Axx.companion.data.prefs.mutedAll = false; Axx.companion?.openChat?.(false); }")
    page.wait_for_timeout(300)
    page.evaluate("() => { const p = document.getElementById('panel'); if (p) { p.hidden = false; p.dataset.view = 'chat'; } const cw = document.getElementById('chat-workspace'); if (cw) cw.hidden = false; Axx.chatWorkspace = { ready: true, active: { id: 'conv-real' } }; }")
    page.wait_for_function("() => { const b = document.querySelector('#freefall-live-launch'); return b && b.getBoundingClientRect().width > 0 && b.getBoundingClientRect().height > 0; }", timeout=8000)
    page.click('#freefall-live-launch')
    page.wait_for_function("() => Axx.freefallLive.active && Axx.freefallLive.metrics.worklet === 'audio_worklet' && Axx.freefallLive.metrics.sentFrames > 0", timeout=12000)
    metrics = page.evaluate('() => Axx.freefallLive.metrics')
    assert metrics['sentFrames'] > 0 and metrics['worklet'] == 'audio_worklet', metrics
    frames = page.evaluate('() => window.__fflReal.frames.slice(0, 4).map(f => ({bytes: Array.from(f.slice(0, 4)).map(c => String.fromCharCode(c)).join(""), len: f.length, isArrayBuffer: true}))')
    assert frames and frames[0]['bytes'] == 'AXL1' and frames[0]['len'] == 664, frames
    controls = page.evaluate('() => window.__fflReal.controls.map(c => c.type)')
    assert 'client.info' in controls and 'audio.start' in controls, controls
    page.evaluate('() => Axx.freefallLive.stop()')
    page.wait_for_function('() => !Axx.freefallLive.active')
    return len(frames)


def main():
    server, port = start_static()
    base = f'http://127.0.0.1:{port}/Axx.html'
    results = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("AXX_TEST_CHROMIUM") or None, headless=True)
        try:
            context = browser.new_context(viewport={'width': 1360, 'height': 900}, reduced_motion='reduce')
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda err: errors.append(str(err)))
            page.add_init_script(INIT_SCRIPT)
            results['main_requests'] = check_main(page, base)
            results['main_page_errors'] = errors[:5]
            context.close()
        finally:
            browser.close()
        # Separate context with fake media devices for the real AudioWorklet + getUserMedia path.
        browser2 = p.chromium.launch(executable_path=os.environ.get("AXX_TEST_CHROMIUM") or None, headless=True, args=['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', '--autoplay-policy=no-user-gesture-required'])
        try:
            context3 = browser2.new_context(viewport={'width': 1360, 'height': 900}, reduced_motion='reduce', permissions=['microphone'])
            page3 = context3.new_page()
            errors3 = []
            page3.on('pageerror', lambda err: errors3.append(str(err)))
            page3.add_init_script(REAL_INIT)
            results['real_worklet_frames'] = check_real_worklet(page3, base)
            results['real_worklet_page_errors'] = errors3[:5]
            assert not errors3, errors3
            context3.close()
        finally:
            browser2.close()
    server.shutdown()
    print(json.dumps(results, ensure_ascii=False, indent=2))
    assert not results.get('main_page_errors'), results


if __name__ == '__main__':
    main()
