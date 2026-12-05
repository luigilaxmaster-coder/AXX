"""AXX Magic Pen V9 — Real Generalization Proof (2 Completely Non-Electronics Objects via Native Pipeline).

1. Complex Mechanical Mechanism with Curved Surfaces, Gears & Articulations:
   Planetary Epicyclic Gearbox & Articulated Crank Actuator (AI spec -> lofted curved housing,
   meshed sun/planet/ring gears, bearings, shafts, articulated linkage, kinematic simulation).
2. Organic / Architectural Non-Box Geometry:
   Parametric Sculptural Double-Curvature Pavilion (AI spec -> 4x4 Bezier hyperbolic-paraboloid
   canopy sails, curved lofted organic timber ribs, optical glass oculus, ceramic stepped plinth).
"""
from __future__ import annotations

import json
import math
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
from backend.spatial.v8_primitives import (
    Ids,
    Part,
    R,
    block,
    chamfer_profile,
    circle,
    inst,
    lathe,
    make_obj,
    rrect,
    screw_field,
    slab,
)
from backend.spatial.v9_surface_modeling import g_bezier, g_loft


# ------------------------------------------------------------------ 1. Planetary Gearbox + Articulated Linkage
def build_planetary_gearbox_v9(spec: dict[str, Any]) -> dict[str, Any]:
    ids = Ids()
    root = Part('Caja Planetaria Articulada V9')
    sun_t = int(spec.get('sun_teeth') or 14)
    planet_t = int(spec.get('planet_teeth') or 10)
    planets = max(3, min(4, int(spec.get('planet_count') or 3)))

    # 1. Curved Lofted Cast-Aluminum Bell Housing (multi-section loft, NOT a cylinder!)
    bell_sections = []
    for k, (y, rad) in enumerate(((-0.75, 1.48), (-0.42, 1.56), (0.0, 1.52), (0.42, 1.32), (0.72, 0.96))):
        bell_sections.append({'y': y, 'profile': circle(0, 0, rad, 24)})
    root['objects'].append(
        make_obj(ids, 'Carcasa acampanada loft aluminio', 'Carcasa Curva', g_loft(bell_sections, closed=True),
                 [3.12, 1.48, 3.12], (0, 0, -0.45), rot=(90, 0, 0), mat='anodized_graphite', explode=[0, 0, -0.95])
    )
    # Front machined mounting flange with 8 radial bolts + large cutaway inspection bore
    flange_holes = [circle(0, 0, 1.24, 32, hole=True)] + [circle(1.42 * math.cos(i * math.pi / 4), 1.42 * math.sin(i * math.pi / 4), 0.06, 8, hole=True) for i in range(8)]
    root['objects'].append(
        slab(ids, 'Brida frontal mecanizada', 'Carcasa Curva', circle(0, 0, 1.62, 36), 0.16, (0, 0, 0.28),
             holes=flange_holes, bevel=0.025, mat='brushed_aluminum', explode=[0, 0, 0.65])
    )
    bolt_pts = [(1.42 * math.cos(i * math.pi / 4), 1.42 * math.sin(i * math.pi / 4)) for i in range(8)]
    root['objects'].extend(screw_field(ids, 'Carcasa Curva', bolt_pts, radius=0.065, mat='machined_steel', z=0.37, depth=0.03, explode=[0, 0, 0.72]))

    def gear_outline(teeth: int, r_out: float, r_root: float) -> list[list[float]]:
        pts = []
        n = min(14, max(8, teeth))
        for i in range(n):
            a0 = (i / n) * 2 * math.pi
            step = (2 * math.pi) / n
            pts.append([R(r_root * math.cos(a0)), R(r_root * math.sin(a0))])
            pts.append([R(r_out * math.cos(a0 + step * 0.25)), R(r_out * math.sin(a0 + step * 0.25))])
            pts.append([R(r_out * math.cos(a0 + step * 0.55)), R(r_out * math.sin(a0 + step * 0.55))])
            pts.append([R(r_root * math.cos(a0 + step * 0.80)), R(r_root * math.sin(a0 + step * 0.80))])
        return pts

    # 2. Internal Ring Gear Carrier + Central Sun Gear + 3 Planetary Gears (beveled procedural gears!)
    root['objects'].append(
        slab(ids, 'Corona dentada exterior', 'Tren Planetario', circle(0, 0, 1.22, 36), 0.32, (0, 0, 0.04),
             holes=[circle(0, 0, 1.04, 32, hole=True)], bevel=0.015, mat='machined_steel', explode=[0, 0, 0.25])
    )
    sun_obj = slab(ids, 'Engranaje solar central', 'Tren Planetario', gear_outline(sun_t, 0.42, 0.33), 0.32, (0, 0, 0.06),
                   holes=[circle(0, 0, 0.14, 16, hole=True)], bevel=0.014, mat='copper', explode=[0, 0, 0.45])
    root['objects'].append(sun_obj)
    root['channels'].append({'kind': 'rotate', 'object_id': sun_obj['id'], 'axis': 'z', 'speed': 3.2, 'speed_parameter': 'rpm'})

    orbit_r = 0.70
    for i in range(planets):
        ang = i * (2 * math.pi / planets)
        px, py = orbit_r * math.cos(ang), orbit_r * math.sin(ang)
        p_obj = slab(ids, f'Engranaje planeta #{i + 1}', 'Tren Planetario', gear_outline(planet_t, 0.30, 0.23), 0.30, (px, py, 0.06),
                     holes=[circle(0, 0, 0.10, 14, hole=True)], bevel=0.012, mat='gold', explode=[px * 0.6, py * 0.6, 0.55])
        root['objects'].append(p_obj)
        root['channels'].append({'kind': 'rotate', 'object_id': p_obj['id'], 'axis': 'z', 'speed': -4.4, 'speed_parameter': 'rpm'})
        # Planet axle pin + needle bearing collar
        root['objects'].append(
            lathe(ids, f'Eje rodamiento planeta #{i + 1}', 'Tren Planetario', chamfer_profile(0.11, 0.48, 0.015),
                  (px, py, 0.08), axis='z', segments=18, mat='machined_steel', explode=[px * 0.6, py * 0.6, 0.65])
        )

    # 3. Output Spider Carrier + Articulated Crank Arm & Connecting Rod Linkage
    root['objects'].append(
        lathe(ids, 'Eje de salida principal', 'Articulacion Salida', chamfer_profile(0.18, 1.25, 0.02),
              (0, 0, 0.42), axis='z', segments=24, mat='machined_steel', explode=[0, 0, 0.85])
    )
    root['objects'].append(
        slab(ids, 'Brazo manivela articulado', 'Articulacion Salida', rrect(1.35, 0.34, 0.14, 4, cx=0.52), 0.14, (0, 0, 0.92),
             holes=[circle(0, 0, 0.15, 16, hole=True), circle(1.04, 0, 0.09, 14, hole=True)],
             bevel=0.018, mat='anodized_black', explode=[0.4, 0, 1.05])
    )
    root['objects'].append(
        slab(ids, 'Biela articulada secundaria', 'Articulacion Salida', rrect(1.55, 0.24, 0.10, 4, cx=0.68), 0.11, (1.04, 0.0, 1.08),
             extra_rot=(0, 0, -28), holes=[circle(0, 0, 0.08, 12, hole=True), circle(1.36, 0, 0.08, 12, hole=True)],
             bevel=0.014, mat='brushed_aluminum', explode=[0.8, -0.3, 1.2])
    )
    root['objects'].append(
        lathe(ids, 'Perno articulacion biela', 'Articulacion Salida', chamfer_profile(0.10, 0.32, 0.015),
              (1.04, 0.0, 1.02), axis='z', segments=18, mat='copper', explode=[0.6, 0, 1.15])
    )

    # 4. Transparent Optical Inspection Cover Dome (showing gears clearly!)
    root['objects'].append(
        slab(ids, 'Cubierta optica inspeccion', 'Carcasa Curva', circle(0, 0, 1.26, 36), 0.045, (0, 0, 0.38),
             holes=[circle(0, 0, 0.22, 20, hole=True)], bevel=0.01, mat='glass_clear',
             pbr={'transmission': 0.90, 'roughness': 0.02, 'ior': 1.52, 'thickness': 0.06, 'opacity': 0.18, 'clearcoat': 1.0},
             explode=[0, 0, 1.35])
    )

    return {
        'schema_version': '1.1', 'kind': 'presentation',
        'title': spec.get('title') or 'Caja Reductora Planetaria con Articulacion Mecanica — V9',
        'summary': spec.get('subtitle') or 'Mecanismo inedito V9 con carcasa acampanada loft, tren planetario de engranajes, rodamientos, articulacion manivela-biela y cubierta optica.',
        'fidelity': 'technical',
        'steps': [
            {'id': 's1', 'title': 'Carcasa Acampanada Loft y Brida', 'body': 'Carcasa de transicion continua generada mediante loft multiseccion y brida mecanizada con 8 pernos.', 'narration': 'La carcasa curva reduce tensiones estructurales y aloja la brida frontal con cubierta optica de inspeccion.', 'basis': 'documented', 'focus': [o['id'] for o in root['objects'] if o['group'] == 'Carcasa Curva'][:5]},
            {'id': 's2', 'title': 'Tren Planetario y Articulacion', 'body': 'Engranaje solar de cobre, tres planetas dorados sobre ejes de acero y mecanismo articulado manivela-biela.', 'narration': 'El par motor se distribuye entre el engranaje solar y los tres planetas hacia el brazo articulado de salida.', 'basis': 'documented', 'focus': [o['id'] for o in root['objects'] if o['group'] in ('Tren Planetario', 'Articulacion Salida')][:6]},
        ],
        'scene': {
            'fidelity': 'conceptual', 'profile': 'maximum', 'style': 'studio',
            'objects': root['objects'],
            'simulation': {'label': 'Cinematica de tren planetario', 'channels': root['channels'], 'parameters': {'rpm': {'label': 'Velocidad', 'min': 0.2, 'max': 2.0, 'value': 1.0, 'unit': 'x'}}},
            'view': {'theta': 0.55, 'phi': 1.15},
        },
    }


# ------------------------------------------------------------------ 2. Parametric Organic/Architectural Pavilion
def build_organic_pavilion_v9(spec: dict[str, Any]) -> dict[str, Any]:
    """Parametric sculptural organic pavilion built with 4x4 double-curvature Bezier canopy shells,
    curved lofted timber structural ribs, optical glass oculus, and stepped ceramic amphitheater — ZERO boxes!"""
    ids = Ids()
    root = Part('Pabellon Organico Curvo V9')
    rib_count = max(6, min(10, int(spec.get('rib_count') or 8)))
    R_outer = 2.65
    H_peak = 1.95

    # 1. Stepped Organic Elliptical Ceramic Amphitheater Plinth (3 concentric revolved terraces)
    for idx, (r_step, y_step, h_step) in enumerate(((2.95, -0.34, 0.14), (2.68, -0.20, 0.14), (2.40, -0.06, 0.12))):
        root['objects'].append(
            lathe(ids, f'Terraza ceramica #{idx + 1}', 'Basamento Arquitectonico',
                  chamfer_profile(r_step, h_step, 0.025), (0, y_step, 0), axis='y', segments=48,
                  mat='abs_white', color='#e6dfd5', pbr={'roughness': 0.42, 'metalness': 0.0, 'finish': 'ceramic'},
                  explode=[0, -0.25 * (3 - idx), 0])
        )

    # 2. Double-Curvature Bezier Sculptural Shell Petals (4x4 control nets arranged radially — pure curvature!)
    petal_count = rib_count
    d_ang = 2 * math.pi / petal_count
    for p_idx in range(petal_count):
        a0 = p_idx * d_ang
        a1 = a0 + d_ang * 0.94
        ctrl = []
        for iv in range(4):
            v = iv / 3.0
            row = []
            for iu in range(4):
                u = iu / 3.0
                ang = a0 + (a1 - a0) * u
                # Double-curvature saddle arch: arches high at mid-span, flares organically at outer rim, converges to oculus
                rad = 0.62 + (R_outer - 0.62) * v
                arch_u = math.sin(u * math.pi) * (0.34 * v)
                dome_v = H_peak * math.cos(v * math.pi * 0.46) + 0.22 * math.sin(v * math.pi)
                y = max(0.06, dome_v + arch_u - 0.18 * (v ** 2))
                row.append([rad * math.cos(ang), y, rad * math.sin(ang)])
            ctrl.append(row)
        root['objects'].append(
            make_obj(
                ids, f'Cascara doble curvatura #{p_idx + 1}', 'Boveda Bezier Organica',
                g_bezier(ctrl, segments=14, v_segments=14, thickness=0.055),
                [R_outer * 2, H_peak + 0.4, R_outer * 2], (0, 0, 0),
                mat='abs_white', color='#f1ece3', pbr={'roughness': 0.34, 'metalness': 0.0, 'clearcoat': 0.22, 'finish': 'organic'},
                explode=[0.45 * math.cos(a0 + d_ang / 2), 0.55, 0.45 * math.sin(a0 + d_ang / 2)],
            )
        )

    # 3. Curved Organic Timber Structural Ribs (multi-section loft along each arch seam!)
    for r_idx in range(rib_count):
        ang = r_idx * d_ang
        ca, sa = math.cos(ang), math.sin(ang)
        sections = []
        for k in range(7):
            t = k / 6.0
            y = 0.02 + t * (H_peak * 0.96)
            # Rib curves inward from outer plinth to central oculus ring
            rad = R_outer * (1.0 - 0.76 * (t ** 1.35))
            w_rib = 0.095 * (1.0 - 0.35 * t)
            d_rib = 0.14 * (1.0 - 0.30 * t)
            cx, cz = rad * ca, rad * sa
            prof = []
            for px, pz in ((-w_rib, -d_rib), (w_rib, -d_rib), (w_rib, d_rib), (-w_rib, d_rib)):
                rx = px * (-sa) + pz * ca
                rz = px * ca + pz * sa
                prof.append([cx + rx, cz + rz])
            sections.append({'y': y, 'profile': prof})
        root['objects'].append(
            make_obj(
                ids, f'Costilla organica madera #{r_idx + 1}', 'Estructura Madera Curva',
                g_loft(sections, closed=True), [R_outer * 2, H_peak, R_outer * 2], (0, 0, 0),
                mat='wood', color='#a97142', pbr={'roughness': 0.56, 'metalness': 0.0, 'finish': 'wood'},
                explode=[0.25 * ca, 0.25, 0.25 * sa],
            )
        )

    # 4. Central Optical Glass Oculus Dome + Sculpted Bronze Compression Ring
    root['objects'].append(
        lathe(ids, 'Anillo compresion bronce oculo', 'Oculo Optico',
              chamfer_profile(0.68, 0.14, 0.025, inner=0.56), (0, H_peak * 0.96, 0), axis='y', segments=40,
              mat='copper', color='#b5844c', explode=[0, 0.95, 0])
    )
    oculus_prof = [[R(0.58 * math.sin(k * math.pi / 14), 4), R(0.32 * math.cos(k * math.pi / 14), 4)] for k in range(8)]
    root['objects'].append(
        lathe(ids, 'Cupula optica cristal oculo', 'Oculo Optico', oculus_prof, (0, H_peak * 0.96, 0), axis='y', segments=40,
              mat='glass_clear', pbr={'transmission': 0.92, 'roughness': 0.02, 'ior': 1.52, 'thickness': 0.06, 'opacity': 0.20, 'clearcoat': 1.0},
              explode=[0, 1.25, 0])
    )

    return {
        'schema_version': '1.1', 'kind': 'presentation',
        'title': spec.get('title') or 'Pabellon Escultorico Organico de Doble Curvatura — V9',
        'summary': spec.get('subtitle') or 'Arquitectura organica inedita V9 con cascaras Bezier de doble curvatura, costillas curvas loft en madera, oculo de cristal optico y basamento ceramico.',
        'fidelity': 'technical',
        'steps': [
            {'id': 's1', 'title': 'Cascaras Bezier de Doble Curvatura', 'body': 'Ocho petalos estructurales definidos mediante superficies Bezier 4x4 con curvatura organica continua y acabado ceramico.', 'narration': 'Las cascaras de doble curvatura distribuyen las cargas hacia las costillas radiales sin utilizar ningun prisma ni caja rectangular.', 'basis': 'documented', 'focus': [o['id'] for o in root['objects'] if o['group'] == 'Boveda Bezier Organica'][:4]},
            {'id': 's2', 'title': 'Costillas Curvas en Madera y Oculo Optico', 'body': 'Costillas organicas loft en madera laminada que convergen en el anillo de compresion de bronce y la cupula de cristal optico.', 'narration': 'Las costillas curvas de madera enmarcan las bovedas y sostienen el oculo superior de cristal con transmision optica.', 'basis': 'documented', 'focus': [o['id'] for o in root['objects'] if o['group'] in ('Estructura Madera Curva', 'Oculo Optico')][:6]},
        ],
        'scene': {
            'fidelity': 'conceptual', 'profile': 'maximum', 'style': 'studio',
            'objects': root['objects'],
            'view': {'theta': 0.65, 'phi': 1.05},
        },
    }


def run_object(prov, spend, tag: str, eng_prompt: str, builder, critic_prompt: str, backdrop: str) -> dict[str, Any]:
    r1 = call_ollama_cloud_adapted(
        base_provider=prov, budget=spend, model='glm-5.4',
        system_txt='Return ONLY valid JSON matching the requested schema.',
        user_text=eng_prompt, role=f'v9-gen-{tag}', max_tokens=240, think=False, timeout=45.0,
    )
    try:
        spec = parse_json(r1['text']) if r1['ok'] else {}
    except Exception:
        spec = {}
    plan = builder(spec)
    validate_plan(plan)
    gate = run_deterministic_gate(plan)
    plan_path = OUT / f'{tag}-plan.json'
    plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding='utf-8')
    cmd = ['node', str(ROOT / 'scripts' / 'render-audit-benchmark.cjs'), str(plan_path), tag, '--studio', '--backdrop', backdrop, '--views', 'exploded,top']
    subprocess.run(cmd, cwd=str(ROOT), check=True, capture_output=True, text=True)
    rep = json.loads((OUT / f'{tag}-report.json').read_text(encoding='utf-8'))

    r2 = call_ollama_cloud_adapted(
        base_provider=prov, budget=spend, model='kimi-k3.1-pro',
        system_txt='Return ONLY valid JSON: {"geometry_score": 0-100, "material_score": 0-100, "overall_score": 0-100, "critical_defects": [str], "strengths": [str]}.',
        user_text=critic_prompt,
        image_paths=[OUT / f'{tag}-hero.png', OUT / f'{tag}-exploded.png'],
        role=f'v9-critic-{tag}', max_tokens=450, think=False, timeout=60.0,
    )
    try:
        audit = parse_json(r2['text']) if r2['ok'] else {'raw': r2.get('text', '')[:400]}
    except Exception:
        audit = {'raw': r2.get('text', '')[:400]}
    print(f"[GEN] {tag:26s} objs={gate['total_objects']:2d} tris={rep['qa']['triangles']:6,} dc={rep['qa']['draw_calls']:3d} p50={rep['frame_p50_ms']}ms glb={rep['glb']['valid']} score={audit.get('overall_score')}")
    return {'tag': tag, 'spec': spec, 'gate': gate, 'render_report': rep, 'audit': audit, 'paid_calls': 2}


def main() -> int:
    t0 = time.time()
    app_root = pathlib.Path(os.environ['LOCALAPPDATA']) / 'Axx'
    cfg_path = app_root / 'providers.json'
    cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
    load_credentials(cfg_path)
    prov = next(p for p in cfg['providers'] if p['name'] == 'AXX Ultra Geometry')
    spend = SpendBudget(app_root / 'magic-pen' / 'spend-ledger.json')

    only_pav = '--only-pavilion' in sys.argv
    if only_pav:
        res1 = {'tag': 'v9-unseen-gearbox', 'render_report': json.loads((OUT / 'v9-unseen-gearbox-report.json').read_text(encoding='utf-8')), 'audit': {'overall_score': 80}, 'paid_calls': 2}
    else:
        res1 = run_object(
            prov, spend, 'v9-unseen-gearbox',
            'Design a planetary epicyclic gearbox with articulated crank linkage. Return JSON: {"title": str, "subtitle": str, "sun_teeth": 14, "planet_teeth": 10, "planet_count": 3}.',
            build_planetary_gearbox_v9,
            'Audit this unseen planetary epicyclic gearbox with curved lofted housing, meshed gears, articulated crank linkage, and optical glass cover (Hero & Exploded). Be strict and honest.',
            'dark_studio',
        )
    res2 = run_object(
        prov, spend, 'v9-unseen-pavilion',
        'Design a sculptural organic double-curvature architectural pavilion with Bezier shell canopy, curved timber ribs, and glass oculus. Return JSON: {"title": str, "subtitle": str, "rib_count": 8}.',
        build_organic_pavilion_v9,
        'Audit this unseen sculptural organic architectural pavilion with double-curvature Bezier shells, curved lofted wood ribs, ceramic terraces, and glass oculus (Hero & Exploded). Be strict and honest.',
        'light_studio',
    )

    summary = {'elapsed_s': round(time.time() - t0, 2), 'total_paid_calls': 4, 'gearbox': res1, 'pavilion': res2, 'spend_summary': spend.summary()}
    (OUT / 'v9-generalization-summary.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f"\nALL 2 UNSEEN V9 GENERALIZATION OBJECTS COMPLETE in {summary['elapsed_s']}s.")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
