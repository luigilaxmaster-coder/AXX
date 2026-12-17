"""PROJECT UNITY 0.34: Spaces suggestions, TEAM type, corrections and widget projections."""
from __future__ import annotations

import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest

from backend.mobile import widgets
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.spaces import SpacesService, TYPE_LABELS


class SpaceSuggestionsTests(unittest.TestCase):
    def test_suggest_types_and_team_creation_are_general_and_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'state.db'
            leases = ResourceLeaseManager(db)
            service = SpacesService(db, Path(tmp) / 'spaces', leases)
            try:
                browser = service.suggest({'instruction': 'Investiga una página web y resume el sitio'})
                self.assertEqual(browser['space_type'], 'BROWSER')
                self.assertEqual(browser['type_label'], TYPE_LABELS['BROWSER'])
                self.assertEqual(browser['owner_act_id'], 'SCOUT')
                team = service.suggest({'instruction': 'Crea un equipo con ATLAS y FORGE para revisar el proyecto en paralelo'})
                self.assertEqual(team['space_type'], 'TEAM')
                self.assertIn('ATLAS', team['member_act_ids'])
                self.assertIn('FORGE', team['member_act_ids'])
                folder = Path(tmp) / 'mi_proyecto'
                (folder / 'src').mkdir(parents=True)
                (folder / 'src' / 'app.py').write_text('print(1)', encoding='utf-8')
                code = service.suggest({'instruction': 'Revisa este proyecto y corrige errores', 'resource_paths': [str(folder)]})
                self.assertEqual(code['display_name'], 'mi_proyecto')
                self.assertEqual(code['space_type'], 'LIGHT')
                created = service.create({'owner_act_id': 'ATLAS', 'display_name': 'Equipo Unity',
                                          'space_type': 'TEAM', 'member_act_ids': ['ATLAS', 'FORGE'],
                                          'idempotency_key': 'unity-team'})
                self.assertEqual(created['space_type'], 'TEAM')
                self.assertEqual(service.detail(created['space_id'])['space']['space_type'], 'TEAM')
                self.assertIn('TEAM', service.capabilities()['types'])
            finally:
                service.close(); leases.close()

    def test_mission_detail_exposes_result_artifacts_instruction_and_correction(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'state.db'
            leases = ResourceLeaseManager(db)
            service = SpacesService(db, Path(tmp) / 'spaces', leases)
            space = service.create({'owner_act_id': 'FORGE', 'display_name': 'Unity', 'space_type': 'LIGHT',
                                    'idempotency_key': 'unity-detail'})
            key = 'req-unity-detail'
            with service.db:
                service.db.execute("INSERT INTO space_runs_v1 VALUES(?,?,?,?,?,?)",
                                   (key, space['space_id'], 'mission-1', 'RUNNING', None, 'Revisa el documento'))
            mission = {'mission_id': 'mission-1', 'status': 'RUNNING', 'instruction': 'Revisa el documento',
                       'events': [{'event_type': 'act.model_called', 'act_id': 'FORGE', 'verification_status': 'CONFIRMED',
                                   'ts_utc': '2026-12-17T00:00:00Z'}],
                       'result': {'summary': 'Listo'}, 'artifacts': [{'name': 'informe.md'}],
                       'team': [{'act_id': 'FORGE'}], 'created_at': 1.0, 'finished_at': None}
            calls = []
            class Missions:
                def get_mission(self, mid):
                    return mission
                def correct_mission(self, mid, text):
                    calls.append((mid, text)); return {'corrected': True, 'goal_revision': 2}
            service.missions = Missions()
            detail = service.detail(space['space_id'])
            run = detail['missions'][0]
            self.assertEqual(run['instruction'], 'Revisa el documento')
            self.assertEqual(run['result'], {'summary': 'Listo'})
            self.assertEqual(run['artifacts'], [{'name': 'informe.md'}])
            self.assertEqual(run['team_ids'], ['FORGE'])
            corrected = service.correct_run(space['space_id'], {'mission_id': 'mission-1', 'instruction': 'Usa solo el capítulo 2'})
            self.assertTrue(corrected['corrected'])
            self.assertEqual(calls, [('mission-1', 'Usa solo el capítulo 2')])
            row = service.db.execute('SELECT instruction FROM space_runs_v1 WHERE request_key=?', (key,)).fetchone()
            self.assertEqual(row['instruction'], 'Usa solo el capítulo 2')
            service.close(); leases.close()


class PhoneProjectionTests(unittest.TestCase):
    def test_ollama_spaces_acts_and_assistance_projections_are_allowlisted(self):
        snapshot = widgets.project_ollama({
            'schema_version': 'ollama.info.v1',
            'connection': {'state': 'CONNECTED', 'active_provider': 'axx1.1', 'active_model': 'kimi-k2.7-code',
                           'profiles': ['axx1.1', 'duplicate'], 'secret': 'never'},
            'plan': {'name': 'Pro', 'source': 'user_configured'},
            'balance': {'modality': 'credits', 'included': {'balance_usd': 45.3, 'allowance_usd': 60,
                                                             'period_from': 'a', 'period_until': 'b'},
                        'legacy_limits': None, 'purchased': {'balance_usd': 2.6}},
            'usage': {'24h': {'totals': {'request_count': 3, 'usage_usd': 0.5, 'input_tokens': 10,
                                          'cached_input_tokens': 4, 'output_tokens': 2}}},
            'model_usage': {'totals': {'groups': [{'model': 'glm-5.3', 'request_count': 2, 'usage_usd': 0.2}]}},
            'axx_recorded': {'ledger': {'limit_usd': 5, 'spent_usd': 1, 'remaining_usd': 4}},
            'sync': {'updated_at': 10, 'stale': False, 'cached': True, 'age_seconds': 0, 'error': None},
            'api_key': 'secret-key'})
        encoded = str(snapshot)
        self.assertNotIn('secret-key', encoded)
        self.assertEqual(snapshot['balance']['included_balance_usd'], 45.3)
        self.assertEqual(snapshot['top_models'][0]['model'], 'glm-5.3')
        self.assertEqual(snapshot['axx_recorded']['ledger']['spent_usd'], 1)
        spaces = widgets.project_spaces({'spaces': [{
            'space_id': 'a' * 32, 'display_name': 'Proyecto', 'space_type': 'TEAM', 'lifecycle_state': 'READY',
            'owner_act_id': 'ATLAS', 'revision': 2, 'last_activity': 10, 'active_missions': ['mission-1'],
            'workspace_root': 'C:/private', 'secret': 'nope'}]})
        self.assertEqual(spaces['counts']['active_missions'], 1)
        self.assertEqual(spaces['spaces'][0]['active_mission_ids'], ['mission-1'])
        self.assertNotIn('workspace_root', str(spaces))
        self.assertNotIn('nope', str(spaces))
        acts = widgets.project_acts({'profiles': [{'agent_id': 'syndicate-forge', 'name': 'FORGE', 'role': 'Operaciones',
                                                   'enabled': True, 'revision': 1,
                                                   'intelligence': {'model_id': 'kimi-k2.7-code', 'provider_profile_ref': 'axx1.1'},
                                                   'instructions': 'private'}]},
                                    {'profile': 'balanced', 'active_by_act': {'syndicate-forge': 1}}, {'spaces': []})
        self.assertEqual(acts['acts'][0]['active_jobs'], 1)
        self.assertNotIn('private', str(acts))
        assist = widgets.project_assistance({'active': True, 'paused': False, 'mode': 'assistant',
                                             'mode_label': 'Asistente activo', 'expires_in': 100,
                                             'live_context': {'active': True}, 'computer_use': {'active': True}})
        self.assertTrue(assist['live_context'] and assist['computer_use'])
        self.assertEqual(assist['state'], 'active')
        self.assertEqual(widgets.project_assistance(None)['state'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
