"""Acts recover when an Ollama Cloud key is renewed or revoked, and failures explain themselves."""
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from backend.agents.mission_engine import AutonomousMissionEngine
from backend.workspaces.spaces import SpacesService

KEYS = {'AXX_TEST_CLOUD_A': 'expired', 'AXX_TEST_CLOUD_B': 'good'}


class Ambient:
    def update(self, **_kwargs):
        pass


class Adapter:
    """The provider accepts only the key named 'good', like a real revoked credential."""
    def __init__(self, *names):
        self.lock = threading.RLock()
        self.calls = []
        self.revoked = set()
        self.config = {'providers': [{'name': n, 'kind': 'ollama_cloud', 'enabled': True,
                                      'api_key_env': 'AXX_TEST_CLOUD_' + n} for n in names]}

    def route(self, request, **_kwargs):
        name = request['provider_name']
        self.calls.append(name)
        if name in self.revoked or os.environ.get('AXX_TEST_CLOUD_' + name) != 'good':
            return {'ok': False, 'error': {'code': 'UPSTREAM_AUTH', 'upstream_http_status': 403, 'upstream_attempted': True}}
        return {'ok': True, 'message': {'content': 'respuesta de ' + name}, 'usage': {}}


class MissionCloudRecoveryTests(unittest.TestCase):
    def engine(self, adapter):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        engine = AutonomousMissionEngine(db_path=Path(temp.name) / 'state.db', registry=None,
                                         routines=None, ambient=Ambient(), nexus_skills=None, adapter=adapter)
        self.addCleanup(engine.close)
        return engine

    def ask(self, engine):
        return engine._route_cloud(mission_id='mission-test', trace_id='trace-test', act_id='SCOUT', primary_model='m',
                                   messages=[{'role': 'user', 'content': 'x'}],
                                   budget_state={'limit_usd': 1.5, 'spent_usd': 0.0, 'reserved_usd': 0.0,
                                                 'max_calls': 18, 'calls': 0})

    def test_a_renewed_key_works_without_restarting(self):
        with patch.dict(os.environ, KEYS):
            adapter = Adapter('A')
            engine = self.engine(adapter)
            self.assertIsNone(engine._select_healthy_cloud_provider())
            self.assertIsNone(engine._select_healthy_cloud_provider())
            self.assertEqual(adapter.calls, ['A'], 'the same rejected key must not be retried')
            os.environ['AXX_TEST_CLOUD_A'] = 'good'
            self.assertEqual(engine._select_healthy_cloud_provider(), 'A')

    def test_a_key_revoked_later_moves_to_the_other_connection(self):
        with patch.dict(os.environ, KEYS | {'AXX_TEST_CLOUD_A': 'good'}):
            adapter = Adapter('A', 'B')
            engine = self.engine(adapter)
            self.assertEqual(self.ask(engine)['content'], 'respuesta de A')
            adapter.revoked.add('A')
            self.assertEqual(self.ask(engine)['content'], 'respuesta de B')

    def test_a_disabled_or_removed_connection_is_not_reused(self):
        with patch.dict(os.environ, KEYS | {'AXX_TEST_CLOUD_A': 'good'}):
            adapter = Adapter('A', 'B')
            engine = self.engine(adapter)
            self.assertEqual(engine._select_healthy_cloud_provider(), 'A')
            adapter.config['providers'][0]['enabled'] = False
            self.assertEqual(engine._select_healthy_cloud_provider(), 'B')

    def test_no_connection_left_ends_with_the_provider_error(self):
        with patch.dict(os.environ, KEYS | {'AXX_TEST_CLOUD_A': 'good'}):
            adapter = Adapter('A')
            engine = self.engine(adapter)
            self.ask(engine)
            adapter.revoked.add('A')
            self.assertEqual(self.ask(engine)['error'], 'UPSTREAM_AUTH')
            self.assertEqual(self.ask(engine)['error'], 'ollama_cloud_unavailable')

    def test_a_failed_mission_explains_itself(self):
        engine = self.engine(Adapter())
        with tempfile.TemporaryDirectory() as workspace:
            sid = 'a' * 32
            mission = engine.start_mission(instruction='Investiga', workspace_root=workspace, enforce_reserve=False,
                space_context=dict(space_id=sid, owner_act_id='SCOUT', member_act_ids=['SCOUT'],
                                   memory_scope='space:' + sid, provider='ollama_cloud'))
            stored = engine.get_mission(mission['mission_id'])
        node = stored['result']['node_results']['space-owner']
        self.assertEqual((stored['status'], node['error']), ('failed', 'ollama_cloud_unavailable'))
        self.assertIn('clave', node['error_message'])
        self.assertNotIn('expired', json.dumps(stored))

    def test_a_space_lists_the_files_its_acts_delivered(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'space'
            (root / 'artifacts').mkdir(parents=True)
            for name in ('informe.md', 'project_plan.json'):
                (root / 'artifacts' / name).write_text('hecho', encoding='utf-8')
            (Path(temp) / 'ajeno.txt').write_text('fuera del Space', encoding='utf-8')
            artifacts = {'project_plan': str(root / 'artifacts' / 'project_plan.json'),
                         'scout': {'report_path': str(root / 'artifacts' / 'informe.md'), 'sources_count': 0,
                                   'outside': str(Path(temp) / 'ajeno.txt'), 'missing': str(root / 'no-existe.md')},
                         'forge': {'files': ['artifacts/informe.md', '../ajeno.txt']}}
            self.assertEqual(SpacesService._delivered_files(artifacts, str(root)),
                             [{'name': 'artifacts/informe.md', 'act_id': 'SCOUT'}])
            self.assertEqual(SpacesService._delivered_files(None, None), [])


if __name__ == '__main__':
    unittest.main()
