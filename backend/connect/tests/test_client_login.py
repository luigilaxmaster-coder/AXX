import unittest
from unittest.mock import patch,MagicMock
from backend.connect import client_login


class ClientLoginTests(unittest.TestCase):
    def setUp(self):
        with client_login._lock: client_login._attempts.clear()

    def test_discovery_and_status_do_not_start_authentication(self):
        with patch.object(client_login.subprocess,'Popen') as spawn:
            self.assertEqual(client_login.status('claude')['state'],'idle')
            spawn.assert_not_called()
        with self.assertRaises(ValueError):client_login.start('other')

    def test_explicit_claude_login_uses_subscription_and_never_logs_output(self):
        tasks=[]
        class Thread:
            def __init__(self,**kwargs):tasks.append(kwargs['target'])
            def start(self):pass
        process=MagicMock();process.wait.return_value=0;process.poll.return_value=0
        with patch.object(client_login,'claude_executable',return_value='C:/official/claude.exe'),patch.object(client_login.threading,'Thread',Thread),patch.object(client_login.subprocess,'Popen',return_value=process) as spawn:
            first=client_login.start('claude');self.assertEqual(first['state'],'authenticating')
            client_login.start('claude');self.assertEqual(len(tasks),1)
            spawn.assert_not_called();tasks[0]()
            args,kwargs=spawn.call_args
            self.assertEqual(args[0],['C:/official/claude.exe','auth','login','--claudeai'])
            self.assertFalse(kwargs['shell']);self.assertEqual(kwargs['stdout'],client_login.subprocess.DEVNULL)
            self.assertEqual(client_login.status('claude')['state'],'completed')

    def test_antigravity_uses_advertised_personal_oauth_not_api_keys(self):
        tasks=[]
        class Thread:
            def __init__(self,**kwargs):tasks.append(kwargs['target'])
            def start(self):pass
        client=MagicMock();client.initialize.return_value={'authMethods':[{'id':'oauth-personal'}]}
        with patch('backend.connect.antigravity_transport.executable',return_value='agy.exe'),patch('backend.connect.antigravity_transport.ACP',return_value=client),patch.object(client_login.threading,'Thread',Thread):
            client_login.start('antigravity');tasks[0]()
        client.rpc.assert_called_once_with('authenticate',{'methodId':'oauth-personal'})
        client.close.assert_called_once();self.assertEqual(client_login.status('antigravity')['state'],'completed')
