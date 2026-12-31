"""Independent authority regressions with temporary SQLite and no host effects."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backend import authorization as authz
from backend.live.presence import PresenceCoordinator
from backend.permission_broker import UnifiedPermissionBroker


class IndependentAuthorityTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / 'state.db'
        self.broker = UnifiedPermissionBroker(str(self.path))
        self.addCleanup(self.broker.close)

    def enable(self, conversation='c', *, computer_use=None, sentinel=None, connect_id=None, **options):
        return self.broker.authorize_level(conversation, {
            'profile_id': 'personal', 'owner_confirmed': True, 'scope': 'desktop',
            'all_apps': True, 'auto_window': False, 'live_context': False,
            'persistent': True, **options,
        }, computer_use=computer_use, sentinel=sentinel, connect_id=connect_id)

    def activate(self, patch=None):
        if patch:
            self.broker.save_profile('personal', patch)
        return self.broker.activate_profile('personal', owner_confirmed=True,
                                            acceptance_ref='independent-inert-test')

    def request(self, **identity):
        return {'effect': 'navigate', 'identity': {'app': 'chrome', **identity}}

    def test_owner_profile_positive_selectors_are_binding_at_admission(self):
        self.activate({'scope': {'app': ['chrome'], 'device': ['owned-device']}})
        self.enable()
        outside = self.request(app='edge', device='owned-device')
        missing = self.request()
        inside = self.request(device='owned-device')
        self.assertEqual(self.broker.evaluate('c', inside)['decision'], 'ALLOW')
        for request in (outside, missing):
            with self.subTest(request=request):
                self.assertEqual(self.broker.evaluate('c', request)['decision'], 'DENY')
                self.assertEqual(self.broker.admit('c', request)['decision'], 'DENY')

    def test_profile_budget_and_count_need_known_usage(self):
        self.activate({'scope': {'budget': {'actions': 2}, 'duration': {'max_actions': 2}}})
        self.enable()
        request = self.request()
        self.assertEqual(self.broker.evaluate('c', request)['decision'], 'DENY')
        request.update(usage={'actions': 1}, actions_taken=1)
        self.assertEqual(self.broker.evaluate('c', request)['decision'], 'ALLOW')
        request.update(actions_taken=2)
        self.assertEqual(self.broker.admit('c', request)['decision'], 'DENY')

    def test_profile_duration_is_absolute_and_renewal_does_not_extend_it(self):
        accepted = self.activate({'scope': {'duration': {'minutes': 1}}})
        self.enable()
        with patch('backend.permission_broker.time.time', return_value=accepted['accepted_at'] + 30):
            self.broker.renew_profile_grant('c', 'personal')
            self.assertEqual(self.broker.admit('c', self.request())['decision'], 'ALLOW')
        with patch('backend.permission_broker.time.time', return_value=accepted['accepted_at'] + 61):
            self.assertEqual(self.broker.admit('c', self.request())['decision'], 'DENY')
            with self.assertRaises(authz.AuthorizationError):
                self.broker.renew_profile_grant('c', 'personal')

    def test_subordinate_grants_bind_exact_window_and_reject_uncovered_capture(self):
        self.activate({'scope': {'app': ['chrome'], 'duration': {'minutes': 1}}})
        cu, sentinel = Mock(), Mock()
        cu.status.return_value = {'active': False}
        sentinel.status.return_value = {'active': False}
        target = {'window_id': 100, 'pid': 200, 'process_name': 'chrome.exe',
                  'app_key': 'chrome', 'process_started': 10}
        resolver = 'backend.permission_broker.auto_window.resolve_window'
        with patch(resolver, return_value={'status': 'FOUND', 'window': target}):
            self.enable(auto_window=True, live_context=True, computer_use=cu,
                        sentinel=sentinel, connect_id='connect-c')
        self.assertEqual(cu.begin.call_args.kwargs['scope'], 'window')
        self.assertEqual(cu.begin.call_args.args[1:3], (100, 200))
        self.assertLessEqual(cu.begin.call_args.kwargs['ttl_seconds'], 60)
        self.assertEqual(sentinel.begin.call_args.args[0]['window_id'], 100)
        target.update(app_key='edge', process_name='msedge.exe')
        cu.reset_mock()
        sentinel.reset_mock()
        with patch(resolver, return_value={'status': 'FOUND', 'window': target}):
            self.enable(auto_window=True, live_context=True, computer_use=cu,
                        sentinel=sentinel, connect_id='connect-c')
            result = self.broker.ensure_live_context('c', sentinel=sentinel)
        cu.begin.assert_not_called()
        sentinel.begin.assert_not_called()
        self.assertEqual(result['status'], 'DENIED')

    def test_scope_not_enforceable_by_subordinate_cannot_become_desktop_grant(self):
        self.activate({'scope': {'device': ['owned-device']}})
        cu, sentinel = Mock(), Mock()
        cu.status.return_value = {'active': False}
        sentinel.status.return_value = {'active': False}
        self.enable(auto_window=True, live_context=True, computer_use=cu,
                    sentinel=sentinel, connect_id='connect-c')
        cu.begin.assert_not_called()
        sentinel.begin.assert_not_called()

    def test_reaccepting_lower_level_cannot_revive_previous_p6_delegation(self):
        self.activate()
        self.enable()
        self.assertTrue(self.broker.allows('c', 'input'))
        self.activate({'preset': 'P1'})
        # Evaluate before status performs its compatibility cleanup.
        self.assertEqual(self.broker.evaluate('c', self.request())['decision'], 'DENY')
        self.assertFalse(self.broker.allows('c', 'input'))
        self.assertFalse(self.broker.status('c')['active'])

    def test_reaccepting_same_level_revision_requires_new_conversation_grant(self):
        self.activate()
        self.enable()
        self.activate({'scope': {'app': ['chrome']}})
        with self.assertRaises(authz.AuthorizationError):
            self.broker.renew_profile_grant('c', 'personal')
        self.assertEqual(self.broker.admit('c', self.request())['decision'], 'DENY')
        self.enable()
        self.assertEqual(self.broker.admit('c', self.request())['decision'], 'ALLOW')

    def test_repeated_p6_routine_and_restart_renewal_need_no_new_acceptance(self):
        accepted = self.activate()
        self.enable()
        for _ in range(3):
            self.assertEqual(self.broker.admit('c', self.request())['decision'], 'ALLOW')
            self.assertTrue(self.broker.authorize_command(
                'c', 'axx.desktop.installed_app', {'app_id': 'chrome'})[0])
        other = UnifiedPermissionBroker(str(self.path))
        self.addCleanup(other.close)
        renewed = other.renew_profile_grant('c', 'personal')
        self.assertFalse(renewed['requires_owner_dialog'])
        self.assertTrue(renewed['persistent'])
        self.assertEqual(other.get_profile('personal')['accepted_at'], accepted['accepted_at'])
        self.assertEqual(other.admit('c', self.request())['decision'], 'ALLOW')

    def test_switching_the_active_profile_invalidates_the_previous_profile_grant(self):
        self.activate()
        self.enable()
        self.assertEqual(self.broker.admit('c', self.request())['decision'], 'ALLOW')
        other = next(profile['profile_id'] for profile in self.broker.public_profiles()['profiles']
                     if profile['profile_id'] != 'personal')
        self.broker.activate_profile(other, owner_confirmed=True,
                                     acceptance_ref='independent-inert-test')
        self.assertEqual(self.broker.get_profile(other)['status'], 'ACTIVE')
        # The conversation still carries the grant issued for the earlier profile.
        self.assertEqual(self.broker.evaluate('c', self.request())['decision'], 'DENY')
        self.assertEqual(self.broker.admit('c', self.request())['decision'], 'DENY')
        self.assertFalse(self.broker.allows('c', 'input'))
        self.assertFalse(self.broker.authorize_command(
            'c', 'axx.desktop.installed_app', {'app_id': 'chrome'})[0])

    def test_global_stop_then_resume_never_restores_the_old_conversation_grant(self):
        self.activate()
        self.enable()
        self.broker.revoke_all()
        self.assertFalse(self.broker.authorize_command(
            'c', 'axx.desktop.installed_app', {'app_id': 'chrome'})[0])
        resumed = self.broker.resume_profile('personal', owner_confirmed=True)
        self.assertEqual(self.broker.get_profile('personal')['status'], 'ACTIVE')
        self.assertFalse(self.broker.status('c')['active'])
        self.assertEqual(self.broker.admit('c', self.request())['decision'], 'DENY')

    def test_revocation_invalidates_queued_admission_without_dispatch(self):
        self.activate()
        self.enable()
        callback = self.broker.command_admission(
            'c', 'axx.desktop.installed_app', {'app_id': 'chrome'})
        self.broker.revoke_all()
        with self.assertRaises(PermissionError), self.broker._db:
            self.broker._db.execute('BEGIN IMMEDIATE')
            callback(self.broker._db)


class IndependentPresenceAuthorityTests(unittest.TestCase):

    def setUp(self):
        self.presence = PresenceCoordinator()
        self.addCleanup(self.presence.close)

    def test_initiative_cannot_claim_allow_without_authorization(self):
        session = self.presence.start_session(
            conversation_id='c', live_session_id='live-c', level='P6', initiative_level='I4')
        decision = self.presence.evaluate_initiative(
            session['presence_session_id'], {'effect': 'act', 'risk': 'low'})
        self.assertIn(decision['decision'], ('ASK', 'DENY'))

    def test_failed_holdout_cannot_be_promoted_by_boolean(self):
        key = next(f'procedure-{i}' for i in range(100)
                   if not self.presence._holdout(f'procedure-{i}'))
        for _ in range(2):
            observed = self.presence.observe_learning(
                item_key=key, kind='procedure', payload={'command': 'inert-test'},
                validation={'passed': True, 'holdout_ok': False})
        self.assertFalse(observed['active_eligible'])
        result = self.presence.promote_learning(key, holdout_passed=True)
        self.assertFalse(result['promoted'])


if __name__ == '__main__':
    unittest.main()
