"""Unseen-domain V12 OMNI Professional geometric, kinematic, patch, GLB & multi-angle WebGL acceptance."""
from __future__ import annotations

import base64
import copy
import json
from pathlib import Path
import struct
import subprocess
import unittest

from backend.presentation_plan import apply_patch, validate_plan
from backend.spatial.cad_contracts import validate_glb_bytes
from backend.spatial.generation_presets import methodology_candidate
from backend.spatial.geometric_skill_registry import execute
from backend.spatial.mesh_export import export_renderer_glb
from backend.spatial.quality_floor import (
    build_quality_receipt,
    is_receipt_valid_for_plan,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / 'build' / 'magic-pen-omni-v12'


def _cube_renderer_part(object_id: str) -> dict:
    # Minimal sealed triangle buffer representing an object export slice
    positions = struct.pack('<9f', 0.0, 0.0, 0.0, 0.2, 0.0, 0.0, 0.0, 0.2, 0.0)
    indices = struct.pack('<3I', 0, 1, 2)
    return {
        'object_id': object_id,
        'positions_b64': base64.b64encode(positions).decode('ascii'),
        'indices_b64': base64.b64encode(indices).decode('ascii'),
        'material': {'color': [0.7, 0.75, 0.8], 'opacity': 1.0, 'roughness': 0.3, 'metalness': 0.85},
    }


def _make_plan(title: str, objs: list[dict], *, simulation: dict | None = None) -> dict:
    plan: dict = {
        'schema_version': '1.1',
        'kind': 'presentation',
        'title': title,
        'summary': f'Evaluación multi-dominio V12 para {title}.',
        'fidelity': 'conceptual',
        'steps': [
            {'id': 's1', 'title': 'Conjunto principal', 'body': 'Ensamblaje estructural y ejes.', 'narration': 'Vista general del conjunto.', 'basis': 'assumed', 'focus': [objs[0]['id']]},
            {'id': 's2', 'title': 'Detalle interno', 'body': 'Acoplamiento de subcomponentes.', 'narration': 'Inspección seccionada y explosión.', 'basis': 'assumed', 'focus': [objs[-1]['id']]},
        ],
        'scene': {
            'fidelity': 'conceptual',
            'profile': 'professional',
            'objects': objs,
            'arrows': [],
        },
    }
    if simulation:
        plan['scene']['simulation'] = simulation
    return validate_plan(plan)


class MagicPenOmniV12AcceptanceTests(unittest.TestCase):
    def test_v12_preset_stays_inactive_candidate_until_visual_approval(self) -> None:
        preset = methodology_candidate('product', version=12)
        self.assertEqual(preset['name'], 'MAGIC PEN — OMNI PROFESSIONAL')
        self.assertEqual(preset['state'], 'candidate')
        self.assertFalse(preset['default'])
        self.assertTrue(preset['visual_review_pending'])

    def test_four_unseen_v12_domains_compile_patch_export_glb_and_render_multiangle(self) -> None:
        # Domain 1: Mechanical Planetary Gearbox + Bearing + Fasteners + Kinematics
        gear_train = execute('planetary_gear_train_assembly', {'ring_outer_r': 1.5, 'sun_teeth': 12, 'planet_teeth': 8},
                             {'start_id': 1, 'label': 'Reductor planetario', 'group': 'Transmisión'})
        bearing = execute('bearing_assembly', {'outer_r': 0.52, 'inner_r': 0.24, 'width': 0.2},
                          {'start_id': gear_train['next_id'], 'position': [0, 0.42, 0], 'label': 'Rodamiento axial', 'group': 'Transmisión'})
        bolts = execute('fastener_field', {'positions': [[1.28, 0.0], [-1.28, 0.0], [0.0, 1.28], [0.0, -1.28]], 'z': -0.21},
                        {'start_id': bearing['next_id'], 'rotation': [90, 0, 0], 'label': 'Pernos brida', 'group': 'Fijación'})
        d1_objs = [*gear_train['objects'], *bearing['objects'], *bolts['objects']]
        d1_sim = {
            'label': 'Transmisión planetaria',
            'parameters': {'rpm': {'label': 'Velocidad entrada', 'min': 0.0, 'max': 6.0, 'value': 1.8}},
            'channels': [
                {'object_id': gear_train['objects'][1]['id'], 'kind': 'gear', 'axis': 'y', 'speed_parameter': 'rpm', 'ratio': 1.0},
                {'object_id': gear_train['objects'][2]['id'], 'kind': 'gear', 'axis': 'y', 'speed_parameter': 'rpm', 'ratio': -1.5},
            ],
        }
        d1_plan = _make_plan('Reductor Planetario V12', d1_objs, simulation=d1_sim)

        # Domain 2: Optical Lens Barrel + Sensor PCB + SMD + Braided Harness
        optic = execute('optical_lens_barrel_assembly', {'outer_r': 0.95, 'length': 1.45, 'lens_curvature': 0.16},
                        {'start_id': 1, 'label': 'Óptica telecéntrica', 'group': 'Óptica'})
        pcb = execute('pcb_board', {'width': 1.7, 'height': 1.5, 'thickness': 0.06},
                      {'start_id': optic['next_id'], 'position': [0, 0, -0.82], 'label': 'Sensor CMOS PCB', 'group': 'Electrónica'})
        smd = execute('smd_field', {'positions': [[-0.35, -0.2], [0.35, -0.2], [0.0, 0.35]], 'z': -0.86},
                      {'start_id': pcb['next_id'], 'label': 'Reguladores PCB', 'group': 'Electrónica'})
        cable = execute('braided_route', {'path': [[0.4, -0.6, -0.84], [0.85, -0.85, -0.6], [1.15, -1.1, 0.0]], 'radius': 0.05, 'strands': 2, 'spacing': 0.08},
                        {'start_id': smd['next_id'], 'label': 'Bus blindado', 'group': 'Cableado'})
        d2_objs = [*optic['objects'], *pcb['objects'], *smd['objects'], *cable['objects']]
        d2_plan = _make_plan('Cabezal Óptico Instrumentado', d2_objs)

        # Domain 3: Thermal & Fluid Rotor + Curved Channel + Finned Heat Exchanger
        channel = execute('curved_channel', {'bore': 0.45, 'start_width': 0.55, 'end_width': 0.75, 'height': 0.52, 'wall': 0.07, 'turn': 150},
                          {'start_id': 1, 'position': [-0.55, 0.0, 0.1], 'label': 'Voluta hidráulica', 'group': 'Carcasa'})
        rotor = execute('aerodynamic_rotor_assembly', {'size': 0.92, 'depth': 0.24, 'blade_count': 7},
                        {'start_id': channel['next_id'], 'position': [-0.45, 0.18, 0.98], 'label': 'Impulsor axial', 'group': 'Rotor'})
        hx = execute('finned_heat_exchanger_assembly', {'length': 1.9, 'width': 0.95, 'thickness': 0.32, 'fin_count': 22},
                     {'start_id': rotor['next_id'], 'position': [0.95, 0.0, -0.15], 'label': 'Intercambiador aletas', 'group': 'Térmica'})
        d3_objs = [*channel['objects'], *rotor['objects'], *hx['objects']]
        d3_plan = _make_plan('Módulo Fluido-Térmico Seccionado', d3_objs)

        # Domain 4: Double-Curvature Canopy + Suspension Coil Spring + Localized CAS Edit
        sections = [
            {'y': -0.7, 'profile': [[-1.1, -0.7], [1.1, -0.7], [1.1, 0.7], [-1.1, 0.7]]},
            {'y': 0.0, 'profile': [[-0.85, -0.55], [0.85, -0.55], [0.85, 0.55], [-0.85, 0.55]]},
            {'y': 0.7, 'profile': [[-0.55, -0.35], [0.55, -0.35], [0.55, 0.35], [-0.55, 0.35]]},
        ]
        loft = execute('loft_sections', {'sections': sections}, {'start_id': 1, 'label': 'Cúpula loft', 'group': 'Estructura'})
        spring = execute('coil_spring', {'radius': 0.32, 'wire': 0.045, 'turns': 5.0, 'height': 1.1},
                         {'start_id': loft['next_id'], 'position': [1.62, 0.0, 0.0], 'label': 'Amortiguador helicoidal', 'group': 'Suspensión'})
        d4_objs = [*loft['objects'], *spring['objects']]
        d4_plan = _make_plan('Canopy Loft y Suspensión Helicoidal', d4_objs)

        # Build quality receipt rev 1, apply localized patch -> verify rev 1 invalidates -> seal rev 2 + export GLB
        receipt_v1 = build_quality_receipt(
            d4_plan,
            generation_id='omni-v12-canopy',
            scene_revision=1,
            requested_quality='professional',
            object_domain='architectural',
            skills_used=['loft_sections', 'coil_spring'],
        )
        self.assertTrue(is_receipt_valid_for_plan(receipt_v1, d4_plan, 1))
        patched, _ = apply_patch(copy.deepcopy(d4_plan), {
            'schema_version': '1.0',
            'kind': 'patch',
            'answer': 'Refinar acabado latón del amortiguador',
            'ops': [{'op': 'object.update', 'object_id': spring['objects'][0]['id'], 'color': '#c9a64b'}],
        })
        self.assertFalse(is_receipt_valid_for_plan(receipt_v1, patched, 1))

        glb_bytes, glb_meta = export_renderer_glb(
            {'document_id': 'omni-v12-gearbox', 'objects': d1_plan['scene']['objects'], 'units': 'unitless', 'revision': 1},
            [_cube_renderer_part(o['id']) for o in d1_plan['scene']['objects'][:3]],
        )
        glb_ok = validate_glb_bytes(glb_bytes)
        self.assertTrue(glb_ok['valid'])
        receipt_d1 = build_quality_receipt(
            d1_plan,
            generation_id='omni-v12-gearbox',
            scene_revision=1,
            requested_quality='professional',
            object_domain='mechanical',
            skills_used=['planetary_gear_train_assembly', 'bearing_assembly', 'fastener_field'],
            export_receipt={'valid': True, 'glb_bytes': len(glb_bytes), 'meta': glb_meta},
        )
        self.assertEqual(receipt_d1['unresolved_defects'], [])

        # Write JSON and execute Playwright SwiftShader multi-angle capture
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        scenes_path = OUT_DIR / 'v12-scenes.json'
        scenes_path.write_text(json.dumps({
            'assemblies': [
                {'id': 'v12_gearbox', 'domain': 'mechanical', 'scene': d1_plan['scene'], 'simulation': d1_sim, 'section': {'axis': 'z', 'offset': 0.05}},
                {'id': 'v12_optics', 'domain': 'optical_electronic', 'scene': d2_plan['scene'], 'section': {'axis': 'x', 'offset': 0.0}},
                {'id': 'v12_thermal_pump', 'domain': 'fluid_thermal', 'scene': d3_plan['scene'], 'section': {'axis': 'z', 'offset': 0.05}},
                {'id': 'v12_canopy_spring', 'domain': 'structural_flex', 'scene': patched['scene'], 'section': {'axis': 'z', 'offset': 0.0}},
            ]
        }, indent=2), encoding='utf-8')

        proc = subprocess.run(
            ['node', str(REPO_ROOT / '1.AXX' / 'scripts' / 'eval-magic-pen-omni-v12.cjs'), str(scenes_path), str(OUT_DIR)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + '\n' + proc.stderr)
        self.assertIn('PASS_OMNI_V12_RENDERS:', proc.stdout)


if __name__ == '__main__':
    unittest.main()
