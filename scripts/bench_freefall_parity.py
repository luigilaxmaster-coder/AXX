"""Reproducible Freefall-parity benchmark for AXX (offline, source/fixture scope).

It does not call models or the network. Two measurements are produced:
1. Local scenario probes that exercise real AXX protocol/fast-path functions
   (search/answer/scroll/find/click + AXX correct/interrupt/background/guide/
   delegate/recover/resume).
2. LiveService A/B with synthetic PCM, zero-model fixtures and a small injected
   ASR decode delay: baseline (no paused-snapshot reuse) vs candidate reuse.
Numbers are source fixture wall-clock, not installed/GPU/model latency and not
a comparison on Freefall's Apple hardware.
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.actions.fast_path import resolve_fast_path  # noqa: E402
from backend.live import protocol as proto  # noqa: E402
from backend.live.service import LiveService  # noqa: E402

AX_ELEMENTS = [
    {'role': 'Edit', 'name': 'Buscar en la página', 'bounds': {'x': 100, 'y': 80, 'width': 400, 'height': 40},
     'window_id': 10, 'observation_id': 'obs-1', 'enabled': True},
    {'role': 'Button', 'name': 'Enviar', 'bounds': {'x': 600, 'y': 330, 'width': 80, 'height': 60},
     'window_id': 10, 'observation_id': 'obs-1', 'enabled': True},
    {'role': 'Button', 'name': 'Resultado 1', 'bounds': {'x': 100, 'y': 200, 'width': 200, 'height': 30},
     'window_id': 10, 'observation_id': 'obs-2', 'enabled': True},
    {'role': 'Button', 'name': 'Resultado 2', 'bounds': {'x': 100, 'y': 240, 'width': 200, 'height': 30},
     'window_id': 10, 'observation_id': 'obs-2', 'enabled': True},
]


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)], 3)


def stats(values: list[float]) -> dict:
    return {'samples': len(values), 'p50_ms': pct(values, 50), 'p95_ms': pct(values, 95),
            'p99_ms': pct(values, 99), 'min_ms': round(min(values), 3) if values else None,
            'max_ms': round(max(values), 3) if values else None,
            'mean_ms': round(statistics.mean(values), 3) if values else None}


def local_scenarios() -> dict:
    ctx = {'point': {'x': 640, 'y': 360, 'confidence': 0.92, 'label': 'Enviar'},
           'grounded_target': {'point': {'x': 640, 'y': 360}, 'label': 'Enviar'},
           'current_window': {'window_id': 10, 'title': 'Chrome'}}

    def search():
        tracker = proto.StableTranscriptTracker()
        update = tracker.update('Abre Chrome', final=True)
        semantic = update.get('semantic') or {}
        return update.get('executable') and semantic.get('action') == 'open_app'

    def answer():
        speech = proto.classify_speech('¿Qué hora es?')
        reflex = proto.resolve_reflex('¿Qué hora es?', ctx)
        return speech.get('reason') == 'question' and not speech.get('executable') and reflex.get('kind') == 'blocked'

    def scroll():
        r = proto.resolve_reflex('Baja un chin', ctx)
        return r.get('kind') == 'reflex' and r.get('action') == 'scroll' and r.get('direction') == 'down'

    def find():
        r = resolve_fast_path('busca el archivo presupuesto.csv', 'text', workspace_root=str(ROOT))
        return isinstance(r, dict) and r.get('command_id') == 'axx.file.find' and r.get('model_calls') == 0

    def click():
        match = proto.match_ax_element('el botón Enviar', AX_ELEMENTS)
        validate = proto.validate_tool_call('click_point', {'x': 640, 'y': 360, 'observation_id': 'obs-1'})
        return bool(match and match['point'] == {'x': 640, 'y': 360} and validate['valid'])

    def correct():
        tracker = proto.StableTranscriptTracker()
        first = tracker.update('Abre Chrome')
        second = tracker.update('Abre Chrome pero no abras Chrome todavía')
        return bool(second.get('changed') and second.get('invalidated') and not second.get('executable')
                    and tracker.invalidations)

    def interrupt():
        cls = proto.classify_interruption('No, mejor abre Excel', active_kind='speaking')
        return cls['type'] == 'CORRECTION' and cls.get('cancels_work') is True

    def background():
        match = proto.match_ax_element('Enviar', AX_ELEMENTS)
        # Background target resolution must not require foreground activation.
        return bool(match and match['source'] == 'ax_match' and match['point'] == {'x': 640, 'y': 360})

    def guide():
        match = proto.match_ax_element('el segundo botón', AX_ELEMENTS)
        return bool(match and match['label'] == 'Resultado 2' and match['point'] == {'x': 200, 'y': 255})

    def delegate():
        r = proto.resolve_reflex('Abre Chrome y cierra Excel', ctx)
        return r.get('kind') == 'composite' and r.get('executable_primary') is True and bool(r.get('deferred_text'))

    def recover():
        buf = proto.ToolCallBuffer()
        buf.accept({'call_id': 'b1', 'tool': 'open_app', 'arguments_fragment': '{"application":',
                    'fragment_offset': 0, 'fragment_attempt': 0})
        dup = buf.accept({'call_id': 'b1', 'tool': 'open_app', 'arguments_fragment': '{"application":',
                          'fragment_offset': 0, 'fragment_attempt': 0})
        ready = buf.accept({'call_id': 'b1', 'tool': 'open_app', 'arguments_fragment': ' "chrome"}',
                            'fragment_offset': 15, 'fragment_attempt': 0, 'arguments_complete': True})
        return dup.get('state') == 'duplicate' and ready.get('state') == 'ready'

    def resume():
        r = proto.resolve_reflex('Continúa', ctx)
        return r.get('kind') == 'reflex' and r.get('action') == 'continue'

    return {'search': search, 'answer': answer, 'scroll': scroll, 'find': find, 'click': click,
            'correct': correct, 'interrupt': interrupt, 'background': background, 'guide': guide,
            'delegate': delegate, 'recover': recover, 'resume': resume}


class BenchClock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t

    def wall(self):
        return 1700000000.0 + self.t

    def advance(self, delta: float):
        self.t += delta


class BenchASR:
    def __init__(self, decode_ms: float, partial_text: str = 'Abre Chrome'):
        self.decode_ms = max(0.0, decode_ms)
        self.partial_text = partial_text
        self.calls: list[str] = []

    def transcribe(self, body):
        rid = str(body.get('request_id') or '')
        self.calls.append(rid)
        if self.decode_ms:
            time.sleep(self.decode_ms / 1000.0)
        return {'text': self.partial_text, 'timings_ms': {}}

    def cancel(self, request_id):
        return 1


def _frame(seq: int, t_ms: float, amplitude: float) -> bytes:
    samples = []
    for i in range(proto.FRAME_SAMPLES):
        t = (t_ms / 1000.0) + i / proto.SAMPLE_RATE
        samples.append(int(max(-1, min(1, amplitude * math.sin(2 * math.pi * 220 * t))) * 32767))
    return proto.pack_frame(struct.pack('<' + 'h' * len(samples), *samples), seq=seq, capture_mono_ms=t_ms)


def _silence(seq: int, t_ms: float) -> bytes:
    return proto.pack_frame(b'\x00\x00' * proto.FRAME_SAMPLES, seq=seq, capture_mono_ms=t_ms)


def run_live_rep(tmp: str, early_reuse: bool, decode_ms: float) -> dict:
    asr = BenchASR(decode_ms)
    clock = BenchClock()
    events: list[dict] = []
    actions: list[dict] = []

    def executor(snapshot, action, text, plan):
        actions.append(action)
        return {'state': 'succeeded', 'postconditions_passed': True, 'command_id': action.get('command_id'),
                'operation_id': plan.get('operation_id'), 'content': 'Listo.'}

    svc = LiveService(tmp, str(Path(tmp) / 'state.db'), transcription=asr, action_executor=executor,
                      broker_getter=lambda: type('B', (), {'status': lambda *a, **k: {'active': True, 'level': 'P3'},
                                                           'evaluate': lambda *a, **k: {'decision': 'ALLOW',
                                                                                         'category': 'ALLOW_SCOPED',
                                                                                         'reason_code': 'BENCH',
                                                                                         'reason': 'bench',
                                                                                         'level': 'P3'}})(),
                      config_getter=lambda: {'providers': []}, clock=clock, wall_clock=clock.wall,
                      early_transcript_reuse=early_reuse)
    try:
        created = svc.create_session('bench-chat', client={'aec_available': True})
        sid = created['session']['live_session_id']
        svc.attach_socket(sid, lambda event: events.append({**event, 'at': time.perf_counter()}))
        svc.handle_control(sid, {'type': 'audio.start'})
        started = time.perf_counter()
        seq = 0
        tms = 0.0
        for _ in range(16):
            seq += 1
            svc.handle_audio(sid, _silence(seq, tms)); tms += 20; clock.advance(0.02)
        for _ in range(8):
            seq += 1
            tms += 20; svc.handle_audio(sid, _frame(seq, tms, 0.2)); clock.advance(0.02)
        # The real client streams over time; wait for the initial partial so the
        # paused snapshot is the early job (not a busy-ASR fallback).
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if any(e['type'] == 'transcript_partial' for e in events) and not svc._sessions[sid].asr_inflight:
                break
            time.sleep(0.001)
        for _ in range(8):
            seq += 1
            tms += 20; svc.handle_audio(sid, _silence(seq, tms)); clock.advance(0.02)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            utterance = svc._sessions[sid].utterance or {}
            paused_done = bool(utterance.get('early_text')) if early_reuse else (
                len([e for e in events if e['type'] == 'transcript_partial']) >= 2)
            if paused_done and not svc._sessions[sid].asr_inflight:
                break
            time.sleep(0.001)
        for _ in range(10):
            seq += 1
            tms += 20; svc.handle_audio(sid, _silence(seq, tms)); clock.advance(0.02)
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            if any(e['type'] == 'transcript_final' for e in events) and any(e['type'] == 'action_verified' for e in events):
                break
            time.sleep(0.002)
        final = next((e for e in events if e['type'] == 'transcript_final'), None)
        verified = next((e for e in events if e['type'] == 'action_verified'), None)
        return {'success': bool(final and verified and actions),
                'early_reused': bool(final and final.get('early_reused')),
                'decode_calls': len(asr.calls),
                'final_calls': len([c for c in asr.calls if c.startswith('live-f-')]),
                'partial_calls': len([c for c in asr.calls if c.startswith('live-p-')]),
                'wall_ms': round((time.perf_counter() - started) * 1000.0, 3),
                'final_ms': round((verified['at'] - started) * 1000.0, 3) if verified else None}
    finally:
        svc.close()


def live_service_ab(runs: int, decode_ms: float) -> dict:
    results = {'runs': runs, 'scope': 'source LiveService fixture: synthetic PCM16 frames, BenchASR sleep as decode proxy, zero model/network; not acoustics/model/installed latency',
               'asr_decode_proxy_ms': decode_ms}
    for label, early in (('baseline_no_reuse', False), ('candidate_pause_reuse', True)):
        rows = []
        for _ in range(runs):
            with tempfile.TemporaryDirectory() as tmp:
                rows.append(run_live_rep(tmp, early, decode_ms))
        results[label] = {
            'runs': runs,
            'success': sum(1 for r in rows if r['success']),
            'early_reused': sum(1 for r in rows if r['early_reused']),
            'mean_decode_calls': round(statistics.mean(r['decode_calls'] for r in rows), 2),
            'mean_final_calls': round(statistics.mean(r['final_calls'] for r in rows), 2),
            'wall_ms': stats([r['wall_ms'] for r in rows]),
            'final_ms': stats([r['final_ms'] for r in rows if r['final_ms'] is not None]),
        }
    results['delta'] = {
        'saved_mean_decodes': round(results['baseline_no_reuse']['mean_decode_calls'] - results['candidate_pause_reuse']['mean_decode_calls'], 2),
        'saved_final_decodes': round(results['baseline_no_reuse']['mean_final_calls'] - results['candidate_pause_reuse']['mean_final_calls'], 2),
    }
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', type=int, default=30)
    parser.add_argument('--asr-decode-ms', type=float, default=15.0)
    parser.add_argument('--output-dir', default='build/freefall-parity-bench')
    args = parser.parse_args()
    runs = max(1, args.runs)
    out = ROOT / args.output_dir
    out.mkdir(parents=True, exist_ok=True)
    scenarios = local_scenarios()
    local = {}
    for name, fn in scenarios.items():
        values = []
        passed = 0
        for _ in range(runs):
            started = time.perf_counter()
            ok = bool(fn())
            values.append((time.perf_counter() - started) * 1000.0)
            passed += int(ok)
        local[name] = {'runs': runs, 'success': passed, 'success_rate': round(passed / runs, 4),
                       'local_wall_ms': stats(values)}
    live = live_service_ab(runs, args.asr_decode_ms)
    try:
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    except Exception:
        commit = None
    report = {
        'kind': 'FREEFALL_PARITY_BENCH', 'version': 1, 'generated_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'source_commit': commit, 'runs_per_scenario': runs,
        'environment': {'platform': platform.platform(), 'python': platform.python_version(), 'machine': platform.machine()},
        'scope': 'Offline source/fixture benchmark. Local probes use real AXX functions with no model/network; '
                 'LiveService A/B uses synthetic PCM and an injected ASR decode delay (not acoustic/model/installed latency). '
                 'Freefall upstream numbers are separate Apple M1 Pro results and are not merged into these measurements.',
        'local_scenarios': local,
        'live_service_ab': live,
        'limitations': [
            'No model, cloud, GPU, microphone or physical desktop effect is measured here.',
            'Local probes measure isolated AXX functions, not end-to-end Freefall Skydive latency.',
            'No superiority over Freefall is claimed from different hardware/synthetic setups.',
        ],
    }
    (out / 'BENCH_FREEFALL_PARITY.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    lines = ['# AXX Freefall parity benchmark (source/fixture)', '',
             f'Commit: `{commit}` · runs/scenario: {runs} · {platform.platform()} · Python {platform.python_version()}', '',
             '| Scenario | Success | p50 ms | p95 ms | p99 ms |', '| --- | ---: | ---: | ---: | ---: |']
    for name, row in local.items():
        w = row['local_wall_ms']
        lines.append(f"| {name} | {row['success']}/{runs} | {w['p50_ms']} | {w['p95_ms']} | {w['p99_ms']} |")
    lines += ['', 'LiveService A/B (synthetic PCM, injected ASR decode proxy):', '',
              '| Mode | Success | Early reused | Mean partial+early decodes | Mean final decodes | p50 ms | p95 ms |',
              '| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for key in ('baseline_no_reuse', 'candidate_pause_reuse'):
        row = live[key]
        lines.append(f"| {key} | {row['success']}/{runs} | {row['early_reused']} | {row['mean_decode_calls']} | "
                     f"{row['mean_final_calls']} | {row['wall_ms']['p50_ms']} | {row['wall_ms']['p95_ms']} |")
    lines += ['', f"Delta: {live['delta']['saved_final_decodes']} final decodes saved per interaction; "
              f"{live['delta']['saved_mean_decodes']} mean decodes saved.", '',
              'Scope/limits: offline source/fixture; not installed, model, acoustic or physical latency; no direct superiority claim vs Freefall Apple M1 Pro numbers.']
    (out / 'SUMMARY.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps({'result': 'PASS' if all(r['success'] == runs for r in local.values())
                      and live['candidate_pause_reuse']['success'] == runs and live['candidate_pause_reuse']['early_reused'] == runs
                      else 'FAIL',
                      'local': {k: {'success': v['success'], 'p95_ms': v['local_wall_ms']['p95_ms']} for k, v in local.items()},
                      'live_ab': {k: {kk: live[k][kk] for kk in ('success', 'early_reused', 'mean_decode_calls', 'mean_final_calls')}
                                  for k in ('baseline_no_reuse', 'candidate_pause_reuse')},
                      'delta': live['delta'], 'output': str(out)}, ensure_ascii=False))
    return 0 if all(r['success'] == runs for r in local.values()) and live['candidate_pause_reuse']['success'] == runs and live['candidate_pause_reuse']['early_reused'] == runs else 1


if __name__ == '__main__':
    raise SystemExit(main())
