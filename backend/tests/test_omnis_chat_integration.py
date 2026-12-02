"""Tests for AXX OMNIS Native Intelligence Chat Integration Recovery."""
from __future__ import annotations

import tempfile
from pathlib import Path

from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.connect import chat_tools


class _FakeConnect:
    def execute(self, body, chat_policy=None):
        return {'state': 'succeeded', 'operation_id': body['operation_id'], 'postconditions_passed': True}

    def get_task(self, operation_id):
        return {'state': 'succeeded', 'operation_id': operation_id}


def _make_catalog(include_omnis=True):
    tmp = tempfile.TemporaryDirectory()
    executor = ActionExecutor(Path(tmp.name) / 'state.db', Path(tmp.name) / 'artifacts')
    commands = CommandService(executor)
    config = {
        'allow_paid': False,
        'providers': [{'name': 'axx 11', 'model': 'gemma4:31b', 'enabled': True, 'capabilities': ['text', 'tools']}],
    }
    envelope = {'selection_mode': 'manual', 'provider_name': 'axx 11', 'model': 'gemma4:31b'}
    provider, tools = chat_tools.catalog(commands, config, envelope, include_omnis=include_omnis)
    return tmp, executor, commands, config, envelope, provider, tools


def test_omnis_catalog_exposes_all_12_tools_and_preserves_legacy_3():
    tmp, executor, commands, config, envelope, provider, tools = _make_catalog(include_omnis=True)
    try:
        assert provider == 'axx 11'
        assert len(tools) == 12
        for expected in (
            'axx_system_telemetry', 'axx_architecture_status', 'axx_artifact_write',
            'axx_omnis_status', 'axx_sentinel_observe', 'axx_missions_status',
            'axx_agents_overseer', 'axx_evolution_learnings', 'axx_anticipation_opportunities',
            'axx_magic_pen_guide', 'axx_computer_use_status', 'axx_discover_capabilities',
        ):
            assert expected in tools
        _, legacy_tools = chat_tools.catalog(commands, config, envelope, include_omnis=False)
        assert set(legacy_tools) == {'axx_system_telemetry', 'axx_architecture_status', 'axx_artifact_write'}
    finally:
        commands.close()
        executor.close()
        tmp.cleanup()


def test_dynamic_operational_context_contains_real_model_provider_and_tools():
    tmp, executor, commands, config, envelope, _, tools = _make_catalog(include_omnis=True)
    try:
        ctx = chat_tools.build_operational_context(config, envelope, tool_names=list(tools.keys()))
        assert 'axx 11' in ctx
        assert 'gemma4:31b' in ctx
        assert 'axx_sentinel_observe' in ctx
        assert 'axx_agents_overseer' in ctx
        assert 'Sentinel' in ctx
        assert 'Computer Use' in ctx
    finally:
        commands.close()
        executor.close()
        tmp.cleanup()


def test_consultative_omnis_tools_execute_and_explain_permissions():
    tmp, executor, commands, config, envelope, _, tools = _make_catalog(include_omnis=True)
    connect = _FakeConnect()
    try:
        for tname in (
            'axx_omnis_status', 'axx_sentinel_observe', 'axx_missions_status',
            'axx_agents_overseer', 'axx_evolution_learnings', 'axx_anticipation_opportunities',
            'axx_magic_pen_guide', 'axx_computer_use_status',
        ):
            res = chat_tools.dispatch(
                connect,
                [{'id': f'call_{tname}', 'type': 'function', 'function': {'name': tname, 'arguments': '{}'}}],
                tools, f'req-{tname}', {}, config=config, envelope=envelope,
            )
            assert res['state'] == 'succeeded', f'{tname} failed: {res}'
            assert res['consultative'] is True
            assert res['verification'] == 'consultative_read'
            assert isinstance(res['output'], dict)

        # Computer Use explicitly reports PERMISSION_REQUIRED & allow_input=False
        cu = chat_tools.dispatch(
            connect,
            [{'id': 'call_cu', 'type': 'function', 'function': {'name': 'axx_computer_use_status', 'arguments': '{}'}}],
            tools, 'req-cu', {}, config=config, envelope=envelope,
        )
        assert cu['output']['computer_use_status'] == 'PERMISSION_REQUIRED'
        assert cu['output']['allow_input'] is False

        # Discovery filters by intent
        disc = chat_tools.dispatch(
            connect,
            [{'id': 'call_disc', 'type': 'function', 'function': {'name': 'axx_discover_capabilities', 'arguments': '{"query":"sentinel"}'}}],
            tools, 'req-disc', {}, config=config, envelope=envelope,
        )
        assert disc['state'] == 'succeeded'
        assert any(c['id'] == 'sentinel' for c in disc['output']['capabilities'])

        # Blocked tool returns explanatory message & alternative
        blk = chat_tools.dispatch(
            connect,
            [{'id': 'call_bad', 'type': 'function', 'function': {'name': 'unknown_tool', 'arguments': '{}'}}],
            tools, 'req-bad', {}, config=config, envelope=envelope,
        )
        assert blk['state'] == 'blocked'
        assert 'alternative' in blk['error']
    finally:
        commands.close()
        executor.close()
        tmp.cleanup()
