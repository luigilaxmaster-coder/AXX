"""Offline Codex protocol contracts for the isolated proposal-only purpose."""
import hashlib
import base64
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from backend.connect.provider import ProviderError, TERMINAL
from backend.connect.tests.test_provider import ControlledProvider


def request(**changes):
    return {'request_id': 'cap-fixture', 'model': 'gpt-6.1-sol', 'provider_name': '@codex',
            'task': 'code', 'allow_paid': False, 'deadline_ms': 20000,  # roomy for loaded CI; the deadline test sets its own
            'messages': [{'role': 'system', 'content': 'Return one python_transform JSON definition.'},
                         {'role': 'user', 'content': 'Normalizar texto.'}], **changes}


class CapabilityProviderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.dispatched = []
        self.provider = ControlledProvider(None, Path(self.temporary.name) / 'state.db', self.temporary.name,
                                          dispatcher=lambda *args: self.dispatched.append(args))

    def tearDown(self): self.provider.close(); self.temporary.cleanup()

    def wait_started(self, request_id='cap-fixture'):
        deadline = time.monotonic() + 15  # returns as soon as the turn starts; 2 s flaked on loaded CI runners
        while time.monotonic() < deadline:
            try: run = self.provider.get(request_id)
            except ProviderError: run = None
            if run and (run.get('turn_id') or run['state'] in TERMINAL): return run
            time.sleep(.005)
        self.fail('Controlled proposal turn did not start')

    def background(self, body=None, planning=False, **kwargs):
        results = {}
        def work():
            try: results['result'] = (self.provider.generate_plan if planning else self.provider.generate_capability)(body or request(), **kwargs)
            except Exception as exc: results['error'] = exc
        thread = threading.Thread(target=work, daemon=True); thread.start()
        return thread, results

    def test_planning_has_its_own_contract_and_cannot_request_tools(self):
        thread,results=self.background(request(task='plan'),planning=True)
        run=self.wait_started()
        self.assertEqual(run['purpose'],'planning')
        self.assertTrue(run['conversation_id'].startswith('axx-planning-'))
        start=next(params for method,params in self.provider.rpc_calls if method=='thread/start')
        self.assertEqual(start['dynamicTools'],[])
        self.assertIn('capability_request',start['developerInstructions'])
        self.provider._server_request({'id':88,'method':'item/tool/call','params':{
            'threadId':'thread-test','turnId':'turn-test','tool':'axx_execute_action','arguments':{}}})
        thread.join(10)
        self.assertEqual(results['error'].code,'CAPABILITY_TOOLS_FORBIDDEN')
        self.assertEqual(self.dispatched,[])

    def test_act_inference_has_its_own_response_contract_and_no_tools(self):
        rpc=self.provider._request  # Acts are admitted only when the plan usage is known (see test_act_quota)
        self.provider._request=lambda method,params=None,timeout=20: ({**rpc(method,params,timeout),'rateLimits':{'primary':{'usedPercent':20}}}
            if method=='account/rateLimits/read' else rpc(method,params,timeout))
        previous=self.provider.selected_model
        # Act admission requires a measured balance above the personal reserve;
        # the generic ControlledProvider deliberately supplies no numeric quota.
        original=self.provider._request
        def rpc(method, params=None, timeout=20):
            result=original(method,params,timeout)
            if method=='account/rateLimits/read':
                return {**result,'rateLimits':{'primary':{'usedPercent':5}}}
            return result
        self.provider._request=rpc
        thread,results=self.background(request(model='gpt-6.1-terra'),purpose='act_inference')
        run=self.wait_started()
        self.assertEqual(run['purpose'],'act_inference')
        start=next(params for method,params in self.provider.rpc_calls if method=='thread/start')
        self.assertEqual(start['dynamicTools'],[])
        self.assertTrue(start['ephemeral'])
        self.assertEqual(self.provider.selected_model,previous)
        self.assertIn('context_sha256',start['developerInstructions'])
        self.assertNotIn('python_transform must obey',start['developerInstructions'])
        self.provider._server_request({'id':89,'method':'item/tool/call','params':{
            'threadId':'thread-test','turnId':'turn-test','tool':'axx_execute_action','arguments':{}}})
        thread.join(10)
        self.assertEqual(results['error'].code,'CAPABILITY_TOOLS_FORBIDDEN')
        self.assertEqual(self.dispatched,[])

    def test_act_inference_without_measured_quota_never_starts_a_thread(self):
        thread,results=self.background(request(model='gpt-6.1-terra'),purpose='act_inference')
        run=self.wait_started();thread.join(10)
        self.assertEqual(run['state'],'failed')
        self.assertEqual(results['error'].code,'COST_UNKNOWN')
        self.assertFalse(any(method in {'thread/start','turn/start'} for method,_ in self.provider.rpc_calls))
        self.assertEqual(self.dispatched,[])

    def finish(self, text='{"unavailable":"fixture"}', status='completed'):
        self.provider._notification({'method': 'item/agentMessage/delta', 'params': {
            'threadId': 'thread-test', 'turnId': 'turn-test', 'delta': text}})
        self.provider._notification({'method': 'turn/completed', 'params': {
            'threadId': 'thread-test', 'turn': {'id': 'turn-test', 'status': status}}})

    def test_exact_selected_model_json_response_and_fresh_thread_without_tools(self):
        isolated = 'axx-capability-' + hashlib.sha256(b'cap-fixture').hexdigest()[:32]
        with self.provider.lock, self.provider.db:
            self.provider.db.execute('INSERT INTO connect_conversations VALUES (?,?,?,?)',
                                     (isolated + ':axx-direct-v1', 'untrusted-old-chat', 'gpt-6.1-sol', time.time()))
        self.provider._tool_specs = lambda: [{'name': 'axx_execute_action'}]
        thread, results = self.background(); run = self.wait_started()
        self.assertEqual(run['conversation_id'], isolated)
        start = next(params for method, params in self.provider.rpc_calls if method == 'thread/start')
        self.assertEqual(start['dynamicTools'], []); self.assertFalse(start['allowProviderModelFallback'])
        self.assertTrue(start['ephemeral'])
        self.assertEqual(start['sandbox'], 'read-only'); self.assertIn('Return JSON only', start['developerInstructions'])
        self.assertFalse(any(method == 'thread/resume' for method, _ in self.provider.rpc_calls))
        turn = next(params for method, params in self.provider.rpc_calls if method == 'turn/start')
        self.assertEqual(json.loads(turn['input'][0]['text'])['goal'], 'Normalizar texto.')
        self.finish(); thread.join(10)
        self.assertNotIn('error', results, results)
        result = results['result']; self.assertTrue(result['ok'])
        self.assertEqual(result['route'], {'model': 'gpt-6.1-sol', 'provider_name': '@codex'})
        self.assertEqual(result['message']['content'], '{"unavailable":"fixture"}')
        self.assertEqual(self.dispatched, []); self.assertTrue(self.provider.get('cap-fixture')['inference_verified'])
        self.assertTrue(any(method == 'account/rateLimits/read' for method, _ in self.provider.rpc_calls))
        with self.provider.lock:
            self.assertIsNone(self.provider.db.execute('SELECT 1 FROM connect_conversations WHERE conversation_id=?',
                              (isolated+':axx-direct-v2',)).fetchone())

    def test_runtime_must_confirm_ephemeral_before_receiving_private_context(self):
        original = self.provider._request
        def rpc(method, params=None, timeout=20):
            answer = original(method, params, timeout)
            if method == 'thread/start':answer['thread']['ephemeral']=False
            return answer
        self.provider._request = rpc
        with self.assertRaises(ProviderError) as raised:self.provider.generate_plan(request(task='plan'))
        self.assertEqual(raised.exception.code,'EPHEMERAL_UNVERIFIED')
        self.assertFalse(any(method=='turn/start' for method,_ in self.provider.rpc_calls))

    def test_private_planning_image_uses_ephemeral_input_without_persisting_capture(self):
        from PIL import Image
        buffer=io.BytesIO();Image.new('RGB',(32,24),'white').save(buffer,format='JPEG')
        url='data:image/jpeg;base64,'+base64.b64encode(buffer.getvalue()).decode()
        body=request(task='plan',images=[url],sensitivity='approved_sensitive')
        thread,results=self.background(body,planning=True);self.wait_started()
        turn=next(params for method,params in self.provider.rpc_calls if method=='turn/start')
        self.assertEqual(turn['input'][1],{'type':'image','url':url})
        self.finish();thread.join(10)
        self.assertNotIn('error',results,results)
        with self.provider.lock:
            stored=''.join(row[0] for row in self.provider.db.execute('SELECT body_json FROM connect_runs'))
            stored+=''.join(row[0] for row in self.provider.db.execute('SELECT event_json FROM connect_events'))
        self.assertNotIn('data:image',stored)
        self.assertNotIn(url,json.dumps(self.provider.get('cap-fixture')))

    def test_planning_repair_keeps_feedback_separate_from_goal_and_contract(self):
        body=request(task='plan')
        body['messages'].append({'role':'user','content':'Correct the invalid typed parameter.'})
        thread,results=self.background(body,planning=True);self.wait_started()
        turn=next(params for method,params in self.provider.rpc_calls if method=='turn/start')
        data=json.loads(turn['input'][0]['text'])
        self.assertEqual(data['goal'],'Normalizar texto.')
        self.assertEqual(data['preparation_feedback'],['Correct the invalid typed parameter.'])
        self.finish();thread.join(10)
        self.assertNotIn('error',results,results)

    def test_source_echo_is_returned_only_in_memory_and_never_in_provider_journals(self):
        event=threading.Event()
        thread,results=self.background(request(task='plan'),planning=True,cancel_event=event)
        self.wait_started();self.finish('{"needs_input":"PRIVATE_OBSERVATION_SENTINEL"}');thread.join(10)
        self.assertNotIn('error',results,results)
        self.assertIn('PRIVATE_OBSERVATION_SENTINEL',results['result']['message']['content'])
        with self.provider.lock:
            stored=''.join(row[0] for row in self.provider.db.execute('SELECT body_json FROM connect_runs'))
            stored+=''.join(row[0] for row in self.provider.db.execute('SELECT event_json FROM connect_events'))
            self.assertEqual(self.provider.live['cap-fixture']['response'],'')
        self.assertNotIn('PRIVATE_OBSERVATION_SENTINEL',stored)
        self.assertNotIn('PRIVATE_OBSERVATION_SENTINEL',json.dumps(self.provider.history()))
        self.assertFalse(self.provider.get('cap-fixture')['response_retained'])

    def test_source_error_echo_is_not_retained_in_provider_state(self):
        thread,results=self.background(request(task='plan'),planning=True,cancel_event=threading.Event())
        self.wait_started()
        self.provider._notification({'method':'turn/completed','params':{'threadId':'thread-test',
            'turn':{'id':'turn-test','status':'failed','error':{'message':'PRIVATE_ERROR_SENTINEL'}}}})
        thread.join(10)
        self.assertIsInstance(results.get('error'),ProviderError)
        with self.provider.lock:
            self.assertNotIn('PRIVATE_ERROR_SENTINEL',json.dumps(self.provider.live['cap-fixture']['error']))
            self.assertNotIn('PRIVATE_ERROR_SENTINEL','\n'.join(self.provider.db.iterdump()))

    def test_invalid_images_and_source_cancellation_stop_before_dispatch(self):
        for changes in ({'images':['invalid'],'sensitivity':'approved_sensitive'},
                        {'images':['data:image/jpeg;base64,AA=='],'sensitivity':'approved_sensitive'},
                        {'images':['data:image/jpeg;base64,AA==']}, {'images':[True],'sensitivity':'approved_sensitive'}):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):self.provider.generate_plan(request(task='plan',**changes))
        event=threading.Event();event.set()
        with self.assertRaises(ProviderError):self.provider.generate_plan(request(task='plan'),cancel_event=event)
        self.assertEqual(self.provider.rpc_calls,[])
        event.clear()
        thread,results=self.background(request(task='plan'),planning=True,cancel_event=event)
        self.wait_started();event.set();thread.join(10)
        self.assertEqual(results['error'].code,'CANCELLED')
        self.assertTrue(self.provider.get('cap-fixture')['cancel_requested'])

    def assert_request_denied(self, method, params):
        thread, results = self.background(); self.wait_started()
        self.provider._server_request({'id': 99, 'method': method, 'params': {
            'threadId': 'thread-test', 'turnId': 'turn-test', **params}})
        thread.join(10)
        self.assertIsInstance(results.get('error'), ProviderError)
        self.assertEqual(results['error'].code, 'CAPABILITY_TOOLS_FORBIDDEN')
        self.assertEqual(self.dispatched, []); self.assertFalse(self.provider.approvals)
        reply = next(row for row in self.provider.writes if row.get('id') == 99)
        self.assertIn('error', reply)
        self.assertFalse(self.provider.get('cap-fixture')['inference_verified'])

    def test_dynamic_tools_are_denied_even_if_runtime_requests_one(self):
        self.assert_request_denied('item/tool/call', {'tool': 'axx_execute_action', 'arguments': {}})

    def test_native_shell_permission_and_other_server_requests_are_denied(self):
        self.assert_request_denied('item/commandExecution/requestApproval', {'command': 'read a local file'})

    def test_paid_implicit_provider_model_and_unbounded_requests_rejected_before_inference(self):
        for changes in ({'allow_paid': True}, {'model': ''}, {'provider_name': ''}, {'task': 'shell'},
                        {'deadline_ms': 70001}, {'deadline_ms': True},
                        {'messages': [{'role': 'user', 'content': 'act now'}]}):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                self.provider.generate_capability(request(**changes))
        self.assertEqual(self.provider.rpc_calls, [])

    def test_runtime_model_mismatch_has_no_turn_and_no_fallback(self):
        original = self.provider._request
        def rpc(method, params=None, timeout=20):
            answer = original(method, params, timeout)
            return dict(answer, model='different-model') if method == 'thread/start' else answer
        self.provider._request = rpc
        with self.assertRaises(ProviderError) as raised: self.provider.generate_capability(request())
        self.assertEqual(raised.exception.code, 'MODEL_MISMATCH')
        self.assertFalse(any(method == 'turn/start' for method, _ in self.provider.rpc_calls))

    def test_auth_and_included_usage_remain_mandatory(self):
        self.provider.authenticated = False
        with self.assertRaises(ProviderError) as raised: self.provider.generate_capability(request())
        self.assertEqual(raised.exception.code, 'AUTH_REQUIRED')
        self.assertFalse(any(method == 'turn/start' for method, _ in self.provider.rpc_calls))

    def test_generation_deadline_cancels_instead_of_changing_provider(self):
        before = time.monotonic()
        with self.assertRaises(ProviderError) as raised:
            self.provider.generate_capability(request(deadline_ms=50))
        self.assertEqual(raised.exception.code, 'DEADLINE_EXCEEDED')
        # Ignoring the 50 ms deadline would last the fixture's 20 s; admission alone can take 2 s on a loaded runner.
        self.assertLess(time.monotonic() - before, 10)
        self.assertTrue(self.provider.get('cap-fixture')['cancel_requested'])

    def test_capability_request_cannot_reuse_main_chat_or_change_duplicate_goal(self):
        self.provider.start({'request_id': 'cap-fixture', 'conversation_id': 'axx-main', 'model': 'gpt-6.1-sol',
                             'message': 'Contract and goal', 'purpose': 'capability'})
        run = self.wait_started()
        self.assertNotEqual(run['conversation_id'], 'axx-main')
        with self.assertRaises(ProviderError) as raised:
            self.provider.start({'request_id': 'cap-fixture', 'message': 'Changed goal', 'purpose': 'capability'})
        self.assertEqual(raised.exception.code, 'DUPLICATE_MISMATCH')


if __name__ == '__main__': unittest.main()
