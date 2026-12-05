"""Plan adapters are read-only and never authorize inference or infer billing."""
import json
from pathlib import Path
import tempfile
import time
import unittest
import subprocess
import sys
import os
import base64
from unittest.mock import patch
from contextlib import nullcontext

from backend.connect.subscriptions import statusline_snapshot, save_statusline, read_statusline, bridge_setup, claude_subscription, install_bridge, windows_statusline_command, _bridge_arguments, _legacy_windows_command
from backend.connect.tests.test_provider import ControlledProvider
from backend.connect.registry import tool_descriptors, validate
from backend.connect.mcp_server import LocalAxxClient
from backend.connect.session_transport import claude_executable
from backend.connect.session_transport import claude_usage


class SubscriptionTests(unittest.TestCase):
    def test_windows_command_has_no_embedded_cmd_quotes_and_encodes_unsafe_paths(self):
        self.assertEqual(windows_statusline_command(['C:\\Axx\\backend.exe','--status','plain']),r'C:/Axx/backend.exe --status plain')
        args=["C:\\Axx's folder\\backend.exe",'--state-dir','C:\\space & %USERPROFILE%\\state']
        command=windows_statusline_command(args)
        self.assertNotIn('"',command);self.assertNotIn('%USERPROFILE%',command)
        script=base64.b64decode(command.split()[-1]).decode('utf-16-le')
        self.assertIn("Axx''s folder",script);self.assertIn('%USERPROFILE%',script)
        for invalid in ([],[''],['bad\ncommand'],['bad\x00command']):
            with self.assertRaises(ValueError):windows_statusline_command(invalid)

    @unittest.skipUnless(os.name=='nt','Real cmd.exe bridge verification requires Windows')
    def test_real_cmd_receives_json_with_spaces_and_metacharacters_in_state_path(self):
        with tempfile.TemporaryDirectory(prefix='axx status & ') as directory:
            command=bridge_setup(directory,'antigravity')['configuration']['statusLine']['command']
            result=subprocess.run([os.environ['COMSPEC'],'/d','/c',command],input=json.dumps({'product':'antigravity','plan_tier':'Pro','quota':{'gemini-5h':{'remaining_fraction':.72}}}).encode('utf8'),capture_output=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stderr.decode('utf8',errors='replace'))
            report=read_statusline(directory,'antigravity');self.assertEqual(report['windows'][0]['remaining_percent'],72)
            self.assertEqual(report['windows'][0]['window_minutes'],300)

    @unittest.skipUnless(os.name=='nt','Migration concerns Windows command syntax')
    def test_owned_legacy_bridge_migrates_without_replacing_custom_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'settings.json'
            target.write_text(json.dumps({'theme':'dark','statusLine':{'type':'command','command':_legacy_windows_command(_bridge_arguments(directory,'antigravity')),'padding':2,'stack_with_default':True}}))
            result=install_bridge(directory,'antigravity',settings_path=target)
            self.assertTrue(result['migrated_legacy']);self.assertTrue(result['configured'])
            data=json.loads(target.read_text());self.assertEqual(data['theme'],'dark');self.assertEqual(data['statusLine']['padding'],2);self.assertTrue(data['statusLine']['stack_with_default'])
            self.assertEqual(data['statusLine']['command'],bridge_setup(directory,'antigravity')['configuration']['statusLine']['command'])
    def test_claude_unified_windows_report_actual_utilization_and_reset(self):
        result=claude_usage({'rate_limit_info':{'status':'allowed','unifiedWindows':{
            'five_hour':{'utilization':.24,'resetsAt':2000000000},'seven_day':{'utilization':.13,'resetsAt':2000500000}}}})
        self.assertEqual([x['remaining_percent'] for x in result['windows']],[76,87])
        self.assertEqual(result['windows'][0]['resets_at'],2000000000)
        self.assertNotIn('hours_remaining',result)
        for invalid in (True,float('nan'),-1,1.01,'0.5'):
            self.assertFalse(claude_usage({'rate_limit_info':{'utilization':invalid,'rateLimitType':'five_hour'}})['available'])

    def test_antigravity_amount_is_not_fabricated_into_percentage(self):
        with tempfile.TemporaryDirectory() as directory:
            save_statusline(directory,'antigravity',{'product':'antigravity','quota':{
                'ai-credits':{'remaining_amount':42,'reset_in_seconds':600,'disabled':True}}})
            result=read_statusline(directory,'antigravity');window=result['windows'][0]
            self.assertEqual(window['remaining_amount'],42)
            self.assertNotIn('remaining_percent',window)
            self.assertTrue(window['disabled']);self.assertFalse(result['stale'])
            self.assertAlmostEqual(window['resets_at'],result['checked_at']+600,places=3)
            with patch('backend.connect.subscriptions.time.time',return_value=result['checked_at']+601):
                result=read_statusline(directory,'antigravity')
            self.assertTrue(result['stale']);self.assertTrue(result['windows'][0]['expired'])
            self.assertEqual(result['windows'][0]['remaining_amount'],42)

    def test_claude_subscription_reads_latest_project_usage_without_statusline(self):
        with tempfile.TemporaryDirectory() as directory:
            provider=ControlledProvider(None,Path(directory)/'state.db',directory)
            try:
                snapshot=claude_usage({'rate_limits':{'five_hour':{'used_percentage':25}}})
                with provider.db: provider.db.execute("INSERT OR REPLACE INTO connect_settings VALUES ('claude_session_usage',?)",(json.dumps(snapshot),))
                with patch('backend.connect.subscriptions.claude_subscription',return_value={'connection':'connected','provider':'claude','plan':'Pro'}):
                    result=provider.subscription_status('claude')
                self.assertEqual(result['plan'],'Pro');self.assertEqual(result['windows'][0]['remaining_percent'],75)
                self.assertEqual(result['reason'],'')
                self.assertFalse(result['stale'])
            finally:provider.close()

    def test_explicit_bridge_setup_preserves_other_settings_and_never_overwrites_a_hook(self):
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'settings.json'
            target.write_text(json.dumps({'theme':'dark','permissions':{'deny':['Bash']}}))
            result=install_bridge(directory,'claude',settings_path=target)
            self.assertTrue(result['configured'])
            data=json.loads(target.read_text())
            self.assertEqual(data['permissions'],{'deny':['Bash']})
            self.assertEqual(data['theme'],'dark')
            self.assertTrue(install_bridge(directory,'claude',settings_path=target)['configured'])
            original=json.dumps({'statusLine':{'type':'command','command':'my-existing-status'}})
            target.write_text(original)
            self.assertTrue(install_bridge(directory,'claude',settings_path=target)['conflict'])
            self.assertEqual(target.read_text(),original)

    def test_invalid_settings_are_never_replaced_by_bridge_setup(self):
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'settings.json';target.write_text('{invalid')
            with self.assertRaises(ValueError): install_bridge(directory,'antigravity',settings_path=target)
            self.assertEqual(target.read_text(),'{invalid')

    def test_antigravity_transport_status_does_not_fabricate_plan_or_quota(self):
        with tempfile.TemporaryDirectory() as directory:
            provider=ControlledProvider(None,Path(directory)/'state.db',directory)
            try:
                with patch.object(provider,'desktop_sessions',return_value={'available':True,'sessions':[]}) as sessions:
                    ordinary=provider.subscription_status('antigravity')
                    sessions.assert_not_called()
                    self.assertEqual(ordinary['connection'], 'unknown')
                    result=provider.subscription_status('antigravity', refresh=True)
                    sessions.assert_called_once()
                self.assertEqual(result['connection'],'reachable')
                self.assertIsNone(result['plan']);self.assertFalse(result['available'])
            finally: provider.close()

    def test_official_user_cli_discovery_with_minimal_path(self):
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory)/'.local'/'bin'/'claude.exe'
            binary.parent.mkdir(parents=True); binary.write_bytes(b'discovery-only fixture; never executed')
            with patch('backend.connect.session_transport.shutil.which', return_value=None), patch('backend.connect.session_transport.Path.home', return_value=Path(directory)):
                self.assertEqual(claude_executable(), str(binary.resolve()))

    def test_antigravity_official_statusline_projection_is_minimal(self):
        result = statusline_snapshot('antigravity', {'product': 'antigravity', 'plan_tier': 'Pro',
            'email': 'private', 'transcript_path': 'private', 'api_key': 'private',
            'quota': {'gemini-weekly': {'remaining_fraction': .72, 'reset_time': '2026-12-01T00:00:00Z'}}})
        self.assertEqual(result['plan'], 'Pro')
        self.assertEqual(result['windows'][0]['remaining_percent'], 72)
        self.assertEqual(result['verification'], 'client_report')
        self.assertNotIn('private', json.dumps(result))
        self.assertNotIn('hours_remaining', result)

    def test_invalid_fraction_is_not_a_quota(self):
        for fraction in (True, float('nan'), float('inf'), -1, 1.01, '0.5', None):
            result = statusline_snapshot('antigravity', {'product': 'antigravity', 'quota': {'weekly': {'remaining_fraction': fraction}}})
            self.assertFalse(result['available'])
        with self.assertRaises(ValueError): statusline_snapshot('antigravity', {'product': 'other'})

    def test_atomic_snapshot_roundtrip_and_freshness(self):
        with tempfile.TemporaryDirectory() as directory:
            payload = {'product': 'antigravity', 'plan_tier': 'Ultra', 'quota': {'weekly': {'remaining_fraction': .4}}}
            save_statusline(directory, 'antigravity', payload)
            self.assertFalse(read_statusline(directory, 'antigravity')['stale'])
            with patch('backend.connect.subscriptions.time.time', return_value=time.time() + 360):
                self.assertTrue(read_statusline(directory, 'antigravity')['stale'])
            self.assertEqual(list(Path(directory).glob('*.tmp')), [])
            Path(directory, 'antigravity.json').write_text('{partial', encoding='utf-8')
            self.assertIsNone(read_statusline(directory, 'antigravity'))

    def test_claude_rate_limit_warning_is_not_balance(self):
        result = statusline_snapshot('claude', {'rate_limit_info': {'status': 'allowed'}})
        self.assertFalse(result['available'])
        result = statusline_snapshot('claude', {'rate_limits': {'five_hour': {'used_percentage': 25}}})
        self.assertEqual(result['windows'][0]['remaining_percent'], 75)

    def test_claude_missing_cli_is_unknown(self):
        with patch('backend.connect.subscriptions.claude_executable', return_value=None):
            result = claude_subscription()
        self.assertIsNone(result['plan'])
        self.assertFalse(result['available'])

    def test_setup_is_configuration_only_and_cwd_independent(self):
        with tempfile.TemporaryDirectory() as directory:
            result = bridge_setup(directory, 'antigravity')
            self.assertIn('subscription-statusline.py', result['configuration']['statusLine']['command'])
            self.assertFalse(result['configured'])
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_source_statusline_entrypoint_works_outside_repository(self):
        script = Path(__file__).resolve().parents[3] / 'scripts' / 'subscription-statusline.py'
        with tempfile.TemporaryDirectory() as directory:
            completed = subprocess.run([sys.executable, str(script), 'antigravity', '--state-dir', directory],
                input=json.dumps({'product': 'antigravity', 'plan_tier': 'Pro', 'email': 'private@example.invalid',
                                  'quota': {'weekly': {'remaining_fraction': .6}}}),
                text=True, capture_output=True, cwd=directory, timeout=10)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertNotIn('private', completed.stdout)
            self.assertEqual(read_statusline(directory, 'antigravity')['plan'], 'Pro')

    def test_codex_metadata_and_cache_never_start_turns(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = ControlledProvider(None, Path(directory) / 'state.db', directory)
            try:
                first = provider.subscription_status('codex')
                second = provider.subscription_status('codex')
                self.assertEqual(first, second)
                self.assertEqual(first['connection'], 'connected')
                self.assertNotIn('email', json.dumps(first))
                self.assertFalse(any(method == 'turn/start' for method, *_ in provider.rpc_calls))
                # Explicit refresh clears cached entry
                refreshed = provider.subscription_status('codex', refresh=True)
                self.assertEqual(refreshed['connection'], 'connected')
                provider.disconnect()
                self.assertEqual(provider.subscription_status('codex')['connection'], 'disconnected')
            finally: provider.close()

    def test_mcp_tools_are_bounded_and_read_only(self):
        descriptors = {tool['name']: tool for tool in tool_descriptors()}
        tool = descriptors['axx_subscription_status']
        validate(tool['inputSchema'], {'provider': 'claude'})
        with self.assertRaises(ValueError): validate(tool['inputSchema'], {'provider': 'other'})
        self.assertTrue(tool['annotations']['readOnlyHint'])

    def test_mcp_routes_subscription_tools_as_get_not_actions(self):
        class Client(LocalAxxClient):
            def _descriptor(self): return {'instance_id': 'fixture'}
            def _request(self, descriptor, method, route, body=None):
                self.last = (method, route)
                return {'instance_id': 'fixture'} if route.endswith('/status') else {'provider': 'claude'}
        client = Client()
        self.assertEqual(client.invoke('axx_subscription_status', {'provider': 'claude'}), {'provider': 'claude'})
        self.assertEqual(client.last, ('GET', '/axx-api/connect/subscriptions?provider=claude'))
        client.invoke('axx_subscription_bridge', {'provider': 'claude'})
        self.assertEqual(client.last, ('GET', '/axx-api/connect/subscriptions/setup?provider=claude'))

    def test_provider_dynamic_tools_have_real_read_handlers(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = ControlledProvider(None, Path(directory) / 'state.db', directory)
            try:
                with patch.object(provider, 'admission_guard', return_value=nullcontext):
                    result = provider._dispatch('axx_subscription_bridge', {'provider': 'antigravity'}, {}, 'read')
                self.assertFalse(result['configured'])
                self.assertIn('statusLine', result['configuration'])
            finally: provider.close()


if __name__ == '__main__': unittest.main()
