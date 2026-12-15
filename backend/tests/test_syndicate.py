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
        self.config = {'providers':[dict(name='ollama-local',kind='ollama',model='llama3.2:1b',enabled=True)]}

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
            verified_summary('Extrae el código de «ABC-42»','ABC-24')
