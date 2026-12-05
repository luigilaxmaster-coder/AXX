"""AXX Magic Pen V8 — Hybrid Gaming PC Showcase Runner (2 paid Ollama Cloud calls max).

Architecture (preserves V7 Hybrid Geometry Engine + reconciled Pay As You Go accounting):
  Call 1 (glm-5.4): AI Chief Engineer outputs a compact V8 Parametric Engineering Spec
                    matching the user's reference showcase Gaming PC.
  Local (0 tokens): v8_industrial_components.assemble_gaming_pc_v8(spec) builds the
                    full 284-part / 1,282-instance industrial assembly + Presentation 1.1 steps.
  Local (0 tokens): validate_plan() + run_deterministic_gate() verifies geometry & finishes.
  Local (0 tokens): Hardware D3D11 Studio Capture renders hero (RGB ON), rgb_off (RGB OFF),
                    clay, technical, wireframe, normals, sheet (6 angles), front, rear, side,
                    top, exploded, section + GLB export + Side-by-Side Reference Comparison PNG.
  Call 2 (kimi-k3.1-pro): Independent multimodal visual critic audits the 6-angle sheet +
                          side-by-side comparison honestly (never manipulated).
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
REF_PHOTO = pathlib.Path(r'C:\Users\luigi\.gemini\antigravity\brain\6f422ce9-cd19-4fe4-a7fb-e74588780e10\.user_uploaded\media_1796267569558_09c38e35.jpg')

from backend.inference.provider_settings import load_credentials
from backend.presentation_plan import parse_json, validate_plan
from backend.spend_budget import SpendBudget
from backend.spatial.deterministic_gate import run_deterministic_gate
from backend.spatial.job_budget import JobExecutionBudget
from backend.spatial.model_adapters import call_ollama_cloud_adapted
from backend.spatial.v8_industrial_components import assemble_gaming_pc_v8

ENGINEER_MODEL = 'glm-5.4'
CRITIC_MODEL = 'kimi-k3.1-pro'


def _make_side_by_side(ref_path: pathlib.Path, render_path: pathlib.Path, out_path: pathlib.Path) -> None:
    ref = Image.open(ref_path).convert('RGB')
    rw, rh = ref.size
    pc_ref = ref.crop((0, int(rh * 0.08), int(rw * 0.49), int(rh * 0.61)))
    ren = Image.open(render_path).convert('RGB')

    target_h = 720
    pc_ref_s = pc_ref.resize((int(pc_ref.width * target_h / pc_ref.height), target_h), Image.Resampling.LANCZOS)
    ren_s = ren.resize((int(ren.width * target_h / ren.height), target_h), Image.Resampling.LANCZOS)

    pad = 24
    header_h = 54
    canvas = Image.new('RGB', (pc_ref_s.width + ren_s.width + pad * 3, target_h + header_h + pad * 2), (18, 22, 30))
    draw = ImageDraw.Draw(canvas)
    canvas.paste(pc_ref_s, (pad, header_h + pad))
    canvas.paste(ren_s, (pc_ref_s.width + pad * 2, header_h + pad))
    draw.text((pad, 18), 'REFERENCIA DEL USUARIO — PC Ensamblaje Completo', fill=(235, 240, 248))
    draw.text((pc_ref_s.width + pad * 2, 18), 'MAGIC PEN V8 — Studio Capture (Hardware D3D11, 284 piezas / 1,282 instancias)', fill=(110, 225, 255))
    canvas.save(out_path, format='PNG')


def main() -> int:
    t_start = time.time()
    app_root = pathlib.Path(os.environ['LOCALAPPDATA']) / 'Axx'
    cfg_path = app_root / 'providers.json'
    cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
    load_credentials(cfg_path)
    prov = next(p for p in cfg['providers'] if p['name'] == 'AXX Ultra Geometry')
    spend = SpendBudget(app_root / 'magic-pen' / 'spend-ledger.json')
    job_budget = JobExecutionBudget(max_paid_calls=6, max_repairs=1, max_visual_audits=1)

    calls_log: list[dict[str, Any]] = []

    # ---- CALL 1: AI Chief Engineer Parametric Spec (glm-5.4) ----
    eng_sys = (
        'You are the Chief Industrial Engineer for AXX Magic Pen V8. '
        'Output ONLY valid JSON with keys: '
        '{"title": str, "subtitle": str, "theme": "white_panoramic"|"black_panoramic", '
        '"rgb_scheme": "rainbow"|"cyan_magenta", "ram_sticks": 4, "gpu_fans": 3, "cables": "black"|"white"}.'
    )
    eng_user = (
        'Design the V8 engineering spec for a flagship panoramic Gaming PC showcase matching the attached reference photo '
        '(open dual-chamber white panoramic tempered glass chassis, dark high-density ATX motherboard with 4 rainbow DDR5 RAM sticks, '
        'dark chamfered triple-fan GPU with RGB edge lightbars, 360mm top AIO liquid cooler with curved braided hoses, '
        '3 vertical side + 3 bottom + 1 rear rainbow RGB fans, ribbed modular PSU, braided cables).'
    )
    job_budget.check_call('engineer_spec')
    r1 = call_ollama_cloud_adapted(
        base_provider=prov, budget=spend, model=ENGINEER_MODEL,
        system_txt=eng_sys, user_text=eng_user,
        image_paths=[REF_PHOTO] if REF_PHOTO.exists() else None,
        role='v8-engineer-spec', max_tokens=512, think=False, timeout=60.0,
    )
    job_budget.record_call('engineer_spec', model=ENGINEER_MODEL, seconds=r1['seconds'], usd=r1['estimated_usd'], tokens=r1['tokens'])
    calls_log.append({'role': 'chief_engineer', 'model': ENGINEER_MODEL, 'ok': r1['ok'], 'tokens': r1['tokens'], 'usd': r1['estimated_usd'], 'seconds': r1['seconds']})
    try:
        spec = parse_json(r1['text']) if r1['ok'] else {}
    except Exception:
        spec = {}
    spec.setdefault('theme', 'white_panoramic')
    spec.setdefault('rgb_scheme', 'rainbow')
    spec['ram_sticks'] = 4
    spec['gpu_fans'] = 3
    print('[CALL 1] Chief Engineer spec:', json.dumps(spec, ensure_ascii=False))

    # ---- LOCAL V8 INDUSTRIAL CONSTRUCTION + DETERMINISTIC GATE (0 tokens) ----
    plan = assemble_gaming_pc_v8(spec)
    validate_plan(plan)
    gate = run_deterministic_gate(
        plan,
        required_groups=['Chasis Panoramico', 'Placa Base ATX', 'GPU Triple Ventilador', 'Radiador 360mm', 'Bomba AIO', 'Fuente Modular PSU', 'Cableado Trenzado'],
        min_industrial_finishes=5,
        min_instance_total=500,
    )
    plan_path = OUT / 'v8-gaming-pc-plan.json'
    plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f"[LOCAL] Built & validated Gaming PC V8: objs={gate['total_objects']} insts={gate['total_instances']} finishes={len(gate['industrial_finishes'])} gate_passed={gate['passed']}")

    # ---- RENDER ALL MANDATORY VIEWS + GLB + RUNTIME/STUDIO BENCHMARK (0 tokens) ----
    views = 'rgb_off,front,rear,side,top,exploded,section'
    cmd = ['node', str(ROOT / 'scripts' / 'render-audit-benchmark.cjs'), str(plan_path), 'v8-gaming-pc', '--studio', '--stress', '--views', views]
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    if proc.returncode != 0:
        print('RENDER FAILED:', proc.stderr[-500:] or proc.stdout[-500:])
        return 1
    render_rep = json.loads((OUT / 'v8-gaming-pc-report.json').read_text(encoding='utf-8'))
    print(f"[RENDER] tris={render_rep['qa']['triangles']:,} draw_calls={render_rep['qa']['draw_calls']} p50={render_rep['frame_p50_ms']}ms p95={render_rep['frame_p95_ms']}ms p99={render_rep['frame_p99_ms']}ms studio={render_rep['studio_capture_ms']}ms warmup={render_rep['warmup_ms']}ms glb_valid={render_rep['glb']['valid']} live_after_dispose={render_rep['live_after_dispose']}")

    # ---- SIDE-BY-SIDE COMPARISON WITH USER'S REFERENCE PHOTO ----
    sbs_path = OUT / 'v8-gaming-pc-vs-reference.png'
    if REF_PHOTO.exists():
        _make_side_by_side(REF_PHOTO, OUT / 'v8-gaming-pc-hero.png', sbs_path)
        print('[COMPARE] Saved side-by-side comparison:', sbs_path)

    # ---- CALL 2: INDEPENDENT MULTIMODAL VISUAL CRITIC (kimi-k3.1-pro) ----
    critic_sys = (
        'You are an independent strict industrial 3D visual quality auditor. Be brutally honest; never inflate scores. '
        'Return ONLY valid JSON: {"geometry_score": 0-100, "material_score": 0-100, "assembly_score": 0-100, '
        '"reference_fidelity_score": 0-100, "overall_score": 0-100, "critical_defects": [str], '
        '"strengths": [str], "next_improvements": [str]}.'
    )
    critic_user = (
        'Image 1: Side-by-side comparison of user reference Gaming PC vs Magic Pen V8 Studio Capture. '
        'Image 2: 6-angle inspection sheet (Hero, Rear, Side, Top, Detail, Section) of Magic Pen V8. '
        'Evaluate geometry, PBR materials/finishes, assembly alignment, and visual fidelity to the reference photo.'
    )
    job_budget.check_call('visual_audit')
    r2 = call_ollama_cloud_adapted(
        base_provider=prov, budget=spend, model=CRITIC_MODEL,
        system_txt=critic_sys, user_text=critic_user,
        image_paths=[sbs_path, OUT / 'v8-gaming-pc-sheet.png'],
        role='v8-independent-visual-critic', max_tokens=900, think=False, timeout=90.0,
    )
    job_budget.record_call('visual_audit', model=CRITIC_MODEL, seconds=r2['seconds'], usd=r2['estimated_usd'], tokens=r2['tokens'])
    calls_log.append({'role': 'independent_visual_critic', 'model': CRITIC_MODEL, 'ok': r2['ok'], 'tokens': r2['tokens'], 'usd': r2['estimated_usd'], 'seconds': r2['seconds']})
    try:
        audit = parse_json(r2['text']) if r2['ok'] else {'raw': r2.get('text', '')[:600], 'ok': False}
    except Exception:
        audit = {'raw': r2.get('text', '')[:800], 'parse_error': True}
    print('[CALL 2] Independent Visual Critic:', json.dumps(audit, indent=2, ensure_ascii=False))

    result = {
        'version': 'V8',
        'elapsed_s': round(time.time() - t_start, 2),
        'paid_calls': len(calls_log),
        'calls': calls_log,
        'job_budget': job_budget.summary(),
        'spec': spec,
        'deterministic_gate': gate,
        'render_report': render_rep,
        'independent_visual_audit': audit,
        'spend_status': spend.summary(),
    }
    (OUT / 'v8-gaming-pc-audit-result.json').write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f"\nGAMING PC V8 COMPLETE in {result['elapsed_s']}s with {result['paid_calls']} paid Ollama Cloud calls.")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
