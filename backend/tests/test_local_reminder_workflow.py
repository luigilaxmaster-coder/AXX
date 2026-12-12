"""Authenticated local reminder lifecycle through real commands, scheduler and EventHub."""
from contextlib import closing
import datetime as dt
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import subprocess
import threading
import unittest
import uuid
from unittest.mock import patch

from backend.actions.executor import ActionExecutor
from backend.agents.http_api import EvolutionHttpRuntime
from backend.commands import CommandService
from backend.chat_store import ChatStore
from backend.server import AxxBridgeHandler, ThreadedHTTPServer
from backend.tests import test_internal_closure_step5 as fixtures


class LocalReminderWorkflowTests(unittest.TestCase):
    _req = fixtures.InternalClosureStep5Tests._req

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        self.db = self.work / 'state.db'
        self.executor = ActionExecutor(self.db, workspace_root=self.work / 'artifacts')
        self.commands = CommandService(self.executor)
        self.chats = ChatStore(self.db)
        with self.chats.db() as db:
            self.cid = self.chats._new(db, {'connect_id': 'reminder-connect'})
        self.rt = EvolutionHttpRuntime(self.db, storage_dir=self.work / 'runtime', chat_store=self.chats,
            action_executor=self.executor, command_service=self.commands)
        self.server = ThreadedHTTPServer(('127.0.0.1', 0), AxxBridgeHandler)
        self.server.evolution_runtime = self.rt
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .05}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(3)
        self.rt.close(); self.commands.close(); self.executor.close(); self.chats.close(); self.tmp.cleanup()

    def request(self, action, body=None, binding=None):
        captured = binding or self.rt.event_hub.capture_context(self.cid)
        return self._req('POST', '/axx-api/agents/v1/nexus/reminders/' + action,
                         {'conversation_id': self.cid, 'memory_scope': captured['memory_scope'],
                          'memory_context_id': captured['memory_context_id'], **(body or {})})

    def payload(self, seconds=60):
        return {'reminder_id': str(uuid.uuid4()), 'operation_id': str(uuid.uuid4()), 'title': 'Real local reminder',
                'due_iso': (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=seconds)).isoformat(),
                'timezone': 'UTC', 'approved': True}

    def test_approval_journal_timezone_scheduler_claim_ack_and_replay(self):
        body = self.payload()
        code, prepared = self.request('create', body | {'approved': False})
        self.assertEqual(code, 200, prepared); self.assertEqual(prepared['state'], 'awaiting_approval')
        self.assertEqual(self.rt.nexus.maturity.reminder_delivery(conversation_id=self.cid)['reminders'], [])
        code, result = self.request('create', body)
        self.assertEqual(code, 200, result); self.assertEqual(result['state'], 'succeeded', result)
        self.assertEqual(result['output']['timezone'], 'UTC')
        action_id = result['action_operation_id']
        self.assertEqual(self.executor.get_operation(action_id)['state'], 'succeeded')
        self.assertTrue(self.request('create', body)[1]['replayed'])
        due_ms = int((dt.datetime.fromisoformat(body['due_iso']).timestamp() + 1) * 1000)
        self.rt.routines.tick_due_routines(now_ms=due_ms)
        self.rt.routines.tick_due_routines(now_ms=due_ms)
        code, listing = self.request('list')
        row = listing['reminders'][0]
        self.assertEqual(row['state'], 'due'); self.assertTrue(row['notification_ready'])
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM runtime_events WHERE type='reminder.due'").fetchone()[0], 1)
        self.assertTrue(self.request('claim', row)[1]['claimed'])
        self.assertFalse(self.request('claim', row)[1]['claimed'])
        self.assertTrue(self.request('ack', row)[1]['acknowledged'])
        self.assertEqual(self.request('list')[1]['reminders'][0]['state'], 'notified')

    def test_cancel_before_notification_admission_prevents_claim(self):
        body = self.payload(); self.assertEqual(self.request('create', body)[1]['state'], 'succeeded')
        self.rt.routines.tick_due_routines(now_ms=int((dt.datetime.fromisoformat(body['due_iso']).timestamp()+1)*1000))
        row = self.request('list')[1]['reminders'][0]
        cancelled = self.request('cancel', {'reminder_id':body['reminder_id'],'operation_id':str(uuid.uuid4()),'approved':True})[1]
        self.assertEqual(cancelled['state'], 'succeeded', cancelled)
        self.assertFalse(self.request('claim', row)[1]['claimed'])

    def test_outbox_crash_recovery_and_unacknowledged_claim_never_repeat(self):
        body = self.payload(); self.request('create', body)
        due_ms = int((dt.datetime.fromisoformat(body['due_iso']).timestamp()+1)*1000)
        with patch.object(self.rt.event_hub, 'flush_outbox', side_effect=RuntimeError('Simulated publication interruption')):
            self.rt.routines.tick_due_routines(now_ms=due_ms)
        self.assertFalse(self.request('list')[1]['reminders'][0]['notification_ready'])
        self.rt.routines.tick_due_routines(now_ms=due_ms)
        row = self.request('list')[1]['reminders'][0]
        self.assertTrue(self.request('claim', row)[1]['claimed'])
        self.rt.routines.tick_due_routines(now_ms=due_ms)
        self.assertFalse(self.request('claim', row)[1]['claimed'])
        self.assertEqual(self.request('list')[1]['reminders'][0]['state'], 'notifying')

    def test_simultaneous_claims_have_one_owner(self):
        body=self.payload(); self.request('create',body)
        self.rt.routines.tick_due_routines(now_ms=int((dt.datetime.fromisoformat(body['due_iso']).timestamp()+1)*1000))
        row=self.request('list')[1]['reminders'][0];barrier=threading.Barrier(3);answers=[]
        def claim():
            barrier.wait();answers.append(self.request('claim',row)[1]['claimed'])
        threads=[threading.Thread(target=claim) for _ in range(2)]
        for t in threads:t.start()
        barrier.wait()
        for t in threads:t.join(5)
        self.assertEqual(sorted(answers),[False,True])

    def test_stale_context_foreign_owner_bad_time_and_truthy_approval_fail_closed(self):
        body = self.payload()
        self.assertEqual(self.request('create', body | {'approved': 'true'})[0], 400)
        for replacement in [{'due_iso':'2026-12-20T15:00:00'}, {'timezone':'Invalid/Zone'},
                            {'due_iso':'2026-12-20T15:00:00+00:00','timezone':'America/Santo_Domingo'}]:
            response=self.request('create',body|replacement)
            self.assertNotEqual(response[1].get('state'),'succeeded',response)
        original=self.rt.event_hub.capture_context(self.cid)
        self.assertEqual(self.request('create', self.payload(), binding=original|{'memory_scope':{'task_id':self.cid,'generation':999}})[0],400)
        fresh=self.payload();self.request('create',fresh)
        row=self.request('list')[1]['reminders'][0]
        self.assertNotEqual(self.request('ack',row|{'delivery_outbox_id':'foreign'})[0],200)
        self.rt.nexus.forget_conversation(self.cid)
        self.assertEqual(self.request('list')[1]['reminders'],[])

    def test_actual_ui_creates_receives_acknowledges_and_cancels_via_live_backend(self):
        self.rt.routines.start_scheduler()
        original = self.rt.routines._scheduler_thread
        self.rt.routines.start_scheduler()
        self.assertIs(original, self.rt.routines._scheduler_thread)
        env = dict(os.environ, AXX_TEST_REMINDER_ORIGIN=f'http://127.0.0.1:{self.port}',
            AXX_TEST_REMINDER_TOKEN=self.server.host_token, AXX_TEST_REMINDER_CID=self.cid,
            AXX_TEST_REMINDER_CONTEXT='reminder-connect')
        log = Path('build/nexus-gpt62/local-reminder-browser.log')
        with log.open('w', encoding='utf-8') as output:
            completed = subprocess.run(['node','1.AXX/scripts/phase7-ui-harness.cjs','reminder-test',
                'build/nexus-gpt62/local-reminder-visual'], env=env, stdout=output, stderr=subprocess.STDOUT, timeout=65)
        self.assertEqual(completed.returncode,0,log.read_text(encoding='utf-8',errors='replace')[-1800:])
        with closing(sqlite3.connect(self.db)) as db:
            states = dict(db.execute('SELECT title,state FROM nexus_reminders'))
            self.assertEqual(states, {'Real browser reminder':'notified','Cancel browser reminder':'cancelled'})
            self.assertEqual(db.execute("SELECT COUNT(*) FROM runtime_events WHERE type='reminder.due'").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM command_runs WHERE state='succeeded'").fetchone()[0],3)

    def test_calendar_and_reminder_readback_with_explicit_timezone(self):
        from zoneinfo import ZoneInfo
        event = {'title':'Local rehearsal','start_iso':'2026-12-20T10:00:00-04:00',
                 'end_iso':'2026-12-20T10:30:00-04:00','timezone':'America/Santo_Domingo','approved':True}
        route = '/axx-api/agents/v1/nexus/maturity/calendar/create'
        status, created = self._req('POST',route,event)
        self.assertEqual(status,200,created);self.assertTrue(created['created'])
        self.assertEqual(created['event']['start_utc'],'2026-12-20T14:00:00+00:00')
        self.assertEqual(created['event']['timezone'],event['timezone'])
        self.assertTrue(self._req('POST',route,event)[1]['conflict'])
        body=self.payload();body.update(timezone=event['timezone'],
            due_iso=(dt.datetime.now(ZoneInfo(event['timezone']))+dt.timedelta(minutes=5)).isoformat())
        status,result=self.request('create',body)
        self.assertEqual(status,200,result);self.assertEqual(result['state'],'succeeded',result)
        self.assertEqual(result['output']['timezone'],event['timezone'])

    def test_authenticated_nexus_consumer_returns_only_proven_causal_effects(self):
        csv = self.executor.workspace_root / 'ledger.csv'; csv.parent.mkdir(parents=True, exist_ok=True)
        csv.write_text('item,amount,currency\nHosting,12,USD\n')
        status, plan = self._req('POST','/axx-api/agents/v1/nexus/plan',{
            'instruction':'Concilia datos y crea informe','conversation_id':self.cid,
            'hints':{'required_families':['data.reconcile','doc.studio']},'context_refs':{
                'data.reconcile':{'csv_path':str(csv),'expected_total':12,'currency':'USD'},
                'doc.studio':{'kind':'md','title':'Authenticated report'}}})
        self.assertEqual(status,200,plan)
        status, answer = self._req('POST','/axx-api/agents/v1/nexus/execute',{'plan_id':plan['plan_id'],'confirm_sensitive':True})
        self.assertEqual(status,200,answer);self.assertEqual(answer['status'],'completed')
        self.assertEqual(sum(e['verified_effect'] for e in answer['causal_edges']),1)
        self.assertEqual(sum(e['link_kind']=='data_dependency' for e in answer['causal_edges']),1)
        self.assertEqual(sum(e['link_kind']=='observed_sequence' for e in answer['causal_edges']),2)

