import pytest

from backend.agents.mission_engine import AutonomousMissionEngine
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.spaces import SpacesService


class Ambient:
    def update(self, **kwargs):
        pass


def context(owner='SCOUT', members=None, provider='ollama_cloud'):
    sid = 'a' * 32
    return dict(space_id=sid, owner_act_id=owner, member_act_ids=members or [owner],
                memory_scope='space:' + sid, provider=provider)


def test_selected_act_runs_and_context_is_durable(tmp_path, monkeypatch):
    engine = AutonomousMissionEngine(db_path=tmp_path / 'missions.db', registry=None,
        routines=None, ambient=Ambient(), nexus_skills=None)
    monkeypatch.setattr(engine, '_select_healthy_cloud_provider', lambda: None)
    calls = []
    def execute(*args, **kwargs):
        calls.append(args[5]['act'])
        return {'ok': True, 'provenance': 'test_fixture'}
    monkeypatch.setattr(engine, '_execute_dag_node', execute)
    try:
        result = engine.start_mission(instruction='Research the supplied documents',
            workspace_root=tmp_path / 'space', space_context=context(), enforce_reserve=False)
        assert result['status'] == 'completed'
        assert calls == ['SCOUT']
        assert result['space_context'] == context()
        assert not engine._space_policies
        with pytest.raises(ValueError):
            engine.start_mission(instruction='Invalid', workspace_root=tmp_path,
                space_context=context(members=['FORGE']))
    finally:
        engine.close()


def test_spaces_dispatch_provider_and_scope(tmp_path):
    leases = ResourceLeaseManager(tmp_path / 'state.db')
    spaces = SpacesService(tmp_path / 'state.db', tmp_path / 'spaces', leases)
    class Missions:
        def start_mission(self, **kwargs):
            self.kwargs = kwargs
            return {'mission_id': 'test-mission'}
    missions = Missions()
    spaces.bind_missions(missions)
    try:
        space = spaces.listing()['spaces'][0]
        spaces.run(space['space_id'], {'instruction': 'Review sources', 'revision': space['revision']})
        assert missions.kwargs['space_context']['space_id'] == space['space_id']
        assert missions.kwargs['space_context']['owner_act_id'] == space['owner_act_id']
        assert missions.kwargs['space_context']['provider'] == 'ollama_cloud'
        assert missions.kwargs['enforce_reserve'] is True
        assert missions.kwargs['auto_learn'] is False
    finally:
        spaces.close()
        leases.close()


def test_space_grants_do_not_replace_other_spaces(tmp_path):
    from backend.agents.registry import AgentRegistry
    from backend.agents.syndicate import authorize_operational_syndicate
    registry = AgentRegistry(tmp_path / 'registry.db')
    cfg = {'providers': [{'name': 'cloud', 'kind': 'ollama_cloud', 'model': 'mimo-v2.6-flash', 'enabled': True}]}
    try:
        for sid in ('a' * 32, 'b' * 32):
            authorize_operational_syndicate(registry, cfg, tmp_path / sid,
                space_id=sid, space_acts={'FORGE'})
        authorize_operational_syndicate(registry, cfg, tmp_path / 'legacy')
        profile = registry.get_profile('syndicate-forge')
        refs = profile['permissions']['tool_grant_refs']
        for sid in ('a' * 32, 'b' * 32):
            assert any(ref.startswith('space-' + sid) for ref in refs)
            assert str(tmp_path / sid) in profile['workspace']['allowed_roots']
        assert not any(g['grant_id'].startswith('space-') for g in registry.list_permissions('syndicate-scout'))
        scope_a, scope_b = 'space:' + 'a' * 32, 'space:' + 'b' * 32
        memory = registry.save_private_memory('syndicate-forge', content='Project alpha uses pytest',
                                              memory_scope=scope_a)
        assert registry.search_private_memory('syndicate-forge', 'alpha', memory_scope=scope_a)
        assert not registry.search_private_memory('syndicate-forge', 'alpha', memory_scope=scope_b)
        assert not registry.list_private_memories('syndicate-forge')
        from backend.agents.registry import StaleAgentRevisionError
        with pytest.raises(StaleAgentRevisionError):
            registry.forget_private_memory('syndicate-forge', memory['memory_id'],
                                           expected_revision=1, memory_scope=scope_b)
    finally:
        registry.close()


def test_parallel_spaces_share_cloud_health_probe(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    import time
    class Adapter:
        config = {'providers': [{'name': 'cloud', 'kind': 'ollama_cloud', 'enabled': True,
                                 'api_key_env': 'AXX_TEST_CLOUD_PROBE'}]}
        lock = threading.RLock()
        calls = 0
        def route(self, request):
            self.calls += 1
            time.sleep(0.03)
            return {'ok': True}
    import os
    from unittest.mock import patch
    adapter = Adapter()
    engine = AutonomousMissionEngine(db_path=tmp_path / 'state.db', registry=None,
        routines=None, ambient=Ambient(), nexus_skills=None, adapter=adapter)
    try:
        with patch.dict(os.environ, {'AXX_TEST_CLOUD_PROBE': 'fixture'}):
            with ThreadPoolExecutor(max_workers=8) as pool:
                assert list(pool.map(lambda _: engine._select_healthy_cloud_provider(), range(8))) == ['cloud'] * 8
        assert adapter.calls == 1
    finally:
        engine.close()


def test_browser_context_requires_opt_in_and_is_idempotent(tmp_path):
    leases = ResourceLeaseManager(tmp_path / 'state.db')
    spaces = SpacesService(tmp_path / 'state.db', tmp_path / 'spaces', leases)
    class Missions:
        calls = []
        def start_mission(self, **kwargs):
            self.calls.append(kwargs)
            return {'mission_id': 'mission-' + str(len(self.calls))}
        def get_mission(self, mission_id):
            return {'status': 'running', 'events': []}
    class Browser:
        calls = 0
        def observe(self, sid):
            self.calls += 1
            return {'state': 'observed', 'text': 'Public document'}
    missions, browser = Missions(), Browser()
    spaces.bind_missions(missions)
    spaces.browser_bindings = browser
    try:
        space = spaces.create({'owner_act_id': 'SCOUT', 'space_type': 'BROWSER'})
        body = {'instruction': 'Review source', 'revision': space['revision'], 'include_browser_context': True}
        first = spaces.run(space['space_id'], body)
        assert spaces.run(space['space_id'], body)['mission'] == first['mission']
        root = __import__('pathlib').Path(space['workspace_root'])
        assert next((root / 'sources').glob('browser-*.txt')).read_text(encoding='utf-8').endswith('Public document')
        assert browser.calls == len(missions.calls) == 1
        assert 'sources/browser-' in missions.calls[0]['instruction']
        light = spaces.create({'owner_act_id': 'FORGE'})
        spaces.run(light['space_id'], {'instruction': 'Run tests', 'revision': light['revision']})
        assert browser.calls == 1
    finally:
        spaces.close()
        leases.close()
