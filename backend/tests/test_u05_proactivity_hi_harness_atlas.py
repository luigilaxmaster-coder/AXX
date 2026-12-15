"""Focused U05 tests: Hi Harness signal batching/cooldown/quiet hours, persistent goals, Atlas Needs You & Rolodex."""
from __future__ import annotations

import unittest

from backend.agents.anticipation_m15 import ProactiveCoordinator


class U05ProactivityHiHarnessAtlasTests(unittest.TestCase):
    def setUp(self):
        self.coord = ProactiveCoordinator(':memory:')

    def tearDown(self):
        self.coord.close()

    def test_untrusted_signal_cannot_grant_or_move_resources(self):
        action = self.coord.evaluate_signal_batch([{'key':'x', 'utility':1, 'requires_approval':False,
            'grant_active':True}], profile='Full')[0]
        self.assertEqual(action['action'], 'PREPARE')
        self.assertFalse(action['permission_granted_by_decision'])
        with self.assertRaises(ValueError):
            self.coord.evaluate_signal_batch([{'utility':1}, {'utility':float('nan')}])
        self.assertEqual(self.coord.list_needs_you(), [])
        self.coord.upsert_goal(title='Keep', scope='b', goal_id='x')
        self.coord.upsert_rolodex_entry(name='Keep', relation='local', scope='b', entity_id='c')
        with self.assertRaises(PermissionError):
            self.coord.upsert_goal(title='Other', scope='a', goal_id='x')
        with self.assertRaises(PermissionError):
            self.coord.upsert_rolodex_entry(name='Other', relation='local', scope='a', entity_id='c')

    def test_scopes_with_delimiters_and_wildcards_remain_isolated(self):
        signals = [{'key':key, 'scope':scope, 'utility':1, 'title':'private-title'} for scope,key in
                   [('a%', 'b:c'), ('a%:b','c'), ('abc', 'b:c')]]
        initial = self.coord.evaluate_signal_batch(signals, now=0)
        self.assertEqual([s['action'] for s in initial], ['ASK_APPROVAL'] * 3)
        self.coord.upsert_goal(title='private-title', scope='a%')
        self.assertEqual(self.coord.forget_scope('a%')['dedupe_cleared'], 1)
        self.assertEqual(self.coord.list_goals(scope='a%'), [])
        self.assertNotIn('private-title', str(self.coord.list_needs_you(scope='a%')))
        follow = self.coord.evaluate_signal_batch(signals, now=20)
        self.assertEqual([s['in_cooldown'] for s in follow], [False, True, True])

    def test_hi_harness_signal_batching_cooldown_quiet_hours_and_full_no_permission_bypass(self):
        t0 = 1_700_000_000.0
        # Full mode without grant + requires_approval MUST still ask approval (never bypass permissions)
        res1 = self.coord.evaluate_signal_batch(
            [
                {'key': 'build_fix', 'kind': 'anticipate_error', 'scope': 'proj-a', 'utility': 0.9, 'requires_approval': True, 'grant_active': False},
                {'key': 'noise', 'kind': 'anticipate_error', 'scope': 'proj-a', 'utility': 0.1},
            ],
            profile='Full',
            cooldown_s=300.0,
            now=t0,
        )
        self.assertEqual(res1[0]['action'], 'ASK_APPROVAL')
        self.assertFalse(res1[0]['permission_granted_by_decision'])
        self.assertIsNotNone(res1[0]['needs_you_item_id'])
        self.assertEqual(res1[1]['action'], 'IGNORE')

        # Repeated signal within cooldown is suppressed (anti-spam)
        res2 = self.coord.evaluate_signal_batch(
            [{'key': 'build_fix', 'kind': 'anticipate_error', 'scope': 'proj-a', 'utility': 0.95}],
            profile='Copilot',
            cooldown_s=300.0,
            now=t0 + 60.0,
        )
        self.assertTrue(res2[0]['in_cooldown'])
        self.assertEqual(res2[0]['action'], 'REMEMBER')

        # Quiet hours suppresses notification to PREPARE
        res3 = self.coord.evaluate_signal_batch(
            [{'key': 'new_alert', 'kind': 'review_agent', 'scope': 'proj-a', 'utility': 0.9}],
            profile='Copilot',
            quiet_hours=True,
            now=t0 + 400.0,
        )
        self.assertEqual(res3[0]['action'], 'PREPARE')

    def test_atlas_needs_you_hash_binding_goals_and_rolodex_scope_forget(self):
        g1 = self.coord.upsert_goal(title='Ship U05', scope='proj-a')
        g2 = self.coord.upsert_goal(title='Verify U05', scope='proj-a', depends_on=[g1['goal_id']])
        self.assertEqual(len(self.coord.list_goals(scope='proj-a')), 2)
        self.assertEqual(g2['depends_on'], [g1['goal_id']])

        card = self.coord.enqueue_needs_you(
            kind='approval', title='Apply patch', summary='Review diff', scope='proj-a', payload={'file': 'a.py'}
        )
        with self.assertRaisesRegex(PermissionError, 'NEEDS_YOU_HASH_MISMATCH'):
            self.coord.resolve_needs_you(card['item_id'], verdict='approved', expected_sha256='0' * 64)

        approved = self.coord.resolve_needs_you(
            card['item_id'], verdict='approved', expected_sha256=card['payload_sha256'], reason='Reviewed'
        )
        self.assertEqual(approved['status'], 'approved')

        self.coord.upsert_rolodex_entry(name='Ana', relation='reviewer', scope='proj-a')
        self.coord.upsert_rolodex_entry(name='Luis', relation='reviewer', scope='proj-b')
        self.assertEqual(len(self.coord.query_rolodex(scope='proj-a')), 1)
        self.assertEqual(self.coord.query_rolodex(scope='proj-a')[0]['name'], 'Ana')

        forgotten = self.coord.forget_scope('proj-a')
        self.assertEqual(forgotten['rolodex_deleted'], 1)
        self.assertEqual(self.coord.query_rolodex(scope='proj-a'), [])
        self.assertEqual(len(self.coord.query_rolodex(scope='proj-b')), 1)


if __name__ == '__main__':
    unittest.main()
