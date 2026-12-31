"""G3 admission contract. Only temporary databases and inert tools are used."""
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from backend import authorization as authz
from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.permission_broker import UnifiedPermissionBroker


class PresenceAuthorizationTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / 'state.db'
        self.broker = UnifiedPermissionBroker(str(self.path))
        self.addCleanup(self.broker.close)
        self.req = {'effect': 'navigate', 'identity': {'app': 'chrome'}}
        self.enable()

    def enable(self, level='P3', **options):
        return self.broker.authorize_level('c', {'level': level, 'auto_window': False,
                                                 'live_context': False, **options})

    def test_level_ceiling_denials_and_revocation_beat_specific_rules(self):
        self.broker.add_policy({'effect': 'navigate', 'category': 'ALLOW_SCOPED',
                                'scope': {'app': ['chrome']}})
        for level, result in [('P0', 'DENY'), ('P1', 'DENY'), ('P2', 'ASK')]:
            self.enable(level)
            self.assertEqual(self.broker.evaluate('c', self.req)['decision'], result)
            self.assertEqual(self.broker.tool_command_mode('c'), 'ask')
        self.enable()
        self.assertEqual(self.broker.evaluate('c', self.req)['decision'], 'ALLOW')
        self.broker.revoke_all()
        self.assertEqual(self.broker.evaluate('c', self.req)['decision'], 'DENY')
        self.enable()
        self.broker.add_policy({'effect': 'navigate', 'category': 'DENY'})
        self.assertEqual(self.broker.evaluate('c', self.req)['decision'], 'DENY')
        for command in ('axx.desktop.open_app', 'axx.desktop.installed_app', 'axx.app.open'):
            self.assertFalse(self.broker.authorize_command('c', command, {'application': 'chrome'})[0])

    def test_missing_actor_and_excluded_targets(self):
        self.enable(excluded_apps=['chrome'])
        self.assertEqual(self.broker.evaluate('c', self.req)['decision'], 'DENY')
        self.assertFalse(self.broker.authorize_command('c', 'axx.desktop.open_app', {})[0])
        for dimension in ('user', 'device'):
            self.enable(dimensions={dimension: ['owner']})
            self.assertEqual(self.broker.evaluate('c', self.req)['decision'], 'DENY')

    def test_one_authorization_covers_only_the_accepted_workspace_space_and_act(self):
        self.enable('P3', dimensions={
            'project': ['workspace-alpha'], 'space': ['space-alpha'], 'act': ['FORGE']})
        trusted_target = {
            'workspace_id': 'workspace-alpha', 'space_id': 'space-alpha', 'act_id': 'FORGE'}
        allowed, reason = self.broker.authorize_command(
            'c', 'axx.desktop.media_key', {'key': 'VolumeUp', 'repeat': 1},
            target_identity=trusted_target)
        self.assertTrue(allowed, reason)
        allowed, reason = self.broker.authorize_command(
            'c', 'axx.desktop.installed_app', {'app_id': 'chrome'},
            target_identity=trusted_target)
        self.assertTrue(allowed, reason)

        for target in (
                {'workspace_id': 'workspace-beta', 'space_id': 'space-alpha', 'act_id': 'FORGE'},
                {'workspace_id': 'workspace-alpha', 'space_id': 'space-beta', 'act_id': 'FORGE'},
                {'workspace_id': 'workspace-alpha', 'space_id': 'space-alpha', 'act_id': 'SCOUT'},
                {'workspace_id': 'workspace-alpha', 'space_id': 'space-alpha'}):
            with self.subTest(target=target):
                allowed, reason = self.broker.authorize_command(
                    'c', 'axx.desktop.media_key', {'key': 'VolumeUp', 'repeat': 1},
                    target_identity=target)
                self.assertFalse(allowed, reason)

        # Model-controlled inputs cannot substitute for trusted actor context.
        allowed, _ = self.broker.authorize_command(
            'c', 'axx.desktop.media_key',
            {'key': 'VolumeUp', 'repeat': 1, 'workspace_id': 'workspace-alpha',
             'space_id': 'space-alpha', 'act_id': 'FORGE'})
        self.assertFalse(allowed)

        # Broad mission scope still does not cover sensitive system effects.
        request = self.broker._command_request(
            'axx.desktop.power', {'action': 'shutdown'}, 'system', trusted_target)
        self.assertEqual(self.broker.evaluate('c', request)['decision'], 'ASK')

    def test_p6_needs_explicit_impact_scope_and_known_usage(self):
        self.enable('P6')
        self.broker.add_policy({'effect': '*', 'category': 'ALLOW_PERSISTENT'})
        for effect in ('purchase', 'publish', 'security', 'system', 'external_communication', 'delete'):
            self.assertEqual(self.broker.evaluate('c', dict(self.req, effect=effect))['decision'], 'ASK')
        request = {'effect': 'purchase', 'identity': {'destination': 'test.example'}}
        self.broker.add_policy({'effect': 'purchase', 'category': 'ALLOW_SCOPED',
                                'scope': {'destination': ['test.example'], 'budget': {'usd': 1}}})
        self.assertEqual(self.broker.evaluate('c', request)['decision'], 'ASK')
        self.assertEqual(self.broker.evaluate('c', dict(request, usage={'usd': 2}))['decision'], 'ASK')
        self.assertEqual(self.broker.evaluate('c', dict(request, usage={'usd': 1}))['decision'], 'ALLOW')

    def test_no_observation_and_global_stop(self):
        computer = Mock()
        computer.status.return_value = {'active': False}
        self.broker.authorize_level('c', {'level': 'P3', 'observe': False, 'auto_window': False},
                                    computer_use=computer, connect_id='pc')
        computer.begin.assert_not_called()
        self.assertEqual(self.broker.evaluate('c', {'effect': 'observe'})['decision'], 'DENY')
        self.assertTrue(self.broker.revoke_all(computer_use=computer)['revoked'])
        computer.close.assert_called_once()
        computer.close.side_effect = ValueError('unavailable')
        self.assertFalse(self.broker.revoke_all(computer_use=computer)['revoked'])

    def test_live_session_boundaries_and_ticket_limit(self):
        with self.assertRaises(authz.AuthorizationError):
            self.broker.add_grant({'duration_minutes': 721}, conversation_id='c')
        for sid in (None, 'one', 'two'):
            self.broker.add_grant({'effect': 'navigate', 'live_session_id': sid}, conversation_id='c')
        def active(sid):
            return {g['live_session_id'] for g in self.broker.policy_store.active_grants(
                conversation_id='c', live_session_id=sid)}
        self.assertEqual(active(None), {None})
        self.assertEqual(active('two'), {None, 'two'})
        self.assertEqual(self.broker.revoke_session_grants('one'), 1)
        self.assertEqual(active('two'), {None, 'two'})
        self.assertEqual(active('one'), {None})

    def test_preview_does_not_consume_and_concurrent_admissions_claim_once(self):
        self.enable('P4')
        request = {'effect': 'publish', 'identity': {'destination': 'test.example'}}
        self.broker.add_grant({'effect': 'publish', 'one_use': True,
                               'scope': {'destination': ['test.example']}}, conversation_id='c')
        preview = self.broker.evaluate('c', request)
        self.assertEqual(preview['decision'], 'ALLOW')
        self.assertNotIn('grant_consumed', preview)
        other = UnifiedPermissionBroker(str(self.path))
        self.addCleanup(other.close)
        with ThreadPoolExecutor(max_workers=2) as workers:
            decisions = list(workers.map(lambda b: b.admit(
                'c', request, expected_generation=preview['permission_generation'])['decision'],
                (self.broker, other)))
        self.assertCountEqual(decisions, ['ALLOW', 'ASK'])

    def test_claim_and_journal_rollback_together(self):
        self.broker.add_grant({'effect': 'navigate', 'one_use': True, 'live_session_id': 'one'},
                              conversation_id='c')
        validate = self.broker.command_admission('c', 'axx.app.open', {'application': 'chrome'},
                                                  live_session_id='one')
        db = sqlite3.connect(str(self.path))
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE')
        validate(db)
        self.assertTrue(db.in_transaction)
        self.assertEqual(db.execute('SELECT used_count FROM axx_authorization_grants').fetchone()[0], 1)
        db.rollback()
        self.assertEqual(db.execute('SELECT used_count FROM axx_authorization_grants').fetchone()[0], 0)

    def test_executor_refuses_after_pause_and_resume_even_with_identical_scope(self):
        executor = ActionExecutor(self.path, self.path.parent / 'artifacts')
        self.addCleanup(executor.close)
        commands = CommandService(executor)
        self.addCleanup(commands.close)
        inputs = {'key': 'VolumeUp', 'repeat': 2}
        command = 'axx.desktop.media_key'
        prepared = commands.prepare(command, inputs, 'text', conversation_id='c', command_mode='auto_safe')
        self.assertEqual(prepared['state'], 'prepared')
        validate = self.broker.command_admission('c', command, inputs)
        self.broker.pause('c')
        self.broker.resume('c')
        tool = Mock()
        tool.verify_preconditions.return_value = (True, '')
        with patch('backend.actions.executor.get_tool', return_value=tool):
            result = commands.execute(prepared['operation_id'], approved=False, _validate_admission=validate)
        self.assertEqual(result['dispatch_status'], 'not_attempted')
        self.assertTrue(result['evidence']['admission_denied'])
        tool.execute_admitted.assert_not_called()
        tool.execute.assert_not_called()

    def test_executor_refuses_after_mission_revocation_before_dispatch(self):
        executor = ActionExecutor(self.path, self.path.parent / 'artifacts')
        self.addCleanup(executor.close)
        commands = CommandService(executor)
        self.addCleanup(commands.close)
        inputs = {'key': 'VolumeUp', 'repeat': 1}
        command = 'axx.desktop.media_key'
        prepared = commands.prepare(command, inputs, 'text', conversation_id='c', command_mode='auto_safe')
        self.assertEqual(prepared['state'], 'prepared')
        validate = self.broker.command_admission('c', command, inputs)
        self.broker.revoke('c')
        tool = Mock()
        tool.verify_preconditions.return_value = (True, '')
        with patch('backend.actions.executor.get_tool', return_value=tool):
            result = commands.execute(prepared['operation_id'], approved=False, _validate_admission=validate)
        self.assertEqual(result['dispatch_status'], 'not_attempted')
        self.assertTrue(result['evidence']['admission_denied'])
        tool.execute_admitted.assert_not_called()
        tool.execute.assert_not_called()

    def test_local_file_and_content_reads_map_to_read_effect_without_target_identity(self):
        self.enable('P3')
        for command, risk in (('axx.file.find', 'local_file_read'),
                              ('axx.desktop.window.read', 'local_content_read')):
            request = self.broker._command_request(command, {}, risk, None)
            self.assertEqual(request['effect'], 'read', request)
            decided = self.broker.evaluate('c', request)
            self.assertEqual(decided['decision'], 'ALLOW', (command, decided))

    def test_audit_drops_speech_and_bad_policy_cannot_widen_scope(self):
        self.broker.evaluate('c', dict(self.req, clause='PRIVATE_MARKER'))
        self.assertNotIn('PRIVATE_MARKER', str(self.broker.policy_store.audit_entries()))
        self.broker.add_policy({'effect': 'navigate', 'category': 'ALLOW_SCOPED'})
        with self.broker._db:
            self.broker._db.execute("UPDATE axx_authorization_policies SET scope_json='invalid'")
        self.assertEqual(self.broker.evaluate('c', self.req)['decision'], 'DENY')
