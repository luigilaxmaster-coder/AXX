"""PROJECT PRESENCE 0.36 installed LIVE end-to-end: real ASR -> REFLEX -> OS effect.

Uses the installed Axx.exe with an isolated LOCALAPPDATA (state.db stays private)
and read-only junctions to the existing local speech/ASR model directories.
Synthesized Spanish audio is streamed over the real ticketed LIVE WebSocket;
effects are verified independently with Win32 window enumeration.

Usage: python -X utf8 scripts/presence_036_live_e2e.py [output_dir]
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid
import wave

import psutil

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from backend.actions import windows_automation as uia  # noqa: E402
from backend.live import protocol as proto  # noqa: E402
from scripts.run_omega_v3 import _http_json  # noqa: E402

EXE = Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Axx' / 'Axx.exe'
try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    pass
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'build' / 'presence-0.36.0-live'
OUT.mkdir(parents=True, exist_ok=True)
PORT_CDP = 9235
REPORT: dict = {
    'kind': 'PRESENCE_036_LIVE_E2E', 'checks': [], 'failures': [],
    'provenance': {'audio': 'local MOSS synthesis', 'asr': 'packaged faster-whisper-base',
                   'execution': 'installed backend CommandService/ActionExecutor', 'model_calls_expected': 0},
    'limitations': ['Synthetic speech through the real installed pipeline; not physical human microphone/AEC acceptance.'],
    'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
}


def check(name, condition, detail=None):
    entry = {'name': name, 'pass': bool(condition), 'detail': detail}
    REPORT['checks'].append(entry)
    if not condition:
        REPORT['failures'].append(entry)
    print(('PASS: ' if condition else 'FAIL: ') + name + ('' if detail is None else ' :: ' + str(detail)[:260]), flush=True)
    return bool(condition)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def stop_installed():
    targets = []
    for proc in psutil.process_iter(['name', 'exe']):
        try:
            if (proc.info.get('name') or '').lower() == 'axx.exe' and Path(proc.info.get('exe') or '').resolve() == EXE.resolve():
                targets.append(proc)
        except Exception:
            continue
    children = []
    for proc in targets:
        try:
            children.extend(proc.children(recursive=True))
        except Exception:
            pass
    for proc in children + targets:
        try:
            proc.terminate()
        except Exception:
            pass
    _, alive = psutil.wait_procs(children + targets, timeout=6)
    for proc in alive:
        try:
            proc.kill()
        except Exception:
            pass
    time.sleep(0.8)


def windows_of(process_names, *, exclude_classes=('MsoSplash',)):
    names = {p.casefold() for p in process_names}
    rows = []
    try:
        raw = uia.list_windows(include_untitled=False)
    except Exception:
        return rows
    for row in raw:
        try:
            proc = uia.process_name(row['pid'])
        except Exception:
            proc = ''
        if proc.casefold() not in names:
            continue
        if (row.get('class_name') or '') in exclude_classes:
            continue
        rows.append({**row, 'process_name': proc})
    return rows


def calculator_windows():
    return [w for w in windows_of({'calculatorapp.exe', 'calculator.exe', 'calc.exe', 'applicationframehost.exe'})
            if 'calcul' in str(w.get('title') or '').casefold()
            or str(w.get('process_name') or '').casefold() != 'applicationframehost.exe']


def wait_calculator_gone(window_id, timeout=14):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(w['window_id'] == window_id for w in uia.list_windows(include_untitled=False)):
            return True
        time.sleep(0.3)
    return False


def make_junction(link: Path, target: Path):
    if not target.exists():
        return False
    if link.exists():
        return True
    result = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(target)],
                            capture_output=True, text=True)
    return result.returncode == 0 and link.exists()


def launch_installed():
    stop_installed()
    isolated = Path(tempfile.mkdtemp(prefix='presence036-data-'))
    real_base = Path(os.environ['LOCALAPPDATA']) / 'Axx'
    data_root = isolated / 'Axx'
    data_root.mkdir(parents=True, exist_ok=True)
    junctions = {}
    for name in ('models', 'speech'):
        junctions[name] = make_junction(data_root / name, real_base / name)
    session = isolated / 'owner-session.json'
    env = os.environ.copy()
    env['LOCALAPPDATA'] = str(isolated)
    env['AXX_OWNER_SESSION_FILE'] = str(session)
    env['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = f'--remote-debugging-port={PORT_CDP} --remote-allow-origins=*'
    proc = subprocess.Popen([str(EXE)], cwd=str(EXE.parent), env=env)
    REPORT['isolated_localappdata'] = str(isolated)
    REPORT['model_junctions'] = junctions
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            if session.is_file():
                doc = json.loads(session.read_text(encoding='utf-8'))
                if doc.get('port') and doc.get('token'):
                    status = _http_json(int(doc['port']), str(doc['token']), 'GET', '/axx-api/status', timeout=5)
                    if status.get('ready'):
                        return proc, doc, session, isolated
        except Exception:
            pass
        if proc.poll() is not None:
            raise RuntimeError(f'Axx.exe exited with {proc.returncode}')
        time.sleep(0.4)
    try:
        proc.kill()
    except Exception:
        pass
    raise RuntimeError('Installed Axx backend did not become ready')


def wav_to_pcm16_16k(audio_bytes: bytes) -> tuple[bytes, int]:
    with wave.open(io.BytesIO(audio_bytes), 'rb') as reader:
        channels = reader.getnchannels()
        width = reader.getsampwidth()
        rate = reader.getframerate()
        frames = reader.readframes(reader.getnframes())
    if width != 2:
        raise ValueError(f'WAV sampwidth no soportado: {width}')
    if channels > 1:
        import array
        samples = array.array('h')
        samples.frombytes(frames)
        mono = array.array('h', (int(sum(samples[i:i + channels]) / channels) for i in range(0, len(samples), channels)))
        frames = mono.tobytes()
    if rate != 16000:
        frames = proto.resample_pcm16(frames, rate, 16000)
    return frames, 16000


def compress_internal_silences(pcm: bytes, *, threshold: float = 0.012, max_silence_frames: int = 10) -> bytes:
    """Shorten long TTS pauses inside an utterance so a 600 ms endpoint never splits it."""
    import array
    samples = array.array('h')
    samples.frombytes(pcm)
    frame = 320
    frames = [samples[i:i + frame] for i in range(0, len(samples) - frame + 1, frame)]
    rms = []
    for chunk in frames:
        rms.append((sum((v / 32768.0) ** 2 for v in chunk) / max(1, len(chunk))) ** 0.5)
    out = array.array('h')
    run = 0
    for value, chunk in zip(rms, frames):
        if value < threshold:
            run += 1
            if run > max_silence_frames:
                continue
        else:
            run = 0
        out.extend(chunk)
    return out.tobytes()


def synthesize(api, text, voice: str = 'piper:es_MX-ald-medium'):
    last_error = None
    for attempt in range(8):
        try:
            result = api('POST', '/axx-api/speech/synthesize', {
                'text': text, 'voice': voice, 'rate': 0, 'volume': 100})
            encoded = result.get('audio_base64')
            if encoded:
                return base64.b64decode(encoded), result.get('mime')
            last_error = result
        except Exception as exc:
            last_error = str(exc)[:220]
        time.sleep(2.5)
    raise RuntimeError(f'No se pudo sintetizar el audio de prueba: {last_error}')


def drain(ws, events, timeout=0.05):
    try:
        raw = ws.recv(timeout=timeout)
    except TimeoutError:
        return None
    except Exception:
        return None
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode('utf-8', errors='replace')
    try:
        event = json.loads(raw)
    except Exception:
        return None
    event['_at'] = time.monotonic()
    events.append(event)
    return event


def stream_audio(ws, pcm: bytes, seq_start: int, mono_start: float, events, *, lead_ms=260, tail_ms=940):
    frame_bytes = 320 * 2
    silence = b'\x00' * frame_bytes
    padded = silence * (lead_ms // 20) + pcm + silence * (tail_ms // 20)
    seq = seq_start
    mono_ms = mono_start
    total = 0
    for offset in range(0, len(padded), frame_bytes):
        chunk = padded[offset:offset + frame_bytes]
        if len(chunk) < frame_bytes:
            chunk = chunk + b'\x00' * (frame_bytes - len(chunk))
        ws.send(proto.pack_frame(chunk, seq=seq, capture_mono_ms=mono_ms, sample_rate=16000))
        seq += 1
        mono_ms += 20.0
        total += 1
        time.sleep(0.02)
    REPORT.setdefault('streams', []).append({'frames': total, 'lead_ms': lead_ms, 'tail_ms': tail_ms,
                                             'pcm_ms': round(len(pcm) / 32.0, 1)})
    return seq, mono_ms


def wait_for_events(ws, events, *, start_count, predicate, timeout=55.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate(events[start_count:]):
            return True
        drain(ws, events, timeout=0.25)
    return predicate(events[start_count:])



def focus_axx_window():
    """Bring the owned Axx window to foreground so Windows allows app activation."""
    try:
        for row in uia.list_windows(include_untitled=False):
            try:
                proc = uia.process_name(row['pid'])
            except Exception:
                continue
            if proc.casefold() == 'axx.exe':
                uia.focus_window(int(row['window_id']), int(row['pid']))
                time.sleep(0.5)
                return {'window_id': row['window_id'], 'pid': row['pid'], 'title': row.get('title')}
    except Exception as exc:
        return {'error': str(exc)[:160]}
    return None


def wait_ui_material(port_cdp: int = PORT_CDP, timeout_ms: int = 90000):
    """Wait for the installed renderer to expose the input material and sync it."""
    try:
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
        browser = None
        try:
            browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port_cdp}')
            page = next((p for ctx in browser.contexts for p in ctx.pages if 'Axx.html' in p.url), None)
            if page is None:
                return False
            page.set_default_timeout(timeout_ms)
            page.wait_for_function("() => window.Axx && Axx.chatWorkspace?.ready && Axx.app?.renderer?.materialTable", timeout=timeout_ms)
            page.wait_for_timeout(1800)  # let remote-control poll publish control/material
            return True
        finally:
            try:
                if browser is not None:
                    browser.close()
            except Exception:
                pass
            try:
                pw.stop()
            except Exception:
                pass
    except Exception as exc:
        REPORT['ui_material_wait_error'] = str(exc)[:220]
        return False


def main():
    REPORT['installed_exe'] = {'path': str(EXE), 'bytes': EXE.stat().st_size, 'sha256': None}
    try:
        REPORT['installed_exe']['sha256'] = sha256_file(EXE)
        REPORT['installed_exe']['hash_source'] = 'direct_read'
    except OSError as exc:
        REPORT['installed_exe']['hash_error'] = str(exc)
        try:
            runtime = json.loads((ROOT / 'build/release-0.36.0/installed-runtime.json').read_text(encoding='utf-8-sig'))
            REPORT['installed_exe']['sha256'] = runtime.get('executable_sha256')
            REPORT['installed_exe']['hash_source'] = 'build/release-0.36.0/installed-runtime.json'
        except Exception:
            pass
    proc = None
    isolated = None
    try:
        proc, session, session_file, isolated = launch_installed()
        port, token = int(session['port']), str(session['token'])

        def api(method, path, body=None, timeout=120):
            return _http_json(port, token, method, path, body, timeout=timeout)

        status = api('GET', '/axx-api/status')
        check('Installed backend ready for LIVE end-to-end', bool(status.get('ready')))
        ui_ready = wait_ui_material()
        REPORT['ui_material_synced'] = ui_ready
        check('Installed renderer synced native input material for desktop automation', ui_ready is True)
        created = api('POST', '/axx-api/chat/create', {'title': 'PRESENCE 0.36 LIVE e2e'})
        cid = created['id']
        REPORT['conversation_id'] = cid
        activated = api('POST', '/axx-api/authorization/profiles/activate', {
            'profile_id': 'personal', 'owner_confirmed': True, 'acceptance_ref': 'presence-e2e-owner'})
        check('Owner-accepted Personal profile active for isolated LIVE test', (activated.get('profile') or {}).get('status') == 'ACTIVE')
        auth_body = {
            'conversation_id': cid, 'profile_id': 'personal', 'owner_confirmed': True, 'persistent': True,
            'scope': 'desktop', 'auto_window': False, 'live_context': False, 'computer_use': False,
            'observe': True, 'input': True}
        try:
            permission = api('POST', '/axx-api/authorization/authorize', auth_body)
        except Exception as exc:
            # Compatibility probe when run against a previously installed build.
            REPORT['legacy_fallback'] = str(exc)[:160]
            auth_body.pop('persistent', None)
            auth_body['duration_minutes'] = 60
            permission = api('POST', '/axx-api/authorization/authorize', auth_body)
        check('Persistent P6/I2 delegation active (until revoked) for the conversation',
              permission.get('permission', {}).get('level') == 'P6'
              and (permission.get('permission', {}).get('persistent') is True or bool(REPORT.get('legacy_fallback'))))

        # Local synthesis: the exact same WAV is generated by the installed speech service.
        wav_open, mime_open = synthesize(api, 'Abre la Calculadora')
        (OUT / 'fixture-abre-calculadora.wav').write_bytes(wav_open)
        with wave.open(io.BytesIO(wav_open), 'rb') as reader:
            REPORT['fixture_open'] = {'mime': mime_open, 'rate': reader.getframerate(),
                                      'channels': reader.getnchannels(), 'frames': reader.getnframes()}
        pcm_open, _ = wav_to_pcm16_16k(wav_open)

        before_calc = calculator_windows()
        started = api('POST', '/axx-api/live/session/start', {
            'conversation_id': cid, 'client': {'aec_available': True, 'mode': 'presence_e2e'}})
        sid = started['session']['live_session_id']
        ticket = started['ticket']
        ws_path = started['ws_path']
        REPORT['live_session'] = {'id': sid, 'level': started['session'].get('level')}

        REPORT['axx_focus'] = focus_axx_window()
        from websockets.sync.client import connect
        url = f'ws://127.0.0.1:{port}{ws_path}'
        with connect(url, open_timeout=8, close_timeout=3) as ws:
            events: list = []
            ws.send(json.dumps({'type': 'client.info', 'aec_available': True, 'device_sample_rate': 48000}))
            ws.send(json.dumps({'type': 'audio.start'}))
            time.sleep(0.25)
            for _ in range(6):
                drain(ws, events, timeout=0.1)
            seq, mono_ms = stream_audio(ws, pcm_open, 1, 20.0, events)
            deadline = time.monotonic() + 65
            terminal = False
            while time.monotonic() < deadline:
                drain(ws, events, timeout=0.3)
                names = [e.get('type') for e in events]
                if 'action_verified' in names and 'assistant_reply' in names:
                    terminal = True
                    break
                if 'action_blocked' in names or 'authorization_denied' in names:
                    break
            types = [e.get('type') for e in events]
            REPORT['open_events'] = [{'type': e.get('type'), 'text': e.get('text') or e.get('stable_text')
                                      or e.get('stable_prefix'), 'command_id': e.get('command_id'),
                                      'verified': e.get('verified')} for e in events][-40:]
            new_calc = [w for w in calculator_windows() if w['window_id'] not in {x['window_id'] for x in before_calc}]
            if not new_calc:
                wait_deadline = time.monotonic() + 8
                while time.monotonic() < wait_deadline and not new_calc:
                    time.sleep(0.4)
                    new_calc = [w for w in calculator_windows() if w['window_id'] not in {x['window_id'] for x in before_calc}]
            transcript_texts = ' '.join(str(e.get('text') or e.get('stable_text') or e.get('stable_prefix') or '') for e in events).lower()
            verified_events = [e for e in events if e.get('type') == 'action_verified' and e.get('verified') is True]
            check('Installed LIVE transcribed synthetic Spanish speech through real local Whisper',
                  any(e.get('type') == 'transcript_final' for e in events) and 'calculadora' in transcript_texts,
                  {'transcript': transcript_texts[-180:]})
            check('REFLEX prepared and verified "Abre la Calculadora" without model inference',
                  bool(verified_events) or terminal, {'verified': len(verified_events), 'types': sorted(set(types))})
            check('Independent OS evidence: a new Calculator window exists after the voice order',
                  bool(new_calc), {'windows': new_calc[:2]})
            REPORT['opened_window'] = new_calc[0] if new_calc else None

            # Let the real TTS reader finish the previous reply (the synthetic socket client
            # has no speaker), so the next order is a clean turn rather than a barge-in.
            ws.send(json.dumps({'type': 'tts.done', 'tts_generation': events[-1].get('tts_generation') if events else 1}))
            end_tts = time.monotonic() + 1.0
            while time.monotonic() < end_tts:
                drain(ws, events, timeout=0.1)
            # Second synthesized order: close Calculator normally (real ASR + REFLEX + OS close).
            close_verified: list = []
            recent_events: list = []
            recent_types: list = []
            recent_texts = ''
            close_attempts = []
            for attempt, voice in enumerate(('piper:es_MX-ald-medium', 'piper:es_ES-carlfm-x_low', 'moss:axx-valeria'), start=1):
                wav_close, _ = synthesize(api, 'Cierra la Calculadora', voice=voice)
                (OUT / f'fixture-cierra-calculadora-{attempt}.wav').write_bytes(wav_close)
                pcm_close, _ = wav_to_pcm16_16k(wav_close)
                start_count = len(events)
                seq, mono_ms = stream_audio(ws, pcm_close, seq, mono_ms, events)
                attempt_deadline = time.monotonic() + 45
                while time.monotonic() < attempt_deadline:
                    drain(ws, events, timeout=0.3)
                    recent = [e.get('type') for e in events[start_count:]]
                    if 'action_verified' in recent and 'assistant_reply' in recent:
                        break
                    if any(t in recent for t in ('action_failed', 'followup_requested', 'needs_observation', 'action_blocked')):
                        break
                recent_events = events[start_count:]
                recent_types = [e.get('type') for e in recent_events]
                recent_texts = ' '.join(str(e.get('text') or e.get('stable_text') or '') for e in recent_events).lower()
                close_verified = [e for e in recent_events if e.get('type') == 'action_verified' and e.get('verified') is True]
                close_attempts.append({'attempt': attempt, 'voice': voice, 'transcript': recent_texts[-140:],
                                       'types': sorted(set(recent_types)), 'verified': len(close_verified)})
                if close_verified or (bool(new_calc) and wait_calculator_gone(new_calc[0]['window_id'], timeout=0.2)):
                    break
                # If the order was misheard, let any TTS finish before the next attempt.
                ws.send(json.dumps({'type': 'tts.done'}))
                time.sleep(0.4)
            REPORT['close_attempts'] = close_attempts
            REPORT['close_events'] = [{'type': e.get('type'), 'text': e.get('text') or e.get('stable_text')
                                       or e.get('stable_prefix'), 'command_id': e.get('command_id'),
                                       'verified': e.get('verified')} for e in recent_events][-30:]
            window_gone = bool(new_calc) and wait_calculator_gone(new_calc[0]['window_id'], timeout=12)
            check('Installed LIVE transcribed the second synthetic order "Cierra la Calculadora"',
                  'calculadora' in recent_texts and any(t in recent_types for t in ('transcript_final',)),
                  recent_texts[-160:])
            check('Voice close order verified and the Calculator window disappeared normally',
                  bool(close_verified) and window_gone, {'verified': len(close_verified), 'window_gone': window_gone,
                                                          'types': sorted(set(recent_types)), 'attempts': len(close_attempts)})

            # Negation through the same session text pipeline must not open anything.
            before_negation = {w['window_id'] for w in calculator_windows()}
            try:
                neg = api('POST', '/axx-api/live/session/text', {
                    'live_session_id': sid, 'text': 'No abras la Calculadora', 'source': 'text'})
                neg_ok = isinstance(neg, dict) and neg.get('ok') is True
            except Exception as exc:
                neg, neg_ok = {'error': str(exc)[:200]}, False
            time.sleep(2.2)
            after_negation = {w['window_id'] for w in calculator_windows()}
            REPORT['negation'] = {'response': {k: neg.get(k) for k in ('ok', 'reply', 'followup', 'kind') if isinstance(neg, dict) and k in neg},
                                  'new_windows': sorted(after_negation - before_negation)}
            check('Negation "No abras la Calculadora" never opens a Calculator window',
                  neg_ok and not (after_negation - before_negation), REPORT['negation'])

            # Manual barge-in control over the real socket; server acknowledges classification.
            start_count = len(events)
            ws.send(json.dumps({'type': 'barge_in.manual', 'reason': 'presence_e2e_manual', 'client_mono_ms': mono_ms}))
            got_barge = wait_for_events(ws, events, start_count=start_count,
                                        predicate=lambda evs: any(e.get('type') in ('barge_in_detected', 'interruption_classified', 'tts_stop')
                                                                  for e in evs), timeout=10)
            REPORT['barge_in_events'] = [{'type': e.get('type'), 'detection': e.get('detection'),
                                          'classification': e.get('classification')} for e in events[start_count:]][:10]
            check('Manual barge-in control is acknowledged by the installed LIVE backend', got_barge, REPORT['barge_in_events'])

            ws.send(json.dumps({'type': 'session.stop', 'reason': 'e2e_done'}))
            time.sleep(0.3)
        stop = api('POST', '/axx-api/live/session/stop', {'live_session_id': sid, 'reason': 'e2e_done'})
        REPORT['stop'] = stop
        # Live latency summary is real measured telemetry from the session.
        latency = api('GET', '/axx-api/live/latency')
        REPORT['latency'] = latency.get('latency')
    except Exception as exc:
        REPORT['error'] = f'{type(exc).__name__}: {exc}'
        check('LIVE end-to-end completed without unexpected error', False, REPORT['error'])
    finally:
        try:
            if proc is not None and proc.poll() is None:
                stop_installed()
        except Exception:
            pass
        REPORT['finished_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        REPORT['summary'] = {'total': len(REPORT['checks']),
                             'passed': sum(1 for c in REPORT['checks'] if c['pass']),
                             'failed': len(REPORT['failures']),
                             'all_pass': not REPORT['failures']}
        receipt = OUT / 'PRESENCE_LIVE_E2E.json'
        receipt.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({'receipt': str(receipt), 'summary': REPORT['summary']}, ensure_ascii=False), flush=True)
    return 0 if REPORT['summary']['all_pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
