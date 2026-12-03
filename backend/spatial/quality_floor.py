"""AXX Magic Pen — Universal Quality Floor Engine (G0..G8) & Revision-Bound Quality Receipts.

Every gate returns PASS, FAIL, PARTIAL, UNKNOWN, or NOT_APPLICABLE.
UNKNOWN never equals PASS. Critical mandatory failures veto approval regardless of other scores.
Receipts are bound to the exact scene_hash and scene_revision and invalidate automatically on edits.
"""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from backend.spatial.assembly_constraints import analyze_assembly
from backend.spatial.deterministic_gate import run_deterministic_gate
from backend.spatial.geometry_intelligence import detect_oversimplified_parts

QUALITY_PROFILES = ('draft', 'standard', 'professional', 'master')
GATE_STATES = ('PASS', 'FAIL', 'PARTIAL', 'UNKNOWN', 'NOT_APPLICABLE')


def canonical_scene_hash(plan_or_scene: dict[str, Any]) -> str:
    scene = plan_or_scene.get('scene') if isinstance(plan_or_scene, dict) and 'scene' in plan_or_scene else plan_or_scene
    raw = json.dumps(scene or {}, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def detect_anti_simplification_defects(
    plan: dict[str, Any],
    *,
    required_components: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Detect complex functional components reduced to bare boxes/spheres or missing essential internal structure."""
    defects: list[dict[str, Any]] = []
    scene = plan.get('scene') or {}
    objs = scene.get('objects') or []

    # 1. Existing semantic oversimplification detector
    for ov in detect_oversimplified_parts(plan):
        defects.append({'kind': 'oversimplified_primitive', **ov})

    # 2. Check complex functional groups that contain ONLY bare box/sphere/cylinder without procedural geometry
    complex_keywords = ('ventilador', 'fan', 'gpu', 'grafica', 'motor', 'engine', 'gear', 'engranaje',
                        'transmision', 'excavadora', 'brazo', 'corazon', 'heart', 'placa', 'motherboard',
                        'radiador', 'bomba', 'turbina', 'rueda', 'wheel', 'piston')
    by_group: dict[str, list[dict[str, Any]]] = {}
    for o in objs:
        by_group.setdefault((o.get('group') or o.get('label') or 'default'), []).append(o)

    for grp, members in by_group.items():
        low = grp.lower()
        if any(k in low for k in complex_keywords):
            has_procedural = any(m.get('shape') == 'procedural' for m in members)
            bare_only = all(m.get('shape') in ('box', 'sphere', 'cylinder') for m in members)
            if bare_only and not has_procedural and len(members) <= 2:
                defects.append({
                    'kind': 'bare_primitive_substitution',
                    'group': grp,
                    'object_ids': [m.get('id') for m in members],
                    'reason': f"Grupo funcional complejo '{grp}' reducido a primitivas básicas sin geometría procedural.",
                })

    # 3. Domain-specific mandatory functional anatomy checks
    all_labels = ' '.join((o.get('label') or '').lower() + ' ' + (o.get('group') or '').lower() for o in objs)
    if any(k in all_labels for k in ('ventilador', 'fan')) and not any(k in all_labels for k in ('aspa', 'blade', 'rotor', 'impeller')):
        defects.append({'kind': 'missing_functional_anatomy', 'component': 'fan_blades', 'reason': 'Ventilador sin aspas ni rotor.'})
    if any(k in all_labels for k in ('planetar', 'reductora', 'gearbox', 'transmision')) and not any(k in all_labels for k in ('engranaje', 'gear', 'diente', 'pinon', 'solar')):
        defects.append({'kind': 'missing_functional_anatomy', 'component': 'gear_train', 'reason': 'Mecanismo de transmisión sin engranajes.'})
    if any(k in all_labels for k in ('corazon', 'heart')) and not any(k in all_labels for k in ('ventricul', 'auricul', 'aorta', 'valvul', 'miocardio')):
        defects.append({'kind': 'missing_functional_anatomy', 'component': 'cardiac_anatomy', 'reason': 'Objeto anatómico cardíaco sin estructuras esenciales.'})

    # 4. Required blueprint components presence
    present_text = all_labels
    for req in (required_components or []):
        if req.lower() not in present_text:
            defects.append({'kind': 'missing_required_component', 'component': req, 'reason': f"Componente obligatorio ausente: '{req}'."})

    return defects


def evaluate_quality_floor(
    plan: dict[str, Any],
    *,
    requested_quality: str = 'professional',
    required_components: list[str] | None = None,
    reference_lock: dict[str, Any] | None = None,
    render_metrics: dict[str, Any] | None = None,
    visual_review: dict[str, Any] | None = None,
    export_receipt: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate G0..G8 domain-adaptive acceptance gates. UNKNOWN never equals PASS."""
    if requested_quality not in QUALITY_PROFILES:
        raise ValueError(f'Unknown quality profile: {requested_quality}')
    scene = plan.get('scene') or {}
    objs = scene.get('objects') or []
    det = run_deterministic_gate(plan)
    anti = detect_anti_simplification_defects(plan, required_components=required_components)
    asm = analyze_assembly(scene)

    gates: dict[str, dict[str, Any]] = {}

    # G0 — Understanding & References
    has_steps = isinstance(plan.get('steps'), list) and len(plan.get('steps') or []) >= 2
    g0_state = 'PASS' if (plan.get('title') and plan.get('summary') and has_steps) else 'FAIL'
    gates['G0_understanding_references'] = {
        'state': g0_state,
        'reference_locked': bool(reference_lock and reference_lock.get('primary_image_sha256')),
        'steps_count': len(plan.get('steps') or []),
    }

    # G1 — Anatomy & Coverage
    missing_req = [d for d in anti if d['kind'] in ('missing_required_component', 'missing_functional_anatomy')]
    gates['G1_anatomy_coverage'] = {
        'state': 'FAIL' if missing_req or not objs else 'PASS',
        'missing_components': [d.get('component') for d in missing_req],
        'object_count': len(objs),
    }

    # G2 — Geometry & Surfaces
    bare_defs = [d for d in anti if d['kind'] in ('oversimplified_primitive', 'bare_primitive_substitution')]
    proc_ratio = det['procedural_ratio']
    if bare_defs:
        g2_state = 'FAIL'
    elif requested_quality in ('professional', 'master') and proc_ratio < 0.5 and len(objs) >= 3:
        g2_state = 'PARTIAL'
    else:
        g2_state = 'PASS'
    gates['G2_geometry_surfaces'] = {
        'state': g2_state,
        'procedural_ratio': proc_ratio,
        'simplification_defects': bare_defs,
    }

    # G3 — Components & Microdetail
    has_micro = det.get('microdetail_objects', 0) > 0 or det.get('total_instances', 0) >= 8 or det.get('beveled_objects', 0) >= 2
    gates['G3_components_microdetail'] = {
        'state': 'PASS' if has_micro else ('PARTIAL' if requested_quality in ('professional', 'master') else 'PASS'),
        'total_instances': det.get('total_instances', 0),
        'beveled_objects': det.get('beveled_objects', 0),
        'microdetail_objects': det.get('microdetail_objects', 0),
    }

    # G4 — Assembly & Connections
    floating = asm.get('floating_parts', [])
    g4_blockers = [b for b in det['blockers'] if b.get('kind') in ('rotor_protrusion', 'out_of_enclosure_bounds', 'glass_misaligned')]
    if g4_blockers:
        g4_state = 'FAIL'
    elif len(floating) > max(2, len(objs) // 3):
        g4_state = 'PARTIAL'
    else:
        g4_state = 'PASS'
    gates['G4_assembly_connections'] = {
        'state': g4_state,
        'floating_parts_count': len(floating),
        'blockers': g4_blockers,
    }

    # G5 — Materials & Rendering
    materials_used = sorted({o.get('material') for o in objs if o.get('material')})
    finishes = det.get('industrial_finishes', [])
    g5_state = 'PASS' if (len(materials_used) >= 1 and (finishes or any(o.get('pbr') for o in objs))) else 'PARTIAL'
    gates['G5_materials_rendering'] = {
        'state': g5_state,
        'materials': materials_used,
        'industrial_finishes': finishes,
    }

    # G6 — Functionality & Interaction
    sim = scene.get('simulation') or {}
    has_explode = any(o.get('explode') for o in objs)
    gates['G6_functionality_interaction'] = {
        'state': 'PASS' if (has_steps and (has_explode or bool(sim.get('channels')))) else 'PARTIAL',
        'simulation_channels': len(sim.get('channels') or []),
        'has_exploded_vectors': has_explode,
    }

    # G7 — Performance & Export (UNKNOWN when not yet rendered/exported!)
    if render_metrics is None and export_receipt is None:
        g7_state = 'UNKNOWN'
    else:
        glb_ok = bool((export_receipt or {}).get('valid', False)) if export_receipt is not None else True
        live_ok = (render_metrics or {}).get('live_after_dispose', 0) == 0 if render_metrics is not None else True
        g7_state = 'PASS' if (glb_ok and live_ok) else 'FAIL'
    gates['G7_performance_export'] = {
        'state': g7_state,
        'render_metrics': render_metrics,
        'export_valid': (export_receipt or {}).get('valid') if export_receipt is not None else None,
    }

    # G8 — Final Visual Quality (UNKNOWN until real independent visual review exists!)
    if visual_review is None:
        g8_state = 'UNKNOWN'
    else:
        score = visual_review.get('overall') or visual_review.get('overall_score') or 0
        crit = visual_review.get('critical_defects') or []
        if score >= 85 and not crit:
            g8_state = 'PASS'
        elif score >= 65:
            g8_state = 'PARTIAL'
        else:
            g8_state = 'FAIL'
    gates['G8_visual_quality'] = {
        'state': g8_state,
        'visual_review': visual_review,
    }

    states = [g['state'] for g in gates.values()]
    mandatory_veto = any(gates[k]['state'] == 'FAIL' for k in ('G0_understanding_references', 'G1_anatomy_coverage', 'G2_geometry_surfaces', 'G4_assembly_connections'))
    if mandatory_veto or 'FAIL' in states:
        achieved = 'incomplete'
        quality_state = 'FAIL'
    elif 'UNKNOWN' in states or 'PARTIAL' in states:
        achieved = 'candidate_pending_verification'
        quality_state = 'PARTIAL' if 'PARTIAL' in states else 'UNKNOWN'
    else:
        achieved = requested_quality
        quality_state = 'PASS'

    return {
        'requested_quality': requested_quality,
        'achieved_quality': achieved,
        'quality_state': quality_state,
        'mandatory_veto': mandatory_veto,
        'gates': gates,
        'unresolved_defects': anti + det['blockers'],
    }


def build_quality_receipt(
    plan: dict[str, Any],
    *,
    generation_id: str,
    scene_revision: int = 1,
    requested_quality: str = 'professional',
    object_domain: str = 'general',
    blueprint_version: str = '1.0',
    skills_used: list[str] | None = None,
    recipes_used: list[str] | None = None,
    required_components: list[str] | None = None,
    reference_lock: dict[str, Any] | None = None,
    render_metrics: dict[str, Any] | None = None,
    visual_review: dict[str, Any] | None = None,
    export_receipt: dict[str, Any] | None = None,
    model_provenance: dict[str, Any] | None = None,
    inference_usage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a permanent revision-bound Quality Receipt for a Magic Pen scene."""
    scene_hash = canonical_scene_hash(plan)
    floor = evaluate_quality_floor(
        plan,
        requested_quality=requested_quality,
        required_components=required_components,
        reference_lock=reference_lock,
        render_metrics=render_metrics,
        visual_review=visual_review,
        export_receipt=export_receipt,
    )
    missing = floor['gates']['G1_anatomy_coverage']['missing_components']
    req = list(required_components or [])
    verified = [c for c in req if c not in missing]
    return {
        'schema': 'axx.quality_receipt.v1',
        'generation_id': generation_id,
        'scene_revision': int(scene_revision),
        'scene_hash': scene_hash,
        'created_at': round(time.time(), 2),
        'requested_quality': requested_quality,
        'achieved_quality': floor['achieved_quality'],
        'quality_state': floor['quality_state'],
        'object_domain': object_domain,
        'blueprint_version': blueprint_version,
        'skills_used': list(skills_used or []),
        'recipes_used': list(recipes_used or []),
        'required_components': req,
        'verified_components': verified,
        'missing_components': missing,
        'geometry_checks': floor['gates']['G2_geometry_surfaces'],
        'assembly_checks': floor['gates']['G4_assembly_connections'],
        'material_checks': floor['gates']['G5_materials_rendering'],
        'functional_checks': floor['gates']['G6_functionality_interaction'],
        'visual_review': visual_review,
        'gates': floor['gates'],
        'unresolved_defects': floor['unresolved_defects'],
        'model_provenance': model_provenance or {},
        'inference_usage': inference_usage or {},
        'render_metrics': render_metrics,
        'export_status': export_receipt or {'valid': None, 'state': 'UNKNOWN'},
    }


def is_receipt_valid_for_plan(receipt: dict[str, Any], plan: dict[str, Any], scene_revision: int | None = None) -> bool:
    """Return True only if the receipt matches the exact current scene_hash (and revision if provided)."""
    if not isinstance(receipt, dict):
        return False
    if receipt.get('scene_hash') != canonical_scene_hash(plan):
        return False
    if scene_revision is not None and int(receipt.get('scene_revision', -1)) != int(scene_revision):
        return False
    return True
