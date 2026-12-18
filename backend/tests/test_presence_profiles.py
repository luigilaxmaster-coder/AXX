"""Owner policy profiles (AXX LIVE — PERSONAL): explicit acceptance, never auto-granted."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend import authorization as authz
from backend.permission_broker import UnifiedPermissionBroker


class PolicyProfileTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / 'state.db'
        self.broker = UnifiedPermissionBroker(str(self.path))
        self.addCleanup(self.broker.close)

    def reopen(self) -> UnifiedPermissionBroker:
        other = UnifiedPermissionBroker(str(self.path))
        self.addCleanup(other.close)
        return other

    def personal(self, broker=None):
        return (broker or self.broker).public_profiles()

    def activate(self, profile_id='personal', ref='owner-ui-activate'):
        return self.broker.activate_profile(profile_id, owner_confirmed=True, acceptance_ref=ref)

    def enable_personal(self, conversation_id='c', level=None):
        body = {'profile_id': 'personal', 'owner_confirmed': True, 'scope': 'desktop',
                'auto_window': False, 'live_context': False, 'duration_minutes': 60}
        if level is not None:
            body['level'] = level
        return self.broker.authorize_level(conversation_id, body)

    # ------------------------------------------------------------------
    # Built-in personal profile
    # ------------------------------------------------------------------
    def test_personal_profile_is_seeded_saved_and_grants_nothing(self):
        data = self.personal()
        self.assertIsNone(data['active_profile'])
        personal = next(p for p in data['profiles'] if p['profile_id'] == 'personal')
        self.assertEqual(personal['name'], 'AXX LIVE — PERSONAL')
        self.assertEqual(personal['preset'], 'P6')
        self.assertEqual(personal['initiative'], 'I2')
        self.assertEqual(personal['status'], 'SAVED')
        self.assertFalse(personal['accepted'])
        self.assertTrue(personal['requires_owner_acceptance'])
        self.assertIsNone(personal['accepted_at'])
        self.assertTrue(personal['scope']['all_apps'])
        excluded = [e for e in personal['scope']['exclusions'] if isinstance(e, dict)]
        self.assertTrue(any('1password' in (e.get('app') or []) for e in excluded), excluded)
        self.assertTrue(any('keepass' in (e.get('app') or []) for e in excluded), excluded)
        rules = {r['effect']: r['category'] for r in personal['rules']}
        self.assertEqual(rules['navigate'], 'ALLOW_SCOPED')
        self.assertEqual(rules['input'], 'ALLOW_SCOPED')
        self.assertEqual(rules['observe'], 'ALLOW_SCOPED')
        self.assertEqual(rules['external_communication'], 'ASK_EACH')
        self.assertEqual(rules['publish'], 'ASK_EACH')
        self.assertEqual(rules['delete'], 'ASK_EACH')
        self.assertEqual(rules['system'], 'ASK_EACH')
        self.assertEqual(rules['purchase'], 'DENY')
        self.assertEqual(rules['security'], 'DENY')
        self.assertEqual(personal['limits']['ax_connect_reserve_percent'], 30)
        self.assertFalse(personal['limits']['auto_purchase_credits'])
        self.assertTrue(personal['limits']['require_owner_acceptance'])
        # The saved profile never grants permissions by itself.
        denied = self.broker.evaluate('c', {'effect': 'navigate', 'identity': {'app': 'chrome'}})
        self.assertEqual(denied['decision'], 'DENY')
        # Other built-in profiles are available but not active.
        ids = {p['profile_id'] for p in data['profiles']}
        self.assertTrue({'personal', 'oficina', 'programacion', 'arquitectura',
                         'investigacion', 'presentacion', 'privado'} <= ids)

    def test_activation_requires_explicit_owner_confirmation(self):
        gen0 = self.broker.policy_store.audit_entries(limit=1)
        for bad in (False, None, 'yes', 1):
            with self.assertRaises(authz.AuthorizationError):
                self.broker.activate_profile('personal', owner_confirmed=bad)  # type: ignore[arg-type]
        with self.assertRaises(authz.AuthorizationError):
            self.broker.activate_profile('personal', owner_confirmed=False, acceptance_ref='owner-ui')
        self.assertIsNone(self.personal()['active_profile'])
        before = self.broker._db.execute('SELECT value FROM axx_permission_generation WHERE singleton=1').fetchone()[0]
        profile = self.activate(ref='owner-ui-confirm')
        self.assertEqual(profile['status'], 'ACTIVE')
        self.assertEqual(profile['acceptance_ref'], 'owner-ui-confirm')
        self.assertIsInstance(profile['accepted_at'], float)
        after = self.broker._db.execute('SELECT value FROM axx_permission_generation WHERE singleton=1').fetchone()[0]
        self.assertGreater(after, before)
        audit = self.broker.policy_store.audit_entries(limit=5)
        self.assertTrue(any(e['reason_code'] == 'OWNER_ACCEPTED_POLICY' for e in audit))
        # Still no conversation permission after mere activation.
        self.assertEqual(self.broker.evaluate('c', {'effect': 'navigate', 'identity': {'app': 'chrome'}})['decision'], 'DENY')
        self.assertIsNone(self.broker.status('c')['profile_id'])
        _ = gen0

    def test_unknown_profile_and_invalid_ids_are_rejected(self):
        with self.assertRaises(authz.AuthorizationError):
            self.broker.activate_profile('does-not-exist', owner_confirmed=True)
        with self.assertRaises(authz.AuthorizationError):
            self.broker.get_profile('../personal')
        with self.assertRaises(authz.AuthorizationError):
            self.broker.activate_profile('../personal', owner_confirmed=True)
        # Acceptance references are sanitized, never trusted as markup or paths.
        profile = self.broker.activate_profile('personal', owner_confirmed=True,
                                               acceptance_ref='owner ui/<script>')
        self.assertNotIn('<', profile['acceptance_ref'])
        self.assertNotIn(' ', profile['acceptance_ref'])

    # ------------------------------------------------------------------
    # Applying an accepted profile to a conversation
    # ------------------------------------------------------------------
    def test_profile_authorization_requires_acceptance_and_owner_confirmation(self):
        with self.assertRaises(authz.AuthorizationError):
            self.broker.authorize_level('c', {'profile_id': 'personal', 'owner_confirmed': True})
        self.activate()
        for bad in (False, None, 'true'):
            with self.assertRaises(authz.AuthorizationError):
                self.broker.authorize_level('c', {'profile_id': 'personal', 'owner_confirmed': bad,
                                                  'duration_minutes': 30})
        self.assertFalse(self.broker.status('c')['active'])
        status = self.enable_personal()
        self.assertEqual(status['level'], 'P6')
        self.assertEqual(status['profile_id'], 'personal')
        self.assertEqual(status['initiative'], 'I2')
        self.assertTrue(status['active'])
        scope = status['scope']
        self.assertIn('1password', scope['excluded_apps'])
        self.assertIn('keepass', scope['excluded_apps'])
        self.assertIn('1password', (scope.get('dimensions') or {}).get('exclusions')[0].get('app', []))

    def test_personal_profile_allows_routine_and_keeps_high_impact_ceilings(self):
        self.activate()
        self.enable_personal()
        allow = lambda effect, identity: self.broker.evaluate(
            'c', {'effect': effect, 'identity': identity})
        for effect in ('observe', 'read', 'navigate', 'input', 'local_state'):
            decided = allow(effect, {'app': 'chrome'})
            self.assertEqual(decided['decision'], 'ALLOW', (effect, decided))
        for effect in ('external_communication', 'publish'):
            decided = allow(effect, {'destination': 'test.example'})
            self.assertEqual(decided['decision'], 'ASK', (effect, decided))
            self.assertEqual(decided['category'], 'ASK_EACH')
        decided = allow('delete', {'resource': 'C:/tmp/file.txt'})
        self.assertEqual(decided['decision'], 'ASK', decided)
        self.assertEqual(decided['category'], 'ASK_EACH')
        decided = allow('system', {'app': 'powershell', 'command': 'powershell Get-Date'})
        self.assertEqual(decided['decision'], 'ASK', decided)
        self.assertEqual(decided['category'], 'ASK_EACH')
        decided = allow('purchase', {'destination': 'store.example'})
        self.assertEqual(decided['decision'], 'DENY', decided)
        decided = allow('security', {'app': 'windows-security'})
        self.assertEqual(decided['decision'], 'DENY', decided)
        # Excluded credential managers are denied even with all apps in scope.
        for app in ('1password', 'KeePassXC', 'Chrome'):
            expected = 'DENY' if app != 'Chrome' else 'ALLOW'
            decided = allow('navigate', {'app': app})
            self.assertEqual(decided['decision'], expected, (app, decided))
        # A consequential request without structured identity must re-observe.
        missing = self.broker.evaluate('c', {'effect': 'input'})
        self.assertEqual(missing['decision'], 'REQUIRE_REOBSERVATION', missing)
        # A broad user ALLOW cannot lift the profile's confirmation ceiling on publish.
        self.broker.add_policy({'effect': 'publish', 'category': 'ALLOW_SCOPED',
                                'scope': {'destination': ['test.example']}})
        still_ask = allow('publish', {'destination': 'test.example'})
        self.assertEqual(still_ask['decision'], 'ASK', still_ask)
        self.assertEqual(still_ask['category'], 'ASK_EACH')
        # A user DENY still wins over the profile ALLOW.
        self.broker.add_policy({'effect': 'navigate', 'category': 'DENY', 'scope': {'app': ['chrome']}})
        self.assertEqual(allow('navigate', {'app': 'chrome'})['decision'], 'DENY')
        self.assertEqual(allow('navigate', {'app': 'notepad'})['decision'], 'ALLOW')

    def test_profile_choice_overrides_requested_level_when_applied(self):
        self.activate()
        # Client cannot downgrade the accepted preset when applying the profile.
        status = self.enable_personal(level='P0')
        self.assertEqual(status['level'], 'P6')
        # Hard denies and self-grant remain absolute under the profile.
        hard = self.broker.evaluate('c', {'effect': 'security', 'identity': {'app': 'x'},
                                          'action_id': 'permission.self_grant'})
        self.assertEqual(hard['decision'], 'DENY')
        self.assertTrue(hard.get('hard_deny'))

    def test_profile_state_persists_across_restarts(self):
        self.activate(ref='owner-ui-persist')
        self.enable_personal()
        other = self.reopen()
        data = self.personal(other)
        self.assertEqual(data['active_profile']['profile_id'], 'personal')
        self.assertEqual(data['active_profile']['acceptance_ref'], 'owner-ui-persist')
        status = other.status('c')
        self.assertEqual(status['level'], 'P6')
        self.assertEqual(status['profile_id'], 'personal')
        allowed = other.evaluate('c', {'effect': 'navigate', 'identity': {'app': 'chrome'}})
        self.assertEqual(allowed['decision'], 'ALLOW', allowed)

    # ------------------------------------------------------------------
    # Editing, switching, global stop and resume
    # ------------------------------------------------------------------
    def test_saving_an_active_profile_invalidates_its_acceptance(self):
        self.activate()
        self.enable_personal()
        saved = self.broker.save_profile('personal', {'initiative': 'I1'})
        self.assertEqual(saved['status'], 'SAVED')
        self.assertEqual(saved['initiative'], 'I1')
        self.assertEqual(saved['revision'], 2)
        self.assertIsNone(saved['accepted_at'])
        self.assertFalse(saved['accepted'])
        decided = self.broker.evaluate('c', {'effect': 'navigate', 'identity': {'app': 'chrome'}})
        self.assertEqual(decided['decision'], 'DENY')
        self.assertEqual(decided['reason_code'], 'PROFILE_NOT_ACTIVE')
        # Saving cannot grant status or change protected limits.
        with self.assertRaises(authz.AuthorizationError):
            self.broker.save_profile('personal', {'status': 'ACTIVE'})
        with self.assertRaises(authz.AuthorizationError):
            self.broker.save_profile('personal', {'auto_grant': True})
        with self.assertRaises(authz.AuthorizationError):
            self.broker.save_profile('personal', {'rules': [{'effect': '*', 'category': 'ALLOW_PERSISTENT'}]})
        with self.assertRaises(authz.AuthorizationError):
            self.broker.save_profile('personal', {'rules': [{'effect': 'delete', 'category': 'DENY'},
                                                            {'effect': 'delete', 'category': 'DENY'}]})
        resaved = self.broker.save_profile('personal', {
            'limits': {'ax_connect_reserve_percent': 0, 'auto_purchase_credits': True}})
        self.assertEqual(resaved['limits']['ax_connect_reserve_percent'], 30)
        self.assertFalse(resaved['limits']['auto_purchase_credits'])

    def test_switching_profiles_keeps_a_single_active_profile(self):
        self.activate()
        other = self.activate('oficina', ref='owner-ui-oficina')
        self.assertEqual(other['profile_id'], 'oficina')
        data = self.personal()
        self.assertEqual(data['active_profile']['profile_id'], 'oficina')
        statuses = {p['profile_id']: p['status'] for p in data['profiles']}
        self.assertEqual(statuses['personal'], 'SAVED')
        self.assertEqual(statuses['oficina'], 'ACTIVE')
        self.assertEqual(self.broker.evaluate('c', {'effect': 'navigate', 'identity': {'app': 'chrome'}})['decision'], 'DENY')

    def test_global_stop_pauses_profile_and_resume_requires_owner(self):
        self.activate()
        self.enable_personal()
        stopped = self.broker.revoke_all()
        self.assertTrue(stopped['revoked'])
        self.assertEqual(stopped['paused_profiles'], 1)
        self.assertIsNone(self.personal()['active_profile'])
        paused = next(p for p in self.personal()['profiles'] if p['profile_id'] == 'personal')
        self.assertEqual(paused['status'], 'PAUSED')
        self.assertEqual(self.broker.evaluate('c', {'effect': 'navigate', 'identity': {'app': 'chrome'}})['decision'], 'DENY')
        with self.assertRaises(authz.AuthorizationError):
            self.enable_personal()
        with self.assertRaises(authz.AuthorizationError):
            self.broker.resume_profile('personal', owner_confirmed=False)
        resumed = self.broker.resume_profile('personal', owner_confirmed=True)
        self.assertEqual(resumed['status'], 'ACTIVE')
        self.assertEqual(resumed['acceptance_ref'], 'owner-resume')
        # Resuming the profile alone still does not re-grant the conversation.
        self.assertEqual(self.broker.evaluate('c', {'effect': 'navigate', 'identity': {'app': 'chrome'}})['decision'], 'DENY')
        status = self.enable_personal()
        self.assertEqual(status['level'], 'P6')
        self.assertEqual(self.broker.evaluate('c', {'effect': 'navigate', 'identity': {'app': 'chrome'}})['decision'], 'ALLOW')

    def test_pause_active_profile_helper(self):
        self.assertEqual(self.broker.pause_active_profile(), 0)
        self.activate()
        self.assertEqual(self.broker.pause_active_profile(), 1)
        self.assertEqual(self.broker.pause_active_profile(), 0)
        with self.assertRaises(authz.AuthorizationError):
            self.broker.resume_profile('oficina', owner_confirmed=True)

    def test_authorization_center_exposes_profiles_and_effective_profile(self):
        center = self.broker.authorization_center('c')
        self.assertIn('profiles', center)
        self.assertIsNone(center['active_profile'])
        self.activate()
        self.enable_personal()
        center = self.broker.authorization_center('c')
        self.assertEqual(center['active_profile']['profile_id'], 'personal')
        self.assertEqual(center['effective']['level'], 'P6')
        self.assertEqual(center['effective']['profile_id'], 'personal')
        self.assertEqual(center['effective']['initiative'], 'I2')


if __name__ == '__main__':
    unittest.main()
