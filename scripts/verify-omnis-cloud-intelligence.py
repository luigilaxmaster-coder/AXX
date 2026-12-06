"""One scoped OMNIS handoff per existing Ollama/Claude connection, with USD caps.

Reads the owner's existing DPAPI records in the backend. Never copies key files,
prints secrets, changes the stable configuration or falls back to another model.
The acceptance database/outbox is durable: a rerun cannot resend its paid turns.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.inference.vault import CredentialVault
from backend.inference.router import profile_id
from backend.tests.test_acts_inference import _Server, act_spec, CANONICAL_AXX_FORMS
from backend.tests.test_evolution3_full_functional_audit import _grant_fixture_artifact_writer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--ollama-profile', required=True)
    parser.add_argument('--claude-profile', required=True)
    parser.add_argument('--remaining-claude-only', action='store_true',
        help='Inspect the original failed outbox, then test only the never-submitted Claude mission as an explicit human request')
    args = parser.parse_args()
    directory = ROOT / 'build/omnis/increment-04/cloud-intelligence'
    directory.mkdir(parents=True, exist_ok=True)
    resume = args.remaining_claude_only
    if (directory / 'state.db').exists() and not resume:
        raise RuntimeError('Durable cloud acceptance already exists: inspect its original outbox/receipt, do not resend')
    receipt_path = directory / ('receipt-remaining-claude.json' if resume else 'receipt.json')
    if resume:
        import sqlite3
        previous_failure = receipt_path.read_bytes() if receipt_path.exists() else None
        with sqlite3.connect('file:' + (directory / 'state.db').as_posix() + '?mode=ro', uri=True) as db:
            original_outbox = db.execute('SELECT run_id,request_sha256,status,error_code FROM act_team_run_receipts').fetchall()
            if len(original_outbox) != 1 or original_outbox[0][0] != 'omnis-handoff-paid-0' or original_outbox[0][2] != 'unknown':
                raise RuntimeError('Original outbox differs; reconcile before proceeding')
            if db.execute("SELECT COUNT(*) FROM task_graph_runs WHERE run_id='cloud-acceptance-1'").fetchone()[0]:
                raise RuntimeError('Claude mission already exists; do not repeat')
        with sqlite3.connect('file:' + (directory / 'router.db').as_posix() + '?mode=ro', uri=True) as db:
            if db.execute('SELECT attempts FROM usage WHERE name=?', (args.ollama_profile,)).fetchall() != [(1,)]:
                raise RuntimeError('Unexpected original provider attempts')
            if db.execute('SELECT last_status FROM metrics WHERE name=?', (args.ollama_profile,)).fetchall() != [(401,)]:
                raise RuntimeError('Original authentication rejection is not established')
            if db.execute('SELECT COUNT(*) FROM usage WHERE name=? AND attempts>0', (args.claude_profile,)).fetchone()[0]:
                raise RuntimeError('Claude already attempted inference; reconcile instead of resending')
        if previous_failure is not None:
            previous = json.loads(previous_failure)
            if previous.get('result') != 'FAIL' or previous.get('runs') != []:
                raise RuntimeError('Previous acceptance requires reconciliation')
            backup = directory / 'receipt-remaining-claude-preflight-failure.json'
            with backup.open('xb') as stream: stream.write(previous_failure)
    config = json.loads(args.config.read_text(encoding='utf-8-sig'))
    vault = CredentialVault(args.config)
    selected, prior_env = [], {}
    for name, kind, endpoint in ((args.ollama_profile, 'ollama_cloud', 'https://ollama.com/v1'),
                                 (args.claude_profile, 'anthropic', 'https://api.anthropic.com/v1')):
        matches = [entry for entry in config['providers'] if entry['name'] == name]
        if len(matches) != 1: raise ValueError('Choose one existing exact profile')
        entry = copy.deepcopy(matches[0])
        if entry.get('kind') != kind or entry['base_url'] != endpoint or entry.get('billing_allowed') is not True:
            raise ValueError('Existing connection must explicitly authorize the selected official billed route')
        # Only this owned synthetic acceptance profile is constrained; the
        # stable provider, consent, model preference and credentials are unchanged.
        entry.update(enabled=True, route_kind='direct', free_confirmed=False, max_output_tokens=256,
            daily_attempt_limit=2, timeout_seconds=60)
        reference = entry['api_key_env']; prior_env[reference] = os.environ.get(reference)
        os.environ[reference] = vault.api_key(matches[0])
        selected.append(entry)
    if selected[0]['model'] != 'gemma4:31b' or selected[1]['model'] != 'claude-sonnet-5-5':
        raise ValueError('Review the official rate evidence for the newly selected model before admitting spend')
    policy = {'version': 1, 'max_autonomous_concurrency': 1,
        'scopes': {'global': {'limit_usd': '.75', 'human_reserve_usd': '.05'}, 'daily': {'limit_usd': '.75'},
            'provider:' + selected[0]['name']: {'limit_usd': '.25'},
            'provider:' + selected[1]['name']: {'limit_usd': '.50'}}, 'providers': {}}
    evidence = [('https://ollama.com/pricing', {'input': '.14', 'output': '.40', 'cache_read': '.05', 'cache_write': '.14'}),
        ('https://platform.claude.com/docs/en/about-claude/pricing', {'input': '2', 'output': '10', 'cache_read': '.10', 'cache_write': '4'})]
    for entry, (url, rates) in zip(selected, evidence):
        policy['providers'][entry['name']] = {'profile_id': profile_id(entry), 'rates': rates,
            'price_source': url, 'expires_at': time.time() + 86400,
            'max_input_tokens': 32768, 'max_output_tokens': 256}
    paths = [*ROOT.glob('backend/inference/*.py'), ROOT / 'backend/agents/intelligence.py',
        ROOT / 'backend/agents/http_api.py', Path(__file__)]
    source = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    report = {'result': 'FAIL', 'source_hashes': source, 'kind': 'REAL_PAID_PROVIDERS_OWNED_HTTP_MISSION_HANDOFF',
        'configured_acceptance_limits_usd': {'ollama': .25, 'claude': .50},
        'declared_balances_not_verified': True, 'stable_configuration_modified': False,
        'credential_files_copied': False, 'runs': [],
        'not_covered': ['native installed application', 'streaming', 'vision', 'hosted tools', 'ChatGPT OAuth', 'external worktree transfer']}
    if resume:
        report['original_ollama_attempt'] = {'http_status': 401, 'outbox': 'unknown_preserved',
            'reserve_usd': .000413, 'resent': False, 'prior_receipt': 'receipt.json'}
        report['admission_priority'] = 'explicit_human_acceptance_preserving_uncertain_autonomous_owner'
    srv = _Server(directory, selected)
    try:
        srv.adapter.update_config(dict(srv.adapter.config, inference_budgets=policy, max_attempts=1))
        if resume:
            route = srv.adapter.route
            def explicit_acceptance(envelope, **kwargs):
                if envelope.get('provider_name') != args.claude_profile:
                    raise RuntimeError('Remaining acceptance cannot call another provider')
                return route(envelope, budget_context={'priority': 'human', 'subsystem': 'acceptance'}, **kwargs)
            srv.adapter.route = explicit_acceptance
        srv.api.timeout = 100
        for flag in ('omnis_core_v1', 'omnis_active_v1', 'omnis_overseer_v1', 'omnis_continuity_v1', 'agent_profiles_v1', 'team_chat_v1'):
            srv.rt.flags.set_flag(flag, True, reason='Owned bounded real cloud acceptance')
        cid = srv.chats.mutate('create', {'title': 'Owned provider-neutral OMNIS acceptance'})['id']
        def request(path, body):
            status, result = srv.api.request('POST', '/axx-api/agents/v1/' + path, body)
            if status != 200: raise RuntimeError('Scoped request failed: ' + str(status) + ' ' + str(result.get('error', {}).get('code')))
            return result
        for index, entry in enumerate(selected):
            if resume and index != 1: continue
            run_id = 'cloud-acceptance-' + str(index); first, second = run_id + '-first', run_id + '-second'
            profile = act_spec('cloud-recipient-' + str(index), 'Owned cloud recipient ' + str(index), CANONICAL_AXX_FORMS[0], entry['name'], entry['model'])
            srv.rt.registry.create_profile(profile)
            original = f'owned-original-{index}'
            _grant_fixture_artifact_writer(srv.rt, srv.executor.workspace_root, original, relative_path=first + '.txt')
            request('runs/start', {'run_id': run_id, 'conversation_id': cid, 'lead_agent_id': original,
                'goal_spec': {'objective': 'Produce only the two exact synthetic acceptance files',
                    'criteria': [{'id': key, 'kind': 'text_exact', 'parameters': {'path': key + '.txt', 'text': key}} for key in (first, second)]},
                'nodes': [{'task_id': first, 'action_spec': {'tool_name': 'file_artifact_writer', 'inputs': {'path': first + '.txt', 'content': first}}},
                    {'task_id': second, 'depends_on': [first], 'action_spec': {'criterion_id': second,
                        'command_id': 'axx.artifact.write', 'inputs': {'path': second + '.txt', 'content': second}}}]})
            original_op = 'owned-prefix-' + str(index)
            request('approvals/request', {'conversation_id': cid, 'run_id': run_id, 'task_id': first,
                'agent_id': original, 'operation_id': original_op, 'tool_name': 'file_artifact_writer',
                'parameters': {'path': first + '.txt', 'content': first}})
            request('approvals/resolve', {'operation_id': original_op, 'approved': True})
            prefix = request('runs/execute-task', {'task_id': first, 'operation_id': original_op})['task']
            assert prefix['state'] == 'completed'
            audit = request('intelligence/watch', {'conversation_id': cid, 'run_id': run_id})
            assert audit['missing_requirement_ids'] == [second] and not audit['goal_verified']
            prepared = request('intelligence/prepare', {'conversation_id': cid, 'run_id': run_id})
            assert prepared['can_request_resume']
            checkpoint = prepared['checkpoint']; began = time.perf_counter()
            body = {'conversation_id': cid, 'checkpoint_id': checkpoint['checkpoint_id'],
                'expected_checkpoint_sha256': checkpoint['checkpoint_sha256'], 'target_act_id': profile['agent_id'],
                'target_revision': 1, 'operation_id': 'omnis-handoff-paid-' + str(index), 'confirmed': True}
            receipt = request('intelligence/handoff', body)
            assert receipt['model_verified'] and receipt['handoff_acknowledged']
            assert receipt['continuation']['effects_dispatched'] == 1 and receipt['continuation']['after']['goal_verified']
            assert srv.rt.task_graph.get_task(first) == prefix
            assert request('intelligence/handoff', body)['replayed']
            report['runs'].append({'provider_kind': entry['kind'], 'connection': entry['name'], 'model': entry['model'],
                'duration_ms': round((time.perf_counter() - began) * 1000), 'model_verified': True,
                'goal_verified': True, 'prefix_unchanged': True, 'pending_effects_executed': 1,
                'handoff_replayed_without_resubmission': True, 'response_sha256': receipt['response_sha256']})
            receipt_path.write_text(json.dumps(report, indent=2), encoding='utf-8')
        report['budgets'] = srv.adapter.cost_gate.snapshot()
        report['result'] = 'PASS_REAL_CLAUDE_TYPED_MISSION_HANDOFF' if resume else 'PASS_REAL_OLLAMA_CLAUDE_TYPED_MISSION_HANDOFFS'
        if resume:
            with srv.rt.registry._connect() as db:
                after = [tuple(row) for row in db.execute('SELECT run_id,request_sha256,status,error_code FROM act_team_run_receipts WHERE run_id=?', ('omnis-handoff-paid-0',))]
            assert after == original_outbox, 'The uncertain original handoff must remain unchanged'
        assert source == {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    except Exception as exc:
        report['failure'] = type(exc).__name__ + ': ' + str(exc)[:300]
        report['budgets'] = srv.adapter.cost_gate.snapshot() if srv.adapter.cost_gate else None
        raise
    finally:
        receipt_path.write_text(json.dumps(report, indent=2), encoding='utf-8')
        srv.close()
        for reference, previous in prior_env.items():
            if previous is None: os.environ.pop(reference, None)
            else: os.environ[reference] = previous
    print(json.dumps({'result': report['result'], 'runs': report['runs'], 'budgets': report['budgets']}))


if __name__ == '__main__': main()
