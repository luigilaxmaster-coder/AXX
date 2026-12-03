import base64
import copy
import json
import math
import struct
import unittest
from backend.presentation_plan import PlanError, apply_patch, validate_plan, _rotation_matrix
from backend.spatial.connection_routing import local_to_world
from backend.spatial.generation_presets import methodology_candidate, evaluate_benchmark, BENCHMARK_WEIGHTS, REQUIRED_CHECKS
from backend.spatial.mesh_export import export_renderer_glb
from backend.spatial.scene_document import import_presentation_plan_v1
from backend.tests.test_visual_intelligence import scene


class AssemblyQualityTests(unittest.TestCase):
    def connected(self):
        plan = scene()
        plan['scene']['objects'] = [
            {'id': 'o1', 'label': 'Origen', 'shape': 'box', 'size': [1,1,1], 'position': [-3,0,0], 'color': '#111111'},
            {'id': 'o2', 'label': 'Destino', 'shape': 'box', 'size': [1,1,1], 'position': [3,0,0], 'color': '#111111'},
            {'id': 'o3', 'label': 'Conexión', 'shape': 'procedural', 'size': [1,1,1], 'position': [2,1,0],
             'rotation': [20,30,40], 'scale': [2,2,2], 'color': '#111111',
             'geometry': {'op': 'sweep', 'path': [[0,0,0],[1,0,0]], 'radius': .03}},
            {'id': 'o4', 'label': 'Obstáculo', 'shape': 'box', 'size': [2,2,2], 'position': [0,0,0], 'color': '#111111'}]
        plan['scene']['connections'] = [{'id': 'wire1', 'object_id': 'o3', 'radius': .03, 'bend_radius': .1,
            'from': {'object_id': 'o1', 'anchor': [.5,0,0], 'connector_type': 'power'},
            'to': {'object_id': 'o2', 'anchor': [-.5,0,0], 'connector_type': 'power'}, 'avoid': ['o4']}]
        return plan

    def test_routes_bind_exact_endpoints_through_rotated_scaled_local_frame(self):
        raw = self.connected(); untouched = copy.deepcopy(raw)
        plan = validate_plan(raw); wire = plan['scene']['objects'][2]
        world = [local_to_world(wire, p) for p in wire['geometry']['path']]
        for actual, expected in zip((world[0],world[-1]), ([-2.5,0,0],[2.5,0,0])):
            for a,b in zip(actual,expected): self.assertAlmostEqual(a,b,places=9)
        self.assertGreater(len(world), 2)
        self.assertTrue(any(max(abs(p[1]),abs(p[2])) > 1.1 for p in world))
        self.assertEqual(raw, untouched)
        self.assertEqual(validate_plan(plan), plan)
        doc = import_presentation_plan_v1(plan, document_id='wired', source_id='test')
        self.assertEqual(doc['metadata']['vie']['connections'], plan['scene']['connections'])
        moved, _ = apply_patch(plan, {'schema_version':'1.0','kind':'patch','answer':'Mover destino.',
            'ops':[{'op':'object.update','object_id':'o2','position':[4,0,0]}]})
        wire = moved['scene']['objects'][2]
        end = local_to_world(wire, wire['geometry']['path'][-1])
        self.assertAlmostEqual(end[0],3.5)

    def test_incompatible_or_unroutable_connections_fail_without_mutating_master(self):
        for defect in ('type','blocked','scale','missing'):
            plan = self.connected()
            if defect=='type': plan['scene']['connections'][0]['to']['connector_type']='hydraulic'
            elif defect=='blocked': plan['scene']['objects'][0]['position']=[0,0,0]
            elif defect=='scale': plan['scene']['objects'][2]['scale']=[1,2,1]
            else: plan['scene']['connections'][0]['to']['object_id']='o999'
            original=copy.deepcopy(plan)
            with self.subTest(defect=defect), self.assertRaises(PlanError): validate_plan(plan)
            self.assertEqual(plan,original)

    def test_group_rotations_compose_and_do_not_rewrite_local_recipes(self):
        plan=validate_plan(scene());before=copy.deepcopy(plan)
        plan['scene']['objects'][0]['rotation']=[35,25,15]
        recipe=copy.deepcopy(plan['scene']['objects'][0]['geometry'])
        result,_=apply_patch(plan,{'schema_version':'1.0','kind':'patch','answer':'Giro coherente.', 'ops':[
            {'op':'assembly.transform','object_ids':['o1','o2'],'rotation':[20,40,60],'pivot':[1,2,3],'translation':[.3,.2,.1]}]})
        a=_rotation_matrix([20,40,60]);b=_rotation_matrix([35,25,15]);actual=_rotation_matrix(result['scene']['objects'][0]['rotation'])
        for i in range(3):
            for j in range(3): self.assertAlmostEqual(actual[i][j],sum(a[i][k]*b[k][j] for k in range(3)),places=9)
        self.assertEqual(result['scene']['objects'][0]['geometry'],recipe)
        self.assertEqual(before['scene']['objects'][0]['position'],[0,0,0])

    def test_methodology_does_not_activate_with_a_high_average_or_missing_acceptance(self):
        report=evaluate_benchmark()
        self.assertIsNone(report['score']);self.assertFalse(report['eligible'])
        scores={k:10 for k in BENCHMARK_WEIGHTS};checks={k:True for k in REQUIRED_CHECKS}
        self.assertTrue(evaluate_benchmark(scores,checks)['eligible'])
        scores['microdetail']=7
        self.assertFalse(evaluate_benchmark(scores,checks)['eligible'])
        scores['microdetail']=10;checks['user_visual_approval']=None
        self.assertFalse(evaluate_benchmark(scores,checks)['eligible'])
        candidate=methodology_candidate('electronic')
        self.assertFalse(candidate['default']);self.assertEqual(candidate['state'],'candidate')
        self.assertNotIn('objects',candidate);self.assertNotIn('position',candidate)

    def test_glb_retains_surface_normals_glass_and_emission(self):
        doc=import_presentation_plan_v1(validate_plan(scene()),document_id='export',source_id='test')
        encode=lambda fmt,values:base64.b64encode(struct.pack('<'+fmt,*values)).decode()
        part={'object_id':'o1','positions_b64':encode('9f',[0,0,0,1,0,0,0,1,0]),
            'indices_b64':encode('3I',[0,1,2]),'normals_b64':encode('9f',[0,1,0]*3),
            'uvs_b64':encode('6f',[0,0,1,0,0,1]),
            'material':{'color':[.1,.2,.3],'transmission':.8,'ior':1.45,'clearcoat':.5,'emissive':[.1,.2,.3],'emissive_intensity':3}}
        raw,receipt=export_renderer_glb(doc,[part]);n=struct.unpack_from('<I',raw,12)[0];gltf=json.loads(raw[20:20+n]);mat=gltf['materials'][0]
        self.assertTrue(receipt['valid'])
        self.assertIn('TEXCOORD_0', gltf['meshes'][0]['primitives'][0]['attributes'])
        self.assertAlmostEqual(mat['extensions']['KHR_materials_transmission']['transmissionFactor'],.8)
        self.assertEqual(mat['extensions']['KHR_materials_emissive_strength']['emissiveStrength'],3)
        index=gltf['meshes'][0]['primitives'][0]['attributes']['NORMAL'];view=gltf['bufferViews'][gltf['accessors'][index]['bufferView']]
        offset=28+n+view['byteOffset'];self.assertEqual(struct.unpack_from('<3f',raw,offset),(0,1,0))
        part['normals_b64']=encode('9f',[math.nan]*9)
        with self.assertRaisesRegex(ValueError,'normals'): export_renderer_glb(doc,[part])

    def test_local_repair_cannot_edit_neighbors_or_drop_their_anchors(self):
        from backend.spatial.local_refinement import repair_groups,scoped_patch
        plan=validate_plan(scene())
        plan['scene']['objects'][0]['group']='Cuerpo';plan['scene']['objects'][1]['group']='Eje'
        groups=repair_groups(plan,{'visual':{'critical':['o1: falta definición del perfil.'],'findings':[]}})
        self.assertEqual(groups[0]['ids'],['o1'])
        before=copy.deepcopy(plan['scene']['objects'][1])
        patch={'schema_version':'1.0','kind':'patch','answer':'Perfil corregido.', 'ops':[
            {'op':'object.update','object_id':'o1','geometry':{'op':'revolve','profile':[[.5,-1],[1,0],[.5,1]],'segments':48}}]}
        result,_=scoped_patch(plan,patch,groups[0])
        self.assertEqual(result['scene']['objects'][1],before)
        patch['ops'][0]['object_id']='o2'
        with self.assertRaisesRegex(PlanError,'otro subsistema'): scoped_patch(plan,patch,groups[0])
        self.assertEqual(plan['scene']['objects'][1],before)

    def test_bezier_and_nurbs_have_typed_control_domains_and_independent_bevel_depth(self):
        from backend.spatial.visual_intelligence import validate_geometry
        geometry,count=validate_geometry({'op':'bezier','control_points':[[[x,0,z] for x in range(4)] for z in range(4)]})
        self.assertGreater(count,0)
        geometry34,count34=validate_geometry({'op':'bezier','control_points':[[[x,0,z] for x in range(3)] for z in range(4)]})
        self.assertGreater(count34,0)
        with self.assertRaisesRegex(PlanError,'8 × 8'):
            validate_geometry({'op':'bezier','control_points':[[[x,0,z] for x in range(9)] for z in range(4)]})
        g,_=validate_geometry({'op':'extrude','profile':[[0,0],[1,0],[1,1],[0,1]],'depth':.03,'bevel':.2})
        self.assertEqual(g['bevel'],.2);self.assertAlmostEqual(g['bevel_thickness'],.01)

    def test_assembly_analysis_detects_floating_parts_and_obb_collisions(self):
        from backend.spatial.assembly_constraints import analyze_assembly
        plan = validate_plan(self.connected())
        # o4 is at [0,0,0] disconnected from o1/o2/o3 -> detected as floating
        report = analyze_assembly(plan['scene'])
        self.assertTrue(any(f['object_id'] == 'o4' for f in report['floating_parts']))
        self.assertEqual(report['disconnected_connections'], [])
        # Move o2 to overlap o1 solidly -> detected as OBB collision
        overlap_scene = {'objects': [
            {'id': 'a', 'label': 'A', 'shape': 'box', 'size': [1, 1, 1], 'position': [0, 0, 0], 'color': '#888888'},
            {'id': 'b', 'label': 'B', 'shape': 'box', 'size': [1, 1, 1], 'position': [0.4, 0, 0], 'color': '#888888'},
        ]}
        col = analyze_assembly(overlap_scene)
        self.assertFalse(col['passed'])
        self.assertEqual(len(col['collisions']), 1)
        # Linked by attach constraint -> allowed contact, not flagged as collision
        overlap_scene['constraints'] = [{'id': 'c1', 'kind': 'attach', 'object_id': 'b', 'target_id': 'a'}]
        self.assertEqual(analyze_assembly(overlap_scene)['collisions'], [])

    def test_connection_bounds_keep_routes_inside_enclosure_and_support_hydraulic(self):
        plan = self.connected()
        plan['scene']['connections'][0]['kind'] = 'hydraulic'
        plan['scene']['connections'][0]['bounds'] = [[-4, -2, -2], [4, 2, 2]]
        validated = validate_plan(plan)
        wire = validated['scene']['objects'][2]
        for pt in wire['geometry']['path']:
            w = local_to_world(wire, pt)
            self.assertTrue(-4.01 <= w[0] <= 4.01 and -2.01 <= w[1] <= 2.01 and -2.01 <= w[2] <= 2.01)
        bad = self.connected()
        bad['scene']['connections'][0]['bounds'] = [[-1, -1, -1], [1, 1, 1]]
        with self.assertRaisesRegex(PlanError, 'bounds'):
            validate_plan(bad)

    def test_structured_defects_and_deterministic_audit_gate_approval(self):
        from backend.spatial.visual_intelligence import deterministic_defects, validate_quality_review
        plan = validate_plan(self.connected())
        det = deterministic_defects(plan)
        self.assertTrue(any(d['object_id'] == 'o4' and d['category'] == 'assembly' for d in det))
        # High scores cannot pass ultra_fidelity or core when an open critical structured defect exists
        review = validate_quality_review({
            'scores': {'identity': 95, 'geometry': 95, 'technical': 95, 'materials': 95, 'explanation': 95, 'interaction': 95, 'performance': 95},
            'critical': [], 'findings': [],
            'defects': [{
                'defect_id': 'VIS-001', 'object_id': 'o1', 'category': 'geometry', 'severity': 'critical',
                'observed_evidence': 'Box placeholder', 'expected_result': 'Detailed housing',
                'proposed_repair': 'Use shell + extrude with bevel', 'verification_method': 'clay render',
                'status': 'open', 'revision': 'rev1',
            }],
        })
        self.assertFalse(review['core_passed'])
        self.assertFalse(review['ultra_fidelity_passed'])
        # Once verified, ultra_fidelity passes
        review2 = validate_quality_review({
            'scores': review['scores'], 'critical': [], 'findings': [],
            'defects': [{**review['defects'][0], 'status': 'verified'}],
        })
        self.assertTrue(review2['core_passed'])
        self.assertTrue(review2['ultra_fidelity_passed'])


if __name__=='__main__':unittest.main()
