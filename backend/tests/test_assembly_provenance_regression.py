"""Regression coverage for staged assembly provenance and cache invalidation."""
from __future__ import annotations

import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.magic_pen import MagicPenService


def design():
    return {
        'title': 'Mecanismo de referencia', 'summary': 'Dos subconjuntos.',
        'subsystems': [
            {'key': 'a1', 'name': 'Engranaje', 'purpose': 'Transmitir movimiento.',
             'material_notes': 'Acero templado con acabado satinado oscuro.',
             'components': ['Rueda'], 'position': [0, 0, 0], 'size': [2, 2, 1]},
            {'key': 'a2', 'name': 'Soporte', 'purpose': 'Sujetar el eje.',
             'material_notes': 'Aluminio anodizado mate, coherente con el conjunto.',
             'components': ['Soporte'], 'position': [2, 0, 0], 'size': [1, 1, 1]},
        ],
        'steps': [
            {'id': f's{i}', 'title': f'Paso {i}', 'body': 'Componentes de referencia.',
             'narration': 'Vista del mecanismo.', 'basis': 'assumed', 'focus_groups': ['a2']}
            for i in range(1, 5)
        ],
    }


def gear(radius=.6):
    return {'objects': [{'id': 'o1', 'label': 'Rueda', 'position': [0, 0, 0],
                         'feature': {'name': 'spur_gear', 'params': {'radius': radius}}}],
            'component_bindings': {'Rueda': ['o1']}}


def support(label='Soporte anterior'):
    return {'objects': [{'id': 'o101', 'label': label, 'shape': 'box', 'size': [1, 1, 1],
                         'position': [2, 0, 0], 'color': '#667788'}],
            'component_bindings': {'Soporte': ['o101']}}


def patch_plan(ops):
    return {'schema_version': '1.0', 'kind': 'patch', 'answer': 'Montaje revisado.', 'ops': ops}


class AssemblyProvenanceRegressionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.service = MagicPenService(self.directory.name)
        self.addCleanup(self.service.close)
        self.job = {
            'id': 'a' * 32, 'source_id': 'b' * 32,
            'query': {'question': 'Mecanismo de referencia', 'selection': {'bounds': [0, 0, 10, 10]}},
            'snapshot': {'source': {'sha256': 'c' * 64}}, 'cancel': threading.Event(),
        }
        self.request = {'generation': {}, 'messages': [
            {'role': 'system', 'content': ''},
            {'role': 'user', 'content': [{'type': 'text', 'text': 'Mecanismo de referencia'}]},
        ]}
        self.provider = {'name': 'fixture', 'model': 'fixture-model', 'protocol': 'openai'}

    def run_with(self, replies):
        responses = list(copy.deepcopy(replies))
        self.provider_prompts = []

        def provider_call(*args):
            call = args[2]
            self.provider_prompts.append(call['messages'][1]['content'][0]['text'])
            return {'ok': True, 'message': {'content': json.dumps(responses.pop(0))},
                    'usage': {'output_tokens': 1}}

        with patch.object(self.service, '_call', side_effect=provider_call) as call, \
             patch.object(self.service, '_replace_query'):
            result = self.service._generate_assembly(self.job, self.provider, self.request)
        self.assertEqual(responses, [])
        return json.loads(result['message']['content']), call.call_count

    def test_material_notes_reach_the_actual_subsystem_generation_stage(self):
        self.run_with([design(), gear(), support(), patch_plan([])])
        self.assertIn('Acero templado con acabado satinado oscuro.', self.provider_prompts[1])
        self.assertIn('GUÍA DE MATERIALES', self.provider_prompts[1])
        self.assertIn('Aluminio anodizado mate', self.provider_prompts[2])

    def test_regenerated_predecessor_invalidates_subsequent_subsystems(self):
        self.run_with([design(), gear(), support(), patch_plan([])])
        cache_files = list((Path(self.directory.name) / 'magic-pen' / 'assembly-cache').glob('*.json'))
        self.assertEqual(len(cache_files), 1)
        cache = json.loads(cache_files[0].read_text(encoding='utf-8'))
        cache['subsystem_sources'][0]['component_bindings'] = {}
        cache_files[0].write_text(json.dumps(cache), encoding='utf-8')

        changed, calls = self.run_with([gear(.7), support('Soporte regenerado'), patch_plan([])])
        self.assertEqual(calls, 3, 'Both subsystems and the assembly must be rebuilt after predecessor failure')
        self.assertEqual(changed['scene']['objects'][1]['label'], 'Soporte regenerado')
        self.assertFalse(any(item.get('cached') and item.get('stage') == 'part2'
                             for item in self.job['assembly_receipts']))

    def test_invalid_final_contact_pass_keeps_the_built_parts(self):
        # Real gemma4:31b failure: one pipe attached to two bodies, twice. Four valid parts were being thrown away.
        twice = patch_plan([{'op': 'scene.update', 'constraints': [
            {'id': 'c1', 'kind': 'attach', 'object_id': 'o101', 'target_id': 'o1'},
            {'id': 'c2', 'kind': 'attach', 'object_id': 'o101', 'target_id': 'o1'}]}])
        plan, calls = self.run_with([design(), gear(), support(), twice, twice])
        self.assertEqual(calls, 5)
        self.assertEqual({'o1', 'o101'}, {item['id'] for item in plan['scene']['objects']})
        self.assertIn('se conservan las piezas', self.job['assembly_notice'])
        self.assertTrue(self.job['assembly_receipts'][-1]['skipped'])

    def test_retained_skill_requires_its_geometry_to_survive_assembly_patch(self):
        self.run_with([design(), gear(), support(), patch_plan([])])
        self.assertEqual([entry['skill_id'] for entry in self.job['assembly_feature_calls']], ['spur_gear'])

        for operation in (
            {'op': 'object.remove', 'object_id': 'o1'},
            {'op': 'object.update', 'object_id': 'o1',
             'geometry': {'op': 'extrude', 'profile': [[-1, -1], [1, -1], [1, 1], [-1, 1]], 'depth': .2}},
        ):
            with self.subTest(operation=operation['op']), tempfile.TemporaryDirectory() as tmp:
                service = MagicPenService(tmp)
                try:
                    responses = iter([design(), gear(), support(), patch_plan([operation])])
                    with patch.object(service, '_call', side_effect=lambda *_: {
                            'ok': True, 'message': {'content': json.dumps(next(responses))}, 'usage': {}}), \
                         patch.object(service, '_replace_query'):
                        service._generate_assembly(self.job, self.provider, self.request)
                    self.assertEqual(self.job['assembly_feature_calls'], [])
                finally:
                    service.close()

    def test_composite_skill_trace_is_removed_if_its_geometry_is_replaced(self):
        composite = {'objects': [{'id': 'o1', 'label': 'Conjunto', 'construction': {
            'kind': 'group', 'label': 'Soporte', 'children': [
                {'kind': 'skill', 'label': 'Rueda', 'name': 'spur_gear', 'params': {'radius': .6}}]}}],
            'component_bindings': {'Rueda': ['o1']}}
        self.run_with([design(), composite, support(), patch_plan([])])
        self.assertEqual([entry['skill_id'] for entry in self.job['assembly_feature_calls']], ['spur_gear'])
        with tempfile.TemporaryDirectory() as tmp:
            service = MagicPenService(tmp)
            try:
                operation = {'op': 'object.update', 'object_id': 'o1', 'geometry': {
                    'op': 'extrude', 'profile': [[-1, -1], [1, -1], [1, 1], [-1, 1]], 'depth': .2}}
                responses = iter([design(), composite, support(), patch_plan([operation])])
                with patch.object(service, '_call', side_effect=lambda *_: {
                        'ok': True, 'message': {'content': json.dumps(next(responses))}, 'usage': {}}), \
                     patch.object(service, '_replace_query'):
                    service._generate_assembly(self.job, self.provider, self.request)
                self.assertEqual(self.job['assembly_feature_calls'], [])
            finally:
                service.close()


if __name__ == '__main__':
    unittest.main()
