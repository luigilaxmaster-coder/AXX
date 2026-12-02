"""Tests for AXX OMNIS Functional Integration & Flowcharts (AXX-INTEGRACION-FUNCIONAL-Y-FLUJOGRAMAS)."""
from __future__ import annotations

import tempfile
from pathlib import Path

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


def test_omnis_catalog_exposes_14_tools_supports_auto_routing_and_preserves_legacy_3():
    tmp, executor, commands, config, envelope, provider, tools = _make_env(include_omnis=True)
    try:
        assert provider == 'axx 11'
        assert len(tools) == 14
        for expected in (
            'axx_system_telemetry', 'axx_architecture_status', 'axx_artifact_write',
            'axx_omnis_status', 'axx_sentinel_observe', 'axx_missions_status',
            'axx_autopilot_mission', 'axx_agents_overseer', 'axx_evolution_learnings',
            'axx_anticipation_opportunities', 'axx_magic_pen_guide', 'axx_computer_use_status',
            'axx_discover_capabilities', 'axx_execute_capability',
        ):
            assert expected in tools
        _, legacy_tools = chat_tools.catalog(commands, config, envelope, include_omnis=False)
        assert set(legacy_tools) == {'axx_system_telemetry', 'axx_architecture_status', 'axx_artifact_write'}
        # Auto-routing compatibility (Priority #4)
        p_auto, t_auto = chat_tools.catalog(commands, config, {'selection_mode': 'automatic_free'}, include_omnis=True)
        assert p_auto == 'axx 11' and len(t_auto) == 14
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
