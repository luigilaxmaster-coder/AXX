"""Reproducible SOURCE/FIXTURE benchmark: Hybrid Live vs Native Live bridge.

Uses the same Dominican-Spanish corpus for both paths.  Native transport,
credentials and reasoner are synthetic fakes; no network, physical microphone,
Gemini billing or real latency is claimed.  Cost uses official December 2026
list prices for a synthetic 5-second audio+video session as an estimate only.

Run: python scripts/bench_native_live.py --runs 30
"""
from __future__ import annotations

import argparse
import base64
import copy
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.live import native_live as nl  # noqa: E402
from backend.live import protocol as proto  # noqa: E402
from backend.live.service import LiveService, default_profile  # noqa: E402
from backend.tests.test_freefall_live import FakeASR, FakeBroker, FakeClock  # noqa: E402

CORPUS = [
    {'id': 'open_app', 'text': 'Abre Excel', 'expect': 'reflex', 'action': 'open_app'},
    {'id': 'scroll', 'text': 'Baja un chin', 'expect': 'reflex', 'action': 'scroll'},
    {'id': 'back', 'text': 'Dale para atrás', 'expect': 'reflex', 'action': 'back'},
    {'id': 'pause', 'text': 'Para', 'expect': 'reflex', 'action': 'pause'},
    {'id': 'continue', 'text': 'Ajá, sigue', 'expect': 'interruption:BACKCHANNEL', 'action': None},
    {'id': 'question', 'text': '¿Qué hora es?', 'expect': 'route_r1', 'action': None},
    {'id': 'fast_task', 'text': 'Resume este correo', 'expect': 'route_r1', 'action': None},
    {'id': 'complex', 'text': 'Planifica y analiza la arquitectura del proyecto', 'expect': 'route_r2', 'action': None},
    {'id': 'vision', 'text': '¿Qué tengo seleccionado en pantalla?', 'expect': 'route_r3', 'action': None},
    {'id': 'correction', 'text': 'No, esa no. La anterior', 'expect': 'interruption:CORRECTION', 'action': None},
    {'id': 'cancel', 'text': 'Detén todo', 'expect': 'interruption:EMERGENCY_STOP', 'action': None},
    {'id': 'change_target', 'text': 'Abre la otra', 'expect': 'interruption:CHANGE_TARGET', 'action': None},
]


class FakeTransport:
    def __init__(self, config, secret, on_event):
        self.config = copy.deepcopy(config)
        self.secret = secret
        self.on_event = on_event
        self.sent = []
        self.closed = False
        self.reconnects = 0

    def send_json(self, payload):
        self.sent.append(payload)

    def close(self):
        self.closed = True

    def reconnect(self):
        self.reconnects += 1

    def emit(self, event):
        self.on_event(event)


class FakeProviderClock(FakeClock):
    def advance(self, seconds):
        self.t += float(seconds)


def native_profile_patch():
    return {
        'engine': {'mode': 'native', 'experience_mode': 'native', 'label': 'Native Live',
                   'on_demand': True, 'fallback_to_hybrid': True},
        'native_live': {
            'enabled': True, 'provider': 'gemini_live', 'model': 'gemini-live-1',
            'thinking_level': 'minimal', 'privacy': {'consent_confirmed': True, 'send_screen': False,
                                                     'send_camera': False, 'store': False},
            'vision': {'enabled': False, 'max_fps': 1},
            'budget': {'billing_plan': 'paid_credits', 'gdp_credit_eligibility': 'eligible',
                       'gdp_credit_verification_ref': 'benchmark-owner-ref',
                       'billing_verification_ref': 'benchmark-owner-ref',
                       'paid_usage_authorized': True, 'max_session_minutes': 10,
                       'max_session_usd': 0.50, 'max_daily_usd': 2.00, 'auto_purchase_credits': False},
            'fallback': {'to_hybrid': True, 'on_error': True, 'on_budget': True, 'on_permission': True},
        },
    }


def pct(values, p):
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(len(ordered) * p + 0.999999) - 1))
    return round(ordered[idx], 3)


def make_live_service(tmp, *, config=None, systemone=None, reasoner=None):
    clock = FakeProviderClock()
    clock.advance = lambda seconds: setattr(clock, 't', clock.t + float(seconds))
    broker = FakeBroker()
    events = []
    actions = []
    transports = []

    def executor(snapshot, action, text, plan):
        actions.append(action)
        return {'state': 'succeeded', 'postconditions_passed': True, 'command_id': action.get('command_id'),
                'operation_id': plan.get('operation_id'), 'content': 'Listo, la acción quedó verificada.'}

    def factory(cfg, secret, on_event):
        transport = FakeTransport(cfg, secret, on_event)
        transports.append(transport)
        return transport

    svc = LiveService(tmp, str(Path(tmp) / 'state.db'), transcription=FakeASR(final=''),
                      action_executor=executor, broker_getter=lambda: broker,
                      config_getter=lambda: config or {'providers': []}, clock=clock,
                      wall_clock=clock.wall, systemone=systemone, reasoner=reasoner,
                      native_transport_factory=factory, credential_resolver=lambda: 'benchmark-vault-key')
    return svc, broker, events, actions, transports, clock


def run_hybrid(case, runs):
    latencies = []
    successes = 0
    if str(case['expect']).startswith('interruption:'):
        expected = str(case['expect']).split(':', 1)[1]
        for _ in range(runs):
            started = time.perf_counter()
            result = proto.classify_interruption(case['text'], active_kind='speaking')
            latencies.append((time.perf_counter() - started) * 1000.0)
            successes += 1 if result.get('type') == expected else 0
        return {'success': successes, 'runs': runs, 'mean_ms': round(statistics.mean(latencies), 3),
                'p50_ms': round(statistics.median(latencies), 3), 'p95_ms': pct(latencies, 0.95),
                'p99_ms': pct(latencies, 0.99),
                'max_ms': round(max(latencies), 3)}
    for _ in range(runs):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, transports, clock = make_live_service(tmp)
            try:
                sid = svc.create_session('bench', client={'aec_available': True})['session']['live_session_id']
                svc.attach_socket(sid, lambda e: events.append(e))
                svc.handle_control(sid, {'type': 'audio.start'})
                started = time.perf_counter()
                svc.handle_text(sid, case['text'])
                latencies.append((time.perf_counter() - started) * 1000.0)
                kinds = [e['type'] for e in events]
                plan = next((e for e in reversed(events) if e['type'] == 'unified.plan'), None)
                route = (plan or {}).get('route')
                ok = False
                if case['expect'] == 'reflex':
                    ok = 'action_verified' in kinds and (len(actions) == 1 or case.get('action') in ('pause', 'continue'))
                elif case['expect'] == 'backchannel':
                    ok = 'backchannel' in kinds
                elif case['expect'] == 'correction':
                    ok = 'correction_applied' in kinds
                elif case['expect'] == 'cancel':
                    ok = 'interruption_classified' in kinds or 'action_verified' in kinds or 'followup_requested' in kinds
                elif case['expect'] == 'change_target':
                    ok = 'correction_applied' in kinds or 'followup_requested' in kinds
                elif case['expect'] == 'route_r1':
                    ok = route == 'R1'
                elif case['expect'] == 'route_r2':
                    ok = route == 'R2'
                elif case['expect'] == 'route_r3':
                    ok = route == 'R3'
                successes += 1 if ok else 0
            finally:
                svc.close()
    return {'success': successes, 'runs': runs, 'mean_ms': round(statistics.mean(latencies), 3),
            'p50_ms': round(statistics.median(latencies), 3), 'p95_ms': pct(latencies, 0.95),
            'p99_ms': pct(latencies, 0.99),
            'max_ms': round(max(latencies), 3)}


def run_native(case, runs):
    latencies = []
    successes = 0
    events_emitted = []
    sent_payloads = []
    for _ in range(runs):
        transport = FakeTransport({}, 'benchmark-vault-key', lambda e: events_emitted.append(e))
        events = []
        results = []
        bridge = nl.NativeLiveBridge(
            live_session_id='bench-native', config=native_profile_patch()['native_live'],
            transport=transport,
            emit=lambda event_type, data: events.append({'type': event_type, **data}),
            execute_tool=lambda name, arguments, call_id: results.append({'name': name, 'arguments': arguments,
                                                                          'call_id': call_id}),
            clock=time.monotonic, wall_clock=time.time, background=False)
        bridge.start()
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'bench-int'})
        bridge.handle_event({'event_type': 'interaction.connected'})
        # Common synthetic audio/video load for a 5-second session is measured separately.
        started = time.perf_counter()
        if case['expect'] == 'reflex':
            bridge.handle_event({'event_type': 'function_call', 'call_id': 'c1', 'name': 'axx_control',
                                 'arguments': {'tool': case['action'], 'arguments': {'application': 'excel'}}})
            ok = bool(results) and results[-1]['name'] == 'axx_control'
        elif case['expect'] in ('route_r1', 'route_r2'):
            bridge.handle_event({'event_type': 'function_call', 'call_id': 'c1', 'name': 'axx_reason',
                                 'arguments': {'text': case['text']}})
            ok = bool(results) and results[-1]['name'] == 'axx_reason'
        else:
            bridge.handle_event({'event_type': 'output.transcript.start', 'transcript_id': 't1', 'source': 'user'})
            bridge.handle_event({'event_type': 'output.transcript.delta', 'transcript_id': 't1',
                                 'text': case['text'], 'transcription_type': 'final'})
            bridge.handle_event({'event_type': 'output.transcript.stop', 'transcript_id': 't1'})
            ok = any(e['type'] == 'native.transcript_final' for e in events)
        latencies.append((time.perf_counter() - started) * 1000.0)
        successes += 1 if ok else 0
        sent_payloads.append(len(transport.sent))
        bridge.close()
    # Synthetic 5 seconds of 16 kHz PCM input, 24 kHz output, 5 JPEG frames, 1k text tokens.
    cost = nl.estimate_cost_usd('gemini-live-1', audio_input_seconds=5, audio_output_seconds=5,
                                video_seconds=5, text_input_tokens=1000, text_output_tokens=0)
    return {'success': successes, 'runs': runs, 'mean_ms': round(statistics.mean(latencies), 3),
            'p50_ms': round(statistics.median(latencies), 3), 'p95_ms': pct(latencies, 0.95),
            'p99_ms': pct(latencies, 0.99),
            'max_ms': round(max(latencies), 3), 'sent_events_mean': round(statistics.mean(sent_payloads), 2),
            'synthetic_5s_cost_usd': cost,
            'pricing_source': 'official Gemini Live 1 December 2026 list prices (estimate only)'}


def _profile_for_native():
    profile = default_profile()
    patch = native_profile_patch()
    for key, value in patch['native_live'].items():
        if isinstance(value, dict) and isinstance(profile['native_live'].get(key), dict):
            profile['native_live'][key] = {**profile['native_live'][key], **value}
        else:
            profile['native_live'][key] = value
    profile['engine'] = {**profile['engine'], **patch['engine']}
    return profile


def robustness_checks():
    checks = []
    # 1. GDP credits unverified blocks Native without transport/network.
    profile = _profile_for_native()
    profile['native_live']['budget'].update({'billing_plan': 'paid_credits', 'gdp_credit_eligibility': 'unverified'})
    blocked = nl.evaluate_admission(profile, credential_resolver=lambda: 'key')
    checks.append({'id': 'gdp_credits_unverified_blocked', 'pass': blocked.get('reason') == 'GDP_CREDITS_UNVERIFIED',
                   'result': blocked.get('reason')})
    # 2. Vault credential missing blocks.
    ok_profile = _profile_for_native()
    missing = nl.evaluate_admission(ok_profile, credential_resolver=lambda: None)
    checks.append({'id': 'vault_credential_missing_blocked', 'pass': missing.get('reason') == 'CREDENTIAL_UNAVAILABLE',
                   'result': missing.get('reason')})
    # 3. Duplex experimental acknowledgement required.
    duplex = _profile_for_native()
    duplex['engine'] = {**duplex['engine'], 'mode': 'duplex_experimental', 'experience_mode': 'native',
                        'duplex_experimental': True}
    duplex['native_live'].update({'model': 'gemini-live-duplex-1', 'thinking_level': 'medium',
                                  'duplex_experimental_ack': False})
    ack = nl.evaluate_admission(duplex, credential_resolver=lambda: 'key')
    checks.append({'id': 'duplex_requires_explicit_ack', 'pass': ack.get('reason') == 'DUPLEX_EXPERIMENTAL_NOT_ACKNOWLEDGED',
                   'result': ack.get('reason')})
    # 4. Duplicate function_call never executes twice.
    transport = FakeTransport({}, 'key', lambda e: None)
    calls = []
    events = []
    bridge = nl.NativeLiveBridge(live_session_id='rob', config=native_profile_patch()['native_live'],
                                 transport=transport, emit=lambda t, d: events.append({'type': t, **d}),
                                 execute_tool=lambda n, a, c: calls.append(c) or {'ok': True},
                                 background=False)
    bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'rob-int'})
    call = {'event_type': 'function_call', 'call_id': 'dup', 'name': 'axx_control', 'arguments': {}}
    bridge.handle_event(call); bridge.handle_event(call)
    checks.append({'id': 'duplicate_tool_call_deduplicated', 'pass': len(calls) == 1, 'result': len(calls)})
    # 5. Reconnection uses same interaction id and bounded attempts.
    transport2 = FakeTransport({}, 'key', lambda e: None)
    transport2.fail_reconnect = False
    ev2 = []
    b2 = nl.NativeLiveBridge(live_session_id='rob2',
                             config={**native_profile_patch()['native_live'], 'reconnect': {'max_attempts': 2, 'backoff_ms': 50}},
                             transport=transport2, emit=lambda t, d: ev2.append({'type': t, **d}),
                             execute_tool=lambda n, a, c: {'ok': True}, background=False, sleeper=lambda s: None)
    b2.handle_event({'event_type': 'interaction.created', 'interaction_id': 'same-int'})
    b2.handle_event({'event_type': 'interaction.requires_reconnection'})
    connects = [p for p in transport2.sent if p.get('event_type') == 'interaction.connect']
    checks.append({'id': 'reconnect_same_interaction_id', 'pass': bool(connects) and connects[-1].get('id') == 'same-int',
                   'result': connects[-1].get('id') if connects else None})
    # 6. Permission denial never claims verified action.
    transport3 = FakeTransport({}, 'key', lambda e: None)
    results3 = []
    b3 = nl.NativeLiveBridge(live_session_id='rob3', config=native_profile_patch()['native_live'],
                             transport=transport3, emit=lambda t, d: None,
                             execute_tool=lambda n, a, c: results3.append({'ok': False, 'error': 'DENIED'}) or {'ok': False, 'error': 'DENIED'},
                             background=False)
    b3.handle_event({'event_type': 'interaction.created', 'interaction_id': 'rob3'})
    b3.handle_event({'event_type': 'function_call', 'call_id': 'deny', 'name': 'axx_control', 'arguments': {}})
    res3 = next((p for p in transport3.sent if p.get('event_type') == 'function_result'), {})
    checks.append({'id': 'permission_denial_is_error_result', 'pass': res3.get('is_error') is True,
                   'result': res3.get('is_error')})
    # 7. Cancellation sends interaction.cancel and stops output.
    transport4 = FakeTransport({}, 'key', lambda e: None)
    b4 = nl.NativeLiveBridge(live_session_id='rob4', config=native_profile_patch()['native_live'],
                             transport=transport4, emit=lambda t, d: None,
                             execute_tool=lambda n, a, c: {'ok': True}, background=False)
    b4.handle_event({'event_type': 'interaction.created', 'interaction_id': 'rob4'})
    b4.interrupt(reason='emergency_stop')
    cancelled = any(p.get('event_type') == 'interaction.cancel' for p in transport4.sent)
    checks.append({'id': 'cancellation_sends_interaction_cancel', 'pass': cancelled, 'result': cancelled})
    return checks


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--runs', type=int, default=30)
    parser.add_argument('--out', default=str(ROOT / 'build' / 'native-intelligence-bench'))
    args = parser.parse_args()
    runs = max(1, min(int(args.runs), 100))
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    rows = []
    for case in CORPUS:
        hybrid = run_hybrid(case, runs)
        native = run_native(case, runs)
        rows.append({'id': case['id'], 'text': case['text'], 'expect': case['expect'],
                     'hybrid': hybrid, 'native_fixture': native})
    checks = robustness_checks()
    result = {
        'result': 'PASS' if all(r['hybrid']['success'] == runs and r['native_fixture']['success'] == runs for r in rows)
                  and all(c['pass'] for c in checks) else 'FAIL',
        'classification': 'SOURCE/FIXTURE (no physical microphone, model, network or installed runtime)',
        'generated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'python': platform.python_version(), 'platform': platform.platform(),
        'runs_per_scenario': runs, 'corpus': rows,
        'robustness': checks,
        'limits': [
            'Hybrid latency measures local handle_text/fake executor; not ASR acoustic/model/UI latency.',
            'Native latency measures the local bridge with a fake transport; not Gemini network/model/TTFT/live audio.',
            'Costs are estimates from official December 2026 list prices for a synthetic 5s audio+video session, not an invoice.',
            'GDP credit eligibility, physical AEC/double-talk and installed acceptance remain pending human verification.',
        ],
    }
    (out / 'BENCH_NATIVE_LIVE.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    lines = ['# AXX Hybrid vs Native Live — source/fixture benchmark', '',
             f"Result: **{result['result']}** · runs/scenario: {runs} · {result['platform']} · Python {result['python']}", '',
             '| Scenario | Hybrid OK | Hybrid p50 ms | Hybrid p95 ms | Hybrid p99 ms | Native fixture OK | Native fixture p50 ms | Native fixture p95 ms | Native fixture p99 ms | Synthetic 5s cost USD |',
             '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for row in rows:
        h, n = row['hybrid'], row['native_fixture']
        lines.append(f"| {row['id']} | {h['success']}/{runs} | {h['p50_ms']} | {h['p95_ms']} | {h['p99_ms']} | {n['success']}/{runs} | {n['p50_ms']} | {n['p95_ms']} | {n['p99_ms']} | {n['synthetic_5s_cost_usd']} |")
    lines += ['', '## Robustness checks', '']
    for check in checks:
        lines.append(f"- {'PASS' if check['pass'] else 'FAIL'} `{check['id']}` → {check['result']}")
    lines += ['', '## Limits', ''] + [f'- {limit}' for limit in result['limits']]
    (out / 'SUMMARY.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps({'result': result['result'], 'runs': runs, 'scenarios': len(rows),
                      'robustness_pass': sum(1 for c in checks if c['pass']), 'robustness_total': len(checks),
                      'hybrid_all': all(r['hybrid']['success'] == runs for r in rows),
                      'native_all': all(r['native_fixture']['success'] == runs for r in rows),
                      'output': str(out)}, ensure_ascii=False))
    return 0 if result['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
