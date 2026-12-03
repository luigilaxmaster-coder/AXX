"""Build, validate, deterministically audit, and render ALL 8 individual V8 industrial components (0 AI calls)."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / 'build' / 'magic-pen-vie'
OUT.mkdir(parents=True, exist_ok=True)

from backend.spatial.deterministic_gate import run_deterministic_gate
from backend.spatial.v8_industrial_components import (
    assemble_gaming_pc_v8,
    build_aio_v8,
    build_cable_harness_v8,
    build_chassis_v8,
    build_fan_v8,
    build_gpu_v8,
    build_motherboard_v8,
    build_psu_v8,
    build_radiator_v8,
    wrap_single_component,
)
from backend.spatial.v8_primitives import Ids
from backend.presentation_plan import validate_plan

COMPONENTS = [
    ('v8-comp-fan', 'Ventilador Axial RGB 120mm V8', lambda: build_fan_v8(Ids()), ['rgb_off'], {'theta': 0.55, 'phi': 1.15}),
    ('v8-comp-gpu', 'GPU Triple Ventilador V8', lambda: build_gpu_v8(Ids()), ['bottom_3q', 'exploded', 'rgb_off'], {'theta': 0.65, 'phi': 1.12}),
    ('v8-comp-motherboard', 'Placa Base ATX Alta Densidad V8', lambda: build_motherboard_v8(Ids()), ['front', 'macro', 'rgb_off'], {'theta': 0.45, 'phi': 1.28}),
    ('v8-comp-radiator', 'Radiador 360mm + 3 Ventiladores V8', lambda: build_radiator_v8(Ids()), ['bottom_3q'], {'theta': 0.65, 'phi': 1.10}),
    ('v8-comp-aio', 'Bomba AIO CNC + Mangueras Trenzadas V8', lambda: build_aio_v8(Ids()), ['front'], {'theta': 0.55, 'phi': 1.15}),
    ('v8-comp-psu', 'Fuente Modular PSU V8', lambda: build_psu_v8(Ids()), ['rear', 'front'], {'theta': 0.68, 'phi': 1.12}),
    ('v8-comp-cables', 'Cableado Trenzado con Peines V8', lambda: build_cable_harness_v8(Ids()), [], {'theta': 0.65, 'phi': 1.12}),
    ('v8-comp-chassis', 'Chasis Panoramico ATX V8', lambda: build_chassis_v8(Ids(), theme='white_panoramic'), ['rear', 'exploded'], {'theta': 0.68, 'phi': 1.12}),
]


def main() -> int:
    summary = []
    # First validate full Gaming PC V8 schema too
    pc_plan = assemble_gaming_pc_v8()
    try:
        validate_plan(pc_plan)
        pc_val = {'valid': True, 'errors': []}
    except Exception as exc:
        pc_val = {'valid': False, 'errors': [str(exc)]}
    pc_gate = run_deterministic_gate(pc_plan, min_industrial_finishes=4, min_instance_total=150)
    print(f"[CHECK] GAMING_PC_V8 objs={len(pc_plan['scene']['objects'])} valid={pc_val.get('valid')} gate_passed={pc_gate['passed']} finishes={pc_gate['industrial_finishes']} instances={pc_gate['total_instances']}")
    if not pc_val.get('valid'):
        print('PC VALIDATION ERRORS:', pc_val.get('errors')[:5])
        return 1

    for tag, title, builder, extra_views, view in COMPONENTS:
        part = builder()
        plan = wrap_single_component(part, title, view=view)
        try:
            validate_plan(plan)
            val = {'valid': True, 'errors': []}
        except Exception as exc:
            val = {'valid': False, 'errors': [str(exc)]}
        gate = run_deterministic_gate(plan)
        plan_path = OUT / f'{tag}-plan.json'
        plan_path.write_text(json.dumps(plan, indent=2), encoding='utf-8')
        print(f"[BUILD] {tag:22s} objs={len(plan['scene']['objects']):3d} valid={val.get('valid')} gate={gate['passed']} insts={gate['total_instances']}")
        if not val.get('valid'):
            print('  ERRORS:', val.get('errors')[:4])
            return 1
        cmd = ['node', str(ROOT / 'scripts' / 'render-audit-benchmark.cjs'), str(plan_path), tag, '--studio']
        if extra_views:
            cmd.extend(['--views', ','.join(extra_views)])
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
        if proc.returncode != 0:
            print(f'  RENDER FAILED for {tag}:', proc.stderr[-400:] or proc.stdout[-400:])
            return 1
        rep = json.loads((OUT / f'{tag}-report.json').read_text(encoding='utf-8'))
        summary.append({
            'tag': tag,
            'title': title,
            'objects': len(plan['scene']['objects']),
            'triangles': rep['qa']['triangles'],
            'draw_calls': rep['qa']['draw_calls'],
            'frame_p50_ms': rep['frame_p50_ms'],
            'views': rep.get('views_captured', []),
            'glb_valid': bool((rep.get('glb') or {}).get('valid')),
            'live_after_dispose': rep['live_after_dispose'],
            'gate_passed': gate['passed'],
        })
        print(f"  [OK] tris={rep['qa']['triangles']:,} p50={rep['frame_p50_ms']}ms glb={summary[-1]['glb_valid']} views={rep.get('views_captured')}")

    (OUT / 'v8-components-summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(f"\nALL {len(summary)} V8 COMPONENTS BUILT, VALIDATED & RENDERED (0 AI TOKENS).")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
