"""AXX Magic Pen V9 — Reference-Locked Gaming PC V9 Runner + All 8 Isolated Components + V7/V8/V9 Comparison.

Strictly enforces ReferenceLock against the user's original assembled black panoramic Gaming PC photo
(`original.png`, sha256 verified), builds & renders:
  - All 8 standalone V9 components (0 AI calls): lofted aerodynamic fan, sculpted RTX GPU (top/bottom/exploded),
    silkscreen SMD motherboard (hero/macro), white 360mm radiator, white-tubed infinity AIO, modular PSU,
    braided cables, black 45-deg panoramic chassis.
  - Complete Gaming PC V9 (2 paid calls: glm-5.4 engineer spec + kimi-k3.1-pro independent critic):
    assembled dark-studio Hero (RGB ON), RGB OFF, Exploded, Clay, Technical, Wireframe, Normals,
    Section, Front, Rear, Side, Top, 6-angle Sheet, valid GLB, 5-cycle stress check on Intel Iris Xe.
  - Direct Side-by-Side Comparison: Original Reference Photo vs V7 vs V8 vs V9!
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import time
from typing import Any

from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'build' / 'magic-pen-vie'
OUT.mkdir(parents=True, exist_ok=True)

from backend.inference.provider_settings import load_credentials
from backend.presentation_plan import parse_json, validate_plan
from backend.spend_budget import SpendBudget
from backend.spatial.deterministic_gate import run_deterministic_gate
from backend.spatial.job_budget import JobExecutionBudget
from backend.spatial.model_adapters import call_ollama_cloud_adapted
from backend.spatial.reference_lock import lock_original_gaming_pc_reference, verify_reference_lock
from backend.spatial.v8_industrial_components import build_cable_harness_v8, build_psu_v8, wrap_single_component
from backend.spatial.v8_primitives import Ids
from backend.spatial.v9_gaming_pc_engine import (
    assemble_gaming_pc_v9,
    build_aio_v9,
    build_black_panoramic_chassis_v9,
    build_motherboard_v9,
    build_radiator_v9,
)
from backend.spatial.v9_surface_modeling import build_aerodynamic_fan_v9, build_sculpted_gpu_v9


def _make_comparison_strip(items: list[tuple[str, pathlib.Path]], out_path: pathlib.Path, target_h: int = 560) -> None:
    imgs = []
    for label, p in items:
        if not p.exists():
            continue
        im = Image.open(p).convert('RGB')
        w = int(im.width * target_h / im.height)
        imgs.append((label, im.resize((w, target_h), Image.Resampling.LANCZOS)))
    pad, hdr = 18, 46
    total_w = sum(im.width for _, im in imgs) + pad * (len(imgs) + 1)
    canvas = Image.new('RGB', (total_w, target_h + hdr + pad * 2), (14, 18, 26))
    draw = ImageDraw.Draw(canvas)
    x = pad
    for label, im in imgs:
        canvas.paste(im, (x, hdr + pad))
        draw.text((x + 4, 16), label, fill=(225, 238, 255))
        x += im.width + pad
    canvas.save(out_path, format='PNG')


def main() -> int:
    t0 = time.time()

    # 1. Enforce immutable Reference Lock on the user's ORIGINAL black panoramic Gaming PC photo
    ref_lock = lock_original_gaming_pc_reference()
    ref_path = pathlib.Path(ref_lock['primary_image_path'])
    lock_ver = verify_reference_lock(ref_lock, image_path=ref_path, comparison_assembly_state='assembled')
    print('[REFERENCE LOCK]', lock_ver)

    # 2. Build & Render ALL 8 standalone V9 components locally (0 paid calls!)
    comp_specs = [
        ('v9-comp-fan', 'Ventilador Aerodinamico V9 (Aspas Curvas + RGB Continuo)', lambda: build_aerodynamic_fan_v9(Ids()), ['rgb_off'], {'theta': 0.52, 'phi': 1.15}, 'dark_studio'),
        ('v9-comp-gpu', 'GPU RTX Esculpida V9 + Soporte Antisag', lambda: build_sculpted_gpu_v9(Ids()), ['bottom_3q', 'exploded', 'rgb_off'], {'theta': 0.65, 'phi': 1.12}, 'dark_studio'),
        ('v9-comp-motherboard', 'Placa Base ATX Serigrafiada + Microdetalle SMD V9', lambda: build_motherboard_v9(Ids()), ['front', 'macro'], {'theta': 0.45, 'phi': 1.28}, 'dark_studio'),
        ('v9-comp-radiator', 'Radiador 360mm Blanco + 3 Ventiladores Aerodinamicos V9', lambda: build_radiator_v9(Ids()), ['bottom_3q'], {'theta': 0.65, 'phi': 1.10}, 'dark_studio'),
        ('v9-comp-aio', 'Bomba AIO Infinita + Mangueras Trenzadas Blancas V9', lambda: build_aio_v9(Ids()), ['front'], {'theta': 0.55, 'phi': 1.15}, 'dark_studio'),
        ('v9-comp-psu', 'Fuente Modular PSU V9', lambda: build_psu_v8(Ids()), ['rear', 'front'], {'theta': 0.68, 'phi': 1.12}, 'dark_studio'),
        ('v9-comp-cables', 'Cableado Trenzado Negro V9', lambda: build_cable_harness_v8(Ids(), mat='braid_black'), [], {'theta': 0.65, 'phi': 1.12}, 'light_studio'),
        ('v9-comp-chassis', 'Chasis Panoramico Negro Esquina 45° V9', lambda: build_black_panoramic_chassis_v9(Ids()), ['rear', 'exploded'], {'theta': 0.65, 'phi': 1.12}, 'dark_studio'),
    ]
    comp_summary = []
    for tag, title, builder, extra_views, view, bdrop in comp_specs:
        part = builder()
        plan = wrap_single_component(part, title, view=view)
        validate_plan(plan)
        gate = run_deterministic_gate(plan, fan_envelopes=[part['meta']['fan_envelope']] if 'fan_envelope' in part['meta'] else None)
        plan_path = OUT / f'{tag}-plan.json'
        plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding='utf-8')
        cmd = ['node', str(ROOT / 'scripts' / 'render-audit-benchmark.cjs'), str(plan_path), tag, '--studio', '--backdrop', bdrop]
        if extra_views:
            cmd.extend(['--views', ','.join(extra_views)])
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
        if proc.returncode != 0:
            print(f'[ERR] {tag} render failed:', proc.stderr[-300:] or proc.stdout[-300:])
            return 1
        rep = json.loads((OUT / f'{tag}-report.json').read_text(encoding='utf-8'))
        comp_summary.append({'tag': tag, 'objects': len(plan['scene']['objects']), 'triangles': rep['qa']['triangles'], 'draw_calls': rep['qa']['draw_calls'], 'p50_ms': rep['frame_p50_ms'], 'glb_valid': rep['glb']['valid'], 'gate': gate['passed']})
        print(f"[COMP] {tag:22s} objs={len(plan['scene']['objects']):3d} tris={rep['qa']['triangles']:6,} dc={rep['qa']['draw_calls']:3d} p50={rep['frame_p50_ms']}ms glb={rep['glb']['valid']}")
    (OUT / 'v9-components-summary.json').write_text(json.dumps(comp_summary, indent=2), encoding='utf-8')

    # 3. Load Pay As You Go Ollama Cloud provider & reconciled spend ledger
    app_root = pathlib.Path(os.environ['LOCALAPPDATA']) / 'Axx'
    cfg_path = app_root / 'providers.json'
    cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
    load_credentials(cfg_path)
    prov = next(p for p in cfg['providers'] if p['name'] == 'AXX Ultra Geometry')
    spend = SpendBudget(app_root / 'magic-pen' / 'spend-ledger.json')
    job_budget = JobExecutionBudget(max_paid_calls=6, max_repairs=1, max_visual_audits=1)

    # ---- CALL 1: AI Chief Engineer Spec grounded in LOCKED original black panoramic PC photo ----
    eng_sys = (
        'You are the Chief Industrial Engineer for AXX Magic Pen V9. Respect the locked primary reference photo strictly. '
        'Return ONLY valid JSON: {"title": str, "subtitle": str, "ram_rgb": false}.'
    )
    eng_user = (
        'Inspect the attached primary reference photo (fully assembled black panoramic RGB Gaming PC with 45-degree chamfered corner glass, '
        '10 continuous-RGB infinity fans, white 360mm top radiator + white braided AIO tubes, horizontal black RTX GPU with lower silver support bracket, '
        'dark ATX motherboard with dark RAM). Produce a concise Spanish title and subtitle matching this exact reference.'
    )
    job_budget.check_call('v9_engineer_spec')
    r1 = call_ollama_cloud_adapted(
        base_provider=prov, budget=spend, model='glm-5.4',
        system_txt=eng_sys, user_text=eng_user,
        image_paths=[ref_path], role='v9-engineer-spec', max_tokens=300, think=False, timeout=60.0,
    )
    job_budget.record_call('v9_engineer_spec', model='glm-5.4', seconds=r1['seconds'], usd=r1['estimated_usd'], tokens=r1['tokens'])
    try:
        spec = parse_json(r1['text']) if r1['ok'] else {}
    except Exception:
        spec = {}
    spec['ram_rgb'] = False
    print('[CALL 1] Engineer spec:', json.dumps(spec, ensure_ascii=False))

    # ---- LOCAL V9 CONSTRUCTION + DETERMINISTIC GATE (0 calls) ----
    pc_plan = assemble_gaming_pc_v9(spec)
    validate_plan(pc_plan)
    pc_gate = run_deterministic_gate(
        pc_plan,
        required_groups=['Chasis Panoramico Negro V9', 'Placa Base ATX V9', 'Tarjeta Grafica RTX V9', 'Radiador 360mm Blanco V9', 'Bomba AIO Infinita V9', 'Fuente Modular PSU', 'Cableado Trenzado'],
        min_industrial_finishes=5,
        min_instance_total=300,
    )
    pc_plan_path = OUT / 'v9-gaming-pc-plan.json'
    pc_plan_path.write_text(json.dumps(pc_plan, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f"[LOCAL] Gaming PC V9: objs={pc_gate['total_objects']} insts={pc_gate['total_instances']} finishes={pc_gate['industrial_finishes']} gate={pc_gate['passed']}")

    # ---- RENDER ALL MANDATORY V9 VIEWS + GLB + STRESS BENCHMARK (0 calls) ----
    views = 'rgb_off,front,rear,side,top,exploded,section'
    cmd = ['node', str(ROOT / 'scripts' / 'render-audit-benchmark.cjs'), str(pc_plan_path), 'v9-gaming-pc', '--studio', '--backdrop', 'dark_studio', '--stress', '--views', views]
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    if proc.returncode != 0:
        print('[ERR] Gaming PC V9 render failed:', proc.stderr[-500:] or proc.stdout[-500:])
        return 1
    pc_rep = json.loads((OUT / 'v9-gaming-pc-report.json').read_text(encoding='utf-8'))
    print(f"[RENDER] Gaming PC V9: tris={pc_rep['qa']['triangles']:,} draw_calls={pc_rep['qa']['draw_calls']} p50={pc_rep['frame_p50_ms']}ms p95={pc_rep['frame_p95_ms']}ms studio={pc_rep['studio_capture_ms']}ms glb_valid={pc_rep['glb']['valid']} live_after_dispose={pc_rep['live_after_dispose']}")

    # ---- SIDE-BY-SIDE COMPARISONS (Verified Reference Lock!) ----
    sbs_ref_v9 = OUT / 'v9-gaming-pc-vs-original-ref.png'
    _make_comparison_strip([
        ('REFERENCIA ORIGINAL BLOQUEADA (Assembled Black Panoramic)', ref_path),
        ('MAGIC PEN V9 — Studio Capture (Assembled, Lofted Blades, Continuous RGB)', OUT / 'v9-gaming-pc-hero.png'),
    ], sbs_ref_v9, target_h=680)

    sbs_evolution = OUT / 'v9-evolution-v7-v8-v9.png'
    _make_comparison_strip([
        ('Referencia Original', ref_path),
        ('V7 Hybrid (151k tris)', OUT / 'v7-gaming-pc-hero.png'),
        ('V8 Industrial (480k tris)', OUT / 'v8-gaming-pc-hero.png'),
        ('V9 Reference-Locked + Studio V9', OUT / 'v9-gaming-pc-hero.png'),
    ], sbs_evolution, target_h=520)

    # ---- CALL 2: AUTOMATIC REFERENCE MATCHING + INDEPENDENT MULTIMODAL CRITIC (kimi-k3.1-pro) ----
    critic_sys = (
        'You are an independent strict 3D industrial quality and reference-matching auditor. Never inflate scores. '
        'Separate geometric fidelity from lighting fidelity. Return ONLY valid JSON: '
        '{"geometry_score": 0-100, "material_score": 0-100, "lighting_score": 0-100, "assembly_score": 0-100, '
        '"reference_fidelity_score": 0-100, "overall_score": 0-100, '
        '"reference_match_checks": {"silhouette": bool, "black_45deg_chassis": bool, "white_360_aio_and_tubes": bool, "horizontal_rtx_gpu": bool, "continuous_rgb_fans": bool, "assembled_state_match": bool}, '
        '"critical_defects": [str], "strengths": [str], "next_improvements": [str]}.'
    )
    critic_user = (
        'Image 1: Side-by-side comparison of the LOCKED original assembled black panoramic RGB Gaming PC photo vs Magic Pen V9 assembled Studio Capture. '
        'Image 2: 6-angle inspection sheet of Magic Pen V9. '
        'Image 3: Exploded view of Magic Pen V9. '
        'Audit honestly across geometry, PBR materials, continuous RGB lighting/glass, assembly, and fidelity to the locked original photo.'
    )
    job_budget.check_call('v9_visual_audit')
    r2 = call_ollama_cloud_adapted(
        base_provider=prov, budget=spend, model='kimi-k3.1-pro',
        system_txt=critic_sys, user_text=critic_user,
        image_paths=[sbs_ref_v9, OUT / 'v9-gaming-pc-sheet.png', OUT / 'v9-gaming-pc-exploded.png'],
        role='v9-independent-visual-critic', max_tokens=900, think=False, timeout=90.0,
    )
    job_budget.record_call('v9_visual_audit', model='kimi-k3.1-pro', seconds=r2['seconds'], usd=r2['estimated_usd'], tokens=r2['tokens'])
    try:
        audit = parse_json(r2['text']) if r2['ok'] else {'raw': r2.get('text', '')[:600]}
    except Exception:
        audit = {'raw': r2.get('text', '')[:600]}
    print('[CALL 2] Independent Visual Critic V9:', json.dumps(audit, indent=2, ensure_ascii=False))

    result = {
        'version': 'V9',
        'elapsed_s': round(time.time() - t0, 2),
        'reference_lock': lock_ver,
        'paid_calls': 2,
        'job_budget': job_budget.summary(),
        'components': comp_summary,
        'deterministic_gate': pc_gate,
        'render_report': pc_rep,
        'independent_visual_audit': audit,
        'spend_summary': spend.summary(),
    }
    (OUT / 'v9-gaming-pc-audit-result.json').write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f"\nGAMING PC V9 COMPLETE in {result['elapsed_s']}s with 2 paid Ollama Cloud calls.")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
