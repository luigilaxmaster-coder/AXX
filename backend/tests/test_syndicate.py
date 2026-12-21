import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from backend.agents.registry import AgentRegistry
from backend.agents.routines import AutonomousRoutineService
from backend.agents.syndicate import compose, provision, profile, TEAMS, ROUTINES
from backend.chat_store import ChatStore


class SyndicateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name)/'state.db'
        self.registry = AgentRegistry(self.db)
        self.config = {'providers':[dict(name='ollama-cloud',kind='ollama_cloud',model='llama3.2:1b',enabled=True)]}

    def test_idempotent_registry_and_ten_rosters(self):
        result = provision(self.registry,self.config)
        self.assertEqual(len(result['created']),22)
        r = AgentRegistry(self.db)
        self.assertFalse(provision(r,self.config)['created'])
        self.assertEqual(len(r.list_profiles()),12)
        for p in r.list_profiles():
            self.assertFalse(r.list_permissions(p['agent_id']))
            self.assertEqual(p['intelligence']['model_id'],'llama3.2:1b')
        for team in r.list_teams():
            self.assertEqual({m['agent_id'] for m in team['members']},
                             {'syndicate-'+n.lower() for n in TEAMS[team['title']]})

    def test_a_new_install_without_any_connection_already_has_its_twelve_acts(self):
        from backend.agents.syndicate import provision_once
        from backend.inference.intelligence_profile import UnifiedIntelligenceProfile
        choice = UnifiedIntelligenceProfile(self.db)
        self.addCleanup(choice.close)
        runtime = SimpleNamespace(base_dir=self.db.parent, registry=self.registry, intelligence_profile=choice,
                                  inference_adapter=SimpleNamespace(config={'providers': [
                                      dict(name='ollama-local', kind='ollama', model='qwen2.5:3b', enabled=True,
                                           base_url='http://127.0.0.1:11434/v1', capabilities=['text', 'tools'])]}))
        provision_once(runtime)
        profiles = self.registry.list_profiles()
        self.assertEqual(len(profiles), 12)
        self.assertNotIn('ollama-local', {p['intelligence']['provider_profile_ref'] for p in profiles})
        runtime.inference_adapter.config = self.config
        provision_once(runtime)  # the owner connects the cloud later: every Act follows it
        self.assertEqual({p['intelligence']['model_id'] for p in self.registry.list_profiles()}, {'llama3.2:1b'})

    def test_personal_name_is_not_reassigned(self):
        self.registry.create_profile(dict(profile('ATLAS',self.config),agent_id='personal'))
        result = provision(self.registry,self.config)
        self.assertIn('ATLAS',result['conflicts'])
        self.assertEqual(self.registry.get_profile('personal')['revision'],1)
        self.assertNotIn('personal',[m['agent_id'] for t in self.registry.list_teams() for m in t['members']])

    def test_authoring_replay_preserves_owner_changes(self):
        provision(self.registry,self.config)
        chats = ChatStore(self.db)
        self.addCleanup(chats.close)
        chat = chats.mutate('create', {'title':'Plan de obra'})['id']
        runtime = SimpleNamespace(registry=self.registry,chat_store=chats,routines=AutonomousRoutineService(self.db))
        team = compose(runtime,'Crea un equipo Faro con PRISM, LEDGER y FLOW',chat)['team']
        self.assertEqual(len(team['members']),3)
        text = 'Crea una rutina diaria a las 09:25 con PRISM: revisar cotas del proyecto Faro'
        draft = compose(runtime,text,chat)['routine']
        self.assertFalse(draft['enabled'])
        self.assertEqual(draft['schedule_spec'],'25 9 * * *')
        self.assertTrue(draft['requires_approval'])
        runtime.routines.resume_routine(draft['routine_id'])
        self.assertTrue(compose(runtime,text,chat)['routine']['enabled'])
        self.assertEqual(len(ROUTINES),16)
        self.assertEqual(len(AutonomousRoutineService(self.db).list_routines()),1)
        with self.assertRaises(ValueError):
            compose(runtime,'Crea una rutina cada 0 horas con FLOW: algo',chat)

    def test_scheduled_local_extraction_and_recovery_without_provider(self):
        from backend.agents.http_api import EvolutionHttpRuntime
        from backend.agents.syndicate import literal_code, verified_summary
        chats = ChatStore(self.db)
        self.addCleanup(chats.close)
        runtime = EvolutionHttpRuntime(db_path=self.db,chat_store=chats)
        self.addCleanup(runtime.close)
        runtime.flags.set_flag('agent_profiles_v1',True,reason='local acceptance')
        provision(runtime.registry,self.config)
        chat = chats.mutate('create',{'title':'Rutas'})['id']
        service = runtime.routines
        routine = compose(runtime,'Crea una rutina cada 3 horas con ATLAS: Extrae el código de «Lote AZUL-123, pendiente».',chat)['routine']
        rid = routine['routine_id']
        due = service.resume_routine(rid)['next_run_at_ms']
        service.tick_due_routines(now_ms=due)
        self.assertEqual(service.get_routine(rid)['status'],'awaiting_approval')
        self.assertTrue(service.resolve_approval(rid,True)['executed'])
        self.assertFalse(service.resolve_approval(rid,True)['executed'])
        service.pause_routine(rid)
        service.tick_due_routines(now_ms=due+100000000)
        rows = AutonomousRoutineService(self.db).list_runs(routine_id=rid)
        self.assertEqual([(r['status'],r['result_summary']) for r in rows],[('completed','AZUL-123')])
        with self.assertRaises(ValueError):
            literal_code('Extrae el código de «UNO-12 DOS-34»')
        with self.assertRaises(ValueError):
            verified_summary('tarea','〔ATLAS〕 Lo siento, pero no puedo hacerlo.')
        with self.assertRaises(ValueError):
            verified_summary('tarea','〔ATLAS〕 TBD')
        with self.assertRaises(ValueError):
            verified_summary('Extrae el código de «ABC-42»','ABC-24')

    def test_refresh_bindings_preserves_customized_and_personal(self):
        from backend.agents.syndicate import refresh_bindings
        stale = {'providers': [dict(name='ollama-cloud', kind='ollama_cloud', model='missing:model', enabled=True)]}
        provision(self.registry, stale)
        self.registry.create_profile(dict(profile('ATLAS', stale), agent_id='personal', name='Personal', collaboration={'mention': 'personal'}))
        # Customize FORGE (revision becomes 2)
        forge = self.registry.get_profile('syndicate-forge')
        self.registry.update_profile('syndicate-forge', {'instructions': 'Custom Forge instructions'}, expected_revision=forge['revision'])
        # Refresh with new config
        outcome = refresh_bindings(self.registry, self.config)
        self.assertIn('syndicate-atlas', outcome['updated'])
        self.assertIn('syndicate-forge', outcome['skipped'])
        self.assertEqual(self.registry.get_profile('syndicate-atlas')['intelligence']['model_id'], 'llama3.2:1b')
        self.assertEqual(self.registry.get_profile('syndicate-forge')['intelligence']['model_id'], 'missing:model')
        self.assertEqual(self.registry.get_profile('personal')['intelligence']['model_id'], 'missing:model')

    def test_team_routine_governor_pressure_budget_and_recovery(self):
        from backend.agents.http_api import EvolutionHttpRuntime
        chats = ChatStore(self.db)
        self.addCleanup(chats.close)
        runtime = EvolutionHttpRuntime(db_path=self.db, chat_store=chats)
        self.addCleanup(runtime.close)
        runtime.flags.set_flag('agent_profiles_v1', True, reason='g1 syndicate')
        runtime.flags.set_flag('team_chat_v1', True, reason='g1 syndicate')
        provision(runtime.registry, self.config)
        chat = chats.mutate('create', {'title': 'Equipo Faro'})['id']
        team = compose(runtime, 'Crea un equipo Faro con PRISM, LEDGER y FLOW', chat)['team']
        routine = compose(runtime, 'Crea una rutina diaria a las 08:30 con el equipo Faro: consolidar cotas', chat)['routine']
        rid = routine['routine_id']
        self.assertEqual(routine['team_id'], team['team_id'])
        self.assertFalse(routine['enabled'])
        self.assertTrue(routine['requires_approval'])
        service = runtime.routines
        due = service.resume_routine(rid)['next_run_at_ms']
        # Governor voice_active queues routine due to resource pressure
        runtime.governor.update_host_telemetry(voice_active=True)
        service.tick_due_routines(now_ms=due)
        self.assertEqual(service.get_routine(rid)['status'], 'awaiting_approval')
        denied_or_queued = service.resolve_approval(rid, True)
        self.assertEqual(denied_or_queued['status'], 'queued_for_pressure')
        self.assertFalse(denied_or_queued['executed'])
        # Release voice pressure and verify budget enforcement pauses routine when exceeded
        runtime.governor.update_host_telemetry(voice_active=False)
        service.dispatcher = lambda r, run_id: {'summary': 'ok', 'budget_exceeded': True}
        service.resume_routine(rid)
        res = service.trigger_routine(rid, proposes_mutation=False, approved=True)
        self.assertTrue(res['executed'])
        self.assertEqual(res['status'], 'paused_budget_exceeded')
        self.assertFalse(service.get_routine(rid)['enabled'])
        # Startup reconciliation preserves state cleanly
        rec = service.reconcile_on_startup(recover_running=True)
        self.assertEqual(rec['total'], 1)
