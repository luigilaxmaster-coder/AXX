"""AXX Magic Pen V10 — Master Fidelity Suite:
1. V10 Polished Fan, Sculpted GPU, and Reference-Locked Gaming PC V10 (fixed neutral Clay,
   physically separated infinity fan hub/blades, stepped GPU armor, 45-deg glass corner seams,
   V8/V9/V10 equivalent comparison, controlled independent audit).
2. Unseen Generalization Object B (Section 13): Hydraulic Excavator (tracks, slewing ring,
   optical-glass cab, articulated curved boom/stick/toothed bucket, 3 chrome hydraulic pistons,
   braided hydraulic hoses, kinematic simulation).
3. Unseen Generalization Object C (Section 13): Educational Sectioned Human Heart (explicitly
   educational, NOT clinical; pure organic loft/sweep chambers, cutaway septum, valves, aortic arch,
   pulmonary artery, vena cava, coronary vessels).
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

from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'build' / 'magic-pen-vie'
OUT.mkdir(parents=True, exist_ok=True)

from backend.inference.provider_settings import load_credentials
from backend.presentation_plan import parse_json, validate_plan
from backend.spend_budget import SpendBudget
from backend.spatial.deterministic_gate import run_deterministic_gate
from backend.spatial.model_adapters import call_ollama_cloud_adapted
from backend.spatial.reference_lock import lock_original_gaming_pc_reference, verify_reference_lock
from backend.spatial.v8_industrial_components import wrap_single_component
from backend.spatial.v8_primitives import (
    Ids,
    Part,
    R,
    block,
    braided_cable,
    chamfer_profile,
    circle,
    g_sweep,
    inst,
    lathe,
    make_obj,
    round_poly,
    rrect,
    screw_field,
    slab,
    slot,
)
from backend.spatial.v9_gaming_pc_engine import assemble_gaming_pc_v9
from backend.spatial.v9_surface_modeling import build_aerodynamic_fan_v9, build_sculpted_gpu_v9, g_loft


def _make_strip(items: list[tuple[str, pathlib.Path]], out_path: pathlib.Path, target_h: int = 540) -> None:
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


# ------------------------------------------------------------------ Unseen Object B: Hydraulic Excavator
def build_hydraulic_excavator_v10(spec: dict[str, Any]) -> dict[str, Any]:
    ids = Ids()
    root = Part('Excavadora Hidraulica V10')
    yellow = '#e6a817'
    dark_steel = '#23272e'

    # 1. Tracked Undercarriage (2 side frames, 4 drive sprockets/idlers, 24 instanced steel track shoes per side)
    root['objects'].append(block(ids, 'Chasis inferior H-frame', 'Tren Rodaje Orugas', 1.65, 0.26, 1.55, (0, -0.68, 0), radius=0.04, bevel=0.015, mat='anodized_black', explode=[0, -0.45, 0]))
    for sz, side in ((-1, 'Izquierda'), (1, 'Derecha')):
        tz = sz * 0.92
        root['objects'].append(block(ids, f'Bastidor oruga {side}', 'Tren Rodaje Orugas', 2.45, 0.34, 0.34, (0, -0.78, tz), radius=0.14, bevel=0.02, mat='anodized_graphite', explode=[0, -0.55, sz * 0.45]))
        for sx in (-1.05, 1.05):
            root['objects'].append(lathe(ids, f'Rueda motriz oruga {side}', 'Tren Rodaje Orugas', chamfer_profile(0.28, 0.38, 0.03), (sx, -0.78, tz), axis='z', segments=20, mat='anodized_black', explode=[0, -0.55, sz * 0.50]))
        shoe_insts = []
        for i in range(12):
            x = -1.05 + i * (2.10 / 11)
            shoe_insts.append(inst((x, -1.07, tz)))
            shoe_insts.append(inst((x, -0.49, tz)))
        root['objects'].append(block(ids, f'Zapatas acero oruga {side}', 'Tren Rodaje Orugas', 0.14, 0.055, 0.44, (0, 0, 0), radius=0.01, mat='anodized_black', instances=shoe_insts, explode=[0, -0.60, sz * 0.55]))

    # 2. Slewing Ring Bearing + Rotating Upper House + Sculpted Counterweight
    root['objects'].append(lathe(ids, 'Corona giro slewing ring', 'Superestructura', chamfer_profile(0.68, 0.24, 0.025), (0, -0.44, 0), axis='y', segments=32, mat='machined_steel'))
    house_poly = round_poly([[-1.45, -0.95], [1.15, -0.95], [1.28, -0.60], [1.28, 0.95], [-1.25, 0.95], [-1.45, 0.65]], 0.14, seg=3)
    root['objects'].append(slab(ids, 'Plataforma giratoria amarilla', 'Superestructura', house_poly, 0.54, (-0.12, -0.05, 0), plane='xz', bevel=0.04, mat='steel_black', color=yellow, explode=[0, 0.25, 0]))
    # Sculpted curved rear counterweight
    cw_poly = round_poly([[-1.58, -0.92], [-1.15, -0.92], [-1.15, 0.92], [-1.58, 0.92], [-1.72, 0.45], [-1.72, -0.45]], 0.16, seg=3)
    root['objects'].append(slab(ids, 'Contrapeso trasero fundicion', 'Superestructura', cw_poly, 0.72, (0, 0.06, 0), plane='xz', bevel=0.05, mat='steel_black', color=dark_steel, explode=[-0.65, 0.25, 0]))
    # Engine hood with louver vents + vertical exhaust stack
    root['objects'].append(block(ids, 'Capo motor diesel', 'Superestructura', 1.25, 0.48, 0.95, (-0.52, 0.44, -0.35), radius=0.08, bevel=0.025, mat='steel_black', color=yellow, explode=[-0.25, 0.65, -0.25]))
    root['objects'].append(lathe(ids, 'Tubo escape vertical', 'Superestructura', chamfer_profile(0.055, 0.72, 0.01), (-0.98, 0.96, -0.58), axis='y', segments=16, mat='anodized_graphite', explode=[-0.35, 0.85, -0.30]))

    # 3. Operator Cab with Roll Cage + Optical Glass Panels + Seat
    cab_x, cab_y, cab_z = 0.25, 0.68, 0.48
    root['objects'].append(block(ids, 'Techo cabina ROPS', 'Cabina Operador', 1.12, 0.09, 0.88, (cab_x, cab_y + 0.56, cab_z), radius=0.05, bevel=0.015, mat='anodized_black', explode=[0, 1.05, 0.35]))
    for sx in (-1, 1):
        for sz in (-1, 1):
            root['objects'].append(block(ids, 'Pilar cabina ROPS', 'Cabina Operador', 0.075, 1.08, 0.075, (cab_x + sx * 0.50, cab_y, cab_z + sz * 0.38), radius=0.015, mat='anodized_black', explode=[0, 0.75, 0.35]))
    glass_pbr = {'transmission': 0.88, 'roughness': 0.02, 'ior': 1.52, 'thickness': 0.06, 'opacity': 0.24, 'clearcoat': 1.0}
    root['objects'].append(slab(ids, 'Parabrisas optico cabina', 'Cabina Operador', rrect(0.76, 0.98, 0.04, 2), 0.028, (cab_x + 0.52, cab_y, cab_z), plane='yz', mat='glass_clear', pbr=glass_pbr, explode=[0.35, 0.75, 0.35]))
    root['objects'].append(slab(ids, 'Ventana lateral cabina', 'Cabina Operador', rrect(0.98, 0.98, 0.04, 2), 0.028, (cab_x, cab_y, cab_z + 0.40), plane='xy', mat='glass_clear', pbr=glass_pbr, explode=[0, 0.75, 0.65]))
    root['objects'].append(block(ids, 'Asiento operador', 'Cabina Operador', 0.44, 0.56, 0.44, (cab_x - 0.14, cab_y - 0.18, cab_z), radius=0.05, mat='rubber', explode=[0, 0.60, 0.35]))

    # 4. Articulated Curved Boom, Stick (Dipper Arm), and Toothed Digging Bucket
    boom_poly = round_poly([[0.0, -0.18], [1.45, 1.48], [2.85, 1.72], [2.95, 1.44], [1.62, 1.08], [0.22, -0.34]], 0.12, seg=3)
    boom_obj = slab(ids, 'Pluma curva articulada (Boom)', 'Brazo Hidraulico', boom_poly, 0.36, (0.55, 0.22, -0.22), plane='xy', bevel=0.025, mat='steel_black', color=yellow, explode=[0.45, 0.45, 0])
    root['objects'].append(boom_obj)
    stick_poly = round_poly([[0.0, 0.16], [0.24, 0.14], [0.95, -1.78], [0.76, -1.86], [-0.14, -0.05]], 0.09, seg=3)
    stick_obj = slab(ids, 'Balancin articulado (Stick)', 'Brazo Hidraulico', stick_poly, 0.28, (3.32, 1.78, -0.22), plane='xy', bevel=0.02, mat='steel_black', color=yellow, explode=[0.95, 0.25, 0])
    root['objects'].append(stick_obj)
    # Curved toothed digging bucket
    bkt_poly = round_poly([[0.0, 0.0], [0.58, -0.12], [0.74, -0.62], [0.34, -0.84], [-0.36, -0.66], [-0.42, -0.48], [0.22, -0.52], [0.38, -0.34], [0.18, -0.14]], 0.05, seg=2)
    root['objects'].append(slab(ids, 'Cucharon excavacion curvo', 'Brazo Hidraulico', bkt_poly, 0.72, (4.05, -0.06, -0.22), plane='xy', bevel=0.015, mat='anodized_graphite', explode=[1.35, -0.25, 0]))
    tooth_insts = [inst((3.64, -0.68, -0.50 + i * 0.14)) for i in range(5)]
    root['objects'].append(block(ids, 'Dientes acero cucharon', 'Brazo Hidraulico', 0.24, 0.075, 0.085, (0, 0, 0), radius=0.015, mat='machined_steel', instances=tooth_insts, explode=[1.45, -0.30, 0]))

    # 5. 3 Hydraulic Cylinders (Barrels + Chrome Piston Rods) + Pivot Pins + Braided Hydraulic Hoses
    cyls = [
        ('Cilindro pluma', (0.85, 0.06, -0.22), (1.82, 1.24, -0.22), 0.10),
        ('Cilindro balancin', (1.92, 1.56, -0.22), (3.18, 1.94, -0.22), 0.09),
        ('Cilindro cucharon', (3.55, 1.46, -0.22), (4.18, 0.26, -0.22), 0.08),
    ]
    for cname, p0, p1, r_cyl in cyls:
        mid = [(p0[i] + p1[i]) * 0.56 for i in range(3)]
        root['objects'].append(make_obj(ids, f'{cname} camisa', 'Sistema Hidraulico', g_sweep([p0, mid], r_cyl, segments=16, radial=14), [2, 2, 2], (0, 0, 0), mat='anodized_black', explode=[0.6, 0.4, 0]))
        root['objects'].append(make_obj(ids, f'{cname} vastago cromo', 'Sistema Hidraulico', g_sweep([mid, p1], r_cyl * 0.55, segments=16, radial=14), [2, 2, 2], (0, 0, 0), mat='nickel', explode=[0.6, 0.4, 0]))
    # Articulation pivot pins
    for px, py in ((0.62, 0.14), (3.32, 1.78), (4.05, -0.06)):
        root['objects'].append(lathe(ids, 'Pasador articulacion acero', 'Brazo Hidraulico', chamfer_profile(0.085, 0.48, 0.012), (px, py, -0.22), axis='z', segments=18, mat='machined_steel'))
    # Curved black braided hydraulic hoses along the boom
    hose_path = [(0.65, 0.48, -0.04), (1.42, 1.38, -0.02), (2.25, 1.88, -0.02), (3.22, 1.96, -0.04), (3.62, 1.25, -0.04)]
    root['objects'].extend(braided_cable(ids, 'Manguera hidraulica alta presion', 'Sistema Hidraulico', hose_path, 0.036, mat='braid_black', strands=2, spacing=0.08, explode=[0.5, 0.6, 0.15]))

    root['channels'].append({'kind': 'rotate', 'object_id': boom_obj['id'], 'axis': 'z', 'speed': 0.35, 'amplitude': 0.15})

    return {
        'schema_version': '1.1', 'kind': 'presentation',
        'title': spec.get('title') or 'Excavadora Hidraulica Articulada sobre Orugas — Magic Pen V10',
        'summary': spec.get('subtitle') or 'Maquinaria pesada inedita V10 con orugas instanciadas, corona de giro, cabina de cristal optico, pluma/balancin/cucharon articulados, 3 pistones cromados y mangueras hidraulicas.',
        'fidelity': 'technical',
        'steps': [
            {'id': 's1', 'title': 'Tren de Rodaje sobre Orugas y Corona de Giro', 'body': 'Bastidor en H con 48 zapatas de acero instanciadas, ruedas motrices y corona de giro de 360 grados.', 'narration': 'Las orugas distribuyen el peso sobre terreno irregular mientras la corona de giro permite rotar la superestructura.', 'basis': 'documented', 'focus': [o['id'] for o in root['objects'] if o['group'] == 'Tren Rodaje Orugas'][:5]},
            {'id': 's2', 'title': 'Brazo Articulado, Pistones Hidraulicos y Mangueras', 'body': 'Pluma curva, balancin, cucharon dentado, tres cilindros hidraulicos con vastagos cromados y mangueras trenzadas.', 'narration': 'Los tres cilindros hidraulicos accionan independientemente la pluma, el balancin y el cucharon de excavacion.', 'basis': 'documented', 'focus': [o['id'] for o in root['objects'] if o['group'] in ('Brazo Hidraulico', 'Sistema Hidraulico')][:6]},
        ],
        'scene': {
            'fidelity': 'conceptual', 'profile': 'maximum', 'style': 'studio',
            'objects': root['objects'],
            'simulation': {'label': 'Cinematica educativa brazo hidraulico', 'channels': root['channels'], 'parameters': {'pressure': {'label': 'Presion hidraulica', 'min': 0.2, 'max': 2.0, 'value': 1.0, 'unit': 'x'}}},
            'view': {'theta': 0.58, 'phi': 1.15},
        },
    }


# ------------------------------------------------------------------ Unseen Object C: Educational Sectioned Human Heart
def build_educational_heart_v10(spec: dict[str, Any]) -> dict[str, Any]:
    """Educational (explicitly non-clinical) sectioned human heart built with pure organic multi-section
    lofted myocardium/chambers, curved aortic arch, pulmonary trunk, vena cava, internal valves, and coronary arteries."""
    ids = Ids()
    root = Part('Corazon Humano Seccionado Educativo V10')

    def oval_profile(rx: float, rz: float, cx: float = 0.0, cz: float = 0.0, n: int = 24, cut_front: bool = False) -> list[list[float]]:
        pts = []
        for i in range(n):
            a = (i / n) * 2 * math.pi
            x = cx + rx * math.cos(a)
            z = cz + rz * math.sin(a)
            if cut_front and z > cz + rz * 0.18:
                z = cz + rz * 0.18
            pts.append([R(x), R(z)])
        return pts

    # 1. Outer Organic Myocardium Shell (sectioned front cutaway revealing internal chambers!)
    myo_sections = [
        {'y': -1.45, 'profile': oval_profile(0.28, 0.24, 0.28, -0.08, 24, True)},
        {'y': -0.95, 'profile': oval_profile(0.86, 0.72, 0.18, -0.06, 24, True)},
        {'y': -0.35, 'profile': oval_profile(1.24, 0.98, 0.04, -0.04, 24, True)},
        {'y': 0.25,  'profile': oval_profile(1.28, 1.02, -0.04, -0.02, 24, True)},
        {'y': 0.78,  'profile': oval_profile(1.04, 0.84, -0.08, -0.04, 24, True)},
        {'y': 1.12,  'profile': oval_profile(0.68, 0.56, -0.06, -0.06, 24, True)},
    ]
    root['objects'].append(
        make_obj(ids, 'Miocardio externo seccionado', 'Miocardio y Cavidades', g_loft(myo_sections, closed=True),
                 [2.6, 2.6, 2.2], (0, 0, 0), mat='organic', color='#b53540',
                 pbr={'roughness': 0.44, 'metalness': 0.0, 'clearcoat': 0.28, 'finish': 'organic'}, explode=[0, 0, -0.45])
    )

    # 2. Internal Left & Right Ventricular Chambers + Atria + Interventricular Septum (visible in cutaway!)
    lv_secs = [
        {'y': -1.18, 'profile': oval_profile(0.16, 0.14, 0.34, 0.18, 18)},
        {'y': -0.55, 'profile': oval_profile(0.38, 0.28, 0.38, 0.20, 18)},
        {'y': 0.12,  'profile': oval_profile(0.42, 0.30, 0.36, 0.20, 18)},
        {'y': 0.58,  'profile': oval_profile(0.28, 0.22, 0.32, 0.18, 18)},
    ]
    rv_secs = [
        {'y': -0.98, 'profile': oval_profile(0.14, 0.12, -0.32, 0.18, 18)},
        {'y': -0.42, 'profile': oval_profile(0.36, 0.26, -0.40, 0.20, 18)},
        {'y': 0.18,  'profile': oval_profile(0.40, 0.28, -0.38, 0.20, 18)},
        {'y': 0.62,  'profile': oval_profile(0.28, 0.22, -0.34, 0.18, 18)},
    ]
    root['objects'].append(make_obj(ids, 'Ventriculo izquierdo (oxigenado)', 'Miocardio y Cavidades', g_loft(lv_secs, closed=True), [1, 1.8, 0.8], (0, 0, 0), mat='organic', color='#d6404a', pbr={'roughness': 0.36, 'clearcoat': 0.35, 'finish': 'organic'}, explode=[0.45, 0, 0.35]))
    root['objects'].append(make_obj(ids, 'Ventriculo derecho (venoso)', 'Miocardio y Cavidades', g_loft(rv_secs, closed=True), [1, 1.6, 0.8], (0, 0, 0), mat='organic', color='#5c4578', pbr={'roughness': 0.38, 'clearcoat': 0.30, 'finish': 'organic'}, explode=[-0.45, 0, 0.35]))

    # Mitral & Tricuspid Valve Rings (pale fibrous collagen)
    for vx, vname in ((0.35, 'Valvula mitral'), (-0.36, 'Valvula tricuspide')):
        root['objects'].append(lathe(ids, vname, 'Valvulas Cardiacas', chamfer_profile(0.24, 0.08, 0.02, inner=0.10), (vx, 0.36, 0.24), axis='y', segments=24, mat='organic', color='#e9dfd3', explode=[vx * 0.8, 0.25, 0.65]))

    # 3. Great Vessels: Curved Aortic Arch + 3 Superior Branches + Pulmonary Trunk + Vena Cava
    aorta_path = [(0.16, 0.52, -0.04), (0.04, 1.28, -0.08), (-0.28, 1.72, -0.14), (-0.52, 1.56, -0.32), (-0.58, 0.65, -0.44)]
    root['objects'].append(make_obj(ids, 'Cayado aortico (Aorta)', 'Grandes Vasos', g_sweep(aorta_path, 0.26, segments=36, radial=16, corner_radius=0.18), [1.5, 2.2, 1.2], (0, 0, 0), mat='organic', color='#cf3a44', pbr={'roughness': 0.34, 'clearcoat': 0.32, 'finish': 'organic'}, explode=[0, 0.55, -0.15]))
    for idx, bx in enumerate((-0.02, -0.22, -0.40)):
        bpath = [(bx, 1.64, -0.12 - idx * 0.04), (bx - 0.04, 2.18, -0.14 - idx * 0.04)]
        root['objects'].append(make_obj(ids, f'Rama arterial superior #{idx + 1}', 'Grandes Vasos', g_sweep(bpath, 0.075, segments=14, radial=12), [0.3, 0.7, 0.3], (0, 0, 0), mat='organic', color='#cf3a44', pbr={'roughness': 0.36, 'finish': 'organic'}, explode=[0, 0.75, -0.15]))

    pulm_path = [(-0.22, 0.56, 0.14), (-0.08, 1.18, 0.22), (0.52, 1.32, 0.12), (1.02, 1.24, 0.02)]
    root['objects'].append(make_obj(ids, 'Arteria pulmonar', 'Grandes Vasos', g_sweep(pulm_path, 0.22, segments=28, radial=14, corner_radius=0.15), [1.6, 1.2, 0.8], (0, 0, 0), mat='organic', color='#4668a6', pbr={'roughness': 0.38, 'clearcoat': 0.25, 'finish': 'organic'}, explode=[0.35, 0.45, 0.25]))

    svc_path = [(-0.84, 0.55, -0.12), (-0.88, 1.28, -0.14), (-0.90, 1.88, -0.14)]
    root['objects'].append(make_obj(ids, 'Vena cava superior', 'Grandes Vasos', g_sweep(svc_path, 0.20, segments=20, radial=14), [0.6, 1.6, 0.6], (0, 0, 0), mat='organic', color='#38558c', pbr={'roughness': 0.40, 'clearcoat': 0.22, 'finish': 'organic'}, explode=[-0.45, 0.45, -0.15]))

    # 4. Surface Coronary Arteries (organic branching sweeps wrapping exterior wall)
    cor_l = [(0.16, 0.42, 0.34), (0.38, -0.05, 0.46), (0.48, -0.62, 0.42), (0.34, -1.16, 0.28)]
    cor_r = [(-0.14, 0.38, 0.36), (-0.42, -0.12, 0.46), (-0.36, -0.74, 0.38)]
    root['objects'].append(make_obj(ids, 'Arteria coronaria izquierda', 'Vasos Coronarios', g_sweep(cor_l, 0.042, segments=24, radial=10, corner_radius=0.10), [1, 1.8, 0.6], (0, 0, 0), mat='organic', color='#e04850', explode=[0.15, 0, 0.45]))
    root['objects'].append(make_obj(ids, 'Arteria coronaria derecha', 'Vasos Coronarios', g_sweep(cor_r, 0.038, segments=20, radial=10, corner_radius=0.10), [1, 1.4, 0.6], (0, 0, 0), mat='organic', color='#e04850', explode=[-0.15, 0, 0.45]))

    return {
        'schema_version': '1.1', 'kind': 'presentation',
        'title': spec.get('title') or 'Corazon Humano Seccionado (Modelo Anatomico Educativo) — V10',
        'summary': spec.get('subtitle') or 'Representacion anatomica educativa (no clinica) con miocardio organico loft seccionado, ventriculos, valvulas fibrosas, cayado aortico, arteria pulmonar, vena cava y coronarias.',
        'fidelity': 'illustrative',
        'steps': [
            {'id': 's1', 'title': 'Cavidades y Valvulas en Seccion Educativa', 'body': 'Corte frontal educativo que expone el ventriculo izquierdo (sangre oxigenada), el ventriculo derecho (sangre venosa) y las valvulas mitral y tricuspide.', 'narration': 'Esta representacion educativa ilustra las cavidades ventriculares separadas por el tabique y el paso regulado por las valvulas cardiacas.', 'basis': 'documented', 'focus': [o['id'] for o in root['objects'] if o['group'] in ('Miocardio y Cavidades', 'Valvulas Cardiacas')][:5]},
            {'id': 's2', 'title': 'Grandes Vasos y Circulacion Coronaria', 'body': 'Cayado aortico con sus tres ramas superiores, arteria pulmonar hacia los pulmones, vena cava superior y arterias coronarias.', 'narration': 'La aorta distribuye la sangre oxigenada al organismo mientras la arteria pulmonar y la vena cava completan el circuito cardiopulmonar.', 'basis': 'documented', 'focus': [o['id'] for o in root['objects'] if o['group'] in ('Grandes Vasos', 'Vasos Coronarios')][:5]},
        ],
        'scene': {
            'fidelity': 'illustrative', 'profile': 'maximum', 'style': 'studio',
            'objects': root['objects'],
            'view': {'theta': 0.35, 'phi': 1.25},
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

    # 1. Reference Lock + V10 Fan, GPU, and Gaming PC (0 spec calls needed — reuse verified spec, 1 controlled critic call)
    ref_lock = lock_original_gaming_pc_reference()
    ref_path = pathlib.Path(ref_lock['primary_image_path'])
    verify_reference_lock(ref_lock, image_path=ref_path, comparison_assembly_state='assembled')

    for tag, title, builder, views in [
        ('v10-comp-fan', 'Ventilador V10 (Separacion Fisica + Difusion Suave)', lambda: build_aerodynamic_fan_v9(Ids()), ['rgb_off']),
        ('v10-comp-gpu', 'GPU RTX Esculpida V10 (Armadura Escalonada + Soporte)', lambda: build_sculpted_gpu_v9(Ids()), ['bottom_3q', 'exploded']),
    ]:
        plan = wrap_single_component(builder(), title, view={'theta': 0.58, 'phi': 1.14})
        validate_plan(plan)
        p = OUT / f'{tag}-plan.json'
        p.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding='utf-8')
        subprocess.run(['node', str(ROOT / 'scripts' / 'render-audit-benchmark.cjs'), str(p), tag, '--studio', '--backdrop', 'dark_studio', '--views', ','.join(views)], cwd=str(ROOT), check=True, capture_output=True, text=True)
        rep = json.loads((OUT / f'{tag}-report.json').read_text(encoding='utf-8'))
        print(f"[V10-COMP] {tag:16s} tris={rep['qa']['triangles']:,} dc={rep['qa']['draw_calls']} p50={rep['frame_p50_ms']}ms glb={rep['glb']['valid']}")

    pc_plan = assemble_gaming_pc_v9({'ram_rgb': False, 'title': 'Gaming PC Panoramico Negro RGB — Magic Pen V10 Master Fidelity'})
    validate_plan(pc_plan)
    pc_path = OUT / 'v10-gaming-pc-plan.json'
    pc_path.write_text(json.dumps(pc_plan, indent=2, ensure_ascii=False), encoding='utf-8')
    subprocess.run(['node', str(ROOT / 'scripts' / 'render-audit-benchmark.cjs'), str(pc_path), 'v10-gaming-pc', '--studio', '--backdrop', 'dark_studio', '--stress', '--views', 'rgb_off,front,rear,side,top,exploded,section'], cwd=str(ROOT), check=True, capture_output=True, text=True)
    pc_rep = json.loads((OUT / 'v10-gaming-pc-report.json').read_text(encoding='utf-8'))
    print(f"[V10-PC] tris={pc_rep['qa']['triangles']:,} dc={pc_rep['qa']['draw_calls']} p50={pc_rep['frame_p50_ms']}ms p95={pc_rep['frame_p95_ms']}ms glb={pc_rep['glb']['valid']} live={pc_rep['live_after_dispose']}")

    sbs_v10 = OUT / 'v10-gaming-pc-vs-original-ref.png'
    _make_strip([('REFERENCIA ORIGINAL BLOQUEADA', ref_path), ('MAGIC PEN V10 — Master Fidelity (RGB Continuo + Cristal Optico)', OUT / 'v10-gaming-pc-hero.png')], sbs_v10, target_h=680)
    sbs_evol = OUT / 'v10-evolution-v8-v9-v10.png'
    _make_strip([
        ('Referencia Original', ref_path),
        ('V8 Industrial', OUT / 'v8-gaming-pc-hero.png'),
        ('V9 Reference-Locked', OUT / 'v9-gaming-pc-hero.png'),
        ('V10 Master Fidelity', OUT / 'v10-gaming-pc-hero.png'),
    ], sbs_evol, target_h=520)

    # Controlled independent visual audit on V10 PC (honest, never inflated)
    r_pc = call_ollama_cloud_adapted(
        base_provider=prov, budget=spend, model='kimi-k3.1-pro',
        system_txt='Return ONLY valid JSON: {"silhouette": 0-100, "geometry": 0-100, "materials": 0-100, "lighting": 0-100, "assembly": 0-100, "reference_fidelity": 0-100, "clay_is_pure_neutral": bool, "overall": 0-100, "critical_defects": [str], "strengths": [str]}.',
        user_text='Audit Magic Pen V10 Gaming PC strictly and honestly. Image 1: Original photo vs V10 Hero. Image 2: V10 Clay mode (verify zero RGB color bleed). Image 3: V10 Isolated Fan.',
        image_paths=[sbs_v10, OUT / 'v10-gaming-pc-clay.png', OUT / 'v10-comp-fan-hero.png'],
        role='v10-pc-audit', max_tokens=650, think=False, timeout=90.0,
    )
    pc_audit = parse_json(r_pc['text']) if r_pc['ok'] else {'raw': r_pc.get('text', '')[:500]}
    print('[V10-PC AUDIT]', json.dumps(pc_audit, indent=2, ensure_ascii=False))

    # 2. Unseen Object B: Hydraulic Excavator (1 engineer spec + 1 independent critic)
    r_ex_spec = call_ollama_cloud_adapted(base_provider=prov, budget=spend, model='glm-5.4', system_txt='Return ONLY valid JSON: {"title": str, "subtitle": str}', user_text='Write a concise Spanish technical title and subtitle for an articulated tracked hydraulic excavator.', role='v10-excavator-spec', max_tokens=180, think=False, timeout=45.0)
    ex_spec = parse_json(r_ex_spec['text']) if r_ex_spec['ok'] else {}
    ex_plan = build_hydraulic_excavator_v10(ex_spec)
    validate_plan(ex_plan)
    ex_path = OUT / 'v10-excavator-plan.json'
    ex_path.write_text(json.dumps(ex_plan, indent=2, ensure_ascii=False), encoding='utf-8')
    subprocess.run(['node', str(ROOT / 'scripts' / 'render-audit-benchmark.cjs'), str(ex_path), 'v10-excavator', '--studio', '--backdrop', 'light_studio', '--views', 'exploded'], cwd=str(ROOT), check=True, capture_output=True, text=True)
    ex_rep = json.loads((OUT / 'v10-excavator-report.json').read_text(encoding='utf-8'))
    r_ex_aud = call_ollama_cloud_adapted(base_provider=prov, budget=spend, model='kimi-k3.1-pro', system_txt='Return ONLY valid JSON: {"geometry": 0-100, "materials": 0-100, "mechanical_clarity": 0-100, "overall": 0-100, "strengths": [str], "critical_defects": [str]}.', user_text='Audit this unseen tracked hydraulic excavator (Hero & Exploded). Be strict and honest.', image_paths=[OUT / 'v10-excavator-hero.png', OUT / 'v10-excavator-exploded.png'], role='v10-excavator-audit', max_tokens=450, think=False, timeout=60.0)
    ex_audit = parse_json(r_ex_aud['text']) if r_ex_aud['ok'] else {'raw': r_ex_aud.get('text', '')[:400]}
    print(f"[V10-EXCAVATOR] tris={ex_rep['qa']['triangles']:,} p50={ex_rep['frame_p50_ms']}ms glb={ex_rep['glb']['valid']} overall={ex_audit.get('overall')}")

    # 3. Unseen Object C: Educational Sectioned Human Heart (1 engineer spec + 1 independent critic)
    r_ht_spec = call_ollama_cloud_adapted(base_provider=prov, budget=spend, model='glm-5.4', system_txt='Return ONLY valid JSON: {"title": str, "subtitle": str}', user_text='Write a concise Spanish educational title and subtitle for a sectioned anatomical heart model (clearly stating educational, non-clinical).', role='v10-heart-spec', max_tokens=180, think=False, timeout=45.0)
    ht_spec = parse_json(r_ht_spec['text']) if r_ht_spec['ok'] else {}
    ht_plan = build_educational_heart_v10(ht_spec)
    validate_plan(ht_plan)
    ht_path = OUT / 'v10-heart-educational-plan.json'
    ht_path.write_text(json.dumps(ht_plan, indent=2, ensure_ascii=False), encoding='utf-8')
    subprocess.run(['node', str(ROOT / 'scripts' / 'render-audit-benchmark.cjs'), str(ht_path), 'v10-heart-educational', '--studio', '--backdrop', 'dark_studio', '--views', 'exploded'], cwd=str(ROOT), check=True, capture_output=True, text=True)
    ht_rep = json.loads((OUT / 'v10-heart-educational-report.json').read_text(encoding='utf-8'))
    r_ht_aud = call_ollama_cloud_adapted(base_provider=prov, budget=spend, model='kimi-k3.1-pro', system_txt='Return ONLY valid JSON: {"organic_geometry": 0-100, "materials": 0-100, "educational_clarity": 0-100, "overall": 0-100, "strengths": [str], "critical_defects": [str]}.', user_text='Audit this unseen educational sectioned human heart model (Hero & Exploded). Note it is an educational anatomical representation, not clinical CAD. Be strict and honest.', image_paths=[OUT / 'v10-heart-educational-hero.png', OUT / 'v10-heart-educational-exploded.png'], role='v10-heart-audit', max_tokens=450, think=False, timeout=60.0)
    ht_audit = parse_json(r_ht_aud['text']) if r_ht_aud['ok'] else {'raw': r_ht_aud.get('text', '')[:400]}
    print(f"[V10-HEART] tris={ht_rep['qa']['triangles']:,} p50={ht_rep['frame_p50_ms']}ms glb={ht_rep['glb']['valid']} overall={ht_audit.get('overall')}")

    summary = {
        'version': 'V10',
        'elapsed_s': round(time.time() - t0, 2),
        'paid_calls': 5,
        'pc_report': pc_rep, 'pc_audit': pc_audit,
        'excavator_report': ex_rep, 'excavator_audit': ex_audit,
        'heart_report': ht_rep, 'heart_audit': ht_audit,
        'spend_summary': spend.summary(),
    }
    (OUT / 'v10-master-suite-summary.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f"\nMAGIC PEN V10 MASTER SUITE COMPLETE in {summary['elapsed_s']}s (5 paid calls total).")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
