"""Hermetic read-only profile preflight tests; never open the real state.db.

Run: python -m unittest scripts.test_final_acceptance_readiness -v
"""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from scripts import final_acceptance_readiness as readiness


class ProfileReadinessTests(unittest.TestCase):
    NOW = 1_800_000_000.0

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root / 'Axx' / 'state.db'
        self.db.parent.mkdir()
        self.env = patch.dict(os.environ, {'LOCALAPPDATA': str(self.root)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.clock = patch.object(readiness.time, 'time', return_value=self.NOW)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def seed(self, status='SAVED', accepted_at=None, acceptance_ref=None, limits=None):
        template = next(p for p in readiness.authz.builtin_profiles() if p['profile_id'] == 'personal')
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('DROP TABLE IF EXISTS axx_authorization_profiles')
            con.execute('''CREATE TABLE axx_authorization_profiles (
                profile_id TEXT PRIMARY KEY, name TEXT, status TEXT,
                accepted_at REAL, acceptance_ref TEXT, limits_json TEXT,
                revision INTEGER, principal_id TEXT, preset TEXT, initiative TEXT,
                scope_json TEXT, rules_json TEXT, created_at REAL, updated_at REAL, source TEXT)''')
            con.execute('INSERT INTO axx_authorization_profiles VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        ('personal', 'PERSONAL', status, accepted_at, acceptance_ref,
                         json.dumps(limits if limits is not None else {
                             'ax_connect_reserve_percent': 30, 'auto_purchase_credits': False}), 1,
                         'owner', template['preset'], template['initiative'],
                         json.dumps(template['scope']), json.dumps(template['rules']),
                         self.NOW - 120, self.NOW - 60, 'builtin'))

    def alter(self, **fields):
        with closing(sqlite3.connect(self.db)) as con, con:
            for key, value in fields.items():
                con.execute(f'UPDATE axx_authorization_profiles SET {key}=?', (value,))

    def read(self):
        before = self.db.read_bytes() if self.db.exists() else None
        statements, connections = [], []
        connect = sqlite3.connect

        def traced_connect(*args, **kwargs):
            self.assertIn('?mode=ro', args[0])
            self.assertTrue(kwargs['uri'])
            con = connect(*args, **kwargs)
            con.set_trace_callback(statements.append)
            connections.append(con)
            return con

        with patch.object(readiness.sqlite3, 'connect', side_effect=traced_connect):
            profile = readiness.read_real_profile()
        self.assertEqual(before, self.db.read_bytes() if self.db.exists() else None)
        self.assertTrue(all(s.split()[0] in ('BEGIN', 'PRAGMA', 'SELECT') for s in statements))
        for con in connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                con.execute('SELECT 1')
        return profile

    def test_saved_pending_remains_ready_and_pending(self):
        self.seed()
        profile = self.read()
        self.assertTrue(profile['status_saved'])
        self.assertTrue(profile['pending_owner_acceptance'])
        self.assertFalse(profile['acceptance_metadata_valid'])
        self.assertEqual(profile['preservation_state'], 'SAVED_PENDING_OWNER_ACCEPTANCE')
        self.assertEqual(readiness.profile_preservation_gate(profile), 'READY')

    def test_active_with_explicit_acceptance_metadata_is_preserved(self):
        self.seed('ACTIVE', self.NOW - 60, 'owner-ui-activate')
        profile = self.read()
        self.assertFalse(profile['status_saved'])
        self.assertFalse(profile['pending_owner_acceptance'])
        self.assertTrue(profile['acceptance_metadata_valid'])
        self.assertEqual(profile['preservation_state'], 'ACTIVE_ACCEPTED_METADATA')
        self.assertFalse(profile['execution_authorized_by_preflight'])
        self.assertEqual(readiness.profile_preservation_gate(profile), 'READY')

    def test_active_missing_or_inconsistent_acceptance_is_blocked(self):
        for stamp, ref in [(None, None), (None, 'owner-ui'), (self.NOW - 1, None),
                           (self.NOW - 1, ''), (self.NOW - 1, ' owner-ui '),
                           (self.NOW - 1, '<script>'), (self.NOW - 1, 'a' * 81),
                           ('invalid', 'owner-ui'), (0, 'owner-ui'), (-1, 'owner-ui'),
                           (float('inf'), 'owner-ui'), (self.NOW + 60, 'owner-ui')]:
            with self.subTest(stamp=stamp, ref=ref):
                self.seed('ACTIVE', stamp, ref)
                profile = self.read()
                self.assertFalse(profile['acceptance_metadata_valid'])
                self.assertEqual(readiness.profile_preservation_gate(profile), 'BLOCKED_PROFILE_STATE')

    def test_paused_history_with_cleared_or_retained_ref_never_resumes(self):
        for ref in (None, 'owner-ui-activate'):
            with self.subTest(ref=ref):
                self.seed('PAUSED', self.NOW - 60, ref)
                profile = self.read()
                self.assertEqual(profile['preservation_state'], 'PAUSED_ACCEPTANCE_HISTORY')
                self.assertTrue(profile['requires_owner_resume'])
                self.assertFalse(profile['execution_authorized_by_preflight'])
                self.assertEqual(readiness.profile_preservation_gate(profile), 'READY')

    def test_paused_without_history_or_with_corrupt_ref_is_ambiguous(self):
        for stamp, ref in ((None, None), (self.NOW - 1, 'bad ref'), (0, None)):
            with self.subTest(stamp=stamp, ref=ref):
                self.seed('PAUSED', stamp, ref)
                self.assertEqual(readiness.profile_preservation_gate(self.read()), 'BLOCKED_PROFILE_STATE')

    def test_ambiguous_saved_history_and_unsupported_status_block(self):
        # Switching away can retain acceptance history in SAVED; no assumption
        # that it is currently authorized or newly pending is safe here.
        for status, stamp, ref in [('SAVED', self.NOW - 1, 'owner-ui'),
                                   ('REVOKED', self.NOW - 1, 'owner-ui'),
                                   ('active', self.NOW - 1, 'owner-ui')]:
            with self.subTest(status=status):
                self.seed(status, stamp, ref)
                self.assertEqual(readiness.profile_preservation_gate(self.read()), 'BLOCKED_PROFILE_STATE')

    def test_cap_drift_blocks_every_preservable_state(self):
        for status, stamp, ref in [('SAVED', None, None), ('ACTIVE', self.NOW - 1, 'owner-ui'),
                                   ('PAUSED', self.NOW - 1, None)]:
            for limits in ({}, {'ax_connect_reserve_percent': 0, 'auto_purchase_credits': False},
                           {'ax_connect_reserve_percent': '30', 'auto_purchase_credits': False},
                           {'ax_connect_reserve_percent': 30, 'auto_purchase_credits': True},
                           {'ax_connect_reserve_percent': 30, 'auto_purchase_credits': 0}):
                with self.subTest(status=status, limits=limits):
                    self.seed(status, stamp, ref, limits)
                    self.assertEqual(readiness.profile_preservation_gate(self.read()), 'BLOCKED_PROFILE_STATE')

    def test_malformed_limits_block_without_writes(self):
        for limits_json in ('[]', 'null', 'broken'):
            with self.subTest(limits_json=limits_json):
                self.seed()
                with closing(sqlite3.connect(self.db)) as con, con:
                    con.execute('UPDATE axx_authorization_profiles SET limits_json=?', (limits_json,))
                profile = self.read()
                self.assertIn('error', profile)
                self.assertEqual(readiness.profile_preservation_gate(profile), 'BLOCKED_PROFILE_STATE')

    def test_missing_db_table_columns_and_row_fail_closed(self):
        self.assertFalse(self.read()['exists'])
        self.seed()
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('DELETE FROM axx_authorization_profiles')
        self.assertIn('error', self.read())
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('DROP TABLE axx_authorization_profiles')
            con.execute('CREATE TABLE axx_authorization_profiles(profile_id TEXT, status TEXT)')
        self.assertIn('error', self.read())
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('DROP TABLE axx_authorization_profiles')
        self.assertIn('error', self.read())

    def test_connection_error_fails_closed(self):
        self.seed()
        before = self.db.read_bytes()
        with patch.object(readiness.sqlite3, 'connect', side_effect=sqlite3.OperationalError('denied')):
            profile = readiness.read_real_profile()
        self.assertIn('error', profile)
        self.assertEqual(readiness.profile_preservation_gate(profile), 'BLOCKED_PROFILE_STATE')
        self.assertEqual(before, self.db.read_bytes())

    def test_policy_identity_revision_scope_and_rules_fail_closed(self):
        for fields in ({'principal_id': 'other'}, {'profile_id': 'oficina'},
                       {'revision': -1}, {'revision': 0}, {'revision': 1.5}, {'revision': None},
                       {'preset': 'P7'}, {'initiative': 'I99'},
                       {'scope_json': 'null'}, {'scope_json': 'broken'}, {'scope_json': '{}'},
                       {'scope_json': json.dumps({'all_apps': True, 'exclusions': []})},
                       {'rules_json': '[]'}, {'rules_json': 'null'}, {'rules_json': 'broken'},
                       {'rules_json': json.dumps([{'effect': '*', 'category': 'ALLOW_PERSISTENT'}])},
                       {'rules_json': json.dumps([{'effect': 'delete', 'category': 'ALLOW_SCOPED'}])}):
            with self.subTest(fields=fields):
                self.seed('ACTIVE', self.NOW - 60, 'owner-ui-activate')
                self.alter(**fields)
                profile = self.read()
                self.assertIn('error', profile)
                self.assertEqual(readiness.profile_preservation_gate(profile), 'BLOCKED_PROFILE_STATE')

    def test_validity_uses_scope_minutes_not_descriptive_limits(self):
        for elapsed, ready in ((30, True), (60, False), (61, False)):
            with self.subTest(elapsed=elapsed):
                self.seed('ACTIVE', self.NOW - elapsed, 'owner-ui-activate')
                scope = next(p for p in readiness.authz.builtin_profiles()
                             if p['profile_id'] == 'personal')['scope']
                scope['duration'] = {'minutes': 1}
                self.alter(scope_json=json.dumps(scope))
                profile = self.read()
                self.assertEqual(profile['scope_expired'], not ready)
                self.assertEqual(profile['profile_eligible_for_broker_admission'], ready)
                self.assertEqual(readiness.profile_preservation_gate(profile),
                                 'READY' if ready else 'BLOCKED_PROFILE_STATE')
        self.seed('ACTIVE', self.NOW - 100000, 'owner-ui-activate')
        profile = self.read()
        self.assertIsNone(profile['scope_deadline_at'])
        self.assertFalse(profile['scope_expired'])
        self.assertEqual(readiness.profile_preservation_gate(profile), 'READY')

    def test_policy_narrowing_is_preserved_without_fabricating_grant(self):
        self.seed('ACTIVE', self.NOW - 1, 'owner-ui-activate')
        scope = next(p for p in readiness.authz.builtin_profiles()
                     if p['profile_id'] == 'personal')['scope']
        scope.update(app=['notepad'], all_apps=False)
        self.alter(scope_json=json.dumps(scope), revision=3, name='Renamed by owner')
        profile = self.read()
        self.assertTrue(profile['policy_valid'])
        self.assertEqual(profile['principal_id'], 'owner')
        self.assertEqual(profile['revision'], 3)
        self.assertTrue(profile['profile_eligible_for_broker_admission'])
        self.assertIn('NOT_VERIFIED', profile['grant_validity'])
        self.assertFalse(profile['execution_authorized_by_preflight'])
        self.assertEqual(readiness.profile_preservation_gate(profile), 'READY')

    def test_main_retains_legacy_gate_and_reports_active_state(self):
        self.seed('ACTIVE', self.NOW - 1, 'owner-ui-activate')
        for name in ('windows-security-preflight.ps1', 'install-verified-windows.ps1'):
            path = self.root / 'scripts' / name
            path.parent.mkdir(exist_ok=True)
            path.touch()
        output = self.root / 'report.json'
        before = self.db.read_bytes()
        with patch.object(readiness, 'ROOT', self.root), \
             patch.object(readiness, 'git_state', return_value={'tree_clean': True}), \
             patch.object(readiness, 'companion_gate', return_value={'result': 'PASS'}), \
             patch.object(readiness, 'defender_state', return_value={
                 'protection_active': True, 'active_axx_or_bearfoos_threats': 0}), \
             patch.object(readiness, 'authenticode', return_value={'valid': False}), \
             patch.object(readiness, 'run', return_value={'exit_code': 0}), \
             patch('sys.argv', ['preflight', '--output', str(output), '--require-ready']), \
             patch('builtins.print'):
            self.assertEqual(readiness.main(), 1)
        report = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual(report['gates']['personal_profile_preserved_saved'], 'READY')
        self.assertEqual(report['real_profile']['preservation_state'], 'ACTIVE_ACCEPTED_METADATA')
        self.assertFalse(report['ready_for_install_acceptance'])
        self.assertIn('installer_authenticode_valid', report['blocked_by'])
        self.assertIn('microsoft_or_owner_resolution', report['blocked_by'])
        self.assertEqual(before, self.db.read_bytes())


if __name__ == '__main__':
    unittest.main()
