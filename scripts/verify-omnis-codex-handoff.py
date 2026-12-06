"""Real official Codex handoff and scoped supervision, using owned fixture files.

Existing subscription only; no paid API, credential copying, user project or
external session discovery. Provider identity is fixed by the required --model.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.connect.provider import CodexProvider
from backend.connect.service import ConnectService
from backend.memory.procedural_memory import ProceduralMemory
from backend.tests.test_acts_inference import _Server, act_spec, CANONICAL_AXX_FORMS
from backend.tests.test_evolution3_full_functional_audit import _grant_fixture_artifact_writer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', required=True)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/omnis/increment-04/codex-handoff.json')
    args = parser.parse_args(); args.output.parent.mkdir(parents=True, exist_ok=True)
    runtime = Path(tempfile.mkdtemp(prefix='codex-handoff-', dir=args.output.parent.resolve()))
    report = {'result': 'FAIL', 'kind': 'REAL_CODEX_CONNECT_SCOPED_HTTP_AND_SQLITE', 'model': args.model,
        'runtime': str(runtime), 'not_covered': ['native host UI', 'Claude', 'Antigravity', 'external mutable worktree transfer']}
    paths = [*ROOT.glob('backend/agents/*.py'), *ROOT.glob('backend/connect/*.py'), ROOT / 'backend/commands.py',
             ROOT / 'backend/goal_criteria.py', Path(__file__)]
    fingerprints = lambda: {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    source = fingerprints()
    srv = _Server(runtime, []); memory = ProceduralMemory(runtime / 'state.db')
    connect = ConnectService(srv.commands, memory)
    codex = CodexProvider(srv.commands, runtime / 'state.db', runtime, dispatcher=connect.dispatch)
    srv.server.RequestHandlerClass.connect = connect; srv.server.RequestHandlerClass.provider = codex
    owner = None
    try:
        status = codex.status()
        assert status['authenticated'], 'Official Codex subscription is unavailable'
        assert args.model in status['models'], 'The exact selected model is not in the official catalog'
        original_model = codex.selected_model
        for flag in ('omnis_core_v1', 'omnis_active_v1', 'omnis_overseer_v1', 'omnis_continuity_v1', 'agent_profiles_v1', 'team_chat_v1'):
            srv.rt.flags.set_flag(flag, True, reason='Owned real Codex handoff acceptance')
        cid = srv.chats.mutate('create', {'title': 'Owned OMNIS Codex acceptance'})['id']
        profile = act_spec('codex-recipient', 'Codex acceptance recipient', CANONICAL_AXX_FORMS[0], 'axx-connect', args.model)
        srv.rt.registry.create_profile(profile)
        _grant_fixture_artifact_writer(srv.rt, srv.executor.workspace_root, 'original-owner', relative_path='first.txt')
        def request(path, body):
            code, value = srv.api.request('POST', path, body)
            assert code == 200, {'http_status': code, 'body': value}
            return value
        base = '/axx-api/agents/v1/'
        criteria = [{'id': key, 'kind': 'text_exact', 'parameters': {'path': key + '.txt', 'text': key}}
                    for key in ('first', 'second')]
        request(base + 'runs/start', {'run_id': 'owned-mission', 'conversation_id': cid, 'lead_agent_id': 'original-owner',
            'goal_spec': {'objective': 'Produce the two exact declared acceptance files', 'criteria': criteria},
            'nodes': [{'task_id': 'first', 'action_spec': {'tool_name': 'file_artifact_writer',
                       'inputs': {'path': 'first.txt', 'content': 'first'}}},
                {'task_id': 'second', 'depends_on': ['first'], 'action_spec': {'criterion_id': 'second',
                    'command_id': 'axx.artifact.write', 'inputs': {'path': 'second.txt', 'content': 'second'}}}]})
        request(base + 'approvals/request', {'conversation_id': cid, 'run_id': 'owned-mission', 'task_id': 'first',
            'agent_id': 'original-owner', 'operation_id': 'original-first', 'tool_name': 'file_artifact_writer',
            'parameters': {'path': 'first.txt', 'content': 'first'}})
        request(base + 'approvals/resolve', {'operation_id': 'original-first', 'approved': True})
        prefix = request(base + 'runs/execute-task', {'task_id': 'first', 'operation_id': 'original-first'})['task']
        assert prefix['state'] == 'completed'
        audit = request(base + 'intelligence/watch', {'conversation_id': cid, 'run_id': 'owned-mission'})
        assert audit['missing_requirement_ids'] == ['second'] and audit['goal_verified'] is False
        prepared = request(base + 'intelligence/prepare', {'conversation_id': cid, 'run_id': 'owned-mission'})
        assert prepared['can_request_resume']
        checkpoint = prepared['checkpoint']
        body = {'conversation_id': cid, 'checkpoint_id': checkpoint['checkpoint_id'],
            'expected_checkpoint_sha256': checkpoint['checkpoint_sha256'], 'target_act_id': 'codex-recipient',
            'target_revision': 1, 'operation_id': 'omnis-handoff-real-codex', 'confirmed': True}
        response, errors, observations = {}, [], []
        def transfer():
            try: response.update(request(base + 'intelligence/handoff', body))
            except Exception as exc: errors.append(type(exc).__name__ + ': ' + str(exc)[:800])
        srv.api.timeout = 100
        owner = threading.Thread(target=transfer, name='owned-codex-handoff'); owner.start()
        binding = srv.rt.event_hub.capture_context(cid)
        deadline = time.monotonic() + 95
        while owner.is_alive() and time.monotonic() < deadline:
            snapshot = srv.rt.event_hub.supervision_snapshot(cid, event_context=binding)
            observations.extend({k: run[k] for k in ('request_id', 'provider', 'runtime_state', 'health', 'progress_evidence')}
                for run in snapshot['runs'] if run['request_id'] == body['operation_id'])
            time.sleep(.1)
        owner.join(3)
        assert not owner.is_alive(), 'Handoff has not stopped; preserve its owned runtime'
        assert not errors, errors
        assert response['handoff_acknowledged'] and response['model_verified']
        assert response['continuation']['effects_dispatched'] == 1
        assert response['continuation']['after']['goal_verified']
        assert srv.rt.task_graph.get_task('first') == prefix
        final = srv.rt.event_hub.supervision_snapshot(cid, event_context=binding)
        selected = [run for run in final['runs'] if run['request_id'] == body['operation_id']]
        assert len(selected) == 1 and selected[0]['inference_identity_verified']
        assert selected[0]['health'] == 'reported_complete' and selected[0]['verification_status'] == 'unverified'
        assert any(row['health'] in ('running', 'running_silent') for row in observations), 'No in-flight transport state observed'
        assert request(base + 'intelligence/handoff', body)['replayed']
        assert codex.selected_model == original_model
        assert fingerprints() == source, 'Source drift during real transport acceptance'
        report.update(result='PASS_REAL_CODEX_HANDOFF_AND_SUPERVISION', source_hashes=source,
            receipt=response, in_flight_observations=len(observations),
            observed_runtime_states=sorted({row['runtime_state'] for row in observations}),
            selected_transport=selected[0], prefix_unchanged=True, replay_resubmitted=False,
            owner_provider_selection_unchanged=True)
    except Exception as exc:
        report['failure'] = type(exc).__name__ + ': ' + str(exc)[:1200]
        raise
    finally:
        if owner and owner.is_alive():
            for event in list(srv.rt.intelligence.handoff_cancellations.values()): event.set()
            owner.join(7)
        args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
        if owner and owner.is_alive(): raise TimeoutError('Live handoff owner retained; do not reuse its resources')
        codex.close(); connect.close(); memory.close(); srv.close()
    print(report['result'])


if __name__ == '__main__': main()
