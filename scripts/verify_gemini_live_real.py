"""Real Gemini Live 1 verification through AXX's Vault + Native Live bridge.

Requires explicit ``--allow-real`` because it opens a real, potentially billed
Gemini Live interaction.  It never prints or stores the API key and records a
sanitized receipt in ``build/gemini-live-real.json``.

Order (docs/live-api/live-interactions):
  A. auth + model catalog (zero-generation GET /v1beta/models)
  B. official Live Interactions WebSocket session with store=false
  C. interaction.created
  D. synthetic non-private audio input (pre-synthesized with local Piper before
     session start; sent at real-time 20 ms pacing)
  E. valid 24 kHz PCM audio output
  F. WAV artifact written (physical speaker playback is verified separately)

Timing marks are recorded on one monotonic clock and split into:
  session_start -> interaction.created -> voice_start -> voice_end -> stream_end
  (end of trailing silence; server VAD endpoint is remote) -> first provider
  event -> first output.audio.start -> first PCM chunk.  Physical playback and
  first verified action are NOT inferred from this network-only probe; they
  must be measured in the installed runtime with authorized real effects.
  Pre-synthesis happens before session_start so Piper startup never contaminates
  the turn latency.

Run:
  python scripts/verify_gemini_live_real.py --allow-real
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.live import native_live as nl  # noqa: E402
from backend.live import one_touch  # noqa: E402
from backend.live.credentials import resolve_vault_secret  # noqa: E402


def _local_data_dir(value: str | None) -> Path:
    if value:
        return Path(value)
    return Path(os.environ['LOCALAPPDATA']) / 'Axx'


def _synthesize_pcm(text: str, data_dir: Path) -> tuple[bytes, dict]:
    """Generate non-private Spanish test speech with the owner's local Piper voice."""
    piper_root = data_dir / 'speech' / 'piper'
    python = piper_root / '.venv' / 'Scripts' / 'python.exe'
    worker = ROOT / 'resources' / 'piper_worker.py'
    models = piper_root / 'models'
    voice = 'es_MX-ald-medium'
    if not (python.is_file() and worker.is_file() and (models / (voice + '.onnx')).is_file()):
        return b'', {'available': False, 'reason': 'local_piper_voice_unavailable'}
    proc = subprocess.Popen([str(python), str(worker), str(models)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding='utf-8')
    try:
        ready = proc.stdout.readline()
        proc.stdin.write(json.dumps({'id': 1, 'voice': voice, 'text': text,
                                     'rate': 0, 'volume': 100}, ensure_ascii=False) + '\n')
        proc.stdin.flush()
        line = proc.stdout.readline()
        proc.stdin.close()
        proc.wait(timeout=30)
        result = json.loads(line)
        if 'audio_base64' not in result:
            return b'', {'available': False, 'reason': 'piper_failed'}
        raw_wav = base64.b64decode(result['audio_base64'])
    finally:
        if proc.poll() is None:
            proc.kill()
    with wave.open(io.BytesIO(raw_wav), 'rb') as wav:
        rate = wav.getframerate()
        channels = wav.getnchannels()
        frames = wav.readframes(wav.getnframes())
    import numpy as np
    samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if rate != 16000:
        count = int(len(samples) * 16000 / rate)
        samples = samples[np.linspace(0, len(samples) - 1, count).astype(np.int64)]
    pcm = np.clip(samples, -32768, 32767).astype(np.int16).tobytes()
    return pcm, {'available': True, 'voice': voice, 'source_rate': rate, 'pcm_bytes': len(pcm)}


def run(args: argparse.Namespace) -> int:
    out_dir = Path(args.out); out_dir.mkdir(parents=True, exist_ok=True)
    data_dir = _local_data_dir(args.data_dir)
    config_path = data_dir / 'providers.json'
    if not config_path.is_file():
        receipt = {'result': 'BLOCKED', 'reason': 'NO_PROVIDERS_CONFIG'}
        (out_dir / 'gemini-live-real.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        print(json.dumps(receipt)); return 2
    config = json.loads(config_path.read_text(encoding='utf-8'))
    resolved = resolve_vault_secret(config_path, config, args.connection)
    key = resolved.get('api_key')
    receipt: dict = {
        'schema': 'axx.gemini_live.real.v1',
        'started_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'classification': 'REAL_PROVIDER_NETWORK (no mocks); audio input is synthetic local Piper speech',
        'vault_state': resolved.get('state'),
        'key_present': bool(key),
        'connection': args.connection,
        'model': args.model,
        'steps': {},
    }
    if not key:
        receipt.update({'result': 'BLOCKED', 'reason': 'VAULT_CREDENTIAL_UNAVAILABLE'})
        (out_dir / 'gemini-live-real.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        print(json.dumps(receipt)); return 2

    # A. Authentication + catalog (zero generation).
    check = one_touch.verify_gemini_credential(key, args.model)
    receipt['steps']['A_auth_catalog'] = {k: check.get(k) for k in (
        'verified', 'auth_verified', 'http_status', 'models_count', 'model_available',
        'live_models', 'auth_error', 'auth_message', 'billing_verified')}
    if not check.get('auth_verified') or not check.get('model_available'):
        receipt.update({'result': 'FAIL', 'reason': 'AUTH_OR_MODEL_UNAVAILABLE'})
        (out_dir / 'gemini-live-real.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        print(json.dumps({k: v for k, v in receipt.items() if k != 'steps'}))
        print(json.dumps(receipt['steps']['A_auth_catalog'])); return 1

    cfg = {
        'enabled': True, 'provider': 'gemini_live', 'model': args.model,
        'models': ['gemini-live-1', 'gemini-live-duplex-1'],
        'transport': 'live_interactions_websocket', 'voice': 'Fola', 'language': 'es-US',
        'thinking_level': 'minimal', 'vault_connection': args.connection,
        'vision': {'enabled': False, 'max_fps': 1},
        'privacy': {'consent_confirmed': True, 'send_screen': False, 'send_camera': False, 'store': False},
        'device': {'input': 'auto', 'output': 'auto'}, 'duplex_experimental_ack': False,
        'budget': {'billing_plan': 'unverified', 'gdp_credit_eligibility': 'unverified',
                   'owner_usage_authorized': True, 'paid_usage_authorized': True,
                   'max_session_minutes': 1, 'max_session_usd': 0.10, 'max_daily_usd': 0.50,
                   'idle_timeout_seconds': 60, 'auto_purchase_credits': False},
        'reconnect': {'max_attempts': 2, 'backoff_ms': 200},
        'fallback': {'to_hybrid': True, 'on_error': True, 'on_budget': True, 'on_permission': True},
    }
    profile = {'engine': {'mode': 'native'}, 'native_live': cfg,
               'budget': {'auto_purchase_credits': False, 'ax_connect_reserve_percent': 30}}
    admission = nl.evaluate_admission(profile, credential_resolver=lambda: key)
    receipt['steps']['admission'] = {k: admission.get(k) for k in (
        'allowed', 'reason', 'model', 'credentials_state', 'estimated_reserve_usd',
        'billing_plan_unverified', 'owner_usage_authorized')}
    if not admission.get('allowed'):
        receipt.update({'result': 'BLOCKED', 'reason': admission.get('reason')})
        (out_dir / 'gemini-live-real.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        print(json.dumps(receipt)); return 2

    # Synthesize the non-private test phrase BEFORE opening the session so
    # Piper startup/model load never contaminates session or turn timings.
    pcm, synth_info = _synthesize_pcm(args.audio_text, data_dir)

    events: list[tuple[float, dict]] = []
    lock = threading.Lock()
    marks: dict[str, float] = {}
    state = {'connected': threading.Event(), 'created': threading.Event(),
             'audio': threading.Event(), 'idle': threading.Event(), 'error': None}
    bridge_holder: dict = {}
    provider_event_types = {
        'native.transcript_start', 'native.transcript_delta', 'native.transcript_final',
        'native.audio_start', 'native.audio.append', 'native.audio_stop', 'native.status',
        'native.interrupted', 'native.tool_call', 'native.tool_result',
    }

    def on_emit(event_type, data):
        ev = {'type': event_type, **data}
        now = time.monotonic()
        with lock:
            events.append((now, ev))
            if event_type == 'native.created' and 'session_created' not in marks:
                marks['session_created'] = now
            elif event_type == 'native.audio_start' and 'first_audio_start' not in marks:
                marks['first_audio_start'] = now
            elif event_type == 'native.audio.append' and 'first_audio_chunk' not in marks:
                marks['first_audio_chunk'] = now
            elif event_type == 'native.transcript_start' and 'first_transcript_start' not in marks:
                marks['first_transcript_start'] = now
            elif event_type == 'native.transcript_final' and 'first_transcript_final' not in marks:
                marks['first_transcript_final'] = now
        if event_type == 'native.created':
            state['created'].set(); state['connected'].set()
        elif event_type == 'native.connected':
            state['connected'].set()
        elif event_type == 'native.audio_start':
            state['audio'].set()
        elif event_type == 'native.status' and data.get('status') == 'idle':
            state['idle'].set()
        elif event_type in ('native.error', 'native.fallback'):
            if event_type == 'native.error':
                state['error'] = {k: data.get(k) for k in ('code', 'message', 'phase', 'http_status', 'request_id')}

    def on_event(event):
        bridge = bridge_holder.get('bridge')
        if bridge is not None:
            bridge.handle_event(event)

    transport = nl.GeminiLiveWebSocketTransport(api_key=key, on_event=on_event)
    bridge = nl.NativeLiveBridge(
        live_session_id='live-real-verification', config=cfg, transport=transport,
        emit=on_emit,
        execute_tool=lambda name, arguments, call_id: {'ok': True, 'verified': True,
                                                       'inert_probe': True, 'tool': name},
        background=False, sleeper=lambda s: time.sleep(s))
    bridge_holder['bridge'] = bridge
    start_t = time.monotonic()
    marks['session_start'] = start_t
    snap = bridge.start()
    connected = state['connected'].wait(15)
    connected_at = time.monotonic()
    receipt['steps']['B_session_created'] = {
        'connected': connected, 'state': snap.get('state'),
        'connect_ms': round((marks.get('session_created', connected_at) - start_t) * 1000, 1),
        'connected_wait_ms': round((connected_at - start_t) * 1000, 1),
        'interaction_id_present': bool(bridge.interaction_id),
    }
    if not connected:
        receipt.update({'result': 'FAIL', 'reason': state['error'] or 'NO_INTERACTION_CREATED',
                        'error': state['error'], 'transport': transport.stats()})
        try: bridge.close(reason='probe_failed')
        except Exception: pass
        (out_dir / 'gemini-live-real.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        print(json.dumps(receipt)); return 1

    # C. create payload/tools declaration acknowledged via interaction.created.
    create_payload = nl.build_create_payload(cfg)
    receipt['steps']['C_interaction_created'] = {
        'event': 'interaction.created', 'interaction_id_present': bool(bridge.interaction_id),
        'model': cfg['model'], 'store': create_payload.get('store'),
        'tools_declared': [t.get('name') for t in create_payload.get('tools', [])],
        'speech_config': create_payload.get('generation_config', {}).get('speech_config'),
    }

    # D. Non-private synthetic audio input.  The timestamps below separate the
    # actual voice interval, the trailing-silence stream end (server VAD
    # endpoint is decided remotely and has no explicit event) and provider
    # response events.
    audio_sent_chunks = 0
    if pcm:
        frame = 640  # 20 ms PCM16 at 16 kHz
        marks['voice_start'] = time.monotonic()
        for offset in range(0, len(pcm), frame):
            chunk = pcm[offset:offset + frame]
            if len(chunk) < frame:
                chunk += bytes(frame - len(chunk))
            bridge.send_audio(chunk)
            audio_sent_chunks += 1
            if args.realtime_pace:
                time.sleep(0.02)
        marks['voice_end'] = time.monotonic()
        # trailing silence so automatic VAD closes the user turn
        silence = bytes(frame)
        for _ in range(50):
            bridge.send_audio(silence)
            audio_sent_chunks += 1
            if args.realtime_pace:
                time.sleep(0.02)
        marks['stream_end'] = time.monotonic()
        receipt['steps']['D_audio_input'] = {
            'mode': 'synthetic_local_piper_pcm16_16k', 'sent_chunks': audio_sent_chunks,
            'input_seconds': round(audio_sent_chunks * 0.02, 2), **synth_info,
        }
    else:
        sent = bridge.send_text(args.audio_text)
        marks['voice_start'] = time.monotonic()
        marks['voice_end'] = marks['stream_end'] = marks['voice_start']
        receipt['steps']['D_audio_input'] = {'mode': 'text_fallback_no_piper', 'sent': sent, **synth_info}

    # E. Receive audio output.
    got_audio = state['audio'].wait(30)
    state['idle'].wait(12)
    time.sleep(0.2)
    output_pcm = bytearray()
    model_transcript_parts: list[str] = []
    for _, ev in events:
        if ev.get('type') == 'native.audio.append':
            try:
                output_pcm.extend(base64.b64decode(ev.get('data') or ''))
            except Exception:
                pass
        elif ev.get('type') == 'native.transcript_delta' and ev.get('source') == 'model':
            if not ev.get('interim'):
                model_transcript_parts.append(str(ev.get('text') or ''))
        elif ev.get('type') == 'native.transcript_final' and ev.get('source') == 'model':
            model_transcript_parts = [str(ev.get('text') or '')]
    model_text = ''.join(model_transcript_parts).strip()
    wav_path = out_dir / 'gemini-live-real-24k.wav'
    wav_valid = False
    if output_pcm:
        with wave.open(str(wav_path), 'wb') as wav:
            wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(24000)
            wav.writeframes(bytes(output_pcm))
        wav_valid = True
    receipt['steps']['E_audio_output'] = {
        'received_audio_start': got_audio, 'output_pcm_bytes': len(output_pcm),
        'output_seconds': round(len(output_pcm) / 2 / 24000, 2),
        'wav_valid': wav_valid, 'wav_path': str(wav_path) if wav_valid else None,
        'model_transcript': model_text[:300],
    }
    receipt['steps']['F_playback'] = {
        'wav_written': wav_valid, 'physical_speaker_played': False,
        'note': 'El WAV PCM16 24 kHz es válido; la reproducción física en altavoz no se automatiza aquí.',
    }
    receipt['steps']['G_interrupt'] = {
        'manual_interrupt_supported': bridge.interrupt(reason='barge_in').get('interrupted') is True,
        'note': 'La interrupción física con voz humana durante audio se valida por separado.',
    }
    receipt['steps']['H_tools'] = {
        'declared': [t.get('name') for t in create_payload.get('tools', [])],
        'invoked': any(e.get('type') == 'native.tool_call' for _, e in events),
    }
    receipt['steps']['usage'] = bridge.snapshot().get('usage')

    def rel_ms(value):
        return round((value - start_t) * 1000, 1) if isinstance(value, (int, float)) else None

    def delta_ms(later, earlier):
        if not isinstance(later, (int, float)) or not isinstance(earlier, (int, float)):
            return None
        return round((later - earlier) * 1000, 1)

    with lock:
        snapshot_events = list(events)
    provider_after_voice = [
        t for t, ev in snapshot_events
        if ev.get('type') in provider_event_types and 'voice_start' in marks and t >= marks['voice_start']
    ]
    first_provider_event = min(provider_after_voice) if provider_after_voice else None
    marks['first_provider_event'] = first_provider_event
    tool_result_times = [t for t, ev in snapshot_events if ev.get('type') == 'native.tool_result']
    tool_call_times = [t for t, ev in snapshot_events if ev.get('type') == 'native.tool_call']
    marks['first_tool_call'] = min(tool_call_times) if tool_call_times else None
    marks['first_tool_result'] = min(tool_result_times) if tool_result_times else None
    timeline = []
    for t, ev in snapshot_events:
        row = {'t_ms': rel_ms(t), 'type': ev.get('type')}
        for k in ('source', 'interim', 'status', 'code', 'phase', 'http_status', 'request_id'):
            if k in ev:
                row[k] = ev.get(k)
        if isinstance(ev.get('text'), str):
            row['text'] = ev['text'][:200]
        timeline.append(row)
    receipt['event_timeline'] = timeline
    receipt['timings_ms'] = {
        # Absolute marks relative to session_start (all on the same monotonic clock).
        'marks_from_session_start': {k: rel_ms(v) for k, v in marks.items() if k != 'session_start'},
        # Session creation (provider interaction.created).
        'session_created': delta_ms(marks.get('session_created'), start_t),
        # Voice interval and trailing-silence stream end.
        'voice_duration': delta_ms(marks.get('voice_end'), marks.get('voice_start')),
        'silence_stream_duration': delta_ms(marks.get('stream_end'), marks.get('voice_end')),
        # Provider first event after voice_start (any transcript/audio/status event).
        'voice_start_to_first_provider_event': delta_ms(first_provider_event, marks.get('voice_start')),
        'voice_end_to_first_provider_event': delta_ms(first_provider_event, marks.get('voice_end')),
        'stream_end_to_first_provider_event': delta_ms(first_provider_event, marks.get('stream_end')),
        # First audio events from provider.
        'voice_start_to_first_audio_start': delta_ms(marks.get('first_audio_start'), marks.get('voice_start')),
        'voice_end_to_first_audio_start': delta_ms(marks.get('first_audio_start'), marks.get('voice_end')),
        'stream_end_to_first_audio_start': delta_ms(marks.get('first_audio_start'), marks.get('stream_end')),
        'first_audio_start_to_first_chunk': delta_ms(marks.get('first_audio_chunk'), marks.get('first_audio_start')),
        'stream_end_to_first_pcm_chunk': delta_ms(marks.get('first_audio_chunk'), marks.get('stream_end')),
        # Physical playback and verified action require a live UI/authorized tool;
        # they are never inferred from network-only measurements.
        'first_audio_physically_played_ms': None,
        'first_verified_action_ms': None,
        'first_tool_call_ms': rel_ms(marks.get('first_tool_call')),
        'first_tool_call_to_result': delta_ms(marks.get('first_tool_result'), marks.get('first_tool_call')),
        'first_verified_action_note': ('No se solicitó herramienta/acción en esta sonda de conversación.'
                                       if not tool_call_times else 'resultado de herramienta inerte; no es efecto real de Windows'),
    }
    receipt['timings_notes'] = {
        'endpoint': ('El endpoint VAD lo decide el servidor y no emite un evento propio; stream_end marca el fin del silencio local enviado.'),
        'playback': 'La reproducción física en altavoz no se mide en este script headless.',
        'verified_action': 'La primera acción verificada se mide en el runtime (action_verified / native.tool_result) con un efecto real autorizado.',
        'clock': 'time.monotonic() del mismo proceso; voice_start/voice_end/stream_end tomados por el hilo emisor y eventos por el hilo receptor.',
    }
    receipt['events'] = [e.get('type') for _, e in events]
    bridge.close(reason='verification_complete')
    time.sleep(0.3)
    receipt['transport_stats'] = transport.stats()
    ok = bool(got_audio and len(output_pcm) >= 320 and len(output_pcm) % 2 == 0 and wav_valid and not state['error'])
    receipt['result'] = 'PASS' if ok else 'FAIL'
    if not ok:
        receipt['reason'] = state['error'] or 'NO_AUDIO_OUTPUT'
    receipt['completed_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    (out_dir / 'gemini-live-real.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: receipt[k] for k in ('result', 'model', 'classification', 'steps', 'timings_ms')
                      if k in receipt}, ensure_ascii=False)[:2400])
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--allow-real', action='store_true',
                        help='Confirm explicit owner authorization to open a real Gemini Live session')
    parser.add_argument('--connection', default='gemini')
    parser.add_argument('--model', default='gemini-live-1', choices=['gemini-live-1'])
    parser.add_argument('--audio-text', default='Hola, responde con una frase corta.')
    parser.add_argument('--data-dir', default='')
    parser.add_argument('--out', default=str(ROOT / 'build' / 'gemini-live-real'))
    parser.add_argument('--no-realtime-pace', dest='realtime_pace', action='store_false')
    args = parser.parse_args()
    if not args.allow_real:
        print(json.dumps({'result': 'BLOCKED', 'reason': 'EXPLICIT_ALLOW_REAL_REQUIRED',
                          'detail': 'Ejecuta con --allow-real solo si autorizas una sesión Gemini real.'}))
        return 2
    return run(args)


if __name__ == '__main__':
    raise SystemExit(main())
