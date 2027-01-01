import queue
import threading
import time
import unittest
from unittest.mock import patch
from backend.connect.codex_project import run


class CodexProjectTests(unittest.TestCase):
    def test_native_tools_use_the_selected_session_and_one_explicit_decision(self):
        clients=[];reviews=[]
        class Client:
            def __init__(self,**kwargs):self.kwargs=kwargs;self.messages=queue.Queue();self.sent=[];clients.append(self)
            def rpc(self,method,params,notify=None):
                if method=='initialize':return{}
                if method=='thread/resume':
                    self.resume=params;return{'thread':{'id':'selected'},'modelProvider':'openai','model':'gpt-6.1-sol'}
                self.turn=params
                self.messages.put({'id':7,'method':'item/commandExecution/requestApproval','params':{'threadId':'selected','turnId':'turn-1','command':'pwd'}})
                self.messages.put({'method':'item/agentMessage/delta','params':{'threadId':'selected','turnId':'turn-1','delta':'Done'}})
                self.messages.put({'method':'turn/completed','params':{'threadId':'selected','turn':{'id':'turn-1','status':'completed'}}})
                return{'turn':{'id':'turn-1'}}
            def write(self,value):self.sent.append(value)
            def close(self):self.closed=True
        with patch('backend.connect.codex_project.ACP',Client),patch('backend.connect.provider.select_codex',return_value=('codex.exe','0.178.0')):
            answer=run({'cwd':'.','session_id':'selected','expected_model':'gpt-6.1-sol'},'Run pwd',threading.Event(),time.monotonic()+3,lambda _:None,lambda name,data:reviews.append(data) or True,{}, {})
        self.assertEqual(answer,'Done');client=clients[0]
        self.assertEqual(client.resume['threadId'],'selected');self.assertEqual(client.turn['sandboxPolicy'],{'type':'readOnly','networkAccess':False})
        self.assertEqual(client.turn['approvalsReviewer'],'user');self.assertEqual(client.turn['serviceTier'],'default')
        self.assertIn('features.code_mode_host=true',client.kwargs['_command'])
        self.assertEqual(len(reviews),1);self.assertEqual(client.sent[-1],{'id':7,'result':{'decision':'accept'}});self.assertTrue(client.closed)

    def test_model_mismatch_stops_before_the_prompt(self):
        class Client:
            def __init__(self,**kwargs):self.calls=[]
            def rpc(self,method,params,notify=None):
                if method=='initialize':return{}
                return{'thread':{'id':'selected'},'modelProvider':'other','model':'different'}
            def write(self,value):pass
            def close(self):pass
        with patch('backend.connect.codex_project.ACP',Client),patch('backend.connect.provider.select_codex',return_value=('codex.exe','0.178.0')):
            with self.assertRaisesRegex(RuntimeError,'modelo y proveedor'):
                run({'cwd':'.','session_id':'selected','expected_model':'gpt-6.1-sol'},'Do not send',threading.Event(),time.monotonic()+3,lambda _:None,lambda *_:True,{}, {})


class ProjectRuntimeAdmissionTests(unittest.TestCase):
    def test_project_worker_refuses_an_unverified_runtime(self):
        from backend.connect import codex_project
        from backend.connect.provider import ProviderError
        refused = ProviderError('VERSION_MISMATCH', 'unverified')
        with patch('backend.connect.provider.select_codex', side_effect=refused), \
                patch('backend.connect.codex_project.ACP') as client:
            with self.assertRaises(ProviderError):
                codex_project.run({'session_id': 's', 'cwd': '.', 'expected_model': 'm'}, 'hi', None, 0,
                                  lambda d: None, lambda *a: False, {}, {})
            client.assert_not_called()
