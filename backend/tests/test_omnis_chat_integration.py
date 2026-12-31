"""Tests for AXX OMNIS Functional Integration & Flowcharts (AXX-INTEGRACION-FUNCIONAL-Y-FLUJOGRAMAS)."""
from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import patch
import json

import pytest

from backend.actions.executor import ActionExecutor
from backend.agents.autopilot import AutopilotEngine
from backend.commands import CommandService
from backend.connect import chat_tools


class _FakeConnect:
    def __init__(self):
        self.calls = []

    def execute(self, body, chat_policy=None):
        self.calls.append(body)
        return {'state': 'succeeded', 'operation_id': body['operation_id'], 'postconditions_passed': True, 'output': {'ok': True}}

    def get_task(self, operation_id):
        return {'state': 'succeeded', 'operation_id': operation_id}


def _make_env(include_omnis=True, selection_mode='manual'):
    tmp = tempfile.TemporaryDirectory()
    executor = ActionExecutor(Path(tmp.name) / 'state.db', Path(tmp.name) / 'artifacts')
    commands = CommandService(executor)
    config = {
        'allow_paid': False,
        'providers': [{'name': 'axx 11', 'model': 'gemma4:31b', 'enabled': True, 'capabilities': ['text', 'tools']}],
    }
    envelope = {'selection_mode': selection_mode, 'provider_name': 'axx 11', 'model': 'gemma4:31b'}
    provider, tools = chat_tools.catalog(commands, config, envelope, include_omnis=include_omnis)
    return tmp, executor, commands, config, envelope, provider, tools


def test_omnis_catalog_exposes_26_tools_supports_auto_routing_and_preserves_legacy_3():
    tmp, executor, commands, config, envelope, provider, tools = _make_env(include_omnis=True)
    try:
        assert provider == 'axx 11'
        assert len(tools) == 26
        for expected in (
            'axx_system_telemetry', 'axx_architecture_status', 'axx_artifact_write',
            'axx_omnis_status', 'axx_sentinel_observe', 'axx_missions_status',
            'axx_autopilot_mission', 'axx_agents_overseer', 'axx_evolution_learnings',
            'axx_anticipation_opportunities', 'axx_magic_pen_guide', 'axx_computer_use_status',
            'axx_discover_capabilities', 'axx_execute_capability',
            'axx_desktop_action', 'axx_nexus_plan_and_run', 'axx_nexus_search_knowledge',
            'axx_nexus_maturity_action', 'axx_nexus_verify_claims', 'axx_nexus_world_state',
            'axx_nexus_deep_research', 'axx_nexus_prompt_library', 'axx_nexus_blackboard',
            'axx_nexus_health', 'axx_nexus_simulate', 'axx_nexus_creative',
        ):
            assert expected in tools
        _, legacy_tools = chat_tools.catalog(commands, config, envelope, include_omnis=False)
        assert set(legacy_tools) == {'axx_system_telemetry', 'axx_architecture_status', 'axx_artifact_write'}
        # Auto-routing compatibility (Priority #4)
        p_auto, t_auto = chat_tools.catalog(commands, config, {'selection_mode': 'automatic_free'}, include_omnis=True)
        assert p_auto == 'axx 11' and set(t_auto) == set(tools)
    finally:
        commands.close()
        executor.close()
        tmp.cleanup()


def test_operational_context_enforces_privacy_gate_no_auto_screen_observation():
    tmp, executor, commands, config, envelope, _, tools = _make_env(include_omnis=True)
    try:
        ctx = chat_tools.build_operational_context(config, envelope, tool_names=list(tools.keys()), has_live_context_grant=False)
        assert 'axx 11' in ctx
        assert 'gemma4:31b' in ctx
        assert 'NO se adjuntan observaciones de pantalla automáticamente' in ctx
        assert 'window_title' not in ctx
    finally:
        commands.close()
        executor.close()
        tmp.cleanup()


def test_executable_discovery_execute_capability_and_multi_call_batch_ids():
    tmp, executor, commands, config, envelope, _, tools = _make_env(include_omnis=True)
    connect = _FakeConnect()
    try:
        # 1. Discover executable commands from real CommandService
        disc = chat_tools.dispatch(
            connect,
            [{'id': 'c1', 'type': 'function', 'function': {'name': 'axx_discover_capabilities', 'arguments': '{"query":"telemetry"}'}}],
            tools, 'req-disc', {}, commands=commands, config=config, envelope=envelope,
        )
        assert disc['state'] == 'succeeded'
        assert disc['output']['executable_count'] >= 1
        assert any(c.get('command_id') == 'axx.system.telemetry' for c in disc['output']['capabilities'])

        # 2. Execute discovered command via axx_execute_capability
        exec_res = chat_tools.dispatch(
            connect,
            [{'id': 'c2', 'type': 'function', 'function': {'name': 'axx_execute_capability', 'arguments': '{"command_id":"axx.system.telemetry","inputs":{}}'}}],
            tools, 'req-exec', {}, commands=commands, config=config, envelope=envelope,
        )
        assert exec_res['state'] == 'succeeded'
        assert connect.calls[-1]['command_id'] == 'axx.system.telemetry'

        # 3. Multi-call batch produces unique per-step operation IDs
        batch = chat_tools.dispatch_batch(
            connect,
            [
                {'id': 'b1', 'type': 'function', 'function': {'name': 'axx_omnis_status', 'arguments': '{}'}},
                {'id': 'b2', 'type': 'function', 'function': {'name': 'axx_agents_overseer', 'arguments': '{}'}},
            ],
            tools, 'req-batch', {}, round_index=0, max_calls=4, commands=commands, config=config, envelope=envelope,
        )
        assert len(batch) == 2
        assert batch[0]['state'] == 'succeeded' and batch[1]['state'] == 'succeeded'
        assert batch[0]['operation_id'] != batch[1]['operation_id']
    finally:
        commands.close()
        executor.close()
        tmp.cleanup()


def test_executive_autopilot_mission_distinct_from_consultative_status():
    tmp, executor, commands, config, envelope, _, tools = _make_env(include_omnis=True)
    connect = _FakeConnect()
    ap = AutopilotEngine(Path(tmp.name) / 'omnis.db')

    class _Rt:
        autopilot = ap

    try:
        created = chat_tools.dispatch(
            connect,
            [{'id': 'm1', 'type': 'function', 'function': {'name': 'axx_autopilot_mission', 'arguments': '{"action":"create","title":"Prueba Inc10","goal":"Validar misión ejecutiva"}'}}],
            tools, 'req-m1', {}, commands=commands, config=config, envelope=envelope, omnis_runtime=_Rt(),
        )
        assert created['state'] == 'succeeded'
        assert created['consultative'] is False
        assert created['verification'] == 'sqlite_persisted'

        status = chat_tools.dispatch(
            connect,
            [{'id': 'm2', 'type': 'function', 'function': {'name': 'axx_missions_status', 'arguments': '{}'}}],
            tools, 'req-m2', {}, commands=commands, config=config, envelope=envelope, omnis_runtime=_Rt(),
        )
        assert status['state'] == 'succeeded'
        assert status['consultative'] is True
        assert status['output']['autopilot_missions_count'] >= 1
    finally:
        ap.close()
        commands.close()
        executor.close()
        tmp.cleanup()


def _calls(n):
    return [{'id': f'call_{i}', 'type': 'function', 'function': {'name': 'example', 'arguments': '{}'}} for i in range(n)]


@pytest.mark.parametrize('state', ['unknown', 'awaiting_approval', 'cancelled', 'prepared', 'running'])
def test_batch_stops_after_unresolved_operation_and_receipts_cover_all_calls(state):
    calls = _calls(7)
    with patch.object(chat_tools, 'dispatch_single', return_value={'tool_call_id': 'call_0', 'state': state}) as dispatch:
        receipts = chat_tools.dispatch_batch(None, calls, {}, 'request', {}, max_calls=4)
    assert dispatch.call_count == 1
    assert [r['tool_call_id'] for r in receipts] == [c['id'] for c in calls]
    assert receipts[0]['state'] == state
    assert all(r['error']['code'] == 'PREVIOUS_TOOL_NOT_RESOLVED' for r in receipts[1:])


@pytest.mark.parametrize('limit', [2, 4])
def test_batch_limit_has_individual_results_and_anthropic_protocol_ids(limit):
    from backend.inference.router import _prepare_http_request

    calls = _calls(7)
    def perform(_connect, call, *_args, **_kwargs):
        return {'tool_call_id': call['id'], 'state': 'succeeded'}
    with patch.object(chat_tools, 'dispatch_single', side_effect=perform) as dispatch:
        receipts = chat_tools.dispatch_batch(None, calls, {}, 'request', {}, max_calls=limit)
    assert dispatch.call_count == limit
    assert [r['tool_call_id'] for r in receipts] == [c['id'] for c in calls]
    assert all(r['error']['code'] == 'TOOL_CALL_LIMIT_EXCEEDED' for r in receipts[limit:])
    body = {'model': 'fixture', 'messages': [
        {'role': 'user', 'content': 'fixture'}, {'role': 'assistant', 'content': '', 'tool_calls': calls},
        *[{'role': 'tool', 'tool_call_id': r['tool_call_id'], 'content': json.dumps(r)} for r in receipts],
    ]}
    _, _, _, payload = _prepare_http_request({'protocol': 'anthropic', 'base_url': 'https://example.invalid/v1', 'model': 'fixture'}, body)
    messages = json.loads(payload)['messages']
    assert [x['id'] for x in messages[-2]['content'] if x['type'] == 'tool_use'] == [c['id'] for c in calls]
    assert [x['tool_use_id'] for x in messages[-1]['content']] == [c['id'] for c in calls]


def test_revoked_batch_returns_a_blocked_receipt_for_each_call():
    calls = _calls(7)
    receipts = chat_tools.blocked_batch(calls, 'MODE_CHANGED', 'La autorización cambió')
    assert [r['tool_call_id'] for r in receipts] == [c['id'] for c in calls]
    assert all(r['state'] == 'blocked' and r['error']['code'] == 'MODE_CHANGED' for r in receipts)


@pytest.mark.parametrize('denial', [('MODE_CHANGED', 'La conversación cambió'), ('ACT_PERMISSION_REVOKED', 'Permiso revocado')])
def test_batch_rechecks_authorization_before_every_executed_call(denial):
    calls = _calls(4)
    guard = iter([None, denial])
    with patch.object(chat_tools, 'dispatch_single', return_value={'tool_call_id': 'call_0', 'state': 'succeeded'}) as dispatch:
        receipts = chat_tools.dispatch_batch(None, calls, {}, 'request', {}, authorization_guard=lambda: next(guard))
    assert dispatch.call_count == 1
    assert [r['tool_call_id'] for r in receipts] == [c['id'] for c in calls]
    assert all(r['error']['code'] == denial[0] for r in receipts[1:])


def test_authorization_check_error_blocks_all_following_calls():
    def failed_check():
        raise RuntimeError('private internal details')
    calls = _calls(3)
    with patch.object(chat_tools, 'dispatch_single') as dispatch:
        receipts = chat_tools.dispatch_batch(None, calls, {}, 'request', {}, authorization_guard=failed_check)
    dispatch.assert_not_called()
    assert all(r['error']['code'] == 'AUTHORIZATION_CHECK_FAILED' for r in receipts)
    assert 'private internal details' not in json.dumps(receipts)


def test_unobserved_services_do_not_claim_availability_or_invent_records():
    with patch.object(chat_tools, '_supervisor_summary', return_value={'status': 'CONFIG_REQUIRED'}):
        matrix = {c['id']: c for c in chat_tools.build_capability_matrix({}, None, None)}
        for name in ('autopilot', 'guardian', 'continuity', 'evolution', 'anticipation', 'magic_pen'):
            assert matrix[name]['state'] == 'UNKNOWN'
        def query(name):
            return chat_tools._execute_omnis_tool(name, {}, connect=None, commands=None, policy={},
                op_id='op', request_id='request', config={}, envelope={}, omnis_runtime=None)['output']
        assert query('axx_missions_status')['autopilot_missions'] is None
        assert query('axx_evolution_learnings')['active_candidate_strategies'] is None
        assert query('axx_anticipation_opportunities')['pending_suggestions'] is None


@pytest.mark.parametrize(('heartbeat', 'expected'), [
    ({'state': 'STOPPED', 'pid': 123, 'last_heartbeat': 100}, 'STOPPED'),
    ({'state': 'RUNNING', 'pid': 123, 'last_heartbeat': 100}, 'UNKNOWN'),
    (None, 'UNKNOWN'),
])
def test_supervisor_database_does_not_prove_live_daemon(heartbeat, expected):
    status = {'continuity': {'mode': 'fixture', 'level': 0}, 'last_supervisor_heartbeat': heartbeat}
    with patch('pathlib.Path.is_file', return_value=True), patch('backend.agents.engineering_supervisor.EngineeringSupervisor') as supervisor:
        supervisor.return_value.status.return_value = status
        result = chat_tools._supervisor_summary()
    assert result['status'] == expected
    assert result['database_status'] == 'AVAILABLE'
    assert result['status_basis'] == 'last_saved_heartbeat_process_not_verified'
    supervisor.return_value.close.assert_called_once()
