"""Spoken/written assignments become a real mission team and run through the existing TaskGraph pipeline.

Registry, team graph validation, TaskGraph, handoffs and the HTTP API are real; only the model is a fixture that
echoes what each Act was given, so the test proves who ran after whom and what each Act could read.
"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.agents.http_api import EvolutionHTTP
from backend.agents.syndicate import assignment_graph, parse_assignments, plan_delegation
from backend.tests.test_acts_inference import _Server, act_spec, provider

ACTS = [('syndicate-forge', 'FORGE', 'Core'), ('syndicate-prism', 'PRISM', 'Prism'),
        ('syndicate-sentinel', 'SENTINEL', 'Helix'), ('syndicate-scout', 'SCOUT', 'Flow')]
ASSIGN = 'Pon a FORGE a programar el login, a PRISM a revisar el diseño y a SENTINEL a verificarlo mientras seguimos hablando'


class ParseTests(unittest.TestCase):
    def test_assignments_tasks_and_stages(self):
        found = parse_assignments(ASSIGN)
        self.assertEqual(found, [('FORGE', 'programar el login'), ('PRISM', 'revisar el diseño'), ('SENTINEL', 'verificarlo')])
        graph, kinds = assignment_graph(found)
        self.assertEqual(kinds, {'FORGE': 'produce', 'PRISM': 'review', 'SENTINEL': 'verify'})
        self.assertEqual(sorted((e['from'], e['to']) for e in graph['edges']), [
            ('syndicate-forge', 'syndicate-prism'), ('syndicate-forge', 'syndicate-sentinel'), ('syndicate-prism', 'syndicate-sentinel')])

    def test_independent_producers_stay_parallel(self):
        found = parse_assignments('Pon a FORGE a programar la API, a SCOUT a investigar las referencias y a SENTINEL a verificarlo')
        graph, _ = assignment_graph(found)
        pairs = {(e['from'], e['to']) for e in graph['edges']}
        self.assertNotIn(('syndicate-forge', 'syndicate-scout'), pairs)
        self.assertNotIn(('syndicate-scout', 'syndicate-forge'), pairs)
        self.assertEqual({p for p in pairs if p[1] == 'syndicate-sentinel'},
                         {('syndicate-forge', 'syndicate-sentinel'), ('syndicate-scout', 'syndicate-sentinel')})

    def test_owner_phrase_with_elided_verb(self):
        # The owner's literal acceptance phrase: "a PRISM en el diseño" reuses the previous verb.
        found = parse_assignments('Pon a FORGE a trabajar en el código, a PRISM en el diseño y a SENTINEL a verificarlo, mientras seguimos hablando')
        self.assertEqual(found, [('FORGE', 'trabajar en el código'), ('PRISM', 'trabajar en el diseño'), ('SENTINEL', 'verificarlo')])
        graph, kinds = assignment_graph(found)
        self.assertEqual(kinds, {'FORGE': 'produce', 'PRISM': 'produce', 'SENTINEL': 'verify'})
        self.assertEqual(sorted((e['from'], e['to']) for e in graph['edges']), [
            ('syndicate-forge', 'syndicate-sentinel'), ('syndicate-prism', 'syndicate-sentinel')])

    def test_not_an_assignment(self):
        for text in ('pon música', 'Pon a FORGE a programar', 'crea equipo X con FORGE y PRISM',
                     'Pon a FORGE a programar y a FORGE a revisar', 'Pon a NADIE a programar y a OTRO a revisar'):
            self.assertEqual(parse_assignments(text), [], text)


class DelegationRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.srv = _Server(Path(self.tmp.name), [provider('loop-a', 'http://127.0.0.1:9/v1', 'model-alpha')])
        self.srv.rt.flags.set_flag('agent_profiles_v1', True, reason='delegation test')
        for aid, name, form in ACTS:
            code, body = self.srv.api.request('POST', '/axx-api/agents/v1/profiles', act_spec(aid, name, form, 'loop-a', 'model-alpha'))
            self.assertEqual(code, 200, body)
        self.prompts = {}
        test = self

        def fake_infer(http, act, envelope, conversation_id, cancel_event=None):
            test.prompts[act['act_id']] = envelope['messages'][-1]['content']
            return {'ok': True, 'message': {'content': f'salida-de-{act["act_id"]}'}}, {'model_verified': True, 'model': 'model-alpha'}
        patcher = patch.object(EvolutionHTTP, '_infer_act', fake_infer)
        patcher.start(); self.addCleanup(patcher.stop)

    def tearDown(self):
        self.srv.close(); self.tmp.cleanup()

    def test_assignment_runs_as_real_team_with_dependencies(self):
        plan = plan_delegation(self.srv.rt.registry, ASSIGN, 'conv-d')
        self.assertEqual([a['act'] for a in plan['assignments']], ['FORGE', 'PRISM', 'SENTINEL'])
        self.assertEqual(plan['endpoint'], '/axx-api/agents/v1/teams/run')
        # Same command reuses the same persisted mission team instead of piling up duplicates.
        self.assertEqual(plan_delegation(self.srv.rt.registry, ASSIGN, 'conv-d')['team']['team_id'], plan['team']['team_id'])
        code, res = self.srv.api.request('POST', plan['endpoint'], {**plan['run'], 'run_id': 'deleg-run'})
        self.assertEqual(code, 200, res)
        self.assertEqual([s['act_id'] for s in res['steps']], ['syndicate-forge', 'syndicate-prism', 'syndicate-sentinel'])
        self.assertNotIn('salida-de-', self.prompts['syndicate-forge'])
        self.assertIn('salida-de-syndicate-forge', self.prompts['syndicate-prism'])
        for upstream in ('syndicate-forge', 'syndicate-prism'):
            self.assertIn('salida-de-' + upstream, self.prompts['syndicate-sentinel'])
        self.assertIn('Tu parte en este flujo: FORGE: programar el login', self.prompts['syndicate-forge'])
        self.assertIn('Tu parte en este flujo: SENTINEL: verificarlo', self.prompts['syndicate-sentinel'])
        deps = {n['agent_id']: n['depends_on'] for n in res['graph']['nodes']}
        task = {n['agent_id']: n['task_id'] for n in res['graph']['nodes']}
        self.assertEqual(sorted(deps['syndicate-sentinel']), sorted([task['syndicate-forge'], task['syndicate-prism']]))

    def test_compose_endpoint_returns_the_plan(self):
        code, res = self.srv.api.request('POST', '/axx-api/agents/v1/profiles/syndicate', {'instruction': ASSIGN, 'conversation_id': 'conv-d'})
        self.assertEqual(code, 200, res)
        self.assertEqual(res['delegation']['run']['team_id'], res['delegation']['team']['team_id'])

    def test_disabled_specialist_blocks_planning(self):
        self.assertEqual(self.srv.api.request('POST', '/axx-api/agents/v1/profiles/disable', {'agent_id': 'syndicate-prism'})[0], 200)
        with self.assertRaises(ValueError):
            plan_delegation(self.srv.rt.registry, ASSIGN, 'conv-d')


if __name__ == '__main__':
    unittest.main()
