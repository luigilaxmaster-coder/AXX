import tempfile
import time
import unittest
from pathlib import Path

from backend.agents.http_api import EvolutionHttpRuntime
from backend.agents.routine_composer import compose_routine_draft, promote_routine_to_skill, simulate_routine
from backend.agents.syndicate import provision
from backend.chat_store import ChatStore


class RoutineComposerE2ETests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'state.db'
        self.chats = ChatStore(self.db)
        self.addCleanup(self.chats.close)
        self.runtime = EvolutionHttpRuntime(db_path=self.db, chat_store=self.chats)
        self.addCleanup(self.runtime.close)
        self.runtime.flags.set_flag('agent_profiles_v1', True, reason='g7 routines')
        self.runtime.flags.set_flag('team_chat_v1', True, reason='g7 routines')
        provision(self.runtime.registry, {'providers': [dict(name='ollama-cloud', kind='ollama_cloud', model='llama3.2:1b', enabled=True)]})
        self.chat_id = self.chats.mutate('create', {'title': 'Rutinas G7'})['id']

    def test_event_triggers_validation_and_dry_run_simulation(self):
        # 1. File change natural language routine
        r_file = compose_routine_draft(
            self.runtime,
            'Crea una rutina cuando cambie el archivo presupuesto.csv con LEDGER: revisa totales',
            self.chat_id,
        )['routine']
        self.assertEqual(r_file['trigger_meta']['kind'], 'file_change')
        self.assertEqual(r_file['trigger_meta']['conditions']['watch_path'], 'presupuesto.csv')
        self.assertFalse(r_file['enabled'])

        # 2. App event natural language routine
        r_app = compose_routine_draft(
            self.runtime,
            'Crea una rutina cuando abra AutoCAD con PRISM: verifica capas activas',
            self.chat_id,
        )['routine']
        self.assertEqual(r_app['trigger_meta']['kind'], 'app_event')

        # 3. Simulation produces preview with 0 side effects
        sim = simulate_routine(self.runtime, r_file['routine_id'])
        self.assertEqual(len(sim['next_runs_ms']), 3)
        self.assertEqual(sim['side_effects'], 0)
        self.assertTrue(sim['requires_approval'])

        # 4. Forbidden microphone capability & unvalidated code must be rejected
        with self.assertRaises(ValueError):
            compose_routine_draft(self.runtime, {
                'trigger_kind': 'schedule',
                'schedule_spec': 'every:5m',
                'agent_name': 'FLOW',
                'prompt': 'graba audio',
                'capabilities': ['microphone'],
            }, self.chat_id)
        with self.assertRaises(ValueError):
            compose_routine_draft(self.runtime, {
                'trigger_kind': 'schedule',
                'schedule_spec': 'every:5m',
                'agent_name': 'FLOW',
                'prompt': 'ejecuta __import__("os").system("whoami")',
            }, self.chat_id)

    def test_real_scheduler_execution_e2e_and_skill_promotion(self):
        # Cannot promote before a verified completed run exists
        draft = compose_routine_draft(self.runtime, {
            'trigger_kind': 'provider_available',
            'schedule_spec': 'every:80ms',
            'agent_name': 'ATLAS',
            'prompt': 'Extrae el código de «Orden HYPER-2026 verificada».',
            'provider_requirement': 'any_authorized',
        }, self.chat_id)['routine']
        rid = draft['routine_id']
        with self.assertRaises(ValueError):
            promote_routine_to_skill(self.runtime, rid, skill_name='extract_order_code')

        # Start real background scheduler, resume routine, wait for real scheduled due tick
        svc = self.runtime.routines
        svc.resume_routine(rid)
        svc.start_scheduler(poll_interval_sec=0.04)
        try:
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                if svc.get_routine(rid)['status'] == 'awaiting_approval':
                    break
                time.sleep(0.03)
            self.assertEqual(svc.get_routine(rid)['status'], 'awaiting_approval')

            # Owner approves the scheduled slot -> executes deterministically via ATLAS literal_code (0 LLM calls)
            approved = svc.resolve_approval(rid, True)
            self.assertTrue(approved['executed'])
            self.assertEqual(approved['summary'], 'HYPER-2026')
            # Second approve on same slot is idempotent no-op
            self.assertFalse(svc.resolve_approval(rid, True)['executed'])
        finally:
            svc.stop_scheduler()
            svc.pause_routine(rid)

        # Promote verified completed routine into reusable skill candidate
        promoted = promote_routine_to_skill(
            self.runtime,
            rid,
            skill_name='extract_hyper_code',
            parameters_schema={'type': 'object', 'properties': {'text': {'type': 'string'}}, 'required': ['text']},
            steps=[{'tool': 'system_telemetry', 'args': {}}],
            holdout_inputs=[{'text': 'Orden ABC-123'}],
        )
        self.assertEqual(promoted['stage'], 'candidate')
        self.assertEqual(promoted['source_routine_id'], rid)
        self.assertGreaterEqual(promoted['verified_runs'], 1)
        self.assertFalse(promoted['auto_promoted'])


if __name__ == '__main__':
    unittest.main()
