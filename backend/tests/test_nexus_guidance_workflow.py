"""Normal Magic Pen endpoints use Nexus and the existing live observation owner.

Fixture tests separate protocol/race evidence from optional real Windows UIA.
The prepared guide is a fixture, not a real provider generation benchmark.
"""
import copy
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
import uuid
from unittest.mock import patch

from PIL import Image
from backend.agents import scene
from backend.magic_pen import MagicPenService, write_json
from backend.tests import test_local_reminder_workflow as http_fixture
from backend.tests import test_omnis_live_guide as guide_fixture


class NexusGuidanceWorkflowTests(unittest.TestCase):
    setUpServer = http_fixture.LocalReminderWorkflowTests.setUp
    tearDownServer = http_fixture.LocalReminderWorkflowTests.tearDown
    _req = http_fixture.LocalReminderWorkflowTests._req

    def setUp(self):
        self.setUpServer()
        self.pen = MagicPenService(self.work / 'pen')
        self.rt.magic_pen = self.pen
        self.rt.flags.set_flag('omnis_active_v1', True, reason='private_guidance_fixture')
        fixture = guide_fixture.LiveGuideTests()
        fixture.setUp()
        self.raw, self.grant = fixture.raw, fixture.grant
        self.current = copy.deepcopy(fixture.current)
        self.guide_plan = copy.deepcopy(fixture.plan)
        self.patches = [patch.object(self.rt.sentinel, 'scene', side_effect=lambda *a, **kw:copy.deepcopy(self.current)),
                        patch.object(self.rt.sentinel, 'status', return_value={'active':True,'grant_id':'grant'})]
        for p in self.patches:
            p.start()
        self.doc = self.pen.acquire(Image.new('RGB', (200, 100), 'white'), {'id':'private-fixture','x':0,'y':0})
        self.query_id = uuid.uuid4().hex
        self.store_query()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.pen.close()
        self.tearDownServer()

    def store_query(self):
        doc = self.pen.get(self.doc['id'])
        doc['queries'] = [{'id':self.query_id,'state':'completed','guide':self.guide_plan,
                           'guide_window':copy.deepcopy(self.current['window']),'guide_progress':{}}]
        write_json(self.pen.directory(self.doc['id']) / 'document.json', doc)

    def start(self):
        return self._req('POST','/axx-api/agents/v1/sentinel/guide/start',{
            'conversation_id':self.cid,'grant_id':'grant','id':self.doc['id'],'query_id':self.query_id})

    def tick(self, started):
        return self._req('POST','/axx-api/agents/v1/sentinel/guide/tick',{
            'conversation_id':self.cid,'guide_id':started['guide_id']})

    def advance_scene(self):
        self.raw['observation_id'] += 'b'
        self.current = scene.build(self.raw, self.grant, self.current, 200)
        self.current['age_ms'] = 0

    def test_missing_context_is_not_catalog_success(self):
        answer = self.rt.nexus.execute(instruction='Guíame',conversation_id=self.cid,
            mode='guide',hints={'required_families':['magic_pen.guide']})
        self.assertEqual(answer['status'],'needs_context',answer)
        self.assertFalse(next(iter(answer['step_results'].values()))['verified'])

    def test_explicit_guide_mode_cannot_be_rerouted_to_actions_or_search(self):
        for text in ('Guíame', 'Enséñame a crear un informe PDF', 'Open the settings'):
            intent = self.rt.nexus.compile_intent(text, mode='guide', hints={'required_families': ['doc.studio']})
            self.assertEqual(intent['families'], ['magic_pen.guide'])
            self.assertFalse(intent['dispatch_allowed'])
            self.assertEqual(intent['deliverables'], [])

    def test_normal_model_tool_never_labels_missing_guidance_verified(self):
        from backend.connect import chat_tools
        _,tools=chat_tools.catalog(self.commands,
            {'providers':[{'name':'local','model':'fixture','enabled':True,'capabilities':['tools']}]},
            {'provider_name':'local','model':'fixture','selection_mode':'manual'},include_omnis=True)
        receipts=chat_tools.dispatch_batch(None,[{'id':'guide-call','type':'function','function':{
            'name':'axx_nexus_plan_and_run','arguments':json.dumps({'instruction':'Guíame','mode':'guide'})}},
            {'id':'following-write','type':'function','function':{'name':'axx_nexus_plan_and_run',
            'arguments':json.dumps({'instruction':'Crea informe','mode':'command'})}}],
            tools,'guide-turn',{'conversation_id':self.cid},commands=self.commands,omnis_runtime=self.rt)
        receipt=receipts[0]
        self.assertEqual(receipt['state'],'unknown',receipt)
        self.assertNotEqual(receipt.get('verification'),'nexus_verified',receipt)
        self.assertFalse(receipt.get('postconditions_passed'),receipt)
        self.assertEqual(receipt['output']['status'],'needs_context')
        self.assertEqual(receipts[1]['state'],'blocked')
        self.assertEqual(receipts[1]['error']['code'],'PREVIOUS_TOOL_NOT_RESOLVED')
        self.assertEqual(self.executor.db.execute('SELECT COUNT(*) FROM operations').fetchone()[0],0)

    def test_cached_model_tool_dictation_never_reinterpreted_as_query(self):
        from backend.connect import chat_tools
        with patch.object(self.rt.nexus,'_dispatch_family_step',side_effect=AssertionError('dictation must not dispatch')):
            result=chat_tools._execute_omnis_tool('axx_nexus_plan_and_run',
                {'instruction':'Guíame y crea informe','mode':'dictation'},connect=None,commands=self.commands,
                policy={'conversation_id':self.cid},op_id='dictation-guide',request_id='dictation-turn',
                config=None,envelope={},omnis_runtime=self.rt)
        self.assertEqual(result['output']['status'],'dictation_no_dispatch')
        self.assertFalse(result['postconditions_passed'])

    def test_normal_endpoint_observation_reanchor_explanation_and_independent_confirmation(self):
        code, started = self.start()
        self.assertEqual(code,200,started);self.assertEqual(started['nexus_status'],'waiting_user')
        code, waiting = self.tick(started)
        self.assertEqual(code,200,waiting);self.assertEqual(waiting['state'],'WAITING_USER')
        self.assertEqual(waiting['instruction'],'Pulsa Confirmar')
        self.assertEqual(waiting['bounds']['x'],-800)
        self.assertFalse(waiting['input_allowed'])
        self.assertEqual(self.tick(started)[1]['verified_step_ids'],[])
        self.raw['controls'][0]['bounds']['x'] = -700
        self.advance_scene()
        self.assertEqual(self.tick(started)[1]['bounds']['x'],-700)
        self.raw['controls'][1]['name'] = 'Confirmado'
        self.advance_scene()
        code, done = self.tick(started)
        self.assertEqual(code,200,done);self.assertEqual(done['state'],'STEP_VERIFIED')
        self.assertEqual(done['nexus_status'],'completed')
        self.assertIsNone(done['bounds'])
        query = self.pen.query({'id':self.doc['id'],'query_id':self.query_id})
        self.assertEqual(query['guide_progress']['g1']['state'],'VERIFIED')
        row = self.rt.nexus._db.execute('SELECT status,execution_json FROM nexus_cognitive_plans WHERE plan_id=?',(started['nexus_plan_id'],)).fetchone()
        self.assertEqual(row['status'],'completed')
        self.assertTrue(next(iter(json.loads(row['execution_json']).values()))['verified'])
        events = self.rt.event_hub.replay_sse(self.cid)['events']
        self.assertEqual(sum(e['type']=='nexus.plan.completed' for e in events),1)

    def test_replacement_stop_and_query_window_identity(self):
        code, first = self.start();self.assertEqual(code,200,first)
        code, second = self.start();self.assertEqual(code,200,second)
        old = self.rt.nexus._db.execute('SELECT status FROM nexus_cognitive_plans WHERE plan_id=?',(first['nexus_plan_id'],)).fetchone()
        self.assertEqual(old['status'],'revoked')
        self.assertNotEqual(self.tick(first)[0],200)
        code, stopped = self._req('POST','/axx-api/agents/v1/sentinel/guide/stop',{
            'conversation_id':self.cid,'guide_id':second['guide_id']})
        self.assertEqual(code,200,stopped);self.assertEqual(stopped['state'],'STOPPED')
        self.assertNotEqual(self.tick(second)[0],200)
        self.current['window']['pid'] += 1
        self.assertNotEqual(self.start()[0],200)

    def test_revocation_during_observation_suppresses_pointer_and_completion(self):
        code, started = self.start();self.assertEqual(code,200,started)
        reached, resume = threading.Event(), threading.Event()
        reader = self.rt.sentinel.scene
        result, errors = [], []
        def observe(*args,**kwargs):
            reached.set()
            if not resume.wait(5):raise AssertionError('reader barrier not released')
            return reader(*args,**kwargs)
        def run():
            try:result.append(self.tick(started))
            except Exception as exc:errors.append(exc)
        with patch.object(self.rt.sentinel,'scene',side_effect=observe):
            worker = threading.Thread(target=run);worker.start()
            try:
                self.assertTrue(reached.wait(5))
                # SQL is the durable revoke point; allow the blocked observer to
                # return before session cleanup takes LiveGuide's lock.
                with self.rt.nexus._lock,self.rt.nexus._db:
                    self.rt.nexus._db.execute("UPDATE nexus_cognitive_plans SET status='revoked' WHERE plan_id=?",(started['nexus_plan_id'],))
            finally:
                resume.set();worker.join(5)
        self.assertFalse(worker.is_alive());self.assertEqual(errors,[])
        self.assertNotEqual(result[0][0],200)
        self.assertNotIn('bounds',result[0][1])
        self.assertEqual(self.rt.live_guide.sessions,{})

    def test_transient_geometry_change_keeps_bounded_reanchor_session(self):
        code, started = self.start();self.assertEqual(code,200,started)
        with patch.object(self.rt.sentinel,'scene',side_effect=ValueError('SOURCE_BUSY')):
            self.assertNotEqual(self.tick(started)[0],200)
        self.assertEqual(self.tick(started)[0],200)

    def test_guidance_then_real_following_consumer_does_not_complete_early(self):
        target=self.executor.workspace_root/'guided-result.md'
        plan=self.rt.nexus.plan(instruction='Guía y crea informe',conversation_id=self.cid,mode='command',
            hints={'required_families':['magic_pen.guide','doc.studio']},context_refs={
                'magic_pen.guide':{'id':self.doc['id'],'query_id':self.query_id,'grant_id':'grant'},
                'doc.studio':{'kind':'md','output_path':str(target),'title':'Guided result','sections':['Confirmed guide completion']}})
        self.assertEqual([s['family'] for s in plan['steps']],['magic_pen.guide','doc.studio'])
        result=self.rt.nexus.execute(plan_id=plan['plan_id'],confirm_sensitive=True)
        started=next(v['data'] for v in result['step_results'].values() if v['family']=='magic_pen.guide')
        self.assertEqual(result['status'],'waiting_user')
        self.tick(started)
        self.raw['controls'][1]['name']='Confirmado';self.advance_scene()
        done=self.tick(started)[1]
        self.assertEqual(done['nexus_status'],'waiting_resume')
        self.assertFalse(target.exists())
        replay=self.rt.nexus.execute(plan_id=plan['plan_id'],confirm_sensitive=True)
        self.assertEqual(replay['status'],'completed',replay)
        self.assertTrue(target.is_file())
        self.assertIn('Confirmed guide completion',target.read_text(encoding='utf-8'))


@unittest.skipUnless(os.name=='nt' and os.environ.get('AXX_RUN_UIA_FIXTURE')=='1',
                     'Opt-in private native WPF observation fixture')
class NexusGuidanceNativeWorkflowTests(unittest.TestCase):
    setUpServer = http_fixture.LocalReminderWorkflowTests.setUp
    tearDownServer = http_fixture.LocalReminderWorkflowTests.tearDown
    _req = http_fixture.LocalReminderWorkflowTests._req

    @classmethod
    def setUpClass(cls):
        from backend.tests import test_ui_core_closures_real as native
        cls.bin_dir=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.exe=native._compile_wpf_host(Path(cls.bin_dir.name))

    @classmethod
    def tearDownClass(cls):cls.bin_dir.cleanup()

    def setUp(self):
        from backend.tests import test_ui_core_closures_real as native
        self.setUpServer()
        self.proc,self.window=native._spawn_window(self.exe,'AXX_PRIVATE_NEXUS_GUIDE_'+uuid.uuid4().hex[:8])
        self.pen=MagicPenService(self.work/'pen');self.rt.magic_pen=self.pen
        for flag in ('omnis_core_v1','omnis_sentinel_v1','omnis_active_v1'):
            self.rt.flags.set_flag(flag,True,reason='private_native_guidance_consumer')

    def tearDown(self):
        try:
            if self.proc.poll() is None:
                self.proc.stdin.write('CLOSE\n');self.proc.stdin.flush()
                self.proc.wait(timeout=5)
        finally:
            if self.proc.poll() is None:self.proc.kill();self.proc.wait(timeout=5)
            if self.proc.stdin:self.proc.stdin.close()
            self.pen.close();self.tearDownServer()

    def test_real_native_window_guided_through_normal_authenticated_endpoints(self):
        from backend.tests import test_ui_core_closures_real as native
        grant=self.rt.sentinel.begin({'conversation_id':self.cid,'window_id':self.window['window_id'],
            'pid':self.window['pid'],'mode':'ON_DEMAND','observe':True,'retain':False,'send_to_provider':False})
        observed=self.rt.sentinel.scene(self.cid,grant['grant_id'],fresh=True)
        doc=self.pen.acquire(Image.new('RGB',(200,100),'white'),{'id':'private-reference-fixture','x':0,'y':0})
        qid=uuid.uuid4().hex
        plan={'schema_version':'1.0','kind':'guide','goal':'Actualizar entrada y aplicar en ventana privada',
              'steps':[{'id':'g1','instruction':'Introduce AXX_NEXUS_NATIVE en EntradaPrincipal',
                        'target':{'name':'EntradaPrincipal','control_type':'Edit','automation_id':'EntradaPrincipal'},
                        'postcondition':{'kind':'value_changed'}},
                       {'id':'g2','instruction':'Pulsa Aplicar para confirmar',
                        'target':{'name':'Aplicar','control_type':'Button'},
                        'postcondition':{'kind':'exists','target':{'name':'Aplicado: AXX_NEXUS_NATIVE','control_type':'Text'}}}]}
        doc['queries']=[{'id':qid,'state':'completed','guide':plan,'guide_window':observed['window'],'guide_progress':{}}]
        write_json(self.pen.directory(doc['id'])/'document.json',doc)
        code,started=self._req('POST','/axx-api/agents/v1/sentinel/guide/start',{
            'conversation_id':self.cid,'grant_id':grant['grant_id'],'id':doc['id'],'query_id':qid})
        self.assertEqual(code,200,started);self.assertEqual(started['nexus_status'],'waiting_user')
        body={'conversation_id':self.cid,'guide_id':started['guide_id']}
        def tick():
            code,result=self._req('POST','/axx-api/agents/v1/sentinel/guide/tick',body)
            self.assertEqual(code,200,result);return result
        def await_state(expected):
            deadline=time.monotonic()+5
            result=tick()
            while result['state']!=expected and time.monotonic()<deadline:
                time.sleep(.2)
                result=tick()
            self.assertEqual(result['state'],expected,result)
            return result
        waiting=tick();self.assertEqual(waiting['state'],'WAITING_USER')
        self.assertFalse(waiting['input_allowed'])
        self.assertEqual(waiting['window']['pid'],self.proc.pid)
        # Read actual Win32/UIA geometry. The renderer's native overlay remains
        # a separate acceptance step; synthetic reference pixels prove no image recognition.
        if waiting['window']['foreground']:
            self.assertIsNotNone(waiting['bounds'])
            self.assertGreater(waiting['bounds']['width'],4)
        native._send_ui_cmd(self.proc,'SET_TEXT:AXX_NEXUS_NATIVE')
        first_verified=await_state('STEP_VERIFIED')
        self.assertNotEqual(first_verified['scene_id'],waiting['scene_id'])
        self.assertEqual(tick()['state'],'WAITING_USER')
        native._send_ui_cmd(self.proc,'CLICK_APPLY')
        done=await_state('STEP_VERIFIED')
        self.assertEqual(done['nexus_status'],'completed');self.assertEqual(done['verified_step_ids'],['g1','g2'])
        self.assertIsNone(done['bounds'])
        query=self.pen.query({'id':doc['id'],'query_id':qid})
        self.assertEqual(set(query['guide_progress']),{'g1','g2'})
        code,replay=self._req('GET','/axx-api/agents/v1/events/sse?conversation_id='+self.cid)
        self.assertEqual(code,200,replay)
        self.assertEqual(sum(e['type']=='nexus.plan.completed' for e in replay['events']),1)
        self.rt.sentinel.stop(self.cid,grant['grant_id'])
        self.assertNotEqual(self._req('POST','/axx-api/agents/v1/sentinel/guide/tick',body)[0],200)


if __name__=='__main__':unittest.main()
