"""Normal managed workspace -> approved common read -> real reconciliation/trace/report."""
import hashlib
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

from backend.actions.data_reconcile import DataReconcileTool
from backend.actions.tools import get_tool
from backend.tests.test_local_reminder_workflow import LocalReminderWorkflowTests as Fixture


class NexusDataConsumerTests(unittest.TestCase):
    setUp = Fixture.setUp
    tearDown = Fixture.tearDown
    _req = Fixture._req

    def plan(self, report=False, **changes):
        self.source = self.executor.workspace_root / 'ledger.csv'
        self.source.parent.mkdir(parents=True, exist_ok=True)
        self.source.write_text('item,amount,currency\nHosting,0.10,USD\nStorage,0.20,USD\n', encoding='utf-8')
        refs = {'data.reconcile': {'csv_path': str(self.source), 'expected_total': 0.30, 'currency': 'USD'}}
        families = ['data.reconcile']
        if report:
            families += ['doc.studio']
            refs['doc.studio'] = {'kind': 'md', 'title': 'Reviewed reconciliation'}
        body = {'instruction': 'Concilia los gastos y prepara informe', 'conversation_id': self.cid,
                'hints': {'required_families': families}, 'context_refs': refs, **changes}
        code, plan = self._req('POST', '/axx-api/agents/v1/nexus/plan', body)
        self.assertEqual(code, 200, plan)
        return plan

    def run_plan(self, plan, **extra):
        return self._req('POST', '/axx-api/agents/v1/nexus/execute', {'plan_id': plan['plan_id'], **extra})

    def test_normal_workspace_approval_exact_decimal_trace_and_real_report(self):
        roots = list(self.rt.nexus.competitive.allowed_roots)
        plan = self.plan(report=True)
        contract = self.commands.review_task_action('data_reconcile',
            {'path': str(self.source), 'expected_total': 0.30, 'currency': 'USD'})
        self.assertEqual(contract['family'], 'files')
        self.assertEqual(contract['file_targets'], [str(self.source.resolve())])
        self.assertEqual(contract['scope_target'], str(self.source.resolve()))
        with patch('backend.actions.data_reconcile.read_workspace_snapshot', side_effect=AssertionError('Approval required before read')):
            self.assertEqual(self.run_plan(plan)[1]['status'], 'waiting_approval')
        self.assertEqual(self.commands.operations(), [])
        code, done = self.run_plan(plan, confirm_sensitive=True)
        self.assertEqual(code, 200, done)
        self.assertEqual(done['status'], 'completed', done)
        outcomes = list(done['step_results'].values())
        data = next(x for x in outcomes if x['family']=='data.reconcile')
        self.assertTrue(data['verified'])
        self.assertTrue(data['data']['reconciled'])
        self.assertEqual(data['data']['computed_total'], 0.3)
        self.assertEqual(data['source_fingerprint']['sha256'], hashlib.sha256(self.source.read_bytes()).hexdigest())
        operation = self.executor.get_operation(data['data']['action_operation_id'])
        self.assertEqual(operation['tool_name'], 'data_reconcile')
        self.assertEqual(operation['state'], 'succeeded')
        self.assertTrue(operation['postconditions_passed'])
        self.assertEqual(operation['evidence']['verification'],
            'opened_handle_identity_stable_csv_sha256_and_decimal_reconciliation')
        report = next(x for x in outcomes if x['family']=='doc.studio')
        self.assertIn('0.3', Path(report['data']['path']).read_text(encoding='utf-8'))
        self.assertEqual(roots, self.rt.nexus.competitive.allowed_roots)
        code, replay = self._req('GET', '/axx-api/agents/v1/events/sse?conversation_id='+self.cid)
        self.assertEqual(code, 200)
        self.assertEqual(len([e for e in replay['events'] if e['type']=='nexus.plan.completed']), 1)

    def test_csv_command_contract_rejects_non_csv_artifact(self):
        self.source = self.executor.workspace_root / 'ledger.txt'
        self.source.parent.mkdir(parents=True, exist_ok=True)
        self.source.write_text('not a csv')
        with self.assertRaises(ValueError):
            self.commands.review_task_action('data_reconcile', {'path': str(self.source)})

    def test_model_roots_cannot_grant_access_and_changed_source_cannot_replace_approval(self):
        plan = self.plan()
        code, result = self._req('POST', '/axx-api/agents/v1/nexus/plan', {
            'instruction': 'Concilia', 'conversation_id': self.cid,
            'context_refs': {'allowed_roots': [str(self.work.parent)]},
            'hints': {'required_families': ['data.reconcile']}})
        self.assertEqual(code, 403, result)
        other = self.work / 'outside.csv';other.write_text('item,amount,currency\nPrivate,1,USD\n')
        code, changed = self.run_plan(plan, confirm_sensitive=True,
            context_refs={'data.reconcile': {'csv_path': str(other)}})
        self.assertEqual(code, 403, changed)
        self.assertEqual(self.commands.operations(), [])

    def test_outside_opened_handle_rejected_without_reading_payload(self):
        plan = self.plan()
        outside = self.work / 'redirected.csv';outside.write_text('Synthetic outside bytes')
        real_open = Path.open; reads = []
        class Redirected:
            def __enter__(self):self.f=real_open(outside,'rb');return self
            def __exit__(self,*args):self.f.close()
            def fileno(self):return self.f.fileno()
            def read(self,*args):reads.append(True);raise AssertionError('Escaped handle read')
        with patch.object(Path, 'open', return_value=Redirected()):
            result = get_tool('data_reconcile').execute_cancellable(
                {'path':str(self.source)}, self.executor.workspace_root, threading.Event())
        self.assertFalse(result.success)
        self.assertEqual(reads, [])

    def test_changed_source_after_readback_is_unknown_on_replay_without_repeat(self):
        plan = self.plan()
        self.assertEqual(self.run_plan(plan, confirm_sensitive=True)[1]['status'], 'completed')
        self.source.write_text('item,amount,currency\nChanged,12,USD\n')
        with patch.object(DataReconcileTool, 'execute_cancellable', side_effect=AssertionError('No automatic repeat')):
            code, replay = self.run_plan(plan, confirm_sensitive=True)
        self.assertEqual(code, 200, replay)
        self.assertEqual(replay['status'], 'unknown', replay)
        self.assertEqual(sum(x['command_id']=='axx.data.reconcile' for x in self.commands.operations()), 1)

    def test_revocation_after_prepare_before_executor_admission_prevents_read(self):
        plan = self.plan()
        entered, resume = threading.Event(), threading.Event()
        responses = []
        original = self.commands.execute
        def delayed(*args, **kwargs):
            entered.set()
            if not resume.wait(3):raise AssertionError('Missing barrier release')
            return original(*args, **kwargs)
        with patch.object(self.commands, 'execute', side_effect=delayed), patch(
                'backend.actions.data_reconcile.read_workspace_snapshot', side_effect=AssertionError('Revoked plan cannot read')):
            worker = threading.Thread(target=lambda: responses.append(self.run_plan(plan, confirm_sensitive=True)))
            worker.start()
            try:
                self.assertTrue(entered.wait(3))
                self.rt.nexus.revoke_plan(plan['plan_id'])
            finally:
                resume.set()
                worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertTrue(responses)
        self.assertNotEqual(responses[0][1].get('status'), 'completed')
        self.assertFalse(any(x['state']=='succeeded' for x in self.executor.list_operations()))

    def test_invalid_columns_budget_and_currency_are_never_verified(self):
        for text in ('amount,amount,currency\n1,2,USD\n', 'item,amount,currency\n"unterminated,1,USD\n',
                     'item,amount,currency\n'+('Oversized,'+'1,USD\n')*501):
            with self.subTest(text_length=len(text)):
                self.source=self.executor.workspace_root/'invalid.csv'
                self.source.parent.mkdir(parents=True, exist_ok=True);self.source.write_text(text)
                result=get_tool('data_reconcile').execute_cancellable({'path':str(self.source)},
                    self.executor.workspace_root,threading.Event())
                self.assertFalse(result.success)
        for inputs in ({'path':str(self.source),'expected_total':float('nan')},
                       {'path':str(self.source),'currency':'$'}, {'path':str(self.source),'expected_total':True}):
            self.assertFalse(get_tool('data_reconcile').verify_preconditions(inputs)[0])

    def test_time_machine_snapshot_uses_approved_command_and_shared_store_receipt(self):
        self.source=self.executor.workspace_root/'snapshot-source.md'
        self.source.parent.mkdir(parents=True,exist_ok=True);self.source.write_text('Approved synthetic snapshot')
        code,plan=self._req('POST','/axx-api/agents/v1/nexus/plan',{
            'instruction':'Guarda snapshot time machine','conversation_id':self.cid,
            'hints':{'required_families':['time_machine.snapshot']},
            'context_refs':{'time_machine.snapshot':{'target_path':str(self.source),'label':'approved-fixture'}}})
        self.assertEqual(code,200,plan)
        self.assertEqual(self.run_plan(plan)[1]['status'],'waiting_approval')
        self.assertEqual(len(self.commands.operations()),0)
        code,done=self.run_plan(plan,confirm_sensitive=True)
        self.assertEqual(code,200,done);self.assertEqual(done['status'],'completed',done)
        item=next(x for x in done['step_results'].values() if x['family']=='time_machine.snapshot')
        operation=self.commands.get(item['data']['operation_id'])
        self.assertEqual(operation['command_id'],'axx.time_machine.snapshot')
        self.assertEqual(operation['state'],'succeeded')
        self.assertEqual(item['data']['content_sha256'],hashlib.sha256(self.source.read_bytes()).hexdigest())
        row=self.executor.db.execute('SELECT content_sha256,content_blob FROM nexus_time_machine WHERE snapshot_id=?',
            (item['data']['snapshot_id'],)).fetchone()
        self.assertEqual(row[0],hashlib.sha256(bytes(row[1])).hexdigest())
        self.assertEqual(bytes(row[1]),self.source.read_bytes())
        self.assertEqual(self.executor.db.execute('SELECT COUNT(*) FROM nexus_time_machine').fetchone()[0],1)
        # A Nexus replay observes the original receipt and does not insert again.
        code,replay=self.run_plan(plan,confirm_sensitive=True)
        self.assertEqual(code,200,replay);self.assertEqual(replay['status'],'completed',replay)
        self.assertEqual(self.executor.db.execute('SELECT COUNT(*) FROM nexus_time_machine').fetchone()[0],1)
        self.assertEqual(sum(x['command_id']=='axx.time_machine.snapshot' for x in self.commands.operations()),1)

    def test_snapshot_cancellation_during_protected_read_prevents_database_commit(self):
        self.source=self.executor.workspace_root/'snapshot-cancel.md'
        self.source.parent.mkdir(parents=True,exist_ok=True);self.source.write_text('Synthetic cancellation fixture')
        entered,resume=threading.Event(),threading.Event();results=[]
        from backend.actions.time_machine_snapshot import TimeMachineSnapshotTool
        original=TimeMachineSnapshotTool.execute_admitted
        # Cancellation at the native read boundary must abort before snapshot insertion.
        def delayed(tool,inputs,workspace,cancelled,executor,operation_id):
            entered.set()
            if not resume.wait(3):raise AssertionError('Snapshot barrier was not released')
            cancelled.set()
            return original(tool,inputs,workspace,cancelled,executor,operation_id)
        with patch.object(TimeMachineSnapshotTool,'execute_admitted',delayed):
            op=threading.Thread(target=lambda:results.append(self.executor.execute_action(
                'time_machine_snapshot',{'source_path':str(self.source),'label':'cancel-fixture'},
                operation_id='snapshot-cancel-fixture',cancel_event=threading.Event())))
            op.start()
            self.assertTrue(entered.wait(3));resume.set();op.join(4)
        self.assertFalse(op.is_alive())
        self.assertEqual(self.executor.db.execute('SELECT COUNT(*) FROM nexus_time_machine').fetchone()[0],0)
        self.assertIn(results[0]['state'],('cancelled','failed'))

    def test_mobile_delivery_waits_for_real_scoped_transfer_receipt(self):
        from backend.mobile.gateway import MobileGateway
        gateway=MobileGateway(self.db,self.work,lambda *args:{'ok':True},host_resolver=lambda:'127.0.0.1')
        try:
            pairing=gateway.store.create_pairing(scopes=('query','files.read'))
            device=gateway.store.consume_pairing(pairing,'Synthetic paired phone')
            gateway.transfers.configure({'device_id':device['device_id'],'read':True,'write':False,
                'roots':[str(self.executor.workspace_root)]})
            self.rt.mobile_gateway=gateway
            code,plan=self._req('POST','/axx-api/agents/v1/nexus/plan',{
                'instruction':'Crea un documento y envíalo al teléfono','conversation_id':self.cid,
                'hints':{'required_families':['doc.studio','mobile.deliver']},
                'context_refs':{'doc.studio':{'kind':'md','title':'Phone handoff'},
                    'mobile.deliver':{'device_id':device['device_id']}}})
            self.assertEqual(code,200,plan)
            code,waiting=self.run_plan(plan,confirm_sensitive=True)
            self.assertEqual(code,200,waiting);self.assertEqual(waiting['status'],'waiting_recipient',waiting)
            step=next(x for x in waiting['step_results'].values() if x['family']=='mobile.deliver')
            transfer_id=step['data']['transfer_id']
            self.assertEqual(step['state'], 'waiting_recipient')
            command = next(x for x in self.commands.operations() if x['command_id'] == 'axx.mobile.transfer.queue')
            self.assertEqual(command['state'], 'succeeded')
            self.assertTrue(command['postconditions_passed'])
            action = self.executor.get_operation(command['action_operation_id'])
            self.assertEqual(action['tool_name'], 'mobile_transfer_queue')
            self.assertEqual(action['state'], 'succeeded')
            self.assertTrue(action['postconditions_passed'])
            deadline=__import__('time').monotonic()+5
            while __import__('time').monotonic()<deadline:
                item=gateway.transfers._load(transfer_id,device['device_id'])
                if item['state']=='ready':break
                __import__('time').sleep(.02)
            self.assertEqual(item['state'],'ready',item)
            for index in range(item['chunk_count']):
                chunk=gateway.transfers.chunk(device['device_id'],{'transfer_id':transfer_id,'index':index})
                self.assertEqual(hashlib.sha256(__import__('base64').b64decode(chunk['data'])).hexdigest(),chunk['sha256'])
            received=b''.join(__import__('base64').b64decode(gateway.transfers.chunk(device['device_id'],
                {'transfer_id':transfer_id,'index':i})['data']) for i in range(item['chunk_count']))
            self.assertEqual(hashlib.sha256(received).hexdigest(),item['sha256'])
            receipt=gateway.transfers.action('receipt',device['device_id'],
                {'transfer_id':transfer_id,'size':len(received),'sha256':hashlib.sha256(received).hexdigest()})
            self.assertEqual(receipt['state'],'completed')
            with patch('backend.actions.mobile_delivery.MobileDeliveryTool.execute_with_runtime',
                       side_effect=AssertionError('A queued transfer must not be dispatched again')):
                code,done=self.run_plan(plan,confirm_sensitive=True)
            self.assertEqual(code,200,done);self.assertEqual(done['status'],'completed',done)
            delivered=next(x for x in done['step_results'].values() if x['family']=='mobile.deliver')
            self.assertTrue(delivered['verified']);self.assertEqual(delivered['data']['status'],'completed')
            self.assertEqual(delivered['sha256'],receipt['sha256'])
            self.assertEqual(sum(x['command_id']=='axx.mobile.transfer.queue' for x in self.commands.operations()), 1)
        finally:
            gateway.close()
            self.rt.mobile_gateway=None

    def test_mobile_destination_change_after_plan_requires_replan_before_dispatch(self):
        code, plan = self._req('POST', '/axx-api/agents/v1/nexus/plan', {
            'instruction': 'Crea el documento y envíalo al teléfono', 'conversation_id': self.cid,
            'hints': {'required_families': ['doc.studio', 'mobile.deliver']},
            'context_refs': {'doc.studio': {'kind': 'md', 'title': 'Bound transfer'},
                             'mobile.deliver': {'device_id': 'approved-device'}}})
        self.assertEqual(code, 200, plan)
        self.assertEqual(self.run_plan(plan)[1]['status'], 'waiting_approval')
        code, rejected = self.run_plan(plan, confirm_sensitive=True,
            context_refs={'mobile.deliver': {'device_id': 'different-device'}})
        self.assertEqual(code, 403, rejected)
        operations = self.commands.operations()
        self.assertEqual([row['command_id'] for row in operations], ['axx.document.create'])
        self.assertFalse(any(row['command_id'] == 'axx.mobile.transfer.queue' for row in operations))
        self.assertTrue(any(path.name.startswith(plan['plan_id']) for path in self.executor.workspace_root.iterdir()))


if __name__ == '__main__':unittest.main()
