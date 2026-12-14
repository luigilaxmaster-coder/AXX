import hashlib
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from backend.magic_pen import MagicPenService
from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.spatial.sculta_adapter import compile_component, run_component, ScultaCancelled, ScultaUnavailable
from backend.spatial.offline_glb import validate_offline_glb
from backend.tests.test_offline_glb import triangle


def spec():
    return {'units': 'mm', 'base': {'kind': 'box', 'x': 4, 'y': 3, 'z': 1},
            'operations': [{'kind': 'difference', 'solid': {'kind': 'cylinder', 'radius': .3, 'height': 2},
                            'at': [1, 0, 0]}]}


class ScultaAdapterTests(unittest.TestCase):
    def test_cancellation_terminates_and_waits_for_local_worker(self):
        cancel = threading.Event()
        class Process:
            args = ['fixture']
            returncode = None
            stopped = False
            waited = False
            def communicate(self, input=None, timeout=None):
                cancel.set()
                raise subprocess.TimeoutExpired(self.args, timeout)
            def poll(self):
                return self.returncode
            def terminate(self):
                self.stopped = True
                self.returncode = 1
            def wait(self, timeout=None):
                self.waited = True
                return self.returncode
        process = Process()
        with open(sys.executable, 'rb') as binary:
            digest = hashlib.sha256(binary.read()).hexdigest()
        with patch.dict('os.environ', {'AXX_SCULTA_PATH': sys.executable, 'AXX_SCULTA_SHA256': digest}), \
             patch('backend.spatial.sculta_adapter.subprocess.Popen', return_value=process):
            with self.assertRaises(ScultaCancelled):
                run_component(spec(), cancelled=cancel)
        self.assertTrue(process.stopped and process.waited)

    def test_component_runs_through_approved_command_and_readback(self):
        scene, raw = triangle()
        scene['units'] = 'mm'
        digest = hashlib.sha256(raw).hexdigest()
        built = {'bytes': raw, 'sha256': digest, 'inspection': validate_offline_glb(raw),
                 'engine_sha256': 'a' * 64, 'upstream_reference': 'reference',
                 'script_sha256': 'b' * 64, 'units': 'mm', 'visual_quality_verified': False}
        with tempfile.TemporaryDirectory() as root:
            service = MagicPenService(root)
            executor = ActionExecutor(db_path=service.root/'actions-test.db', workspace_root=root)
            commands = CommandService(executor)
            try:
                for flag in ('magic_scene_v2', 'cad_worker_v1', 'asset_gate_mcp_v1'):
                    service.evolution_flags.set_flag(flag, True, actor='test')
                service.scenes_v2.create_document(scene)
                executor.runtime_services['magic_pen_provider'] = lambda: service
                pending = commands.prepare('axx.spatial.sculta_component', {'document_id': 'scene',
                    'base_revision': 1, 'object_id': 'component', 'name': 'Componente', 'spec': spec()})
                self.assertEqual(pending['state'], 'awaiting_approval')
                with patch('backend.spatial.sculta_adapter.run_component', return_value=built):
                    result = commands.execute(pending['operation_id'], approved=True)
                self.assertEqual(result['state'], 'succeeded', result)
                self.assertTrue(result['postconditions_passed'])
                self.assertEqual(service.scenes_v2.get_document('scene')['revision'], 2)
                missing = commands.prepare('axx.spatial.sculta_component', {'document_id': 'scene',
                    'base_revision': 2, 'object_id': 'other', 'name': 'Otro', 'spec': spec()})
                with patch.dict('os.environ', {'AXX_SCULTA_PATH': '', 'AXX_SCULTA_SHA256': ''}):
                    blocked = commands.execute(missing['operation_id'], approved=True)
                self.assertEqual(blocked['state'], 'failed', blocked)
                self.assertEqual(service.scenes_v2.get_document('scene')['revision'], 2)
                pending = commands.prepare('axx.spatial.sculta_component', {'document_id': 'scene',
                    'base_revision': 2, 'object_id': 'recovered', 'name': 'Recuperado', 'spec': spec()})
                original_build = service.build_sculta_component_v2
                def interrupted(**kwargs):
                    original_build(**kwargs)
                    raise RuntimeError('Interrupted after scene commit')
                with patch('backend.spatial.sculta_adapter.run_component', return_value={**built, 'bytes': raw}) as worker, \
                     patch.object(service, 'build_sculta_component_v2', side_effect=interrupted):
                    unknown = commands.execute(pending['operation_id'], approved=True)
                    self.assertEqual(unknown['state'], 'unknown')
                    recovered = commands.reconcile(pending['operation_id'])
                    self.assertEqual(recovered['state'], 'succeeded', recovered)
                    self.assertEqual(worker.call_count, 1)
                    self.assertEqual(recovered['output']['revision'], 3)
                    self.assertEqual(commands.reconcile(pending['operation_id'])['state'], 'succeeded')
            finally:
                commands.close()
                executor.close()
                service.close()

    def test_closed_translation_and_optional_engine(self):
        self.assertIn('cut(cyl(0.3,2),at=(1,0,0))', compile_component(spec()))
        self.assertIn('box(4,1,3)', compile_component(spec()))
        shifted = spec()
        shifted['operations'][0]['at'] = [1, 2, 3]
        self.assertIn('at=(1,-3,2)', compile_component(shifted))
        shifted['operations'].extend([{'kind': 'bevel', 'width': .1},
                                      {'kind': 'shell', 'thickness': .2, 'open_top': True}])
        self.assertIn('bevel(all,0.1,segs=1) | shell(0.2,open_top=true)', compile_component(shifted))
        bad = spec()
        bad['base']['x'] = '1);load("secret")'
        with self.assertRaises(ValueError):
            compile_component(bad)
        with patch.dict('os.environ', {'AXX_SCULTA_PATH': '', 'AXX_SCULTA_SHA256': ''}):
            with self.assertRaises(ScultaUnavailable):
                run_component(spec())

    def test_profiles_and_loft_follow_vie_axes_and_reject_invalid_contours(self):
        profile = [[-40, -20], [40, -20], [40, 20], [-40, 20]]
        hole = [[-3, -2], [3, -2], [3, 2], [-3, 2]]
        component = {'units': 'mm', 'base': {'kind': 'extrude_profile', 'profile': profile,
                      'holes': [hole], 'height': 8}, 'operations': []}
        script = compile_component(component)
        self.assertIn('extrude2d([(-40,20),(40,20),(40,-20),(-40,-20)],-4,4,holes=', script)
        component['base'] = {'kind': 'loft', 'sections': [
            {'y': -2, 'profile': profile}, {'y': 3, 'profile': hole}]}
        self.assertIn('loft([(-2,', compile_component(component))
        component['base']['sections'][1]['y'] = -3
        with self.assertRaises(ValueError):
            compile_component(component)
        component['base'] = {'kind': 'extrude_profile', 'profile': [[0, 0], [2, 2], [0, 2], [2, 0]],
                             'holes': [], 'height': 1}
        with self.assertRaises(ValueError):
            compile_component(component)

    def test_curved_routes_and_threads_are_bounded_and_axis_converted(self):
        component = {'units': 'mm', 'base': {'kind': 'tube_path', 'path': [[0, 0, 0], [1, 2, 3]],
                     'radius': .3}, 'operations': []}
        self.assertIn('tube([(0,0,0),(1,-3,2)],r=0.3)', compile_component(component))
        component['base']['path'].append([1, 2, 3])
        with self.assertRaises(ValueError):
            compile_component(component)
        component['base'] = {'kind': 'thread', 'minor_radius': 1, 'major_radius': 1.3,
                             'pitch': .5, 'turns': 5}
        self.assertIn('thread(1,1.3,0.5,5)', compile_component(component))
        component['base']['major_radius'] = 1
        with self.assertRaises(ValueError):
            compile_component(component)

    def test_material_presets_translate_only_supported_pbr_factors(self):
        component = spec()
        component['material'] = 'tempered_glass'
        result = compile_component(component)
        self.assertIn('transmission=0.82', result)
        self.assertIn('ior=1.52', result)
        self.assertNotIn('clearcoat', result)
        component['material'] = 'untrusted\") | load("secret")'
        with self.assertRaises(ValueError):
            compile_component(component)

    def test_component_is_registered_in_revisioned_scene(self):
        scene, raw = triangle()
        scene['units'] = 'mm'
        digest = hashlib.sha256(raw).hexdigest()
        built = {'bytes': raw, 'sha256': digest, 'inspection': validate_offline_glb(raw),
                 'engine_sha256': 'a' * 64, 'upstream_reference': 'reference',
                 'script_sha256': 'b' * 64, 'units': 'mm', 'visual_quality_verified': False}
        with tempfile.TemporaryDirectory() as root:
            service = MagicPenService(root)
            try:
                for flag in ('magic_scene_v2', 'cad_worker_v1', 'asset_gate_mcp_v1'):
                    service.evolution_flags.set_flag(flag, True, actor='test')
                service.scenes_v2.create_document(scene)
                with patch('backend.spatial.sculta_adapter.run_component', return_value=built):
                    out = service.build_sculta_component_v2(document_id='scene', base_revision=1,
                        operation_id='op-sculta', object_id='component', name='Componente', spec=spec())
                self.assertEqual(out['document']['revision'], 2)
                part = next(o for o in out['document']['objects'] if o['id'] == 'component')
                self.assertEqual(part['transform']['scale'], [1000., 1000., 1000.])
                self.assertEqual(service.asset_registry.get_asset(part['geometry_asset_id'])['sha256'], digest)
                self.assertFalse(part['properties']['visual_quality_verified'])
                from backend.spatial.patches import apply_scene_patch
                moved = apply_scene_patch(service.scenes_v2, {'document_id': 'scene', 'base_revision': 2,
                    'operation_id': 'move', 'target_object_ids': ['component'], 'allowed_paths': ['transform'],
                    'changes': [{'op': 'object.update', 'object_id': 'component',
                                 'fields': {'transform': {'position': [2, 3, 4]}}}]})
                changed = spec()
                changed['base']['x'] = 6
                with patch('backend.spatial.sculta_adapter.run_component', return_value={**built, 'bytes': raw}):
                    revised = service.build_sculta_component_v2(document_id='scene', base_revision=3,
                        operation_id='edit-sculta', object_id='component', name='Componente', spec=changed, replace=True)
                edited = next(o for o in revised['document']['objects'] if o['id'] == 'component')
                self.assertEqual(edited['transform'], moved['document']['objects'][-1]['transform'])
                self.assertEqual(edited['properties']['sculta_spec']['base']['x'], 6)
                self.assertEqual(revised['document']['revision'], 4)
                self.assertEqual(service.scenes_v2.get_document('scene', revision=2)['objects'][-1]['properties']['sculta_spec']['base']['x'], 4)
            finally:
                service.close()
