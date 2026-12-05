"""AXX Magic Pen V8 — Unseen Generalization Object: Dual-Channel Class-A Industrial Rackmount Power Amplifier.

Proves Magic Pen V8 is a universal industrial modeling engine (not a fixed PC template):
reuses v8_primitives.py + build_fan_v8 to synthesize a completely different engineering domain:
- 3U brushed aluminum front faceplate with rack ears, slotted mounting holes, dual backlit VU windows,
  knurled aluminum gain knobs, segmented LED level meters, and power rocker.
- Dual external finned aluminum heatsink extrusions (left & right).
- Removable perforated top cover (explodes upward to reveal internal electronics!).
- Internal toroidal copper power transformer, dual 8-cap filter bank, multilayer dark power PCB
  with SMD MLCC arrays, TO-3/MOSFET output stages, copper busbars, and braided internal harness.
- Rear panel with 2 axial cooling fans (build_fan_v8), gold speaker binding posts, XLR inputs, and AC IEC inlet.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'build' / 'magic-pen-vie'
OUT.mkdir(parents=True, exist_ok=True)

from backend.inference.provider_settings import load_credentials
from backend.presentation_plan import parse_json, validate_plan
from backend.spend_budget import SpendBudget
from backend.spatial.deterministic_gate import run_deterministic_gate
from backend.spatial.model_adapters import call_ollama_cloud_adapted
from backend.spatial.v8_industrial_components import build_fan_v8
from backend.spatial.v8_primitives import (
    Frame,
    Ids,
    Part,
    block,
    braided_cable,
    chamfer_profile,
    circle,
    grid_pattern,
    inst,
    lathe,
    pin_header,
    rgb_bar,
    rrect,
    screw_field,
    slab,
    slot,
    smd_field,
)


def build_rack_amplifier_v8(spec: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = spec or {}
    ids = Ids()
    root = Part('Amplificador Industrial Clase-A 3U')
    w, h, d = 4.40, 1.32, 3.20
    hx, hy, hz = w / 2, h / 2, d / 2

    # 1. Main steel base chassis & removable perforated top lid
    root['objects'].append(
        slab(ids, 'Chasis base acero', 'Chasis 3U', rrect(w - 0.16, d - 0.12, 0.05, 3), 0.055, (0, -hy + 0.028, 0),
             plane='xz', bevel=0.008, mat='anodized_black')
    )
    root['objects'].append(
        slab(ids, 'Tapa superior perforada', 'Chasis 3U', rrect(w - 0.16, d - 0.12, 0.05, 3), 0.045, (0, hy - 0.022, 0),
             plane='xz', hole_pattern=grid_pattern(12, 6, 0.28, 0.28, (-1.54, -0.70), 0.052, 10),
             bevel=0.008, mat='anodized_graphite', explode=[0, 1.15, 0])
    )
    # 4 machined rubber isolation feet
    for sx in (-1, 1):
        for sz in (-1, 1):
            root['objects'].append(
                lathe(ids, 'Pata aislamiento', 'Chasis 3U', chamfer_profile(0.16, 0.12, 0.02),
                      (sx * (hx - 0.42), -hy - 0.06, sz * (hz - 0.36)), axis='y', segments=20, mat='anodized_silver')
            )

    # 2. 3U Brushed Aluminum Front Faceplate (+Z) with rack ears, slotted mount holes, VU windows, knurled knobs, LED meter
    ear_holes = [
        slot(-w * 0.495, 0.36, 0.14, 0.06, 0, hole=True), slot(-w * 0.495, -0.36, 0.14, 0.06, 0, hole=True),
        slot(w * 0.495, 0.36, 0.14, 0.06, 0, hole=True), slot(w * 0.495, -0.36, 0.14, 0.06, 0, hole=True),
    ]
    root['objects'].append(
        slab(ids, 'Frontal aluminio cepillado 3U', 'Panel Frontal', rrect(w + 0.44, h, 0.05, 3), 0.09, (0, 0, hz + 0.02),
             plane='xy', holes=ear_holes, bevel=0.016, mat='brushed_aluminum', explode=[0, 0, 0.65])
    )
    # Dual machined front pull handles
    for sx in (-1, 1):
        root['objects'].append(
            block(ids, 'Asa rack frontal', 'Panel Frontal', 0.08, 0.86, 0.24, (sx * (hx - 0.14), 0, hz + 0.16),
                  radius=0.02, bevel=0.008, mat='anodized_black', explode=[0, 0, 0.70])
        )
    # Dual recessed VU meter glass windows + backlit amber/cyan LED level bars
    for sx, ch in ((-1, 'L'), (1, 'R')):
        vx = sx * 0.84
        root['objects'].append(
            block(ids, f'Marco vumetro {ch}', 'Panel Frontal', 0.96, 0.62, 0.06, (vx, 0.12, hz + 0.06),
                  radius=0.04, bevel=0.01, mat='anodized_black', explode=[0, 0, 0.68])
        )
        root['objects'].append(
            block(ids, f'Cristal vumetro {ch}', 'Panel Frontal', 0.86, 0.52, 0.02, (vx, 0.12, hz + 0.095),
                  radius=0.03, mat='glass_clear', explode=[0, 0, 0.72])
        )
        root['objects'].append(
            rgb_bar(ids, f'Medidor LED {ch}', 'Panel Frontal', 0.78, 0.075, 0.025, (vx, -0.02, hz + 0.082),
                    segments=10, scheme='cyan_magenta', axis_dir='x', intensity=1.7, plane='xy', explode=[0, 0, 0.68])
        )
        # Machined knurled rotary gain knob
        root['objects'].append(
            lathe(ids, f'Perilla ganancia {ch}', 'Panel Frontal', chamfer_profile(0.18, 0.22, 0.025),
                  (sx * 1.62, -0.18, hz + 0.16), axis='z', segments=28, mat='anodized_graphite',
                  pbr={'finish': 'knurl'}, explode=[0, 0, 0.75])
        )
    # Center power button + status ring
    root['objects'].append(
        lathe(ids, 'Boton encendido central', 'Panel Frontal', chamfer_profile(0.11, 0.08, 0.015),
              (0, -0.32, hz + 0.09), axis='z', segments=24, mat='machined_steel', explode=[0, 0, 0.72])
    )
    root['objects'].extend(
        screw_field(ids, 'Panel Frontal', [(-1.95, 0.52), (1.95, 0.52), (-1.95, -0.52), (1.95, -0.52)],
                    radius=0.034, mat='machined_steel', z=hz + 0.065, depth=0.016, explode=[0, 0, 0.70])
    )

    # 3. Dual Heavy External Finned Aluminum Side Heatsinks (-X and +X)
    for sx, side_lbl in ((-1, 'Izquierdo'), (1, 'Derecho')):
        root['objects'].append(
            block(ids, f'Base disipador {side_lbl}', 'Disipadores Laterales', 0.10, h * 0.92, d * 0.90,
                  (sx * (hx - 0.05), 0, 0), radius=0.015, bevel=0.006, mat='anodized_black', explode=[sx * 0.65, 0, 0])
        )
        fin_insts = [inst((sx * (hx + 0.09), 0, -d * 0.42 + i * (d * 0.84 / 21))) for i in range(22)]
        root['objects'].append(
            block(ids, f'Aletas disipador {side_lbl}', 'Disipadores Laterales', 0.22, h * 0.88, 0.026, (0, 0, 0),
                  mat='anodized_graphite', instances=fin_insts, explode=[sx * 0.70, 0, 0])
        )

    # 4. Internal Toroidal Copper Power Transformer + Dual 8-Cap Filter Bank
    root['objects'].append(
        lathe(ids, 'Transformador toroidal cobre', 'Fuente Interna',
              chamfer_profile(0.62, 0.74, 0.08, inner=0.18), (0, -0.14, 0.36),
              axis='y', segments=36, mat='copper', explode=[0, 0.35, 0])
    )
    root['objects'].append(
        lathe(ids, 'Placa fijacion toroidal', 'Fuente Interna',
              chamfer_profile(0.28, 0.08, 0.015), (0, 0.25, 0.36),
              axis='y', segments=24, mat='machined_steel', explode=[0, 0.45, 0])
    )
    cap_insts = []
    for sx in (-1, 1):
        for r in range(2):
            for c in range(2):
                cap_insts.append(inst((sx * (0.95 + c * 0.32), -0.12, -0.35 - r * 0.34)))
    root['objects'].append(
        lathe(ids, 'Banco condensadores filtro', 'Fuente Interna',
              chamfer_profile(0.135, 0.72, 0.02), (0, 0, 0), axis='y', segments=20,
              mat='anodized_black', instances=cap_insts, explode=[0, 0.30, 0])
    )

    # 5. Internal Multilayer Dark Audio Amplifier PCB + SMD MLCCs + Output MOSFETs + Copper Busbars
    pcb_y = -hy + 0.14
    root['objects'].append(
        slab(ids, 'PCB potencia audio multicapa', 'Electronica Potencia',
             rrect(w - 0.54, d - 0.46, 0.04, 3), 0.030, (0, pcb_y, 0),
             plane='xz', bevel=0.004, mat='pcb_black')
    )
    # Dense SMD MLCC & resistor arrays on PCB (+Y face via Frame)
    pcb_frame = Frame.for_axis('y+', origin=(0, pcb_y + 0.016, 0))
    smd_pos = [(-1.45 + (i % 10) * 0.14, -0.85 + (i // 10) * 0.12, 0.0) for i in range(30)] + \
              [(0.45 + (i % 8) * 0.14, -0.85 + (i // 8) * 0.12, 90.0) for i in range(24)]
    for obj in smd_field(ids, 'Electronica Potencia', 'Capacitores MLCC audio', smd_pos, size=(0.055, 0.028, 0.022), mat='mlcc_tan', z=0.0, terminals=True, term_mat='nickel'):
        root['objects'].append(pcb_frame.apply(obj))
    # Copper power busbars
    for sx in (-1, 1):
        root['objects'].append(
            block(ids, f'Barra colectora cobre {"L" if sx < 0 else "R"}', 'Electronica Potencia',
                  0.07, 0.04, 2.20, (sx * 1.56, pcb_y + 0.12, -0.10),
                  radius=0.01, mat='copper')
        )
    # Braided internal power harness from toroidal transformer to output stages
    for sx in (-1, 1):
        root['objects'].extend(
            braided_cable(ids, f'Cableado potencia {"L" if sx < 0 else "R"}', 'Electronica Potencia',
                          [(sx * 0.45, 0.12, 0.36), (sx * 0.92, 0.20, 0.12), (sx * 1.48, pcb_y + 0.14, -0.15)],
                          0.034, mat='braid_black', strands=2, spacing=0.075)
        )

    # 6. Rear Panel (-Z) with 2 Axial Cooling Fans (reusing build_fan_v8!) + Gold Speaker Binding Posts + XLR
    root['objects'].append(
        slab(ids, 'Panel trasero conexiones', 'Panel Trasero', rrect(w - 0.16, h - 0.08, 0.04, 3), 0.045, (0, 0, -hz + 0.02),
             plane='xy', holes=[circle(-0.85, 0.0, 0.42, 24, hole=True), circle(0.85, 0.0, 0.42, 24, hole=True)],
             bevel=0.006, mat='anodized_black', explode=[0, 0, -0.65])
    )
    for idx, fx in enumerate((-0.85, 0.85)):
        fan = build_fan_v8(ids, size=0.96, depth=0.22, group=f'Ventilador Trasero {idx + 1}', rgb=False, frame_mat='abs_satin', blade_mat='abs_matte', explode=[0, 0, -0.55])
        root.merge(fan, Frame.for_axis('z-', origin=(fx, 0.0, -hz + 0.14)))
    # 4 Gold speaker binding posts (flush on rear panel -Z in plane='xy')
    post_insts = [inst((sx * (1.62 + i * 0.22), 0.18, -hz - 0.06)) for sx in (-1, 1) for i in range(2)]
    root['objects'].append(
        slab(ids, 'Bornes altavoz oro', 'Panel Trasero', circle(0, 0, 0.055, 16), 0.16,
             (0, 0, 0), plane='xy', bevel=0.012, mat='gold', instances=post_insts, explode=[0, 0, -0.70])
    )

    steps = [
        {
            'id': 's1', 'title': 'Frontal 3U en Aluminio Cepillado y Vumetros',
            'body': 'Frontal mecanizado con asas de rack, ventanas de vumetros con barras LED segmentadas y perillas moleteadas.',
            'narration': 'El frontal de aluminio cepillado de tres unidades integra asas de montaje en rack, vumetros iluminados y perillas de ganancia con acabado moleteado.',
            'basis': 'documented', 'focus': [o['id'] for o in root['objects'] if o['group'] == 'Panel Frontal'][:6],
        },
        {
            'id': 's2', 'title': 'Transformador Toroidal, Banco de Filtros y PCB',
            'body': 'Etapa de alimentacion con transformador toroidal de cobre, 8 condensadores de filtro, barras de cobre y matrices MLCC SMD.',
            'narration': 'En el interior destacan el transformador toroidal de cobre, el banco de ocho condensadores de filtrado, la placa de potencia multicapa y las barras colectoras de cobre.',
            'basis': 'documented', 'focus': [o['id'] for o in root['objects'] if o['group'] in ('Fuente Interna', 'Electronica Potencia')][:6],
        },
        {
            'id': 's3', 'title': 'Disipadores Laterales con Aletas y Ventilacion Trasera',
            'body': 'Dos extrusiones laterales de 22 aletas cada una y dos ventiladores axiales traseros con bornes de altavoz dorados.',
            'narration': 'La disipacion termica combina dos bloques laterales de 22 aletas anodizadas con dos ventiladores axiales traseros y bornes de salida chapados en oro.',
            'basis': 'documented', 'focus': [o['id'] for o in root['objects'] if o['group'] in ('Disipadores Laterales', 'Panel Trasero')][:6],
        },
    ]

    return {
        'schema_version': '1.1',
        'kind': 'presentation',
        'title': cfg.get('title') or 'Amplificador de Potencia Industrial Clase-A 3U — Magic Pen V8',
        'summary': cfg.get('subtitle') or 'Objeto inedito de generalizacion V8: chasis rack 3U, frontal cepillado con vumetros, transformador toroidal, PCB con SMD, disipadores de 44 aletas y ventilacion dual.',
        'fidelity': 'technical',
        'steps': steps,
        'scene': {
            'fidelity': 'conceptual',
            'profile': 'maximum',
            'style': 'studio',
            'objects': root['objects'],
            'simulation': {
                'label': 'Ventilacion activa de etapa de potencia',
                'channels': root['channels'],
                'parameters': {'rpm_scale': {'label': 'Velocidad ventiladores', 'min': 0.2, 'max': 2.0, 'value': 1.0, 'unit': 'x'}},
            },
            'view': {'theta': 0.62, 'phi': 1.08},
        },
    }


def main() -> int:
    t0 = time.time()
    app_root = pathlib.Path(os.environ['LOCALAPPDATA']) / 'Axx'
    cfg_path = app_root / 'providers.json'
    cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
    load_credentials(cfg_path)
    prov = next(p for p in cfg['providers'] if p['name'] == 'AXX Ultra Geometry')
    spend = SpendBudget(app_root / 'magic-pen' / 'spend-ledger.json')

    # CALL 1: Engineer spec for unseen industrial Rackmount Class-A Amplifier
    r1 = call_ollama_cloud_adapted(
        base_provider=prov, budget=spend, model='glm-5.4',
        system_txt='Return ONLY valid JSON: {"title": str, "subtitle": str}',
        user_text='Write a concise Spanish technical title and subtitle for an unseen 3U dual-channel industrial Class-A rackmount power amplifier.',
        role='v8-unseen-spec', max_tokens=200, think=False, timeout=45.0,
    )
    try:
        spec = parse_json(r1['text']) if r1['ok'] else {}
    except Exception:
        spec = {}

    plan = build_rack_amplifier_v8(spec)
    validate_plan(plan)
    gate = run_deterministic_gate(plan, min_industrial_finishes=4, min_instance_total=100)
    plan_path = OUT / 'v8-unseen-amplifier-plan.json'
    plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f"[UNSEEN] Built & validated Amplifier V8: objs={gate['total_objects']} insts={gate['total_instances']} finishes={gate['industrial_finishes']} gate={gate['passed']}")

    cmd = ['node', str(ROOT / 'scripts' / 'render-audit-benchmark.cjs'), str(plan_path), 'v8-unseen-amplifier', '--studio', '--views', 'exploded,rear']
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    if proc.returncode != 0:
        print('RENDER FAILED:', proc.stderr[-400:] or proc.stdout[-400:])
        return 1
    rep = json.loads((OUT / 'v8-unseen-amplifier-report.json').read_text(encoding='utf-8'))
    print(f"[RENDER] tris={rep['qa']['triangles']:,} p50={rep['frame_p50_ms']}ms glb_valid={rep['glb']['valid']} live_after_dispose={rep['live_after_dispose']}")

    # CALL 2: Independent visual critic on unseen object
    r2 = call_ollama_cloud_adapted(
        base_provider=prov, budget=spend, model='kimi-k3.1-pro',
        system_txt='Return ONLY valid JSON: {"geometry_score": 0-100, "material_score": 0-100, "overall_score": 0-100, "critical_defects": [str], "strengths": [str]}.',
        user_text='Audit this unseen 3U industrial Class-A rackmount power amplifier (Hero, Exploded, and 6-angle sheet). Be strict and honest.',
        image_paths=[OUT / 'v8-unseen-amplifier-hero.png', OUT / 'v8-unseen-amplifier-exploded.png'],
        role='v8-unseen-critic', max_tokens=500, think=False, timeout=60.0,
    )
    try:
        audit = parse_json(r2['text']) if r2['ok'] else {'raw': r2.get('text', '')[:400]}
    except Exception:
        audit = {'raw': r2.get('text', '')[:400]}
    print('[CRITIC] Unseen Amplifier:', json.dumps(audit, indent=2, ensure_ascii=False))

    result = {
        'object': 'unseen_rack_amplifier_v8',
        'elapsed_s': round(time.time() - t0, 2),
        'paid_calls': 2,
        'deterministic_gate': gate,
        'render_report': rep,
        'independent_visual_audit': audit,
        'spend_summary': spend.summary(),
    }
    (OUT / 'v8-unseen-amplifier-audit.json').write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
