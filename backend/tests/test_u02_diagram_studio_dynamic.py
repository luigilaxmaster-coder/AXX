"""Focused U02 tests: topology-aware layouts (10/30/100/250 nodes), cycles/SCC, groups, pinned edits, and runtime binding."""
from __future__ import annotations

import unittest

from backend.spatial.diagram_studio import (
    DIAGRAM_FAMILIES,
    analyze_diagram_topology,
    auto_layout_diagram,
    bind_diagram_runtime_state,
    build_workflow_diagram,
    check_diagram_qa,
    export_diagram_svg,
)


class U02DiagramStudioDynamicTests(unittest.TestCase):
    def test_stress_10_30_100_250_nodes_zero_overlap_and_zero_clip(self):
        for count in (10, 30, 100, 250):
            nodes = [
                {'id': f'n{i}', 'label': f'Stage {i}: Verify subsystem telemetry & route'}
                for i in range(count)
            ]
            edges = [{'id': f'e{i}', 'from': f'n{i}', 'to': f'n{i + 1}'} for i in range(count - 1)]
            laid = auto_layout_diagram({'family': 'flow', 'nodes': nodes, 'edges': edges}, algorithm='layered')
            qa = check_diagram_qa(laid)
            self.assertTrue(qa['passed'], f'QA failed for {count} nodes: {qa}')
            self.assertEqual(qa['overlaps'], [])
            self.assertEqual(qa['clipped_labels'], [])
            self.assertEqual(qa['out_of_bounds'], [])

    def test_cycle_scc_backedge_detection_and_algorithms(self):
        graph = {
            'family': 'architecture',
            'nodes': [
                {'id': 'a', 'label': 'Ingress Gateway', 'group_id': 'edge'},
                {'id': 'b', 'label': 'Intent Compiler', 'group_id': 'core'},
                {'id': 'c', 'label': 'Action Executor', 'group_id': 'core'},
                {'id': 'd', 'label': 'Recovery Reconciler', 'group_id': 'core'},
            ],
            'edges': [
                {'id': 'e1', 'from': 'a', 'to': 'b'},
                {'id': 'e2', 'from': 'b', 'to': 'c'},
                {'id': 'e3', 'from': 'c', 'to': 'd'},
                {'id': 'e4', 'from': 'd', 'to': 'b', 'label': 'retry'},
            ],
            'groups': [{'id': 'edge', 'label': 'Edge'}, {'id': 'core', 'label': 'Nexus Core'}],
        }
        topo = analyze_diagram_topology(graph)
        self.assertTrue(topo['has_cycles'])
        self.assertIn('e4', topo['backedge_ids'])

        for alg in ('layered', 'swimlane', 'radial', 'timeline'):
            laid = auto_layout_diagram(graph, algorithm=alg)
            qa = check_diagram_qa(laid)
            self.assertTrue(qa['passed'], f'Algorithm {alg} failed QA: {qa}')

    def test_pinned_manual_position_preserved_and_runtime_binding(self):
        wf = build_workflow_diagram(
            'Nexus Mission',
            [
                {'id': 'plan', 'label': 'Plan Mission', 'state': 'planned'},
                {'id': 'guard', 'label': 'Guardian Admission', 'depends_on': ['plan'], 'state': 'planned'},
                {'id': 'exec', 'label': 'Execute & Readback', 'depends_on': ['guard'], 'state': 'planned'},
            ],
        )
        wf['nodes'][0]['pinned'] = True
        pinned_bounds = list(wf['nodes'][0]['bounds'])
        re_laid = auto_layout_diagram(wf, preserve_pinned=True)
        self.assertEqual(re_laid['nodes'][0]['bounds'], pinned_bounds)
        self.assertTrue(check_diagram_qa(re_laid)['passed'])

        bound = bind_diagram_runtime_state(
            re_laid,
            [
                {'step_id': 'plan', 'state': 'verified', 'sequence': 1},
                {'step_id': 'guard', 'state': 'running', 'sequence': 2},
            ],
        )
        self.assertEqual(bound['runtime_sequence'], 2)
        states = {n['id']: n['runtime_state'] for n in bound['nodes']}
        self.assertEqual(states['plan'], 'verified')
        self.assertEqual(states['guard'], 'running')
        self.assertEqual(states['exec'], 'planned')
        svg = export_diagram_svg(bound)
        self.assertIn('<svg', svg)
        self.assertGreaterEqual(len(DIAGRAM_FAMILIES), 15)


if __name__ == '__main__':
    unittest.main()
