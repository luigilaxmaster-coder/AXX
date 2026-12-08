"""Magic Pen Advanced 3D Quality, Unseen Assemblies, Diagrams, Simulation & Interactive Guides (Step 5 / NX-MAGIC-PEN-ADVANCED)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import sys
import unittest

from PIL import Image, ImageDraw

os.environ.setdefault('NO_PROXY', '127.0.0.1,localhost')
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import drawing_guide
from backend.agents.magic_pen_live import MAGIC_PEN_MODALITIES, generate_live_guide_plan, reanchor_guide_step
from backend.spatial.assembly_constraints import solve_attachments, transform_assembly, validate_attachments
from backend.spatial.deterministic_gate import run_deterministic_gate
from backend.spatial.diagram_studio import (
    auto_layout_diagram,
    check_diagram_qa,
    export_diagram_png,
    export_diagram_svg,
    export_diagram_to_mermaid,
    parse_mermaid_to_diagram,
)
from backend.spatial.diorama_engine import AvatarMaterialProtectedError, apply_scene_material_or_diorama_mode
from backend.spatial.generation_presets import methodology_candidate
from backend.spatial.offline_glb import validate_offline_glb
from backend.spatial.patches import apply_scene_patch
from backend.spatial.scene_document import SceneDocumentStore, import_presentation_plan_v1, validate_scene_document_v2


def _unseen_planetary_gearbox_plan() -> dict:
    """Unseen non-PC multi-part mechanical assembly (coaxial planetary gearbox)."""
    return {
        'scene': {
            'objects': [
                {'id': 'housing_ring', 'shape': 'cylinder', 'size': [4.0, 1.2, 4.0], 'position': [0, 0, 0], 'color': '#475569', 'material': 'brushed_steel', 'group': 'casing'},
                {'id': 'sun_gear', 'shape': 'cylinder', 'size': [1.0, 1.4, 1.0], 'position': [0, 0, 0], 'color': '#eab308', 'material': 'brass', 'group': 'gear_train'},
                {'id': 'planet_carrier', 'shape': 'cylinder', 'size': [2.8, 0.4, 2.8], 'position': [0, 0.9, 0], 'color': '#94a3b8', 'material': 'anodized_aluminum', 'group': 'gear_train'},
                {'id': 'output_shaft', 'shape': 'cylinder', 'size': [0.55, 1.8, 0.55], 'position': [0, 2.0, 0], 'color': '#cbd5e1', 'material': 'chrome_steel', 'group': 'drivetrain'},
            ],
            'arrows': [
                {'from': 'sun_gear', 'to': 'planet_carrier', 'label': 'epicyclic_mesh'},
                {'from': 'planet_carrier', 'to': 'output_shaft', 'label': 'spline_drive'},
            ],
        },
    }


def _build_pbr_gear_glb() -> bytes:
    pos = struct.pack('<9f', 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    idx = struct.pack('<4H', 0, 1, 2, 0)
    bin_chunk = pos + idx
    gltf = {
        'asset': {'version': '2.0', 'generator': 'axx-magic-pen-v2'},
        'scene': 0,
        'scenes': [{'nodes': [0, 1]}],
        'nodes': [
            {'mesh': 0, 'name': 'sun_gear', 'translation': [0.0, 0.0, 0.0]},
            {'mesh': 0, 'name': 'planet_gear_1', 'translation': [1.5, 0.0, 0.0]},
        ],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}, 'indices': 1, 'material': 0}]}],
        'materials': [{
            'name': 'brass_satin',
            'pbrMetallicRoughness': {'baseColorFactor': [0.85, 0.68, 0.25, 1.0], 'metallicFactor': 0.9, 'roughnessFactor': 0.28},
        }],
        'buffers': [{'byteLength': len(bin_chunk)}],
        'bufferViews': [
            {'buffer': 0, 'byteOffset': 0, 'byteLength': 36, 'target': 34962},
            {'buffer': 0, 'byteOffset': 36, 'byteLength': 6, 'target': 34963},
        ],
        'accessors': [
            {'bufferView': 0, 'componentType': 5126, 'count': 3, 'type': 'VEC3', 'min': [0.0, 0.0, 0.0], 'max': [1.0, 1.0, 0.0]},
            {'bufferView': 1, 'componentType': 5123, 'count': 3, 'type': 'SCALAR'},
        ],
    }
    json_bytes = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
    json_bytes += b' ' * ((-len(json_bytes)) % 4)
    total = 12 + 8 + len(json_bytes) + 8 + len(bin_chunk)
    return (
        struct.pack('<III', 0x46546C67, 2, total)
        + struct.pack('<II', len(json_bytes), 0x4E4F534A)
        + json_bytes
        + struct.pack('<II', len(bin_chunk), 0x004E4942)
        + bin_chunk
    )


class MagicPenAdvancedQualityTests(unittest.TestCase):
    def test_omni_preset_remains_inactive_and_avatar_surface_protected(self) -> None:
        omni = methodology_candidate('mechanical', version=12)
        self.assertEqual(omni['name'], 'MAGIC PEN — OMNI PROFESSIONAL')
        self.assertEqual(omni['state'], 'candidate')
        self.assertFalse(omni['default'])
        self.assertTrue(omni['visual_review_pending'])
        doc = import_presentation_plan_v1(_unseen_planetary_gearbox_plan(), document_id='gearbox-protect', source_id='test')
        with self.assertRaises(AvatarMaterialProtectedError):
            apply_scene_material_or_diorama_mode(doc, target_surface='main_avatar', diorama_preset='studio_clay')
        safe_doc = apply_scene_material_or_diorama_mode(doc, target_surface='magic_pen_scene', diorama_preset='technical_blueprint_diorama')
        self.assertEqual(safe_doc['metadata']['diorama_preset']['id'], 'technical_blueprint_diorama')

    def test_unseen_mechanical_assembly_constraints_transform_and_deterministic_gate(self) -> None:
        plan = _unseen_planetary_gearbox_plan()
        objs = plan['scene']['objects']
        constraints = validate_attachments([
            {
                'id': 'c-carrier-mount',
                'kind': 'attach',
                'object_id': 'planet_carrier',
                'target_id': 'housing_ring',
                'self_anchor': [0, -0.2, 0],
                'target_anchor': [0, 0.6, 0],
                'offset': [0, 0.05, 0],
            },
            {
                'id': 'c-shaft-mount',
                'kind': 'attach',
                'object_id': 'output_shaft',
                'target_id': 'planet_carrier',
                'self_anchor': [0, -0.9, 0],
                'target_anchor': [0, 0.2, 0],
                'offset': [0, 0, 0],
            },
        ], {o['id'] for o in objs})
        solved = solve_attachments(objs, constraints)
        by_id = {o['id']: o for o in solved}
        self.assertAlmostEqual(by_id['planet_carrier']['position'][1], 0.85, places=3)
        self.assertAlmostEqual(by_id['output_shaft']['position'][1], 1.95, places=3)

        # Rotate upper subassembly atomically (exploded/articulation view check)
        transform_assembly(
            {'objects': solved},
            {'op': 'assembly.transform', 'object_ids': ['planet_carrier', 'output_shaft'], 'translation': [0, 0.5, 0], 'rotation': [0, 45, 0]},
        )
        self.assertAlmostEqual(by_id['planet_carrier']['position'][1], 1.35, places=3)
        self.assertAlmostEqual(by_id['output_shaft']['position'][1], 2.45, places=3)

        # Deterministic gate catches rotor blade protrusion BEFORE spending AI quota
        bad_gate = run_deterministic_gate(plan, fan_envelopes=[{'blade_tip_r': 1.8, 'aperture_r': 1.5}])
        self.assertFalse(bad_gate['passed'])
        self.assertEqual(bad_gate['blockers'][0]['kind'], 'rotor_protrusion')

        # Clean gearbox bounds pass deterministic gate
        good_gate = run_deterministic_gate(
            plan,
            fan_envelopes=[{'blade_tip_r': 1.2, 'aperture_r': 1.5}],
            interior_bounds={'min': [-3.0, -3.0, -3.0], 'max': [3.0, 3.0, 3.0]},
        )
        self.assertTrue(good_gate['passed'], good_gate)

        # Illustrative vs measured fidelity check on SceneDocument v2
        doc_v2 = import_presentation_plan_v1(plan, document_id='gearbox-v2', source_id='unseen-cad')
        self.assertEqual(validate_scene_document_v2(doc_v2)['fidelity'], 'conceptual')

    def test_five_domain_unseen_families_and_localized_repair(self) -> None:
        """Verify Electronic, Architectural, Anatomical & Educational unseen assemblies + localized CAS repair."""
        import tempfile
        domain_plans = {
            'electronic': {
                'scene': {
                    'objects': [
                        {'id': 'pcb_main', 'shape': 'box', 'size': [4.2, 0.12, 3.0], 'position': [0, 0, 0], 'color': '#14532d', 'material': 'pcb', 'group': 'substrate'},
                        {'id': 'vrm_heatsink', 'shape': 'box', 'size': [0.8, 0.9, 2.2], 'position': [-1.4, 0.5, 0], 'color': '#94a3b8', 'material': 'anodized', 'group': 'thermal'},
                        {'id': 'cap_bank', 'shape': 'cylinder', 'size': [0.25, 0.4, 0.25], 'position': [0.9, 0.25, 0.4], 'color': '#38bdf8', 'material': 'aluminum', 'group': 'power'},
                    ],
                    'arrows': [{'from': 'vrm_heatsink', 'to': 'pcb_main', 'label': 'thermal_pad'}],
                },
            },
            'architectural': {
                'scene': {
                    'objects': [
                        {'id': 'plinth', 'shape': 'box', 'size': [6.0, 0.4, 4.0], 'position': [0, 0, 0], 'color': '#64748b', 'group': 'foundation'},
                        {'id': 'skylight_roof', 'shape': 'box', 'size': [5.4, 0.18, 3.4], 'position': [0, 2.6, 0], 'color': '#bae6fd', 'material': 'glass', 'group': 'enclosure'},
                    ],
                    'arrows': [{'from': 'plinth', 'to': 'skylight_roof', 'label': 'truss_span'}],
                },
            },
            'organic_anatomical': {
                'scene': {
                    'objects': [
                        {'id': 'left_ventricle', 'shape': 'sphere', 'size': [1.6, 2.2, 1.4], 'position': [0, 0, 0], 'color': '#b91c1c', 'group': 'cardiac_chamber'},
                        {'id': 'aortic_arch', 'shape': 'cylinder', 'size': [0.45, 1.6, 0.45], 'position': [0.1, 1.4, 0], 'color': '#dc2626', 'group': 'vessel'},
                    ],
                    'arrows': [{'from': 'left_ventricle', 'to': 'aortic_arch', 'label': 'ejection_tract'}],
                },
            },
            'educational_scientific': {
                'scene': {
                    'objects': [
                        {'id': 'pivot_base', 'shape': 'cylinder', 'size': [1.2, 0.3, 1.2], 'position': [0, 0, 0], 'color': '#334155', 'group': 'rig'},
                        {'id': 'pendulum_arm', 'shape': 'box', 'size': [0.15, 2.2, 0.15], 'position': [0, 1.2, 0], 'color': '#f59e0b', 'group': 'oscillator'},
                    ],
                    'arrows': [{'from': 'pivot_base', 'to': 'pendulum_arm', 'label': 'hinge_axis'}],
                },
            },
        }
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            store = SceneDocumentStore(Path(tmp) / 'scenes.db')
            try:
                for domain, raw in domain_plans.items():
                    gate = run_deterministic_gate(raw, interior_bounds={'min': [-5, -1, -5], 'max': [5, 5, 5]})
                    self.assertTrue(gate['passed'], f'{domain}: {gate}')
                    doc = import_presentation_plan_v1(raw, document_id=f'unseen-{domain}', source_id='eval')
                    self.assertEqual(doc['fidelity'], 'conceptual')
                    created = store.create_document(doc)
                    self.assertEqual(created['revision'], 1)
                # Localized defect repair on architectural skylight without touching plinth
                repaired = apply_scene_patch(store, {
                    'document_id': 'unseen-architectural',
                    'base_revision': 1,
                    'operation_id': 'op-repair-skylight',
                    'target_object_ids': ['skylight_roof'],
                    'allowed_paths': ['transform.position'],
                    'changes': [{
                        'op': 'object.update',
                        'object_id': 'skylight_roof',
                        'fields': {'transform': {'position': [0.0, 2.2, 0.0]}},
                    }],
                })
                self.assertEqual(repaired['revision'], 2)
                fetched = store.get_document('unseen-architectural')
                by_id = {o['id']: o for o in fetched['objects']}
                self.assertEqual(by_id['plinth']['transform']['position'], [0.0, 0.0, 0.0])
                self.assertEqual(by_id['skylight_roof']['transform']['position'], [0.0, 2.2, 0.0])
            finally:
                store.close()

    def test_glb_pbr_roundtrip_and_dynamic_diagram_roundtrip(self) -> None:
        glb = _build_pbr_gear_glb()
        info = validate_offline_glb(glb)
        self.assertEqual(info['triangle_count'], 2)
        self.assertEqual(info['node_count'], 2)

        ast = parse_mermaid_to_diagram(
            'flowchart TD\nA[Sun Gear] --> B[Planet Carrier]\nB --> C[Output Spline]',
            style_template='cad_block_schematic',
        )
        laid = auto_layout_diagram(ast)
        qa = check_diagram_qa(laid)
        self.assertTrue(qa['passed'], qa)
        mermaid_back = export_diagram_to_mermaid(laid)
        self.assertIn('Sun Gear', mermaid_back)
        svg = export_diagram_svg(laid)
        self.assertIn('<svg', svg)
        png = export_diagram_png(laid)
        self.assertTrue(png.startswith(b'\x89PNG'))

    def test_drawing_coach_region_segmentation_and_interactive_guides(self) -> None:
        im = Image.new('RGB', (160, 160), (245, 245, 245))
        draw = ImageDraw.Draw(im)
        draw.ellipse([20, 20, 80, 80], fill=(220, 40, 40))
        draw.rectangle([90, 90, 145, 145], fill=(35, 95, 220))
        analyzed = drawing_guide.analyze(im)
        self.assertGreaterEqual(len(analyzed['regions']), 2)
        colors = {r['color_name'] for r in analyzed['regions']}
        self.assertIn('rojo', colors)
        self.assertIn('azul', colors)

        # All 9 live interactive guide modalities supported without cursor theft
        self.assertGreaterEqual(len(MAGIC_PEN_MODALITIES), 9)
        controls = [
            {'control_id': 'c1', 'name': 'Brush Opacity', 'control_type': 'Slider', 'enabled': True, 'bounds': {'x': 40, 'y': 80, 'width': 120, 'height': 24}},
        ]
        guide = generate_live_guide_plan(
            goal='Guide shading stroke',
            modality='drawing_coach',
            scene_controls=controls,
            model_call=lambda _m: json.dumps({
                'modality': 'drawing_coach',
                'title': 'Sombreado',
                'steps': [{'step_id': 's1', 'target_label': 'Brush Opacity', 'instruction': 'Ajusta la opacidad al 40%', 'highlight': 'spotlight'}],
            }),
        )
        anchored = reanchor_guide_step(guide['steps'][0], controls, dpi_scale=1.5)
        self.assertTrue(anchored['anchored'])
        self.assertEqual(anchored['bounds']['x'], 60)


if __name__ == '__main__':
    unittest.main()
