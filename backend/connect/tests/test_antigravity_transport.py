"""Offline protocol limits, URI normalization and no automatic external tool grants."""
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from backend.connect.antigravity_transport import ACP,local_cwd,sessions,run


class TransportTests(unittest.TestCase):
    def test_windows_uri_paths_and_remote_authorities(self):
        self.assertEqual(local_cwd('/C:/Work/My Project'),'C:/Work/My Project')
        self.assertEqual(local_cwd('file:///C:/Work/My%20Project'),'C:/Work/My Project')
        self.assertIsNone(local_cwd('file://untrusted-server/private'))
        self.assertIsNone(local_cwd('bad\0path'))

    def test_only_existing_projects_are_selectable(self):
        with tempfile.TemporaryDirectory() as d,patch('backend.connect.antigravity_transport.executable',return_value='agy.exe'),patch('backend.connect.antigravity_transport.ACP') as factory:
            factory.return_value.rpc.return_value={'sessions':[{'sessionId':'same','cwd':Path(d).as_uri(),'title':'Project'},{'sessionId':'missing','cwd':d+'/missing'}]}
            result=sessions()
            self.assertTrue(result['available']);self.assertEqual([s['id'] for s in result['sessions']],['same'])
            factory.return_value.close.assert_called_once()

    def test_other_session_is_rejected_before_prompt(self):
        with patch('backend.connect.antigravity_transport.ACP') as factory:
            factory.return_value.rpc.return_value={'sessionId':'other'}
            with self.assertRaisesRegex(RuntimeError,'otra conversación'):
                run({'session_id':'requested','cwd':'.'},'Prompt',threading.Event(),time.monotonic()+10,lambda text:None)
            self.assertEqual(factory.return_value.rpc.call_count,1)
            self.assertEqual(factory.return_value.rpc.call_args.args[0],'session/resume')

    def test_large_metadata_and_permission_request_are_bounded_without_grants(self):
        class Process:
            def __init__(self,*args,**kwargs):
                self.stdin=io.BytesIO();self.stderr=io.BytesIO()
                self.stdout=io.BytesIO((json.dumps({'jsonrpc':'2.0','id':'permission','method':'session/request_permission','params':{}})+'\n'+json.dumps({'jsonrpc':'2.0','id':1,'result':{'metadata':'x'*600000}})+'\n').encode())
            def poll(self):return 0
            def wait(self,timeout=None):return 0
        with patch('backend.connect.antigravity_transport.executable',return_value='agy.exe'),patch('backend.connect.antigravity_transport.subprocess.Popen',Process):
            client=ACP()
            try:
                result=client.rpc('initialize',{})
                self.assertEqual(len(result['metadata']),600000)
                messages=[json.loads(row) for row in client.process.stdin.getvalue().splitlines()]
                self.assertEqual(messages[-1]['result']['outcome']['outcome'],'cancelled')
            finally:client.close()


if __name__=='__main__':unittest.main()
