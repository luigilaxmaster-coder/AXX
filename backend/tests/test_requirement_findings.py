import unittest
from backend.agents.requirement_findings import project


class RequirementFindingTests(unittest.TestCase):
    def setUp(self):
        self.graph = {'run_id': 'mission', 'goal_hash': 'a'*64, 'graph_version': 1, 'status': 'ready',
            'nodes': [{'task_id': 'producer', 'state': 'ready', 'action_spec': {'criterion_id': 'required'}}]}
        self.outcomes = [{'id': 'required', 'status': 'unsatisfied', 'reason_code': 'OUTPUT_MISSING', 'input_versions': []}]

    def test_pending_is_not_abandoned_and_identity_is_stable_for_new_graph_revision(self):
        first = project(self.graph, self.outcomes)[0]
        self.assertEqual(first['category'], 'pending_requirement')
        self.assertFalse(first['abandonment_inferred_from_silence']); self.assertEqual(first['authority'], 'review_only')
        self.graph['graph_version'] += 1
        self.assertEqual(project(self.graph, self.outcomes)[0]['finding_id'], first['finding_id'])

    def test_cancelled_work_is_not_revived_and_unknown_owner_requires_reconciliation(self):
        for status in ('cancelled', 'cancelled_with_effects'):
            self.graph['status'] = status; self.assertEqual(project(self.graph, self.outcomes), [])
        self.graph['status'] = 'unknown'; self.graph['nodes'][0]['state'] = 'unknown'
        row = project(self.graph, self.outcomes)[0]
        self.assertEqual(row['category'], 'owner_reconciliation_required')
        self.assertEqual(row['continuation'], 'observe_original_owner_and_journal')
        self.graph['nodes'][0]['state'] = 'running'
        row = project(self.graph, self.outcomes)[0]
        self.assertEqual(row['category'], 'in_progress_requirement'); self.assertEqual(row['priority'], 'normal')

    def test_reported_completion_and_conflicting_artifact_never_request_prefix_replay(self):
        self.graph['nodes'][0]['state'] = 'completed'
        row = project(self.graph, self.outcomes)[0]
        self.assertEqual(row['category'], 'reported_completion_gap')
        self.assertIn('without_replaying', row['continuation'])
        self.graph['nodes'][0]['state'] = 'ready'; self.outcomes[0]['reason_code'] = 'OUTPUT_MISMATCH'
        row = project(self.graph, self.outcomes)[0]
        self.assertEqual(row['category'], 'artifact_conflict'); self.assertIn('without_overwriting', row['continuation'])
        self.outcomes[0]['status'] = 'satisfied'; self.assertEqual(project(self.graph, self.outcomes), [])
