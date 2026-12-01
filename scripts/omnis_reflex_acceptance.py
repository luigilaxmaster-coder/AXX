"""Native IPC latency over an owned live WPF source, no model or physical input."""
import json
import math
import sqlite3
import time
from backend.actions import windows_automation as uia


def summary(values):
    ordered = sorted(values)
    at = lambda p: round(ordered[max(0, math.ceil(len(ordered) * p) - 1)], 3)
    return {'samples': len(ordered), 'p50_ms': at(.5), 'p95_ms': at(.95), 'p99_ms': at(.99),
            'max_ms': round(max(ordered), 3), 'method': 'nearest_rank_observed_samples'}


def run(page, request, appdata, source_pid, state_file, model, *, event_fixture=False):
    cid = page.evaluate('()=>Axx.chatWorkspace.active.id')
    flag = next(f for f in request('GET', '/axx-api/agents/v1/flags')['flags'] if f['flag_id'] == 'omnis_active_v1')
    request('POST', '/axx-api/agents/v1/flags/set', {'flag_id': flag['flag_id'], 'enabled': True,
        'expected_revision': flag['revision'], 'reason': 'Owned deterministic REFLEX latency acceptance',
        'gate_receipt_ref': 'build/omnis/increment-04/native-reflex.json'})
    windows = [w for w in uia.list_windows() if w['pid'] == source_pid and w['title'] == 'AXX Sentinel acceptance source']
    assert len(windows) == 1
    started = time.perf_counter()
    grant = request('POST', '/axx-api/agents/v1/sentinel/begin', {'conversation_id': cid,
        'window_id': windows[0]['window_id'], 'pid': source_pid, 'mode': 'FOCUSED',
        'observe': True, 'retain': True, 'send_to_provider': True,
        'destination': {'provider_name': 'ollama-local', 'model': model}})
    gid = grant['grant_id']; path = '/axx-api/agents/v1/sentinel/status?conversation_id=' + cid
    try:
        for _ in range(150):
            current = request('GET', path)
            if current.get('evidence'): break
            page.wait_for_timeout(100)
        assert current.get('evidence'), current
        cold_ms = (time.perf_counter() - started) * 1000
        cold = current['evidence']
        token = page.evaluate('()=>Axx.chatWorkspace.captureMemoryToken()')
        body = {'provider_name': 'ollama-local', 'model': model, 'selection_mode': 'manual',
            'memory_scope': token['memory_scope'], 'conversation_id': token['memory_context_id'],
            'messages': [{'role': 'user', 'content': '¿Qué ventana estoy viendo?'}], 'live_context': {'grant_id': gid}}
        warm, refreshed, assembly, concurrent = [], [], [], []
        for index in range(40):
            begin = time.perf_counter()
            answer = request('POST', '/axx-api/chat', dict(body, request_id='owned-reflex-' + str(index)))
            duration = (time.perf_counter() - begin) * 1000
            assert answer['axx_router']['cognitive_level'] == 'REFLEX' and answer['axx_router']['model_calls'] == 0
            assert 'AXX Sentinel acceptance source' in answer['choices'][0]['message']['content'], {
                'owned_fixture_answer': answer['choices'][0]['message']['content'], 'route': answer['axx_router']}
            receipt = answer['axx_live_context']; assert receipt['age_ms'] <= 30000
            (warm if receipt['reused_fresh_observation'] else refreshed).append(duration)
            assembly.append(receipt['assembly_ms'])
        assert len(warm) >= 20, 'Insufficient warm cache samples'
        for batch in range(8):
            results = page.evaluate('''async ({body,batch})=>Promise.all(Array.from({length:4},async(_,i)=>{
                const start=performance.now(); const result=await Axx.backendRequest('POST','/axx-api/chat',
                  {...body,request_id:`owned-concurrent-${batch}-${i}`});
                return {duration_ms:performance.now()-start,route:result.axx_router,receipt:result.axx_live_context};}))''',
                {'body': body, 'batch': batch})
            assert all(r['route']['cognitive_level'] == 'REFLEX' and r['route']['model_calls'] == 0 for r in results)
            concurrent.extend(r['duration_ms'] for r in results)
        before_status = request('GET', path)
        assert before_status['event_monitor']['state'] == 'active', before_status['event_monitor']
        event_before = before_status['event_monitor']['revision']
        before = before_status['evidence']['text_sha256']; changed = time.perf_counter()
        state_file.write_text('Verificado: lote 81', encoding='utf-8')
        for _ in range(180):
            current = request('GET', path)
            if (current.get('evidence') and current['evidence']['text_sha256'] != before
                    and not current.get('source_dirty') and current['state'] in ('READY', 'DEGRADED')): break
            page.wait_for_timeout(100)
        assert (current.get('evidence') and current['evidence']['text_sha256'] != before
            and not current.get('source_dirty') and current['state'] in ('READY', 'DEGRADED'))
        detection = (time.perf_counter() - changed) * 1000
        detected_status = current
        assert current['event_monitor']['revision'] > event_before, 'No native accessibility change event was observed'
        with sqlite3.connect(appdata / 'state.db') as db:
            attempts = db.execute('SELECT COALESCE(SUM(attempts),0) FROM usage').fetchone()[0]
        assert attempts == 0, 'A REFLEX turn consumed upstream inference'
        return {'result': 'PASS_NATIVE_SCENE_REFLEX_NO_INFERENCE', 'source': 'real_authorized_WPF_window',
            'cold_source': {'samples': 1, 'ready_ms': round(cold_ms, 3), 'stages_ms': cold.get('timings_ms'),
                'distribution_not_established': True},
            'warm_turns': summary(warm), 'refreshed_turns': summary(refreshed) if refreshed else None,
            'assembly': summary(assembly), 'four_concurrent_turns': summary(concurrent),
            'change_detection': {'samples': 1, 'elapsed_ms': round(detection, 3), 'stages_ms': detected_status['evidence'].get('timings_ms')},
            'native_events': {'state': current['event_monitor']['state'], 'initial_revision': event_before,
                'content_change_revision': detected_status['event_monitor']['revision'],
                'real_event_received': True, 'fixture_emits_accessibility_notifications': event_fixture,
                'event_content_collected': current['event_monitor']['content_collected']},
            'upstream_attempts': attempts, 'physical_input_performed': False,
            'limitations': ['no provider TTFT measured', 'single cold sample', 'single change-detection sample',
                'not an eight-hour resident acceptance', 'not proof of complex scene interpretation']}
    finally:
        request('POST', '/axx-api/agents/v1/sentinel/stop', {'conversation_id': cid, 'grant_id': gid})
