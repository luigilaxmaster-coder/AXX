import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from backend.connect.tests.test_provider import ControlledProvider
from backend.connect.provider import ProviderError


class ProjectPermissionTests(unittest.TestCase):
    def test_cancel_before_admission_survives_restart_and_blocks_late_dispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            database=Path(directory)/'state.db';provider=ControlledProvider(None,database,directory)
            try:
                result=provider.cancel('pending-before-post',prevent_late_admission=True)
                self.assertEqual(result['state'],'cancelled');self.assertFalse(result['admitted'])
            finally:provider.close()
            provider=ControlledProvider(None,database,directory)
            try:
                with self.assertRaises(ProviderError) as failure:
                    provider.start({'request_id':'pending-before-post','conversation_id':'direct','model':'gpt-6.1-sol','message':'Do not dispatch'})
                self.assertEqual(failure.exception.code,'CANCELLED');self.assertEqual(provider.rpc_calls,[])
                with self.assertRaises(ProviderError) as legacy:provider.cancel('legacy-unknown')
                self.assertEqual(legacy.exception.code,'NOT_FOUND')
            finally:provider.close()
    def test_project_permission_requires_one_explicit_decision_and_never_changes_codex_login(self):
        with tempfile.TemporaryDirectory() as directory:
            provider=ControlledProvider(None,Path(directory)/'state.db',directory)
            provider.local_enabled=False
            approved=[]
            def transport(target,message,cancel,deadline,emit,permission,usage_update=None):
                approved.append(permission('Bash',{'command':'pwd'}));return 'approved' if approved[-1] else 'denied'
            try:
                with patch('backend.connect.session_transport.claude_sessions',return_value={'sessions':[{'id':'test-project','project':directory}]}),patch('backend.connect.claude_project.run',side_effect=transport):
                    provider.start_desktop_session({'provider':'claude','session_id':'test-project','request_id':'project-review','message':'Run pwd','mode':'project','deadline_seconds':60})
                    for _ in range(100):
                        run=provider.get('project-review')
                        if run['pending_approvals']:break
                        time.sleep(.01)
                    self.assertEqual(approved,[])
                    detail=run['approval_details'][0];self.assertTrue(detail['can_accept']);self.assertIn('pwd',detail['description'])
                    provider.approve('project-review',detail['approval_id'],'accept')
                    for _ in range(100):
                        run=provider.get('project-review')
                        if run['state']=='completed':break
                        time.sleep(.01)
                    self.assertEqual(approved,[True]);self.assertEqual(run['response'],'approved');self.assertFalse(provider.local_enabled)
                    with self.assertRaises(ProviderError):provider.approve('project-review',detail['approval_id'],'accept')
            finally:provider.close()

    def test_official_claude_project_transport_asks_and_scrubs_api_environment(self):
        from claude_agent_sdk import ResultMessage, RateLimitEvent, RateLimitInfo
        from backend.connect.claude_project import run
        captured=[]
        class Client:
            def __init__(self,options):self.options=options;captured.append(options)
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            async def query(self,message,session_id):self.session_id=session_id
            async def receive_response(self):
                yield RateLimitEvent(RateLimitInfo(status='allowed',raw={'status':'allowed','rateLimitType':'five_hour','utilization':.25}),uuid='event',session_id=self.session_id)
                result=await self.options.can_use_tool('Bash',{'command':'pwd'},None)
                if result.behavior!='allow':raise RuntimeError('Denied')
                yield ResultMessage(subtype='success',duration_ms=1,duration_api_ms=1,is_error=False,num_turns=1,session_id=self.session_id,result='Done')
        usage=[]
        with patch('backend.connect.claude_project.claude_executable',return_value='claude.exe'),patch('claude_agent_sdk.ClaudeSDKClient',Client),patch.dict('os.environ',{'ANTHROPIC_API_KEY':'sensitive-route-not-used'}):
            answer=run({'cwd':'.','session_id':'selected'},'Run pwd',threading.Event(),time.monotonic()+5,lambda _:None,lambda name,data:True,usage_update=usage.append)
        self.assertEqual(usage[0]['windows'][0]['remaining_percent'],75)
        self.assertEqual(answer,'Done');options=captured[0]
        self.assertEqual(options.resume,'selected');self.assertEqual(options.permission_mode,'default')
        self.assertEqual(options.allowed_tools,[]);self.assertEqual(options.setting_sources,[])
        self.assertIn('no-chrome',options.extra_args)
        self.assertEqual(options.env['ANTHROPIC_API_KEY'],'');self.assertIn('"ask": ["*"]',options.settings)

    def test_unknown_mode_is_rejected_before_any_provider_call(self):
        with tempfile.TemporaryDirectory() as directory:
            provider=ControlledProvider(None,Path(directory)/'state.db',directory)
            try:
                with self.assertRaises(ProviderError):provider.start_desktop_session({'provider':'claude','session_id':'a','request_id':'a','message':'x','mode':'bypass'})
                self.assertEqual(provider.rpc_calls,[])
            finally:provider.close()
