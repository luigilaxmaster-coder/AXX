"""Source UI acceptance for ONE TOUCH LIVE: HUD, wizard, settings center, audio and presence.

Run: python scripts/test-one-touch-live-ui.py
No installed runtime, physical microphone or network provider is used.
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import socketserver
import threading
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
  try { navigator.mediaDevices.enumerateDevices = async () => [
    { kind: 'audioinput', deviceId: 'mic1', label: 'Micrófono de prueba' },
    { kind: 'audiooutput', deviceId: 'spk1', label: 'Altavoces de prueba' }
  ]; } catch {}
  window.__TAURI__ = { core: { invoke: async (name, args) => {
    const desktop = { workWidth: 1920, workHeight: 1080, spaceLeft: 1000, spaceRight: 920, spaceAbove: 540, spaceBelow: 540 };
    if (name === 'native_status') return { native: true, backendReady: false, shortcut: 'Alt+Shift+A', desktop };
    if (name === 'desktop_layout') return { ...desktop, ...(args || {}) };
    if (name === 'dictation_shortcut') return { shortcut: { key: 68, modifiers: 7, activation: 'toggle' }, registered: true };
    if (name === 'dictation_control') return args?.request?.action === 'audio_devices' ? { devices: [] } : { microphone_open: false };
    if (name === 'backend_request') return {};
    if (name === 'live_socket_url') return 'ws://fake.invalid/live';
    return null;
  } }, event: { listen: async () => () => {} } };
  window.__ot = {
    requests: [], controls: [], frames: [], sockets: [], ttsEvents: [], followups: [], magicPoints: [],
    setupCompleted: false, steps: [], repairCalls: 0, socket: null, emitFrame: null
  };
  window.addEventListener('axx-magic-pen-point', ev => window.__ot.magicPoints.push(ev.detail));
  window.__axxLiveTest = {
    speakReply(event, helpers) { window.__ot.ttsEvents.push({ ...event }); helpers.started(20); return true; },
    onFollowup(event) { window.__ot.followups.push({ ...event }); }
  };
  const profile = () => ({
    id: 'axx-live-default', name: 'AXX LIVE — DEFAULT', assistant_active: true,
    language: 'es-DO', auto_start_voice_on_session: true,
    engine: { mode: 'hybrid', experience_mode: 'automatic', label: 'Automático', auto_native_opt_in: false, duplex_experimental: false },
    audio: { full_duplex: true, sample_rate: 16000, frame_ms: 20, vad: { speculative_ms: 140, endpoint_ms: 300, extended_endpoint_ms: 600 } },
    tts: { silent_mode: false, voice: 'moss', fallback_voice: 'piper', speed: 1, volume: 0.8 },
    authorization: { level: 'P3', auto_grant: false },
    native_live: { enabled: true, model: 'gemini-live-1', vision: { enabled: true, max_fps: 1 },
      privacy: { consent_confirmed: true, send_screen: true, send_camera: false, store: false },
      budget: { billing_plan: 'paid_credits', gdp_credit_eligibility: 'eligible', max_session_minutes: 10,
                max_session_usd: 0.5, max_daily_usd: 2, idle_timeout_seconds: 60, auto_purchase_credits: false } },
    setup: { completed: window.__ot.setupCompleted, version: 1, completed_steps: window.__ot.steps,
      recommended_profile: 'personal', authorization_status: 'PENDING_OWNER_ACCEPTANCE',
      voice: 'moss', voice_fallback: 'piper', input_device: 'auto', output_device: 'auto', initiative: 'I2',
      privacy: { screen_share_default: true, consent_required: true, native_consent_confirmed: true },
      features: { auto_window: true, live_context: true, magic_pen: true } }
  });
  const engine = () => ({
    schema_version: 1, mode: 'hybrid', experience_mode: 'automatic', effective_mode: 'native', label: 'Automático',
    hybrid_default: true, auto_native_opt_in: false, duplex_experimental: false,
    modes: [{ id: 'automatic', label: 'Automático' }, { id: 'hybrid', label: 'Hybrid' }, { id: 'native', label: 'Native Live' }],
    native_live: { admission: { allowed: false, reason: 'HYBRID_DEFAULT' }, vault_state: 'READY',
      profile: profile().native_live, meter: { daily: { estimated_cost_usd: 0 } } },
    systemone: { enabled: false, configured: false, model: 'convaiinnovations/laya-multilingual' },
    ax_connect_reserve_percent: 30, auto_purchase_credits: false
  });
  const readiness = () => ({
    overall: 'READY', can_start: true, conversation_ready: true, setup_completed: window.__ot.setupCompleted,
    engine: { experience_mode: 'automatic', effective_mode: 'hybrid' },
    components: [
      { id: 'microphone', label: 'Micrófono', status: 'READY', detail: 'Micrófono de prueba', remediation: null },
      { id: 'ollama_cloud', label: 'Ollama Cloud', status: 'READY', detail: 'Conexión operativa', remediation: null },
      { id: 'gemini_live', label: 'Gemini Native Live', status: 'NEEDS_ACTION', detail: 'Créditos GDP: unverified', remediation: 'Verifica créditos GDP.' },
      { id: 'budget', label: 'Presupuesto', status: window.__ot.settled ? 'READY' : 'NEEDS_ACTION', detail: 'medidor Native', remediation: window.__ot.settled ? null : 'Gasto sin confirmar.' }
    ],
    issues: [{ id: 'gemini_live', label: 'Gemini Native Live', status: 'NEEDS_ACTION', remediation: 'Verifica créditos GDP.' }],
    model_routes: { R1: { model: 'deepseek-v4.1-flash:1214' }, R2: { model: 'mimo-v2.6-pro' }, R3: { model: 'kimi-k2.7-code' } },
    asr: { state: 'READY', available: true }, speech: { moss: { state: 'AVAILABLE' }, piper: { state: 'AVAILABLE' } },
    permissions: { personal: { status: 'SAVED' } },
    hardware: { cpu_percent: 12, ram_percent: 44, gpu: { state: 'IGPU_OR_CPU' }, hardware_profile: 'igpu_8gb' },
    monitors: { state: 'AVAILABLE', count: 1 }, capture_available: true,
    budget: { ax_connect_reserve_percent: 30, auto_purchase_credits: false, native_meter: { daily: { estimated_cost_usd: 0 } } }
  });
  const setup = () => ({
    completed: window.__ot.setupCompleted, setup: profile().setup,
    steps: [{ step: 1, id: 'inteligencia', label: 'Inteligencia', completed: window.__ot.steps.includes(1) },
            { step: 2, id: 'voz_percepcion', label: 'Voz y percepción', completed: window.__ot.steps.includes(2) },
            { step: 3, id: 'autoridad', label: 'Autoridad', completed: window.__ot.steps.includes(3) }],
    recommended: profile().setup,
    profile: { id: 'personal', name: 'AXX LIVE — PERSONAL', preset: 'P6', initiative: 'I2', status: 'SAVED', auto_grant: false, owner_acceptance_required: true },
    authorization: { broker_available: true, active_profile: null, profiles: [], note: 'No concede permisos.' }
  });
  class FakeSocket {
    constructor() { this.readyState = 1; this.bufferedAmount = 0; window.__ot.socket = this; }
    send(data) {
      if (typeof data === 'string') window.__ot.controls.push(JSON.parse(data));
      else {
        const v = new DataView(data); const b = new Uint8Array(data);
        window.__ot.frames.push({ magic: String.fromCharCode(b[0], b[1], b[2], b[3]), bytes: b.byteLength, seq: v.getUint32(8, true), rate: v.getUint16(20, true), samples: v.getUint16(22, true) });
      }
    }
    emit(event) { this.onmessage?.({ data: JSON.stringify(event) }); }
    close() { this.readyState = 3; }
    drop() { this.readyState = 3; this.onclose?.(); }
  }
  window.__installOtTransport = async () => {
    window.__axxLiveTransport = {
      request: async (method, path, body) => {
        window.__ot.requests.push({ method, path, body });
        if (method === 'GET' && path === '/axx-api/live/profile') return { profile: profile() };
        if (path === '/axx-api/intelligence/ranking') return { entries: [
          { provider: 'cloud-a', kind: 'ollama_cloud', model: 'fast-model', connection: { configured: true, base_url: 'https://ollama.com/v1' },
            availability: { ready: true }, performance: { avg_ms: 1700 }, recommendations: { live: { eligible: true, score: 2.3 } } },
          { provider: 'api-b', kind: 'anthropic', model: 'big-model', connection: { configured: true, base_url: 'https://api.example.test' },
            availability: { ready: true }, performance: { avg_ms: 9000 }, recommendations: { live: { eligible: true, score: 1.0 } } },
          { provider: 'ollama-local', kind: null, model: 'small-local', connection: { configured: true, base_url: 'http://127.0.0.1:11434/v1' },
            availability: { ready: true }, performance: {}, recommendations: { live: { eligible: true, score: 2.5 } } },
          { provider: 'off-c', kind: 'gemini', model: 'off-model', connection: { configured: true }, availability: { ready: false, state: 'missing_key' },
            performance: {}, recommendations: { live: { eligible: false, score: 0 } } }] };
        if (path.startsWith('/axx-api/agents/v1/nexus/activation/models') || path === '/axx-api/speech/models/prepare') {
          if (path.endsWith('/install') && !window.__ot.netUp) throw new Error('sin red');
          if (path.endsWith('/install')) window.__ot.earReady = true;
          return { models: [{ id: 'canary-180m-flash', available: Boolean(window.__ot.earReady) }] };
        }
        if (path === '/axx-api/ollama/models') return { available: false, models: [], message: 'Ollama no disponible' };
        if (path.startsWith('/axx-api/connect/usage')) return { available: true, personal_reserve_percent: 30, windows: [{ remaining_percent: 1 }] };
        if (method === 'POST' && path === '/axx-api/live/profile') {
          if (body?.patch?.engine) Object.assign(profile(), { engine: { ...profile().engine, ...body.patch.engine } });
          return { profile: profile(), backup_created: true, session_applied: { applied: Boolean(body?.live_session_id), native_started: false, native_stopped: false, history_preserved: true } };
        }
        if (path === '/axx-api/live/engine') return engine();
        if (path === '/axx-api/live/setup') return setup();
        if (path === '/axx-api/live/readiness' || path.startsWith('/axx-api/live/readiness?')) return readiness();
        if (path === '/axx-api/live/session/start') {
          return { session: { live_session_id: 'live-ot-1', conversation_id: body.conversation_id, duplex_degraded: false, state: 'idle', intent_revision: 0 },
                   ticket: 't'.repeat(43), ws_path: '/axx-api/live/socket?ticket=' + 't'.repeat(43), profile: profile() };
        }
        if (path === '/axx-api/live/ticket') return { ticket: 'n'.repeat(43), session: { live_session_id: body.live_session_id, intent_revision: 0, screen_shared: false } };
        if (path === '/axx-api/live/session/text') return { ok: true, live_session_id: body.live_session_id };
        if (path === '/axx-api/live/session/stop') return { stopped: true };
        if (path === '/axx-api/live/setup/step') {
          window.__ot.steps = Array.from(new Set([...window.__ot.steps, body?.step]));
          if (body?.step === 3) window.__ot.setupCompleted = true;
          return { ok: true, step: body?.step, accepted: Object.keys(body?.data || {}), warnings: [], setup_status: setup() };
        }
        if (path === '/axx-api/live/budget/settle') { window.__ot.settled = true; return { ok: true, charged: 1, charged_usd: 0.5, available: true }; }
        if (path === '/axx-api/live/setup/gemini') return { ok: true, connection: 'gemini', storage: 'vault_dpapi', verified: false, billing_verified: false };
        if (path === '/axx-api/live/engine/mode') {
          return { profile: profile(), session_applied: { applied: true, native_started: body?.mode === 'native', native_stopped: false, history_preserved: true } };
        }
        if (path === '/axx-api/live/perceive') return { sampled: true, changed: true, native_video_forwarded: true };
        if (path === '/axx-api/live/diagnostics/repair') {
          window.__ot.repairCalls += 1;
          return { ok: true, summary: { repaired: 1, ok: 1, action_required: 1, blocked: 0, not_needed: 0 },
                   actions: [{ check: 'profile', result: 'ok', detail: 'Perfil LIVE válido.' },
                             { check: 'asr_worker', result: 'repaired', detail: 'Worker ASR precalentado.' },
                             { check: 'permissions', result: 'action_required', detail: 'Acepta PERSONAL en Autorizaciones.' }],
                   readiness: readiness() };
        }
        return { ok: true };
      },
      socketUrl: async () => 'ws://fake-live.invalid/axx-api/live/socket',
      createSocket: async () => new FakeSocket(),
      getUserMedia: async () => {
        const track = { label: 'Micrófono de prueba', readyState: 'live', enabled: true,
          getSettings: () => ({ echoCancellation: true, noiseSuppression: true, autoGainControl: true, sampleRate: 48000 }),
          getCapabilities: () => ({ echoCancellation: [true] }), stop() {}, addEventListener() {} };
        return { getAudioTracks: () => [track], getTracks: () => [track] };
      },
      aecAvailable: true,
      createAudioPipeline: async ({ onFrame }) => {
        window.__ot.emitFrame = rms => {
          const pcm = new Int16Array(320).fill(Math.round((rms || 0) * 32767));
          onFrame({ pcm: pcm.buffer, rms: rms || 0, sampleRate: 16000, monoMs: performance.now() });
        };
        return { stop() {} };
      }
    };
  };
})();
"""


def check(page, base):
    page.goto(base, wait_until='domcontentloaded')
    page.wait_for_function('() => Axx && Axx.freefallLive && Axx.oneTouchLive && Axx.freefallLive._state?.ui?.launch', timeout=15000)
    page.evaluate('() => window.__installOtTransport()')
    page.evaluate("() => { if (Axx.companion?.data?.prefs) Axx.companion.data.prefs.mutedAll = false; Axx.companion?.openChat?.(false); }")
    page.wait_for_timeout(350)
    page.evaluate("() => { const p = document.getElementById('panel'); if (p) { p.hidden = false; p.dataset.view = 'chat'; } const cw = document.getElementById('chat-workspace'); if (cw) cw.hidden = false; Axx.chatWorkspace = { ready: true, active: { id: 'conv-ot-1' } }; }")
    page.wait_for_function("() => { const b = document.querySelector('#freefall-live-launch'); return b && b.getBoundingClientRect().width > 0; }", timeout=8000)
    page.click('#freefall-live-launch')
    page.wait_for_function("() => Axx.freefallLive.active && Axx.freefallLive.sessionId === 'live-ot-1'", timeout=8000)
    # The engine is set to native but admission is refused: LIVE must not claim Native before the blocked event arrives.
    assert page.evaluate('() => Axx.freefallLive.effectiveMode') == 'hybrid'
    assert 'Preparando' in page.locator('#ffl-state-label').inner_text()
    page.evaluate('() => window.__ot.emitFrame(0.005)')
    page.wait_for_function("() => Axx.freefallLive.capturing && document.querySelector('#ffl-state-label').textContent === 'Escuchando'", timeout=5000)
    assert page.evaluate("() => document.body.dataset.axxLiveState") == 'listening'

    # Minimal HUD: secondary controls wait behind «Más» until asked for.
    assert page.locator('#ffl-mic-toggle').is_visible() and page.locator('#ffl-stop').is_visible()
    assert not page.locator('#ffl-share-screen').is_visible() and not page.locator('#ffl-quick-settings').is_visible()
    page.click('#ffl-more')
    assert page.locator('#ffl-more').get_attribute('aria-expanded') == 'true'
    assert page.locator('#ffl-share-screen').is_visible() and page.locator('#ffl-quick-settings').is_visible()

    # HUD mode selection applies to the same live session.
    page.select_option('#ffl-hud-mode', 'hybrid')
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/engine/mode' && r.body?.live_session_id === 'live-ot-1' && r.body?.mode === 'hybrid')")
    # Microphone mute toggles local track only; reply mute uses existing profile/control.
    page.click('#ffl-mic-toggle')
    assert page.evaluate('() => Axx.freefallLive._state.micMuted') is True
    assert page.locator('#ffl-mic-toggle').inner_text() == 'Activar micrófono'
    page.click('#ffl-mic-toggle')
    assert page.evaluate('() => Axx.freefallLive._state.micMuted') is False
    page.click('#ffl-mute-reply')
    page.wait_for_function("() => window.__ot.controls.some(c => c.type === 'reply.mute')")
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/profile' && r.body?.patch?.tts?.silent_mode === true)")
    page.click('#ffl-mute-reply')
    page.wait_for_function("() => window.__ot.controls.some(c => c.type === 'reply.unmute')")
    # Text composer enters the same persistent LIVE session.
    page.fill('#ffl-text-input', 'Hola desde texto')
    page.click('#ffl-text-send')
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/session/text' && r.body?.text === 'Hola desde texto' && r.body?.live_session_id === 'live-ot-1')")
    assert page.locator('#ffl-text-input').input_value() == ''
    # Manual takeover is an explicit, server-confirmed control change (d3a2e60a): local input stops, sharing is
    # disabled while the owner holds control, and release carries the current epoch/generation.
    page.evaluate('''() => {
      const t=__axxLiveTransport, original=t.request; window.__otControl=[];
      t.request=async(m,p,b)=>{
        if(p!=='/axx-api/live/control') return original(m,p,b);
        __otControl.push(structuredClone(b));
        // Mirrors backend/live/http_api.py: {ok, result: handle_control(...), session: get_session(...)}.
        const s=Axx.freefallLive._state.session, release=b.message.type==='control.release';
        const generation=(s.generation||0)+1, epoch=release?s.control.epoch:(s.control?.epoch||0)+1;
        const state=release?'waiting_approval':'manual', owner=release?'waiting_approval':'user';
        return {ok:true,result:{ok:true,manual_mode:!release,control_owner:owner,state,takeover_epoch:epoch,generation,cancellation_pending:false,receipt:null},
          session:{...s,live_session_id:b.live_session_id,generation,manual_mode:!release,control_owner:owner,
            control:{epoch,state,cancellation_pending:false,physical_control:'NOT_VERIFIED'}}};
      };
    }''')
    page.click('#ffl-takeover')
    page.wait_for_function("() => window.__otControl.some(c => c.message?.type === 'control.takeover' && c.live_session_id === 'live-ot-1')")
    page.wait_for_function('() => Axx.freefallLive._state.session.control?.state === "manual" && !Axx.oneTouchLive.state.controlPending')
    assert not page.is_enabled('#ffl-share-screen')
    page.click('#ffl-release-control')
    page.wait_for_function('() => Axx.freefallLive._state.session.manual_mode === false && !Axx.oneTouchLive.state.controlPending')
    release = page.evaluate("() => window.__otControl.find(c => c.message?.type === 'control.release').message")
    assert release['owner_confirmed'] is True and isinstance(release['takeover_epoch'], int), release
    # Share window only via server-authorized share + perception endpoints; stop is effective.
    page.click('#ffl-share-screen')
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/session/share' && r.body?.enabled === true && r.body?.live_session_id === 'live-ot-1')")
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/perceive' && r.body?.live_session_id === 'live-ot-1')")
    page.wait_for_function("() => document.querySelector('#ffl-share-screen').textContent === 'Dejar de compartir'")
    page.click('#ffl-share-screen')
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/session/share' && r.body?.enabled === false && r.body?.live_session_id === 'live-ot-1')")
    page.wait_for_function("() => document.querySelector('#ffl-share-screen').textContent === 'Compartir ventana'")

    # Pointing from a real verified event drives virtual cursor + Magic Pen event + presence dataset.
    page.evaluate("""() => {
      const ws = window.__ot.socket;
      ws.emit({ type: 'action_verified', plan_id: 'plan-1', operation_id: 'op-1', action: 'point', command_id: 'axx.desktop.pointer.move', verified: true,
        receipt: { state: 'succeeded', pointing: { live_session_id: 'live-ot-1', observation_id: 'obs-fixture-1', window_id: 'window-fixture-1', monitor_id: 'monitor-fixture-1', dpi: 96, intent_revision: 0, expires_at_ms: Date.now() + 1500, surface_width: 1360, surface_height: 900, fencing_token: 1, label: 'Precio', point: { x: 320, y: 210 }, source: 'uia' } } });
    }""")
    page.wait_for_function("() => document.body.dataset.axxLivePointing === 'true'")
    page.wait_for_function('() => window.__ot.magicPoints.length >= 1')
    assert page.evaluate('() => window.__ot.magicPoints[0].source') == 'verified_live_event'
    page.wait_for_function("() => document.querySelectorAll('.axx-virtual-cursor').length >= 1")

    # Native audio is played by the single native player and never starts local TTS.
    page.evaluate("""() => {
      const ws = window.__ot.socket;
      ws.emit({ type: 'native.admitted', model: 'gemini-live-1', mode: 'native' });
      ws.emit({ type: 'native.created', interaction_id: 'int-ot-1' });
      // Mute/unmute above fenced older output generations; a new turn arrives at the current one.
      const g = Axx.freefallLive._state.native.generation; window.__otGen = g;
      ws.emit({ type: 'native.audio_start', output_generation: g, stream_id: 's1' });
      const pcm = btoa(String.fromCharCode(...new Uint8Array(960)));
      ws.emit({ type: 'native.audio.append', data: pcm, sample_rate: 24000, output_generation: g, seq: 1 });
      ws.emit({ type: 'native.tool_result', call_id: 'c1', name: 'axx_control', ok: true, verified: true });
    }""")
    page.wait_for_function("() => Axx.freefallLive.nativeActive && Axx.freefallLive.state === 'speaking'", timeout=5000)
    assert page.evaluate('() => window.__ot.ttsEvents.length') == 0
    assert page.evaluate("() => document.body.dataset.axxLiveNative") == 'true'
    # What AXX says is shown as AXX's, never as something the owner said.
    said = page.evaluate("""() => { const ws = window.__ot.socket, live = Axx.freefallLive;
      ws.emit({ type: 'transcript_final', source: 'user', text: 'pregunta mía' });
      ws.emit({ type: 'transcript_final', source: 'model', text: 'respuesta de AXX' });
      return [live.lastFinalText, String(live._state.detail)]; }""")
    assert said[0] == 'pregunta mía' and 'AXX: «respuesta de AXX»' in said[1], said
    page.evaluate("() => { const ws = window.__ot.socket; ws.emit({ type: 'native.output_interrupted', output_generation: window.__otGen + 1 }); }")
    page.wait_for_function("() => document.querySelector('#ffl-state-label').textContent === 'Interrumpido'")
    page.evaluate("() => { const ws = window.__ot.socket; ws.emit({ type: 'native.fallback', reason: 'reconnect_failed', to: 'hybrid' }); }")
    page.wait_for_function("() => document.body.dataset.axxLiveNative === 'false'")
    assert 'Hybrid' in page.locator('#ffl-detail').inner_text()

    # Setup wizard (3 steps) saves via endpoints and never puts the API key in the profile.
    assert page.locator('#ffl-setup-open').count() == 1
    page.click('#ffl-setup-open')
    page.wait_for_function("() => !document.getElementById('ffl-setup-wizard').hidden")
    assert 'Micrófono de prueba' in page.locator('#ffl-wizard-body').inner_text()
    assert 'Credencial Gemini detectada en Vault' in page.locator('#ffl-wizard-body').inner_text()
    assert 'Verificar credencial Gemini de Vault' in page.locator('#ffl-wizard-gemini-btn').inner_text()
    # With an existing Vault credential the button verifies it without asking for the key again.
    page.click('#ffl-wizard-gemini-btn')
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/setup/gemini' && !('api_key' in (r.body || {})))")
    page.fill('#wiz-gemini-key', 'AIza' + 'x' * 32)
    page.click('#ffl-wizard-gemini-btn')
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/setup/gemini' && typeof r.body?.api_key === 'string')")
    assert page.input_value('#wiz-gemini-key') == ''
    page.select_option('#wiz-systemone', 'laya') if False else page.check('#wiz-systemone')
    page.click('#ffl-wizard-next')
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/setup/step' && r.body?.step === 1)")
    page.wait_for_function("() => document.querySelector('#ffl-wizard-steps li.is-current')?.getAttribute('data-step') === '2'")
    assert page.locator('#wiz-input-device').count() == 1
    page.check('#wiz-aec'); page.check('#wiz-mic-verified'); page.check('#wiz-voice-test')
    page.click('#ffl-wizard-next')
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/setup/step' && r.body?.step === 2)")
    page.wait_for_function("() => document.querySelector('#ffl-wizard-steps li.is-current')?.getAttribute('data-step') === '3'")
    assert 'PERSONAL' in page.locator('#ffl-wizard-body').inner_text()
    page.check('#wiz-exclusions'); page.check('#wiz-accept-personal')
    page.fill('#wiz-acceptance-ref', 'owner-setup-review-test')
    page.click('#ffl-wizard-next')
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/setup/step' && r.body?.step === 3)")
    page.wait_for_function("() => document.getElementById('ffl-setup-wizard').hidden")
    profile_requests = page.evaluate("() => window.__ot.requests.filter(r => r.path === '/axx-api/live/profile' && r.method === 'POST')")
    assert all('AIza' not in json.dumps(r.get('body') or {}) for r in profile_requests)

    # Settings center: 9 sections, values save to the same session, diagnostics repairs honestly.
    page.click('#ffl-quick-settings')
    page.wait_for_function("() => !document.getElementById('ffl-settings-center').hidden")
    tabs = page.evaluate("() => Array.from(document.querySelectorAll('#ffl-settings-tabs [data-settings-tab]')).map(b => b.getAttribute('data-settings-tab'))")
    assert tabs == ['general', 'intelligence', 'voice', 'vision', 'actions', 'autonomy', 'economy', 'performance', 'diagnostics'], tabs
    for tab in tabs:
        page.click(f'[data-settings-tab="{tab}"]')
        page.wait_for_function("() => document.getElementById('ffl-settings-body').innerText.trim().length > 20")
    # One button opens the one-touch profiles and the repair check, through the real request signature.
    page.evaluate("""() => { window.__asked = []; window.__backend = Axx.backendRequest;
      Axx.backendRequest = async (method, path) => { window.__asked.push(`${method} ${path}`); throw new Error('sin red'); }; }""")
    for button, wanted in (('one-touch-profile', 'GET /axx-api/live/dive-setup/discover'), ('check-repair', 'POST /axx-api/live/dive-setup/diagnose-repair')):
        page.click('[data-settings-tab="general"]')
        page.click(f'[data-settings-action="{button}"]')
        page.wait_for_function("wanted => window.__asked.includes(wanted)", arg=wanted)
        page.click('[data-ds-action="close"]')
        page.evaluate("() => Axx.oneTouchLive.openSettings('general')")
        page.wait_for_function("() => !document.getElementById('ffl-settings-center').hidden")
    page.evaluate('() => { Axx.backendRequest = window.__backend; }')
    # Better hearing: nothing is downloaded before his click, a failure can be retried, then it is chosen and loaded.
    page.click('[data-settings-tab="voice"]')
    ear = lambda: page.evaluate("() => window.__ot.requests.filter(r => r.method === 'POST' && /activation|prepare/.test(r.path)).map(r => r.path.split('/').pop())")
    assert ear() == []
    page.click('[data-settings-action="better-ear"]')
    page.wait_for_function("() => document.querySelector('[data-settings-action=better-ear]').textContent.includes('Reintentar')")
    page.evaluate("() => { window.__ot.netUp = true; }")
    page.click('[data-settings-action="better-ear"]')
    page.wait_for_function("() => document.querySelector('[data-settings-action=better-ear]').textContent.startsWith('Listo')")
    assert ear() == ['install', 'install', 'select', 'prepare'], ear()
    page.click('[data-settings-tab="economy"]')
    assert 'Google Developer Program' in page.locator('#ffl-settings-body').inner_text()
    # LIVE model: lightest ready model recommended, closed local and missing key shown honestly, choice saved as-is.
    page.click('[data-settings-tab="intelligence"]')
    body = page.locator('#ffl-settings-body').inner_text()
    assert 'Mínimo recomendado: fast-model' in body, body[:400]
    options = page.evaluate("() => [...document.querySelectorAll('#ffl-live-model option')].map(o => [o.textContent, o.disabled])")
    assert any('small-local' in t and 'Ollama local no está abierto' in t and d for t, d in options), options
    assert any('off-model' in t and 'falta la clave' in t and d for t, d in options), options
    assert any('ChatGPT' in t and 'queda 1 %' in t and d for t, d in options), options
    page.select_option('#ffl-live-model', label=next(t for t, d in options if t.startswith('big-model')))
    page.click('#ffl-settings-save')
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/profile' && r.body?.patch?.provider?.manual_model === 'big-model' && r.body.patch.provider.connection === 'api-b' && r.body.patch.provider.auto_model === false)")
    page.click('[data-settings-tab="diagnostics"]')
    # An unconfirmed Gemini charge blocks Native; the owner closes it from here and the button goes away.
    page.click('[data-settings-action="settle-budget"]')
    page.wait_for_function("() => document.getElementById('ffl-settings-status').innerText.includes('$0.50')")
    assert page.locator('[data-settings-action="settle-budget"]').count() == 0
    page.click('#ffl-repair-btn')
    page.wait_for_function("() => window.__ot.repairCalls >= 1")
    page.wait_for_function("() => document.getElementById('ffl-repair-results') && document.getElementById('ffl-repair-results').innerText.includes('asr_worker')")
    page.click('[data-settings-tab="general"]')
    page.fill('[data-setting="language"]', 'es-DO')
    page.click('#ffl-settings-save')
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/profile' && r.body?.reason === 'settings_center' && r.body?.live_session_id === 'live-ot-1')")
    assert 'guardados' in page.locator('#ffl-settings-status').inner_text().lower()
    page.click('#ffl-settings-center .ffl-dialog-close')
    assert not page.locator('#ffl-settings-center').is_visible()
    # An unexpected socket close resumes the same LIVE session without restarting effects.
    starts_before = page.evaluate("() => window.__ot.requests.filter(r => r.path === '/axx-api/live/session/start').length")
    page.evaluate("() => window.__ot.socket.drop()")
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/ticket')", timeout=8000)
    page.wait_for_function("() => Axx.freefallLive.active && Axx.freefallLive.sessionId === 'live-ot-1'", timeout=8000)
    assert page.evaluate("() => window.__ot.requests.filter(r => r.path === '/axx-api/live/session/start').length") == starts_before
    assert page.evaluate("() => Axx.freefallLive.capturing") is False
    # A dead microphone reopens from the Micrófono key by resuming the same session, not by a restart.
    assert page.evaluate("() => Axx.freefallLive._state.stream") is None  # a resumed socket does not reopen capture by itself
    starts_before = page.evaluate("() => window.__ot.requests.filter(r => r.path === '/axx-api/live/session/start').length")
    page.click('#ffl-mic-toggle')
    page.wait_for_function("() => window.__ot.requests.some(r => r.path === '/axx-api/live/session/stop' && r.body?.reason === 'mic_reopen')")
    page.wait_for_function(f"() => window.__ot.requests.filter(r => r.path === '/axx-api/live/session/start').length > {starts_before}")
    reopen = page.evaluate("() => window.__ot.requests.filter(r => r.path === '/axx-api/live/session/start').pop().body")
    assert reopen.get('resume_session_id') == 'live-ot-1', reopen
    page.wait_for_function("() => Axx.freefallLive.active && Axx.freefallLive.sessionId === 'live-ot-1'", timeout=8000)
    page.evaluate("() => Axx.freefallLive.stop()")
    page.wait_for_function("() => !Axx.freefallLive.active")
    assert page.evaluate("() => document.body.dataset.axxLiveState") == 'idle'
    return page.evaluate('() => window.__ot.requests.length')


def main():
    server, port = start_static()
    base = f'http://127.0.0.1:{port}/Axx.html'
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get("AXX_TEST_CHROMIUM") or None, headless=True)
            try:
                context = browser.new_context(viewport={'width': 1360, 'height': 900}, reduced_motion='reduce')
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda err: errors.append(str(err)))
                page.add_init_script(INIT_SCRIPT)
                requests = check(page, base)
                assert not errors, errors
                print(json.dumps({'one_touch_requests': requests, 'page_errors': errors}, ensure_ascii=False))
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
