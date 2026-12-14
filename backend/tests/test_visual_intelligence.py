import copy
import json
import unittest
import tempfile
from unittest.mock import patch

from backend.presentation_plan import PlanError, apply_patch, validate_plan
from backend.spatial.visual_intelligence import normalize_authored_shapes, validate_geometry, structural_audit, validate_quality_review, PROFILES
from backend.spatial.scene_document import import_presentation_plan_v1, validate_scene_document_v2
from backend.spatial.assembly_generation import validate_design, validate_subsystem, compose_assembly


def scene():
    return {'schema_version': '1.1', 'kind': 'presentation', 'title': 'Carcasa de prueba',
            'summary': 'Carcasa hueca y eje independiente.', 'fidelity': 'conceptual',
            'steps': [{'id': f's{i+1}', 'title': 'Paso', 'body': 'Relación entre carcasa y eje.',
                       'narration': 'La carcasa sostiene el eje.', 'basis': 'assumed', 'focus': ['o1']} for i in range(12)],
            'scene': {'fidelity': 'conceptual', 'profile': 'balanced', 'style': 'studio', 'objects': [
                {'id': 'o1', 'label': 'Carcasa', 'shape': 'procedural', 'size': [4, 6, 4], 'position': [0, 0, 0],
                 'color': '#8899aa', 'material': 'metal_brushed',
                 'geometry': {'op': 'revolve', 'profile': [[1, -1], [1, 1], [.8, 1], [.8, -1], [1, -1]], 'segments': 48}},
                {'id': 'o2', 'label': 'Eje', 'shape': 'cylinder', 'size': [.4, 8, .4], 'position': [0, 0, 0],
                 'color': '#cccccc', 'material': 'metal_polished'}]}}


class VisualIntelligenceTests(unittest.TestCase):
    def test_mesh_topology_reports_boundaries_and_winding_in_quality_gate(self):
        from backend.spatial.quality_floor import evaluate_quality_floor
        plan = scene()
        plan['scene']['objects'][0]['geometry'] = {'op': 'mesh',
            'vertices': [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
            'faces': [[0, 1, 2], [0, 1, 3]]}
        validated = validate_plan(plan)
        gate = evaluate_quality_floor(validated)['gates']['G2_geometry_surfaces']
        mesh = gate['mesh_topology'][0]
        self.assertEqual(mesh['object_id'], 'o1')
        self.assertEqual(mesh['boundary_edges'], 4)
        self.assertEqual(mesh['inconsistent_edges'], 1)
        self.assertNotEqual(gate['state'], 'PASS')

    def test_local_mesh_orientation_preserves_vertices_and_other_pieces(self):
        from backend.spatial.deterministic_gate import inspect_mesh_topology
        from backend.spatial.local_refinement import scoped_patch
        raw = scene()
        raw['scene']['objects'][0]['geometry'] = {'op': 'mesh',
            'vertices': [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
            'faces': [[0, 1, 2], [0, 1, 3]]}
        original = validate_plan(raw)
        patch = {'schema_version': '1.0', 'kind': 'patch', 'answer': 'Orientación coherente.',
                 'ops': [{'op': 'mesh.orient', 'object_id': 'o1'}]}
        result, _ = scoped_patch(original, patch, {'name': 'Carcasa', 'ids': ['o1']})
        old = original['scene']['objects'][0]['geometry']
        new = result['scene']['objects'][0]['geometry']
        self.assertEqual(old['vertices'], new['vertices'])
        self.assertEqual(inspect_mesh_topology(new)['inconsistent_edges'], 0)
        self.assertEqual(result['scene']['objects'][1], original['scene']['objects'][1])
        self.assertEqual(inspect_mesh_topology(new)['boundary_edges'], 4)
        with self.assertRaises(PlanError):
            scoped_patch(original, patch, {'name': 'Eje', 'ids': ['o2']})
        duplicated = copy.deepcopy(original)
        duplicated['scene']['objects'][0]['geometry']['faces'].append([2, 1, 0])
        with self.assertRaises(PlanError):
            apply_patch(duplicated, patch)

    def test_localized_skill_edit_preserves_unaffected_parts_and_rejects_assemblies(self):
        from backend.spatial.part_factory import collect_retained_patch_features
        original = validate_plan(scene())
        edit = {'schema_version': '1.0', 'kind': 'patch', 'answer': 'Pieza actualizada.', 'ops': [{
            'op': 'object.update', 'object_id': 'o1', 'feature': {'name': 'hollow_conduit', 'params': {
                'path': [[0, 0, 0], [0, 2, 0]], 'radius': .4, 'wall': .1, 'taper': 1.5}}}]}
        result, _ = apply_patch(original, edit)
        self.assertEqual(result['scene']['objects'][1], original['scene']['objects'][1])
        piece = result['scene']['objects'][0]
        self.assertEqual(piece['id'], 'o1')
        self.assertEqual(piece['position'], original['scene']['objects'][0]['position'])
        self.assertEqual(piece['material'], original['scene']['objects'][0]['material'])
        self.assertEqual(piece['geometry']['op'], 'mesh')
        calls = collect_retained_patch_features(edit, result['scene'])
        self.assertEqual([(c['skill_id'], c['source_object_id']) for c in calls], [('hollow_conduit', 'o1')])
        replaced = copy.deepcopy(result['scene'])
        replaced['objects'][0]['geometry'] = original['scene']['objects'][0]['geometry']
        self.assertEqual(collect_retained_patch_features(edit, replaced), [])
        edit['ops'][0]['feature'] = {'name': 'bearing_assembly', 'params': {}}
        with self.assertRaises(PlanError):
            apply_patch(original, edit)
        self.assertEqual(original, validate_plan(scene()))

    def test_authoring_geometry_wins_over_known_primitive_tag(self):
        raw = scene()
        expected = validate_plan(raw)
        raw['scene']['objects'][0]['shape'] = 'cylinder'
        with self.assertRaises(PlanError):
            validate_plan(raw)
        self.assertEqual(normalize_authored_shapes(raw['scene']), ['o1'])
        self.assertEqual(validate_plan(raw), expected)
        raw['scene']['objects'][0].update(shape='cylinder', geometry={'op': 'unknown'})
        self.assertEqual(normalize_authored_shapes(raw['scene']), ['o1'])
        with self.assertRaises(PlanError):
            validate_plan(raw)

    def test_contours_preserve_concavity_orientation_and_reject_unsafe_repairs(self):
        profile = [[0, 0], [3, 0], [3, 2], [1, 1], [0, 2]]
        for vertices in (profile, list(reversed(profile))):
            with self.subTest(vertices=vertices):
                result, _ = validate_geometry({'op': 'extrude', 'profile': vertices + [vertices[0]], 'depth': 1})
                self.assertEqual(result['profile'], vertices)
                self.assertEqual(vertices, profile if vertices == profile else list(reversed(profile)))
        invalid = [
            [[0, 0], [2, 0], [2, 0], [0, 2]],
            [[0, 0], [2, 0], [2, 1e-10], [0, 2]],
            [[0, 0], [3, 3], [0, 3], [2, 0]],
            [[0, 0], [2, 0], [1, 0], [1, 2], [0, 2]],
            [[0, 0], [float('inf'), 0], [0, 1]],
        ]
        for vertices in invalid:
            with self.subTest(vertices=vertices), self.assertRaises(PlanError):
                validate_geometry({'op': 'extrude', 'profile': vertices, 'depth': 1})

    def test_extended_storyboard_roundtrip_and_geometry_identity(self):
        raw = scene()
        raw['steps'][2]['view'] = {'theta': .3, 'phi': 1, 'distance': 7, 'section': 'x', 'explode': 1}
        plan = validate_plan(raw)
        self.assertEqual(len(plan['steps']), 12)
        self.assertEqual(validate_plan(plan), plan)
        doc = import_presentation_plan_v1(plan, document_id='vie-1', source_id='capture-1')
        self.assertEqual(doc['objects'][0]['properties']['geometry'], plan['scene']['objects'][0]['geometry'])
        self.assertEqual(doc['metadata']['teaching_steps'], plan['steps'])
        self.assertEqual(doc['metadata']['imported_from_schema'], '1.1')
        self.assertEqual(validate_scene_document_v2(doc), doc)
        self.assertEqual(raw['scene']['objects'][0]['geometry'].get('angle'), None)

    def test_library_is_expanded_without_losing_definition_and_instances_budgeted(self):
        raw = scene()
        part = raw['scene']['objects'][0]
        raw['scene']['geometry_library'] = {'g1': part.pop('geometry')}
        part['geometry_id'] = 'g1'
        part['instances'] = [{'position': [i, 0, 0]} for i in range(4)]
        plan = validate_plan(raw)
        self.assertEqual(len(plan['scene']['objects'][0]['instances']), 4)
        self.assertEqual(validate_plan(plan), plan)
        raw['scene']['profile'] = 'light'
        raw['scene']['geometry_library']['g1']['segments'] = 96
        part['instances'] *= 32
        with self.assertRaisesRegex(PlanError, 'exceden perfil'):
            validate_plan(raw)

    def test_geometry_rejects_code_nan_degeneracy_and_unbounded_recursion(self):
        examples = [
            {'op': 'eval', 'code': 'alert(1)'},
            {'op': 'revolve', 'profile': [[-1, 0], [1, 1]]},
            {'op': 'extrude', 'profile': [[0, 0], [1, 0], [2, 0]], 'depth': 1},
            {'op': 'sweep', 'path': [[0, 0, 0], [0, 0, 0]], 'radius': 1},
            {'op': 'sweep', 'path': [[0, 0, 0], [1, 1, 1]], 'radius': float('nan')},
            {'op': 'mesh', 'vertices': [[0, 0, 0], [1, 0, 0], [2, 0, 0]], 'faces': [[0, 1, 2]]},
            {'op': 'surface', 'rows': [[[0, 0, 0], [1, 0, 0]], [[0, 1, 0]]]},
            {'op': 'loft', 'sections': [{'y': 0, 'profile': [[0, 0], [1, 0], [0, 1]]}, {'y': 0, 'profile': [[0, 0], [1, 0], [0, 1]]}]},
        ]
        for g in examples:
            with self.subTest(g=g), self.assertRaises(PlanError):
                validate_geometry(g)
        g = {'op': 'extrude', 'profile': [[0, 0], [1, 0], [0, 1]], 'depth': 1}
        for _ in range(5):
            g = {'op': 'csg', 'operation': 'difference', 'left': g, 'right': copy.deepcopy(g)}
        with self.assertRaises(PlanError):
            validate_geometry(g)

    def test_patch_is_atomic_and_preserves_unaffected_parts(self):
        plan = validate_plan(scene())
        before = copy.deepcopy(plan)
        patch = {'schema_version': '1.0', 'kind': 'patch', 'answer': 'Acabado más mate.',
                 'ops': [{'op': 'object.update', 'object_id': 'o1', 'pbr': {'roughness': .8, 'metalness': .6}}]}
        updated, answer = apply_patch(plan, patch)
        self.assertEqual(plan, before)
        self.assertEqual(updated['scene']['objects'][1], before['scene']['objects'][1])
        self.assertEqual(updated['scene']['objects'][0]['geometry'], before['scene']['objects'][0]['geometry'])
        patch['ops'].append({'op': 'object.update', 'object_id': 'missing', 'color': '#000000'})
        with self.assertRaises(PlanError):
            apply_patch(plan, patch)
        self.assertEqual(plan, before)

    def test_simulation_references_and_linkage_limits(self):
        raw = scene()
        raw['scene']['simulation'] = {'label': 'Cinemática ideal, sin dinámica verificada.', 'duration': 10,
                                     'channels': [{'kind': 'slider_crank', 'object_id': 'o2', 'axis': 'y', 'speed': 2, 'radius': .5, 'rod_length': 2}]}
        plan = validate_plan(raw)
        self.assertEqual(validate_plan(plan), plan)
        audit = structural_audit(plan)
        self.assertEqual(audit['visual'], 'not_reviewed')
        self.assertIsNone(audit['score'])
        self.assertEqual(len(audit['scene_sha256']), 64)
        raw['scene']['simulation']['channels'][0]['rod_length'] = .4
        with self.assertRaisesRegex(PlanError, 'rod_length'):
            validate_plan(raw)

    def test_unknown_shapes_are_rejected_instead_of_becoming_boxes(self):
        raw = scene()
        raw['scene']['objects'][1]['shape'] = 'invented_turbine'
        with self.assertRaisesRegex(PlanError, 'shape'):
            validate_plan(raw)

    def test_master_recipe_preserves_segments_across_profiles(self):
        raw = scene()
        for profile in PROFILES:
            raw['scene']['profile'] = profile
            self.assertEqual(validate_plan(raw)['scene']['objects'][0]['geometry']['segments'], 48)

    def test_quality_does_not_invent_a_total_or_approve_critical_defects(self):
        raw = {'scores': {'identity': 95, 'geometry': 95, 'technical': 95, 'materials': 95,
                          'explanation': 95, 'interaction': None, 'performance': None}, 'critical': [], 'findings': []}
        review = validate_quality_review(raw)
        self.assertIsNone(review['score'])
        self.assertTrue(review['core_passed'])
        raw['critical'] = ['El eje no conecta con el rotor.']
        self.assertFalse(validate_quality_review(raw)['core_passed'])

    def test_attachment_anchors_resolve_rotated_scaled_targets_and_reject_cycles(self):
        from backend.spatial.assembly_constraints import solve_attachments, validate_attachments
        objects = [{'id': 'a', 'position': [1, 2, 3], 'rotation': [0, 0, 90], 'scale': [2, 2, 2]},
                   {'id': 'b', 'position': [0, 0, 0]}]
        c = validate_attachments([{'id': 'c1', 'kind': 'attach', 'object_id': 'b', 'target_id': 'a',
                                   'self_anchor': [.5, 0, 0], 'target_anchor': [1, 0, 0]}], {'a', 'b'})
        out = solve_attachments(objects, c)
        self.assertEqual(out[1]['position'], [.5, 4, 3])
        self.assertEqual(objects[1]['position'], [0, 0, 0])
        c.append({'id': 'c2', 'kind': 'attach', 'object_id': 'a', 'target_id': 'b',
                  'self_anchor': [0, 0, 0], 'target_anchor': [0, 0, 0], 'offset': [0, 0, 0]})
        with self.assertRaisesRegex(PlanError, 'Ciclo'):
            solve_attachments(objects, c)

    def test_v2_patch_boundary_rejects_malicious_recipe_after_import(self):
        doc = import_presentation_plan_v1(validate_plan(scene()), document_id='vie-2', source_id='capture-1')
        doc['objects'][0]['properties']['geometry'] = {'op': 'eval', 'code': 'import os'}
        with self.assertRaisesRegex(ValueError, 'procedural geometry'):
            validate_scene_document_v2(doc)

    def test_model_decomposition_compiles_disjoint_subsystems_without_topic_templates(self):
        design = validate_design({'title': 'Objeto desconocido', 'summary': 'Dos subsistemas enlazados.',
            'subsystems': [{'key': f'a{i+1}', 'name': f'Subsistema {i+1}', 'purpose': 'Función de referencia.',
                            'components': ['Pieza'], 'position': [i, 0, 0], 'size': [1, 1, 1]} for i in range(2)],
            'steps': [dict(s, focus_groups=['a1'] if i%2 else ['a2']) for i, s in enumerate(scene()['steps'][:4])]})
        pieces = []
        for i, system in enumerate(design['subsystems']):
            obj = copy.deepcopy(scene()['scene']['objects'][0])
            obj['id'] = f'o{i*100+1}'
            obj['basis'] = 'assumed'
            pieces.append(validate_subsystem({'objects': [obj]}, design, system, i, 24))
        plan = compose_assembly(design, pieces)
        self.assertEqual([o['id'] for o in plan['scene']['objects']], ['o1', 'o101'])
        self.assertEqual(plan['steps'][0]['focus'], ['o101'])
        self.assertEqual(plan['scene']['objects'][1]['assembly_path'], ['Subsistema 2'])
        with self.assertRaisesRegex(PlanError, 'rango'):
            validate_subsystem({'objects': [scene()['scene']['objects'][0]]}, design, design['subsystems'][1], 1, 24)

    def test_assembly_cache_reuses_only_exact_source_and_instruction(self):
        from backend.magic_pen import MagicPenService
        design = {'title': 'Ensamblaje nuevo', 'summary': 'Objeto generado por subsistemas.',
            'subsystems': [{'key': f'a{i+1}', 'name': f'Grupo {i+1}', 'purpose': 'Conectar piezas.',
                            'components': ['Pieza'], 'position': [i, 0, 0], 'size': [1, 1, 1]} for i in range(2)],
            'steps': [dict(s, focus_groups=['a1']) for s in scene()['steps'][:4]]}
        replies = [design]
        for i in range(2):
            obj = copy.deepcopy(scene()['scene']['objects'][0]); obj['id'] = f'o{i*100+1}'
            replies.append({'objects': [obj], 'component_bindings': {'Pieza': [obj['id']]}})
        replies.append({'schema_version': '1.0', 'kind': 'patch', 'answer': 'Ensamblaje inspeccionado; falta el render.', 'ops': []})
        with tempfile.TemporaryDirectory() as tmp:
            service = MagicPenService(tmp)
            try:
                import threading
                job = {'id': 'a'*32, 'source_id': 'b'*32, 'query': {'question': 'Objeto de prueba', 'selection': {'bounds': [0, 0, 10, 10]}},
                       'snapshot': {'source': {'sha256': 'c'*64}}, 'cancel': threading.Event()}
                request = {'generation': {}, 'messages': [{'role': 'system', 'content': ''},
                           {'role': 'user', 'content': [{'type': 'text', 'text': 'Objeto de prueba'}, {'type': 'image_url', 'image_url': {'url': 'fixture'}}]}]}
                chosen = {'name': 'fixture', 'model': 'fixture-model', 'protocol': 'openai'}
                def response(*_args):
                    return {'ok': True, 'message': {'content': json.dumps(replies.pop(0))}, 'usage': {'output_tokens': 100}}
                with patch.object(service, '_call', side_effect=response) as call, patch.object(service, '_replace_query'):
                    first = service._generate_assembly(job, chosen, request)
                    self.assertEqual(call.call_count, 4)
                    second = service._generate_assembly(job, chosen, request)
                    self.assertEqual(call.call_count, 4)
                    self.assertEqual(first['message'], second['message'])
                    self.assertTrue(any(r.get('cached') for r in job['assembly_receipts']))
                    job['snapshot']['source']['sha256'] = 'd'*64
                    with self.assertRaises(IndexError):
                        service._generate_assembly(job, chosen, request)
                    self.assertEqual(call.call_count, 5)  # a changed image cannot consume the old geometry
            finally:
                service.close()


if __name__ == '__main__':
    unittest.main()
