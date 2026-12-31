import json
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from PIL import Image
from backend.magic_pen import MagicPenService
from backend.presentation_plan import MAX_OBJECTS, PlanError, apply_patch, normalize_model_focus, normalize_model_object_ids, normalize_strict_output, output_schema, parse_json, plain_text_diagram, validate_2d_plan, validate_plan


def plan(**kw):
    return {'schema_version': '1.0', 'kind': 'presentation', 'title': 'Límite de sin(x)/x', 'summary': 'El cociente tiende a 1.',
            'fidelity': 'conceptual', 'steps': [
                {'id': 's1', 'title': 'Función', 'body': 'f(x)=sin(x)/x', 'narration': 'Empezamos por la función.', 'basis': 'observed'},
                {'id': 's2', 'title': 'Cerca de cero', 'body': 'sin(x)≈x', 'narration': 'Cerca de cero el seno se parece a x.', 'basis': 'assumed'}], **kw}


def scene_plan():
    p = plan(scene={'fidelity': 'conceptual', 'objects': [
        {'id': 'o1', 'label': 'Placa genérica', 'shape': 'box', 'size': [4, .2, 3], 'position': [0, 0, 0], 'color': '#2E8B57', 'explode': [0, -1, 0]},
        {'id': 'o2', 'label': 'Módulo de cámara', 'shape': 'box', 'size': [1, .3, 1], 'position': [0, .5, 0], 'color': '#333333', 'explode': [0, 1.5, 0]}],
        'arrows': [{'from': 'o2', 'to': 'o1', 'label': 'cable plano'}]})
    p['steps'][0]['focus'] = ['o1']
    return p


class SceneContractTests(unittest.TestCase):
    def test_local_2d_recovers_overlays_placed_in_steps_by_local_models(self):
        # Gemma places overlay directly into steps
        raw = {
            'schema_version': '1.0', 'kind': 'presentation', 'title': 'Ventana', 'summary': 'Ventana observada',
            'fidelity': 'illustrative',
            'steps': [{'id': 's1', 'kind': 'box', 'step_id': 's1', 'start': [0.4, 0.3], 'end': [0.6, 0.5], 'text': 'Ventana', 'photo': False}]
        }
        validated = validate_2d_plan(raw)
        self.assertEqual(len(validated['steps']), 1)
        self.assertEqual(validated['steps'][0]['title'], 'Ventana')
        self.assertEqual(len(validated['overlays']), 1)
        self.assertEqual(validated['overlays'][0]['kind'], 'box')
        self.assertEqual(validated['overlays'][0]['text'], 'Ventana')
        self.assertEqual(validated['overlays'][0]['step_id'], 's1')

    def test_parse_json_extracts_from_fences_and_commentary_and_cleans_trailing_commas(self):
        sample = {'schema_version': '1.0', 'kind': 'presentation', 'title': 'Test', 'summary': 'Summary',
                  'fidelity': 'conceptual', 'steps': [{'id': 's1', 'title': 'T', 'body': 'B', 'narration': 'N', 'basis': 'observed'}]}
        wrapped = 'Aquí tienes el modelo 3D:\n```json\n' + json.dumps(sample) + '\n```\nEspero que te sirva.'
        parsed = parse_json(wrapped)
        self.assertEqual(parsed['title'], 'Test')
        with_trailing_comma = '{\n  "schema_version": "1.0",\n  "kind": "presentation",\n  "title": "Test",\n  "summary": "Summary",\n  "fidelity": "conceptual",\n  "steps": [\n    {"id": "s1", "title": "T", "body": "B", "narration": "N", "basis": "observed",},\n  ],\n}'
        parsed2 = parse_json(with_trailing_comma)
        self.assertEqual(parsed2['title'], 'Test')

    def test_normalize_model_object_ids_maps_architectural_shapes_and_colors(self):
        candidate = scene_plan()
        candidate['scene']['objects'][0]['shape'] = 'tower'
        candidate['scene']['objects'][1]['shape'] = 'roof'
        candidate['scene']['objects'][0]['color'] = '#f00'
        candidate['scene']['objects'][1]['color'] = '#ABCDEF'
        normalized = normalize_model_object_ids(candidate)
        self.assertEqual(normalized['scene']['objects'][0]['shape'], 'box')
        self.assertEqual(normalized['scene']['objects'][1]['shape'], 'gable')
        self.assertEqual(normalized['scene']['objects'][0]['color'], '#ff0000')
        self.assertEqual(normalized['scene']['objects'][1]['color'], '#abcdef')
        validated = validate_plan(normalize_model_focus(normalized))
        self.assertEqual(validated['scene']['objects'][0]['shape'], 'box')

    def test_a_scene_without_fidelity_inherits_the_one_the_model_gave_on_the_plan_or_the_stated_default(self):
        for plan_fidelity, expected in (('illustrative', 'illustrative'), ('technical', 'conceptual'), ('conceptual', 'conceptual')):
            with self.subTest(plan_fidelity=plan_fidelity):
                raw = scene_plan()
                del raw['scene']['fidelity']
                raw['fidelity'] = plan_fidelity
                fixed = normalize_model_object_ids(raw)
                self.assertEqual(fixed['scene']['fidelity'], expected)
                self.assertNotIn('fidelity', raw['scene'])  # the input is never mutated
                validate_plan(fixed)

    def test_patch_with_null_or_duplicate_focus_is_normalized_cleanly(self):
        base = validate_plan(scene_plan())
        patch = {'schema_version': '1.0', 'kind': 'patch', 'answer': 'Actualizo foco.',
                 'ops': [{'op': 'step.update', 'step_id': 's1', 'focus': None},
                         {'op': 'step.update', 'step_id': 's2', 'focus': ['o1', 'o1']}]}
        updated, answer = apply_patch(base, patch)
        self.assertEqual(answer, 'Actualizo foco.')
        self.assertNotIn('focus', updated['steps'][0])
        self.assertEqual(updated['steps'][1]['focus'], ['o1'])

    def test_local_2d_plan_discards_scene_and_still_rejects_unknown_fields(self):
        candidate = scene_plan()
        candidate['overlays'] = [{'id': 'a1', 'kind': 'box', 'step_id': 's1', 'start': [.1, .1],
                                  'end': [.3, .4], 'text': 'Figura'}]
        result = validate_2d_plan(candidate)
        self.assertNotIn('scene', result)
        self.assertNotIn('focus', result['steps'][0])
        self.assertEqual(result['overlays'][0]['text'], 'Figura')
        self.assertIs(result['overlays'][0]['photo'], False)
        candidate['script'] = 'alert(1)'
        with self.assertRaises(PlanError): validate_2d_plan(candidate)
        one_step = plan()
        one_step['steps'] = one_step['steps'][:1]
        with self.assertRaises(PlanError): validate_plan(one_step)
        self.assertEqual(len(validate_2d_plan(one_step)['steps']), 1)

    def test_local_2d_recovers_an_underfilled_diagram_without_ignoring_unknown_fields(self):
        candidate = plan(diagram={'nodes': [
            {'id': 'd1', 'label': 'Pistón', 'step_id': 's1', 'bounds': [.41, .22, .15, .3]}],
            'edges': [{'from': 'd1', 'to': 'd2', 'label': 'mueve'}]})
        with self.assertRaises(PlanError):
            validate_plan(candidate)
        self.assertNotIn('diagram', validate_2d_plan(candidate))
        candidate['diagram']['nodes'][0]['script'] = 'alert(1)'
        with self.assertRaises(PlanError):
            validate_2d_plan(candidate)

    def test_a_diagram_written_with_opposite_corners_is_read_and_a_box_outside_is_still_rejected(self):
        # What gemma4:31b returned for a real three-part capture: [left, top, right, bottom].
        def diagram(*boxes):
            return plan(diagram={'nodes': [{'id': f'd{i + 1}', 'label': f'Pieza {i + 1}', 'step_id': 's1', 'bounds': box} for i, box in enumerate(boxes)],
                                 'edges': [{'from': 'd1', 'to': 'd2', 'label': 'mueve'}]})
        nodes = validate_plan(diagram([.05, .1, .25, .2], [.35, .1, .55, .2], [.65, .1, .85, .2]))['diagram']['nodes']
        for node, expected in zip(nodes, ([.05, .1, .2, .1], [.35, .1, .2, .1], [.65, .1, .2, .1])):
            for got, want in zip(node['bounds'], expected):
                self.assertAlmostEqual(got, want)
        sized = validate_plan(diagram([.05, .1, .25, .2], [.35, .1, .25, .2]))['diagram']['nodes']
        self.assertEqual([node['bounds'] for node in sized], [[.05, .1, .25, .2], [.35, .1, .25, .2]])
        with self.assertRaises(PlanError):
            validate_plan(diagram([.9, .1, .3, .2], [.35, .1, .55, .2]))

    def test_normalize_model_object_ids_maps_semantic_ids_and_cleans_nulls(self):
        candidate = scene_plan()
        candidate['scene']['objects'][0]['id'] = 'nave'
        candidate['scene']['objects'][1]['id'] = 'torre'
        candidate['scene']['arrows'] = [{'from': 'nave', 'to': 'torre', 'label': 'apoya'}]
        candidate['steps'][0]['focus'] = ['nave']
        candidate['steps'][1]['focus'] = ['torre']
        candidate['scene']['objects'][0]['rotation'] = None
        candidate['scene']['objects'][0]['explode'] = None
        candidate['diagram'] = None
        candidate['overlays'] = None
        candidate['asset'] = None
        normalized = normalize_model_object_ids(candidate)
        self.assertEqual([o['id'] for o in normalized['scene']['objects']], ['o1', 'o2'])
        self.assertEqual(normalized['scene']['arrows'][0]['from'], 'o1')
        self.assertEqual(normalized['scene']['arrows'][0]['to'], 'o2')
        self.assertEqual(normalized['steps'][0]['focus'], ['o1'])
        self.assertEqual(normalized['steps'][1]['focus'], ['o2'])
        validated = validate_plan(normalize_model_focus(normalized))
        self.assertEqual(len(validated['scene']['objects']), 2)

    def test_optional_model_focus_is_dropped_without_relaxing_plan_validation(self):
        response = scene_plan()
        response['steps'][0]['focus'] = 'o1'
        response['steps'][1]['focus'] = ['o9']
        with self.assertRaises(PlanError): validate_plan(response)
        repaired = validate_plan(normalize_model_focus(response))
        self.assertNotIn('focus', repaired['steps'][0])
        self.assertNotIn('focus', repaired['steps'][1])
        response['script'] = 'alert(1)'
        with self.assertRaises(PlanError): validate_plan(normalize_model_focus(response))

    def test_scene_is_validated_normalized_and_focus_is_cross_checked(self):
        result = validate_plan(scene_plan())
        self.assertEqual(result['scene']['objects'][0]['color'], '#2e8b57')
        self.assertEqual(result['scene']['objects'][0]['size'], [4.0, .2, 3.0])
        self.assertEqual(result['steps'][0]['focus'], ['o1'])
        self.assertNotIn('scene', validate_plan(plan()), 'Plans without 3D stay 2D')

    def test_scene_rejects_unlisted_primitives_ranges_refs_and_fidelity(self):
        def variant(change):
            p = scene_plan(); change(p); return p
        cases = {
            'remote asset': lambda p: p['scene']['objects'][0].update(shape='glb'),
            'extra url': lambda p: p['scene']['objects'][0].update(url='https://x/y.glb'),
            'named color': lambda p: p['scene']['objects'][0].update(color='red'),
            'nan': lambda p: p['scene']['objects'][0].update(position=[0, 0, float('nan')]),
            'out of range': lambda p: p['scene']['objects'][0].update(position=[0, 0, 99]),
            'zero size': lambda p: p['scene']['objects'][0].update(size=[0, 1, 1]),
            'bool vector': lambda p: p['scene']['objects'][0].update(size=[True, 1, 1]),
            'too many': lambda p: p['scene'].update(objects=[dict(p['scene']['objects'][0], id=f'o{i}') for i in range(49)]),
            'duplicate id': lambda p: p['scene']['objects'][1].update(id='o1'),
            'arrow unknown': lambda p: p['scene']['arrows'][0].update(to='o9'),
            'arrow self': lambda p: p['scene']['arrows'][0].update(to='o2'),
            'technical scene': lambda p: p['scene'].update(fidelity='technical'),
            'unknown focus': lambda p: p['steps'][1].update(focus=['o7']),
            'focus without scene': lambda p: p.pop('scene'),
        }
        self.assertEqual(MAX_OBJECTS, 48)
        at_limit = variant(lambda p: p['scene'].update(
            objects=[dict(p['scene']['objects'][0], id=f'o{i}') for i in range(48)]))
        self.assertEqual(len(validate_plan(at_limit)['scene']['objects']), 48)
        for name, change in cases.items():
            with self.subTest(name), self.assertRaises(PlanError):
                validate_plan(variant(change))

    def test_object_update_patch_is_whitelisted_and_revalidated(self):
        base = validate_plan(scene_plan())
        result, _ = apply_patch(base, {'schema_version': '1.0', 'kind': 'patch', 'answer': 'Marco la cámara.',
                                       'ops': [{'op': 'object.update', 'object_id': 'o2', 'color': '#FF8800', 'position': [0, 1, 0]},
                                               {'op': 'step.update', 'step_id': 's2', 'focus': ['o2']}]})
        self.assertEqual(result['scene']['objects'][1]['color'], '#ff8800')
        self.assertEqual(result['steps'][1]['focus'], ['o2'])
        self.assertEqual(base['scene']['objects'][1]['color'], '#333333')
        for op in ({'op': 'object.update', 'object_id': 'o9', 'color': '#000000'}, {'op': 'object.update', 'object_id': 'o1'},
                   {'op': 'object.update', 'object_id': 'o1', 'script': 'x'}, {'op': 'object.update', 'object_id': 'o1', 'size': [50, 1, 1]}):
            with self.subTest(op=op), self.assertRaises(PlanError):
                apply_patch(base, {'schema_version': '1.0', 'kind': 'patch', 'answer': 'x', 'ops': [op]})
        with self.assertRaises(PlanError):
            apply_patch(validate_plan(plan()), {'schema_version': '1.0', 'kind': 'patch', 'answer': 'x',
                                                'ops': [{'op': 'object.update', 'object_id': 'o1', 'color': '#000000'}]})


class ContractTests(unittest.TestCase):
    def test_valid_plan_round_trips_and_trims(self):
        p = plan(title='  Límite  ')
        self.assertEqual(validate_plan(p)['title'], 'Límite')
        self.assertEqual(validate_plan(parse_json('```json\n' + json.dumps(p) + '\n```'))['steps'][1]['id'], 's2')
        prefaced = 'Aquí está el resultado:\n@@FENCE@@json\n' + json.dumps(p) + '\n@@FENCE@@\nFin.'
        self.assertEqual(parse_json(prefaced.replace('@@FENCE@@', chr(96) * 3))['title'], p['title'])

    def test_plain_text_diagram_uses_text_only_and_does_not_claim_visual_accuracy(self):
        response = ('La placa utiliza un procesador central. '
                    'Los puertos conectan dispositivos externos. '
                    'La memoria conserva datos durante la ejecución. ')
        visual = plain_text_diagram(response, 'Explícame esta placa')
        self.assertEqual(visual['fidelity'], 'illustrative')
        self.assertNotIn('scene', visual)
        self.assertGreaterEqual(len(visual['diagram']['nodes']), 2)
        self.assertEqual(len(visual['steps']), len(visual['diagram']['nodes']))
        self.assertTrue(all(s['basis'] == 'assumed' for s in visual['steps']))
        self.assertIn('no verificado', visual['summary'])
        self.assertEqual(len(visual['diagram']['edges']), len(visual['steps']) - 1)
        for rejected in ('<script>alert(1)</script>', '{"incomplete":', '@@@',
                         'Lo siento, no puedo analizar esta imagen.',
                         '##########'):
            with self.subTest(rejected=rejected), self.assertRaises(PlanError):
                plain_text_diagram(rejected, 'Explica')

    def test_rejects_extra_fields_bad_enums_ids_sizes_and_versions(self):
        bad = [plan(script='alert(1)'), plan(fidelity='verified'), plan(schema_version='2.0'), plan(kind='patch'),
               plan(steps=plan()['steps'][:1]), plan(steps=plan()['steps'] * 5), plan(title='x' * 121)]
        dup = plan(); dup['steps'][1]['id'] = 's1'; bad.append(dup)
        html = plan(); html['steps'][0]['onclick'] = 'x'; bad.append(html)
        basis = plan(); basis['steps'][0]['basis'] = 'certain'; bad.append(basis)
        ident = plan(); ident['steps'][0]['id'] = '../s1'; bad.append(ident)
        for case in bad:
            with self.subTest(case=str(case)[:60]), self.assertRaises(PlanError):
                validate_plan(case)
        for text in ('Resumen: no es JSON', '[1,2]', '{"a":'):
            with self.subTest(text=text), self.assertRaises(PlanError):
                validate_plan(parse_json(text))


    def test_patch_updates_inserts_removes_and_revalidates(self):
        base = validate_plan(plan())
        new_step = {'id': 's3', 'title': 'Conclusión', 'body': 'El límite es 1.', 'narration': 'Por eso vale 1.', 'basis': 'inferred'}
        result, answer = apply_patch(base, {'schema_version': '1.0', 'kind': 'patch', 'answer': 'Añado la conclusión.', 'ops': [
            {'op': 'step.update', 'step_id': 's2', 'body': 'sin(x)≈x - x³/6'},
            {'op': 'step.insert_after', 'step_id': 's2', 'step': new_step}]})
        self.assertEqual([s['id'] for s in result['steps']], ['s1', 's2', 's3'])
        self.assertEqual(result['steps'][1]['body'], 'sin(x)≈x - x³/6')
        self.assertEqual(result['steps'][0], base['steps'][0], 'Untouched steps are preserved')
        self.assertEqual(answer, 'Añado la conclusión.')
        self.assertEqual(len(base['steps']), 2, 'The base plan is never mutated')

    def test_patch_rejects_unknown_ops_paths_and_invalid_results(self):
        base = validate_plan(plan())
        bad_ops = [[{'op': 'replace', 'path': '/title', 'value': 'x'}], [{'op': 'step.update', 'step_id': 's9', 'title': 'x'}],
                   [{'op': 'step.update', 'step_id': 's1'}], [{'op': 'step.update', 'step_id': 's1', 'html': '<b>'}],
                   [{'op': 'step.remove', 'step_id': 's1'}],  # would leave one step
                   [{'op': 'step.insert_after', 'step_id': 's1', 'step': dict(base['steps'][1])}],  # duplicate id
                   ['step.remove'], [{'op': 'step.remove', 'step_id': 's1'}] * 9]
        for ops in bad_ops:
            with self.subTest(ops=str(ops)[:60]), self.assertRaises(PlanError):
                apply_patch(base, {'schema_version': '1.0', 'kind': 'patch', 'answer': 'x', 'ops': ops})


class StrictSchemaTests(unittest.TestCase):
    def test_strict_schemas_require_every_property_and_keep_objects_closed(self):
        def inspect(node):
            if not isinstance(node, dict): return
            if node.get('type') == 'object':
                properties = node.get('properties', {})
                self.assertEqual(set(node.get('required', ())), set(properties))
                self.assertIs(node.get('additionalProperties'), False)
                for child in properties.values(): inspect(child)
            if node.get('type') == 'array': inspect(node.get('items'))
            for branch in node.get('anyOf', ()): inspect(branch)

        for kind in ('presentation', 'patch'):
            with self.subTest(kind=kind): inspect(output_schema(kind, strict=True))
        self.assertIn('scene', output_schema('presentation')['properties'])
        self.assertNotIn('anyOf', output_schema('presentation')['properties']['scene'])

    def test_only_schema_declared_optional_nulls_are_removed_before_validation(self):
        raw = scene_plan()
        raw.update(diagram=None, overlays=None, asset=None)
        raw['steps'][1]['focus'] = None
        raw['scene']['arrows'] = None
        raw['scene']['objects'][0]['rotation'] = None
        result = validate_plan(normalize_strict_output(raw, output_schema('presentation', strict=True)))
        self.assertNotIn('diagram', result)
        self.assertNotIn('arrows', result['scene'])
        self.assertNotIn('rotation', result['scene']['objects'][0])
        unknown = scene_plan(); unknown['untrusted'] = None
        with self.assertRaises(PlanError):
            validate_plan(normalize_strict_output(unknown, output_schema('presentation', strict=True)))
        invalid_required = plan(); invalid_required['title'] = None
        with self.assertRaises(PlanError):
            validate_plan(normalize_strict_output(invalid_required, output_schema('presentation', strict=True)))
        patch_schema = output_schema('patch', strict=True)
        operation = {name: None for name in patch_schema['properties']['ops']['items']['properties'] if name != 'op'}
        operation.update(op='step.update', step_id='s1', title='Función principal')
        patch = {'schema_version': '1.0', 'kind': 'patch', 'answer': 'Actualizo el título.', 'ops': [operation]}
        updated, _ = apply_patch(validate_plan(plan()), normalize_strict_output(patch, patch_schema))
        self.assertEqual(updated['steps'][0]['title'], 'Función principal')


class MagicPenPresentationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.service = MagicPenService(self.root)
        self.addCleanup(self.service.close)
        self.doc = self.service.acquire(Image.new('RGB', (200, 100), 'white'), {'id': 'test', 'x': 0, 'y': 0})
        self.replies = []

        class Adapter:
            config = {'allow_paid': False, 'providers': [{'name': 'fixture', 'model': 'visual-model', 'protocol': 'anthropic', 'enabled': True,
                      'free_confirmed': True, 'capabilities': ['vision']}]}
            calls = []
            def route(inner, request):
                inner.calls.append(request)
                return {'ok': True, 'message': {'content': self.replies.pop(0)},
                        'route': {'provider_name': 'fixture', 'model': request['model']}}
            def cancel(inner, request_id): return True
        self.adapter = self.service.adapter = Adapter()
        self.service.save({'id': self.doc['id'], 'expected_revision': 1,
                           'selection': {'shape': 'rect', 'bounds': [5, 5, 60, 60]}, 'strokes': []})

    def ask(self, **kw):
        q = self.service.start({'id': self.doc['id'], 'revision': 2, 'question': '¿Qué aparece?', 'provider': 'fixture',
                                'model': 'visual-model', 'selection_mode': 'manual', 'request_id': uuid.uuid4().hex, **kw})
        end = time.monotonic() + 3
        while q['state'] == 'running' and time.monotonic() < end:
            time.sleep(.01)
            q = self.service.query({'id': q['source_id'], 'query_id': q['id']})
        return q

    def test_presentation_is_validated_persisted_and_patched_without_regeneration(self):
        self.replies.append(json.dumps(plan()))
        first = self.ask(format='presentation')
        self.assertEqual(first['state'], 'completed')
        self.assertEqual(first['presentation']['steps'][0]['title'], 'Función')
        system = self.adapter.calls[0]['messages'][0]['content']
        self.assertIn('"kind":"presentation"', system)
        self.assertEqual(self.adapter.calls[0]['generation']['max_tokens'], 12288)  # a detailed 3D plan may be long; the budget caps the spend
        self.replies.append(json.dumps({'schema_version': '1.0', 'kind': 'patch', 'answer': 'Detallo el paso 2.',
                                        'ops': [{'op': 'step.update', 'step_id': 's2', 'title': 'Aproximación'}]}))
        second = self.ask(format='presentation', base_query_id=first['id'], question='¿Por qué el paso 2?')
        self.assertEqual(second['state'], 'completed', second.get('error'))
        self.assertEqual(second['answer'], 'Detallo el paso 2.')
        self.assertEqual([s['title'] for s in second['presentation']['steps']], ['Función', 'Aproximación'])
        self.assertIn('"kind":"patch"', self.adapter.calls[1]['messages'][0]['content'])
        self.assertIn('Presentación actual', self.adapter.calls[1]['messages'][1]['content'][0]['text'])
        reopened = MagicPenService(self.root, self.adapter)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.query({'id': self.doc['id'], 'query_id': second['id']})['presentation'], second['presentation'])

    def test_gemma_probe_can_validate_local_text_to_diagram_without_claiming_structured_output(self):
        self.adapter.config['providers'][0].update(model='gemma4:31b', protocol='openai')
        self.replies.append('La figura roja es un rectángulo. El círculo azul está a su derecha. '
                            'Ambas figuras están separadas y tienen colores distintos.')
        verified = self.service.verify_spatial({'provider': 'fixture', 'model': 'gemma4:31b', 'effort': 'auto'})
        self.assertEqual(verified['state'], 'ready')
        self.assertIs(verified['structured_output'], False)
        self.assertIs(verified['text_diagram'], True)

    def test_gemma_prose_generates_a_deterministic_2d_visual_with_notice(self):
        self.adapter.config['providers'][0].update(model='gemma4:31b', protocol='openai')
        self.replies.append('La imagen contiene una placa con puertos. La entrada conecta periféricos. '
                            'Los datos se procesan en el chip principal. Luego se genera la salida.')
        result = self.ask(format='presentation', model='gemma4:31b')
        self.assertEqual(result['state'], 'completed', result.get('error'))
        self.assertIn('diagram', result['presentation'])
        self.assertNotIn('scene', result['presentation'])
        self.assertIn('no devolvió JSON', result['visual_notice'])
        self.assertNotIn('output_schema', self.adapter.calls[-1]['generation'])

    def test_a_quota_error_suggests_other_connected_models_and_a_number_inside_text_is_not_a_quota_error(self):
        from unittest.mock import patch
        self.adapter.config['providers'].append({'name': 'other', 'model': 'other-vision', 'protocol': 'openai', 'enabled': True,
                                                 'free_confirmed': True, 'capabilities': ['vision']})
        for message, suggests in (('HTTP 429: demasiadas solicitudes', True), ('Límite de uso de 5 horas alcanzado', True), ('El archivo mide 14290 bytes', False)):
            with self.subTest(message=message), patch.object(self.adapter, 'route', return_value={'ok': False, 'error': {'message': message}}):
                result = self.ask(format='presentation')
                self.assertEqual(result['state'], 'failed')
                self.assertIn(message, result['error'])
                self.assertEqual('other:other-vision' in result['error'], suggests, result['error'])

    IDENTIFICATION = json.dumps({'objeto': 'Placa de circuitos', 'categoria': 'electrico', 'descripcion': 'Placa con puertos.', 'buscar': ['placa'],
                                 'componentes': [{'nombre': 'Placa base', 'forma': 'placa', 'proporcion': 'todo el conjunto', 'material': 'fibra'}], 'dudas': ['no se ve el reverso']})

    def ask_3d(self, *replies, question='Explícame este objeto en 3D'):
        self.adapter.config['providers'][0]['model'] = 'claude-sonnet-5-5'
        self.replies.extend(replies)
        return self.ask(format='presentation', model='claude-sonnet-5-5', question=question)

    def test_explicit_3d_request_identifies_first_and_gives_the_plan_that_analysis_after_the_stable_prefix(self):
        result = self.ask_3d(self.IDENTIFICATION, json.dumps(scene_plan()))
        self.assertEqual(result['state'], 'completed', result.get('error'))
        self.assertEqual(len(self.adapter.calls), 2)
        identify, plan = self.adapter.calls
        self.assertIn('analista técnico', identify['messages'][0]['content'])
        self.assertLess(identify['generation']['max_tokens'], 2000)
        self.assertNotIn('ANÁLISIS PREVIO', plan['messages'][0]['content'])  # the cacheable system prefix never changes with the image
        self.assertIn('ANÁLISIS PREVIO DE LA IMAGEN', plan['messages'][1]['content'][0]['text'])
        self.assertIn('Placa de circuitos', plan['messages'][1]['content'][0]['text'])
        self.assertEqual(result['blueprint']['objeto'], 'Placa de circuitos')
        self.assertIn('una respuesta sin scene se rechaza', plan['messages'][0]['content'])
        if 'output_schema' in plan['generation']:
            self.assertEqual(plan['generation']['output_schema']['required'], ['plan_json'])

    def test_a_failed_identification_never_blocks_the_plan(self):
        result = self.ask_3d('esto no es json', json.dumps(scene_plan()))
        self.assertEqual(result['state'], 'completed', result.get('error'))
        self.assertNotIn('blueprint', result)
        self.assertNotIn('ANÁLISIS PREVIO', self.adapter.calls[1]['messages'][1]['content'][0]['text'])

    def test_an_invalid_plan_is_repaired_once_with_its_own_text_and_the_exact_error(self):
        bad = 'Aquí tienes el modelo, pero sin JSON.'
        result = self.ask_3d(self.IDENTIFICATION, bad, json.dumps(scene_plan()))
        self.assertEqual(result['state'], 'completed', result.get('error'))
        self.assertEqual(result['repairs'], 1)
        retry = self.adapter.calls[2]['messages']
        self.assertEqual([m['role'] for m in retry[-2:]], ['assistant', 'user'])
        self.assertEqual(retry[-2]['content'], bad)
        self.assertIn('no pasó la validación', retry[-1]['content'])
        self.assertNotEqual(self.adapter.calls[2]['request_id'], self.adapter.calls[1]['request_id'])  # a replay can never return the failed answer

    def test_an_explicit_3d_answer_without_a_scene_is_rejected_and_repaired(self):
        diagram_only = scene_plan()
        del diagram_only['scene']
        result = self.ask_3d(self.IDENTIFICATION, json.dumps(diagram_only), json.dumps(scene_plan()))
        self.assertEqual(result['state'], 'completed', result.get('error'))
        self.assertEqual(result['repairs'], 1)
        self.assertIn('scene', result['presentation'])
        self.assertIn('escena 3D', self.adapter.calls[2]['messages'][-1]['content'])
        failed = self.ask_3d(self.IDENTIFICATION, json.dumps(diagram_only), json.dumps(diagram_only))
        self.assertEqual(failed['state'], 'failed')
        self.assertNotIn('presentation', failed)

    def test_a_non_3d_question_is_not_forced_to_have_a_scene_and_costs_one_call(self):
        plain = scene_plan()
        del plain['scene']
        self.adapter.config['providers'][0]['model'] = 'claude-sonnet-5-5'
        self.replies.append(json.dumps(plain))
        result = self.ask(format='presentation', model='claude-sonnet-5-5', question='¿Cómo funciona?')
        self.assertEqual(result['state'], 'completed', result.get('error'))
        self.assertEqual(len(self.adapter.calls), 1)

    def test_the_budget_stops_paid_calls_before_they_are_made(self):
        self.adapter.config['providers'][0].update(free_confirmed=False, billing_allowed=True, kind='anthropic')
        self.service.budget.configure(limit_usd=0.01)
        self.service.budget.record({'name': 'fixture', 'model': 'visual-model', 'kind': 'anthropic', 'billing_allowed': True},
                                   {'input_tokens': 10000, 'output_tokens': 5000})
        result = self.ask_3d(self.IDENTIFICATION, json.dumps(scene_plan()))
        self.assertEqual(result['state'], 'failed')
        self.assertIn('presupuesto', result['error'].lower())
        self.assertEqual(self.adapter.calls, [])

    def test_calls_of_a_paid_connection_are_counted_and_reported(self):
        self.adapter.config['providers'][0].update(free_confirmed=False, billing_allowed=True, kind='anthropic', usd_per_mtok_in=1, usd_per_mtok_out=5)
        original = self.adapter.route
        def with_usage(request):
            reply = original(request)
            reply['usage'] = {'input_tokens': 1000, 'output_tokens': 2000, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0}
            return reply
        self.adapter.route = with_usage
        result = self.ask_3d(self.IDENTIFICATION, json.dumps(scene_plan()))
        self.assertEqual(result['state'], 'completed', result.get('error'))
        self.assertEqual(result['usage']['output_tokens'], 4000)  # identification + plan
        self.assertAlmostEqual(self.service.budget.summary()['spent_usd'], 2 * (1000 + 2000 * 5) / 1_000_000, places=4)
        self.assertEqual(self.service.capabilities()['budget']['limit_usd'], 5.0)

    def render_png(self, size=(64, 48)):
        import base64, io
        buffer = io.BytesIO()
        Image.new('RGBA', size, (200, 40, 40, 255)).save(buffer, format='PNG')
        return 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode()

    def test_compare_mode_sends_the_original_and_the_render_and_applies_the_corrections_as_a_patch(self):
        first = self.ask_3d(self.IDENTIFICATION, json.dumps(scene_plan()))
        self.assertEqual(first['state'], 'completed', first.get('error'))
        patch = {'schema_version': '1.0', 'kind': 'patch', 'answer': 'Corregí el color de la placa.',
                 'ops': [{'op': 'object.update', 'object_id': 'o1', 'color': '#336699'}]}
        self.replies.append(json.dumps(patch))
        before = len(self.adapter.calls)
        result = self.ask(format='presentation', model='claude-sonnet-5-5', base_query_id=first['id'], compare_scene=self.render_png(),
                          question='Compara el modelo con la imagen original y corrige las diferencias.')
        self.assertEqual(result['state'], 'completed', result.get('error'))
        self.assertEqual(len(self.adapter.calls), before + 1)  # one call: no identification pass for a correction
        call = self.adapter.calls[-1]
        images = [part for part in call['messages'][1]['content'] if part['type'] == 'image_url']
        self.assertEqual(len(images), 2)
        self.assertIn('MODO COMPARAR Y CORREGIR', call['messages'][0]['content'])
        self.assertIn('Imagen 2: el render actual', call['messages'][1]['content'][0]['text'])
        self.assertEqual(next(o for o in result['presentation']['scene']['objects'] if o['id'] == 'o1')['color'].lower(), '#336699')

    def test_compare_mode_needs_a_base_presentation_and_a_real_png(self):
        for body in ({'compare_scene': self.render_png()}, {'base_query_id': 'a' * 32, 'compare_scene': 'data:image/png;base64,no'},
                     {'base_query_id': 'a' * 32, 'compare_scene': 'x' * 10}):
            with self.subTest(body=list(body)), self.assertRaises(ValueError):
                self.service.start({'id': self.doc['id'], 'revision': 2, 'question': 'x', 'provider': 'fixture', 'model': 'visual-model',
                                    'selection_mode': 'manual', 'request_id': uuid.uuid4().hex, 'format': 'presentation', **body})

    def test_explicit_3d_request_prioritizes_a_bounded_complete_scene(self):
        self.adapter.config['providers'][0]['model'] = 'claude-sonnet-5-5'
        self.replies.extend([self.IDENTIFICATION, json.dumps(scene_plan())])
        result = self.ask(format='presentation', model='claude-sonnet-5-5',
                          question='Explícame este objeto en 3D')
        self.assertEqual(result['state'], 'completed', result.get('error'))
        contract = self.adapter.calls[-1]['messages'][0]['content']
        self.assertIn('GEOMETRÍA tipada', contract)
        self.assertIn('geometry_library', contract)
        self.assertIn('Construye por subsistemas con group', contract)
        self.assertIn('scene', result['presentation'])

    def test_anthropic_3d_does_not_silently_turn_invalid_json_into_a_fake_model(self):
        self.adapter.config['providers'][0]['model'] = 'claude-sonnet-5-5'
        self.replies.extend(['Este es un mecanismo con engranajes, pero no tengo JSON.'] * 2)  # the answer and its one automatic repair
        result = self.ask(format='presentation', model='claude-sonnet-5-5')
        self.assertEqual(result['state'], 'failed')
        self.assertNotIn('presentation', result)
        self.assertIn('JSON válido', result['error'])
        self.assertEqual(len(self.adapter.calls), 2)

    def test_truncated_spatial_output_gets_one_compact_retry_and_is_then_identified(self):
        self.adapter.config['providers'][0]['model'] = 'claude-sonnet-5-5'
        original_route = self.adapter.route
        def truncated(request):
            result = original_route(request)
            result['finish_reason'] = 'length'
            return result
        self.adapter.route = truncated
        self.replies.extend(['La imagen muestra una placa de circuitos.'] * 2)
        result = self.ask(format='presentation', model='claude-sonnet-5-5')
        self.assertEqual(result['state'], 'failed')
        self.assertIn('agotó los tokens', result['error'])
        self.assertEqual(len(self.adapter.calls), 2)
        self.assertIn('se cortó por longitud', self.adapter.calls[1]['messages'][-1]['content'])
        self.assertEqual(self.adapter.calls[-1]['generation']['max_tokens'], 12288)

    def test_gemma_visual_route_uses_prompted_2d_without_native_schema(self):
        local = self.adapter.config['providers'][0]
        local.update(model='gemma4:31b', protocol='openai')
        response = scene_plan()
        response['steps'][0]['body'] = 'Se ven una figura roja y un círculo azul en la imagen.'  # the aptitude test needs proof that the model saw both figures
        response['overlays'] = [{'id': 'a1', 'kind': 'box', 'step_id': 's1', 'start': [.1, .1],
                                'end': [.3, .4], 'text': 'Placa', 'photo': False}]
        probe = plan(); probe['steps'][0]['body'] = 'Se ven una figura roja y un círculo azul en la imagen.'  # 2D answer: aptitude = 2D only
        self.replies.extend((json.dumps(probe), json.dumps(response)))
        verified = self.service.verify_spatial({'provider': 'fixture', 'model': 'gemma4:31b', 'effort': 'auto'})
        self.assertEqual(verified['verdict'], 'apto_2d')
        self.assertFalse(verified['structured_output'])
        query = self.ask(format='presentation', model='gemma4:31b')
        self.assertEqual(query['state'], 'completed', query.get('error'))
        self.assertNotIn('scene', query['presentation'])
        self.assertEqual(query['presentation']['overlays'][0]['text'], 'Placa')
        self.assertNotIn('output_schema', self.adapter.calls[-1]['generation'])
        self.assertIn('No añadas scene', self.adapter.calls[-1]['messages'][0]['content'])
        self.assertFalse(self.service.capabilities()['vision'][0]['spatial_3d'])

    def test_codex_verification_and_canvas_use_strict_schema_and_accept_null_optionals(self):
        codex_plan = plan(scene=None, asset=None, diagram=None, overlays=None)
        codex_plan['steps'][0]['body'] = 'Se ven una figura roja y un círculo azul en la imagen.'
        for step in codex_plan['steps']: step['focus'] = None
        codex_plan['steps'][1]['focus'] = ['o9']
        chosen = {'name': '@codex', 'model': 'gpt-6.1-sol', 'spatial_3d': True, 'efforts': ['low', 'medium', 'high', 'xhigh', 'max']}

        class CodexProvider:
            def __init__(inner): inner.calls = []
            def generate_spatial(inner, request, **_kwargs):
                inner.calls.append(request)
                return {'ok': True, 'message': {'content': json.dumps(codex_plan)},
                        'route': {'provider_name': '@codex', 'model': 'gpt-6.1-sol'}}

        codex = self.service.codex_provider = CodexProvider()
        self.service._provider = lambda _request: chosen
        verified = self.service.verify_spatial({'provider': '@codex', 'model': 'gpt-6.1-sol', 'effort': 'auto'})
        self.assertEqual((verified['provider'], verified['model']), ('@codex', 'gpt-6.1-sol'))
        result = self.ask(format='presentation', provider='@codex', model='gpt-6.1-sol')
        self.assertEqual(result['state'], 'completed', result.get('error'))
        self.assertNotIn('scene', result['presentation'])
        self.assertTrue(all('focus' not in step for step in result['presentation']['steps']))
        for index, request in enumerate(codex.calls):
            schema = request['generation']['output_schema']
            self.assertEqual(set(schema['properties']), set(schema['required']))
            if index == 0:
                self.assertEqual(schema['properties']['scene']['anyOf'][1], {'type': 'null'})
            else:
                self.assertEqual(schema['properties'], {'plan_json': {'type': 'string'}})
            self.assertFalse(request['allow_paid'])

    def test_auto_effort_uses_supported_levels_for_new_scene_and_followup(self):
        self.adapter.config['providers'][0]['model'] = 'claude-opus-4-6'
        self.replies.append(json.dumps(plan()))
        first = self.ask(format='presentation', model='claude-opus-4-6')
        self.assertEqual(first['state'], 'completed', first.get('error'))
        self.assertEqual(self.adapter.calls[-1]['generation']['effort'], 'medium')
        self.replies.append(json.dumps({'schema_version': '1.0', 'kind': 'patch', 'answer': 'Lo explico con más detalle.', 'ops': []}))
        second = self.ask(format='presentation', model='claude-opus-4-6', base_query_id=first['id'], question='¿Puedes explicar en detalle por qué ocurre?')
        self.assertEqual(second['state'], 'completed', second.get('error'))
        self.assertEqual(self.adapter.calls[-1]['generation']['effort'], 'high')
        self.assertEqual(MagicPenService._effective_effort({'effort': 'auto', 'base_query_id': first['id'], 'question': '¿Qué pieza es?'},
                                                           {'efforts': ['medium', 'high']}), None)
        self.assertEqual(MagicPenService._effective_effort({'effort': 'auto', 'base_query_id': first['id'], 'question': 'Cambia el color de la pieza.'},
                                                           {'efforts': ['low', 'medium', 'high']}), 'low')

    def test_invalid_model_output_fails_closed_and_text_mode_is_unchanged(self):
        self.replies.extend(['<script>alert(1)</script>'] * 2)
        failed = self.ask(format='presentation')
        self.assertEqual(failed['state'], 'failed')
        self.assertNotIn('presentation', failed)
        self.assertIn('presentación válida', failed['error'])
        self.replies.append('Resumen: texto normal.')
        text = self.ask()
        self.assertEqual((text['state'], text['response']), ('completed', 'Resumen: texto normal.'))
        self.assertNotIn('format', text)
        self.assertNotIn('kind', self.adapter.calls[2]['messages'][0]['content'])

    def test_patch_requires_existing_presentation_on_current_revision(self):
        self.replies.append('Resumen: texto.')
        text = self.ask()
        for kw in ({'base_query_id': text['id'], 'format': 'presentation'}, {'base_query_id': uuid.uuid4().hex, 'format': 'presentation'}):
            with self.subTest(kw=kw), self.assertRaisesRegex(ValueError, 'STALE_PRESENTATION'):
                self.ask(**kw)
        for kw in ({'base_query_id': text['id']}, {'format': 'html'}, {'format': 'presentation', 'base_query_id': '../x'}):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.ask(**kw)
        self.assertEqual(len(self.adapter.calls), 1, 'Rejected requests never reach the model')

    def test_scene_png_export_is_verified_exclusive_and_bounded(self):
        import base64, hashlib, io
        def data_url(image, fmt='PNG'):
            buf = io.BytesIO(); image.save(buf, format=fmt)
            return f'data:image/{fmt.lower()};base64,' + base64.b64encode(buf.getvalue()).decode()
        out = self.root / 'exports'
        body = {'id': self.doc['id'], 'revision': 2, 'kind': 'scene', 'directory': str(out), 'name': 'leccion-escena',
                'image': data_url(Image.new('RGBA', (64, 40), (20, 120, 200, 255)))}
        receipt = self.service.export(body)
        self.assertTrue(receipt['verified'])
        self.assertEqual(receipt['sha256'], hashlib.sha256((out / 'leccion-escena.png').read_bytes()).hexdigest())
        with Image.open(out / 'leccion-escena.png') as saved:
            self.assertEqual(saved.size, (64, 40))
        with self.assertRaises(FileExistsError):
            self.service.export(body)
        for name, image in {'jpeg': data_url(Image.new('RGB', (8, 8)), 'JPEG'), 'not base64': 'data:image/png;base64,@@@',
                            'too large': data_url(Image.new('L', (4097, 2))), 'over body limit': 'data:image/png;base64,' + 'A' * 2_000_000,
                            'missing': None}.items():
            with self.subTest(name), self.assertRaisesRegex(ValueError, 'PNG'):
                self.service.export({**body, 'name': 'otra', 'image': image})
        self.assertFalse((out / 'otra.png').exists())


if __name__ == '__main__':
    unittest.main()
