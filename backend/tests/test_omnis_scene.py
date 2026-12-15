"""Scene semantics, grounding and privacy; native producer acceptance is separate."""
import copy
import json
import unittest
from backend.agents import scene


class SceneTests(unittest.TestCase):
    def setUp(self):
        self.grant = {'window_id': 1, 'pid': 2, 'birth': 'original'}
        self.observed = {'observation_id': 'scene-a', 'title': 'Proyecto main.py', 'process_name': 'editor',
            'foreground_window_id': 1, 'window_bounds': {'x': -900, 'y': 0, 'width': 800, 'height': 600},
            'controls': [{'control_id': 'button', 'control_type': 'ControlType.Button', 'automation_id': 'confirm',
                'name': 'Confirmar', 'enabled': True, 'bounds': {'x': -800, 'y': 100, 'width': 120, 'height': 40}},
                {'control_id': 'status', 'control_type': 'ControlType.Text', 'name': 'Pendiente', 'enabled': True,
                 'bounds': {'x': -800, 'y': 150, 'width': 120, 'height': 40}}]}

    def test_scene_contains_observed_controls_geometry_provenance_and_unverified_hint(self):
        result = scene.build(self.observed, self.grant, None, 100)
        self.assertTrue(result['window']['foreground'])
        self.assertEqual(result['window']['application'], 'editor')
        self.assertFalse(result['proves_mission_completion'])
        self.assertEqual(result['document_hint']['confidence'], 'inferred_unverified')
        self.assertEqual(result['coverage']['visual'], 'captured_change_hash_only')
        target = scene.resolve(result, {'automation_id': 'confirm', 'role': 'ControlType.Button'})
        self.assertEqual(target['status'], 'found')
        self.assertEqual(target['node']['bounds']['x'], -800)

    def test_semantic_transition_reports_add_remove_content_geometry_and_error_without_pixel_diff(self):
        previous = scene.build(self.observed, self.grant, None, 100)
        current = copy.deepcopy(self.observed)
        current['observation_id'] = 'scene-b'
        current['controls'][1]['name'] = 'Error: falta una configuración'
        current['controls'][1]['bounds']['y'] = 200
        current['controls'].pop(0)
        current['controls'].append({'control_id': 'new', 'name': 'Reintentar', 'enabled': True})
        result = scene.build(current, self.grant, previous, 200)
        self.assertEqual(result['transition']['added'], ['new'])
        self.assertEqual(result['transition']['removed'], ['button'])
        self.assertEqual(result['transition']['changed'][0]['fields'], ['name', 'bounds'])
        self.assertEqual(result['transition']['new_error_indicators'], ['status'])
        self.assertNotEqual(previous['semantic_sha256'], result['semantic_sha256'])

    def test_passwords_offscreen_and_cross_window_geometry_never_become_targets(self):
        self.observed['controls'].extend([{'control_id': 'secret', 'name': 'PRIVATE_PASSWORD', 'is_password': True},
                                         {'control_id': 'hidden', 'name': 'HIDDEN_TEXT', 'offscreen': True}])
        self.observed['controls'][0]['bounds']['x'] = 2000
        result = scene.build(self.observed, self.grant, None, 100)
        self.assertNotIn('PRIVATE_PASSWORD', json.dumps(result))
        self.assertNotIn('HIDDEN_TEXT', json.dumps(result))
        self.assertEqual(scene.resolve(result, {'name': 'Confirmar'})['status'], 'unavailable')

    def test_ambiguity_partial_coverage_and_coordinate_only_selectors_abstain(self):
        self.observed['controls'].append({**self.observed['controls'][0], 'control_id': 'duplicate'})
        result = scene.build(self.observed, self.grant, None, 100)
        self.assertEqual(scene.resolve(result, {'name': 'Confirmar'})['status'], 'ambiguous')
        self.observed['truncated'] = True
        result = scene.build(self.observed, self.grant, None, 100)
        self.assertEqual(scene.resolve(result, {'node_id': 'button'})['status'], 'incomplete')
        with self.assertRaises(ValueError): scene.resolve(result, {'x': 10, 'y': 30})

    def test_physical_monitor_union_rejects_gaps_without_disclosing_desktop(self):
        self.observed['monitors'] = [
            {'id': 'LEFT_PRIVATE', 'x': -1100, 'y': -150, 'width': 350, 'height': 1000},
            {'id': 'RIGHT_PRIVATE', 'x': -750, 'y': 0, 'width': 900, 'height': 900},
            {'id': 'EXCLUDED_PRIVATE', 'x': 150, 'y': 0, 'width': 900, 'height': 900}]
        first = scene.build(self.observed, self.grant, None, 100)
        self.assertEqual(scene.resolve(first, {'node_id': 'button'})['status'], 'found')
        self.assertEqual(first['window']['visible_regions'], [
            {'x': -900, 'y': 0, 'width': 150, 'height': 600},
            {'x': -750, 'y': 0, 'width': 650, 'height': 600}])
        self.assertNotIn('PRIVATE', json.dumps(scene.prompt(first)))
        self.observed['monitors'].reverse()
        same = scene.build(self.observed, self.grant, first, 200)
        self.assertEqual(first['semantic_sha256'], same['semantic_sha256'])
        self.observed['monitors'][1]['y'] = 110
        missing = scene.build(self.observed, self.grant, same, 300)
        self.assertTrue(missing['transition']['visible_regions_changed'])
        self.assertIsNone(missing['nodes'][0]['bounds'])
        self.assertEqual(scene.resolve(missing, {'node_id': 'button'})['status'], 'unavailable')
        self.assertEqual(scene.resolve(missing, {'node_id': 'status'})['status'], 'found')

    def test_focus_and_process_change_are_distinct_from_text(self):
        first = scene.build(self.observed, self.grant, None, 100)
        self.observed['focused_control_id'] = 'button'
        focused = scene.build(self.observed, self.grant, first, 200)
        self.assertTrue(focused['transition']['focus_changed'])
        self.assertNotEqual(first['semantic_sha256'], focused['semantic_sha256'])
        self.observed['focused_control_id'] = 'PROTECTED_ID'
        later = scene.build(self.observed, dict(self.grant, birth='new'), focused, 300)
        self.assertTrue(later['transition']['baseline'])
        self.assertIsNone(later['transition']['previous_scene_id'])
        self.assertNotIn('PROTECTED_ID', json.dumps(later))

    def test_untrusted_or_duplicate_geometry_does_not_yield_a_target(self):
        for screens in ([], [{}], [self.observed['window_bounds']] * 33):
            with self.subTest(monitors=len(screens)):
                result = scene.build(dict(self.observed, monitors=screens), self.grant, None, 100)
                self.assertEqual(scene.resolve(result, {'node_id': 'button'})['status'], 'unavailable')
        self.observed['controls'].append(self.observed['controls'][0])
        result = scene.build(self.observed, self.grant, None, 100)
        self.assertEqual(scene.resolve(result, {'node_id': 'button'})['status'], 'incomplete')

    def test_scene_and_prompt_have_hard_budgets(self):
        self.observed['controls'] = [{**self.observed['controls'][0], 'control_id': str(i),
            'text': 'T' * 20000, 'value': 'V' * 20000} for i in range(1000)]
        result = scene.build(self.observed, self.grant, None, 100)
        self.assertTrue(result['coverage']['truncated'])
        self.assertLess(len(json.dumps(result).encode()), scene.MAX_SCENE_BYTES)
        self.assertLess(len(json.dumps(scene.prompt(result)).encode()), 24000)

    def test_long_unicode_identities_errors_relations_and_deltas_respect_total_budgets(self):
        self.observed['controls'] = [{**self.observed['controls'][0],
            'control_id': ('界' * 145) + str(i), 'name': 'Error: ' + '界' * 100,
            'bounds': {'x': -890 + i, 'y': 10 + i, 'width': 700 - 2 * i, 'height': 500 - 2 * i}}
            for i in range(128)]
        previous = scene.build(self.observed, self.grant, None, 100)
        current = copy.deepcopy(self.observed)
        current['observation_id'] = 'new-scene'
        for node in current['controls']:
            node['name'] += 'nuevo'; node['control_id'] = node['control_id'].replace('界', '語')
        result = scene.build(current, self.grant, previous, 200)
        before = copy.deepcopy(result)
        projected = scene.prompt(result)
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False).encode()), scene.MAX_SCENE_BYTES)
        self.assertLessEqual(len(json.dumps(projected, ensure_ascii=False).encode()), scene.MAX_PROMPT_BYTES)
        self.assertEqual(result, before)
        identities = {n['node_id'] for n in projected['nodes']}
        self.assertTrue(all(r['from'] in identities and r['to'] in identities for r in projected['relations']))


if __name__ == '__main__': unittest.main()
