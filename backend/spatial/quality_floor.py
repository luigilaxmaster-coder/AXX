"""AXX Magic Pen — Universal Quality Floor Engine (G0..G10) & Revision-Bound Quality Receipts.

Every gate returns PASS, FAIL, PARTIAL, UNKNOWN, or NOT_APPLICABLE.
UNKNOWN never equals PASS. Critical mandatory failures veto approval regardless of other scores.
Receipts are bound to the exact scene_hash and scene_revision and invalidate automatically on edits.
"""
from __future__ import annotations

import hashlib
import json
import copy
import math
import time
from typing import Any

from backend.spatial.assembly_constraints import analyze_assembly
from backend.spatial.deterministic_gate import run_deterministic_gate
from backend.spatial.geometry_intelligence import detect_oversimplified_parts

QUALITY_PROFILES = ('draft', 'standard', 'professional', 'master')
GATE_STATES = ('PASS', 'FAIL', 'PARTIAL', 'UNKNOWN', 'NOT_APPLICABLE')


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value.lower())


def canonical_scene_hash(plan_or_scene: dict[str, Any]) -> str:
    # A plan hash includes the storyboard/explanation as well as the scene; an edit
    # to narration or focus must invalidate the same receipt as a geometry edit.
    raw = json.dumps(plan_or_scene or {}, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _operators(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, dict):
        op = value.get('op')
        if isinstance(op, str):
            found.add(op)
        for child in value.values():
            found.update(_operators(child))
    elif isinstance(value, list):
        for child in value:
            found.update(_operators(child))
    return found


def _feature_check(feature: str, objects: list[dict[str, Any]], operators: set[str]) -> bool | None:
    """Return a structural check for supported features; None means no safe proxy exists."""
    op_rules = {
        'annular_race': {'revolve'}, 'stepped_axis': {'revolve'}, 'helical_wire': {'helix'},
        'twisted_blades': {'blade'}, 'camber': {'blade'}, 'section_transition': {'loft'},
        'double_curvature': {'bezier', 'nurbs', 'surface'}, 'hollow_enclosure': {'shell'},
        'variable_radius_route': {'sweep'}, 'cable_route': {'sweep'}, 'board_outline': {'extrude'},
        'mounting_holes': {'extrude'}, 'perforations': {'extrude'}, 'recessed_heads': {'extrude'},
    }
    if feature in op_rules:
        return bool(op_rules[feature] & operators)
    if feature in ('fasteners', 'radial_instances', 'smd_components', 'thermal_fins'):
        minimum = 4 if feature != 'smd_components' else 2
        return sum(max(1, len(obj.get('instances', []))) for obj in objects) >= minimum
    if feature in ('toothed_profile', 'teeth'):
        return 'extrude' in operators and any(len(o.get('geometry', {}).get('profile', [])) >= 8 for o in objects)
    return None


def _evaluate_blueprint(plan: dict[str, Any], blueprint: dict[str, Any] | None) -> dict[str, Any]:
    """Check explicit requirement-to-object bindings; labels are never treated as proof."""
    if blueprint is None:
        return {'state': 'UNKNOWN', 'requirements': [], 'missing_components': [],
                'reason': 'No structured blueprint with exact object bindings was supplied.'}
    if not isinstance(blueprint, dict) or not isinstance(blueprint.get('requirements'), list) or len(blueprint['requirements']) > 256:
        return {'state': 'FAIL', 'requirements': [], 'missing_components': [], 'reason': 'Blueprint requirements are invalid or exceed the limit.'}
    objects = plan.get('scene', {}).get('objects', [])
    by_id = {o.get('id'): o for o in objects if isinstance(o, dict) and isinstance(o.get('id'), str)}
    seen: set[str] = set()
    results: list[dict[str, Any]] = []
    missing: list[str] = []
    for req in blueprint['requirements']:
        if not isinstance(req, dict) or not isinstance(req.get('id'), str) or not isinstance(req.get('name'), str):
            return {'state': 'FAIL', 'requirements': results, 'missing_components': missing, 'reason': 'Malformed blueprint requirement.'}
        rid = req['id']
        if rid in seen:
            return {'state': 'FAIL', 'requirements': results, 'missing_components': missing, 'reason': 'Duplicate blueprint requirement id.'}
        seen.add(rid)
        importance = req.get('importance', 'required')
        if importance not in ('required', 'conditional', 'optional', 'decorative', 'approximate', 'unobservable'):
            return {'state': 'FAIL', 'requirements': results, 'missing_components': missing, 'reason': 'Unknown requirement importance.'}
        if importance in ('optional', 'decorative', 'unobservable') or (importance == 'conditional' and req.get('condition_met') is False):
            results.append({'id': rid, 'name': req['name'], 'state': 'NOT_APPLICABLE'})
            continue
        ids = req.get('object_ids')
        if not isinstance(ids, list) or any(not isinstance(oid, str) for oid in ids):
            return {'state': 'FAIL', 'requirements': results, 'missing_components': missing, 'reason': f'Invalid object binding for {rid}.'}
        if not ids:
            state = 'UNKNOWN' if importance in ('conditional', 'unobservable', 'approximate') else 'FAIL'
            reason = 'No exact object binding was supplied.'
            missing.append(req['name'])
            results.append({'id': rid, 'name': req['name'], 'state': state, 'reason': reason, 'object_ids': []})
            continue
        absent = [oid for oid in ids if oid not in by_id]
        if absent:
            missing.append(req['name'])
            results.append({'id': rid, 'name': req['name'], 'state': 'FAIL', 'reason': 'Bound object id is absent.', 'object_ids': ids})
            continue
        bound = [by_id[oid] for oid in ids]
        ops = set().union(*(_operators(obj.get('geometry', {})) for obj in bound))
        checks = []
        expected_ops = req.get('expected_operators', req.get('operators_all', []))
        operators_any = req.get('operators_any', [])
        if isinstance(expected_ops, list):
            checks.append(set(expected_ops).issubset(ops))
        if isinstance(operators_any, list) and operators_any:
            checks.append(bool(set(operators_any) & ops))
        min_parts = req.get('min_parts', 1)
        if type(min_parts) is int:
            checks.append(len(bound) >= max(1, min_parts))
        min_instances = req.get('min_instances')
        if type(min_instances) is int:
            count = sum(max(1, len(o.get('instances', []))) for o in bound)
            checks.append(count >= min_instances)
        min_holes = req.get('min_holes')
        if type(min_holes) is int:
            hole_count = sum(json.dumps(o.get('geometry', {})).count('"holes"') for o in bound)
            checks.append(hole_count >= min_holes)
        materials = req.get('material_classes', req.get('materials', []))
        if isinstance(materials, list) and materials:
            actual = {o.get('material') for o in bound}
            checks.append(bool(actual & set(materials)))
        unknown_features = []
        expected_features = req.get('expected_features', req.get('required_features', []))
        if isinstance(expected_features, list):
            for feature in expected_features:
                if not isinstance(feature, str):
                    checks.append(False)
                    continue
                result = _feature_check(feature, bound, ops)
                if result is None:
                    unknown_features.append(feature)
                else:
                    checks.append(result)
        if any(check is False for check in checks):
            state = 'FAIL'
            missing.append(req['name'])
        elif unknown_features:
            state = 'UNKNOWN'
        elif checks:
            state = 'PASS'
        else:
            state = 'UNKNOWN'
        results.append({'id': rid, 'name': req['name'], 'state': state, 'object_ids': ids,
                        'operators': sorted(ops), 'checks': checks, 'unknown_features': unknown_features})
    states = [r['state'] for r in results if r['state'] != 'NOT_APPLICABLE']
    state = 'FAIL' if 'FAIL' in states else 'UNKNOWN' if not states or 'UNKNOWN' in states else 'PASS'
    return {'state': state, 'requirements': results, 'missing_components': sorted(set(missing))}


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
    blueprint: dict[str, Any] | None = None,
    required_components: list[str] | None = None,
    reference_lock: dict[str, Any] | None = None,
    render_metrics: dict[str, Any] | None = None,
    visual_review: dict[str, Any] | None = None,
    export_receipt: dict[str, Any] | None = None,
    functional_evidence: dict[str, Any] | None = None,
    explanation_evidence: dict[str, Any] | None = None,
    edit_evidence: dict[str, Any] | None = None,
    performance_evidence: dict[str, Any] | None = None,
    assembly_evidence: dict[str, Any] | None = None,
    geometry_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate the G0..G10 acceptance floor. UNKNOWN never equals PASS."""
    if requested_quality not in QUALITY_PROFILES:
        raise ValueError(f'Unknown quality profile: {requested_quality}')
    scene = plan.get('scene') or {}
    objs = scene.get('objects') or []
    det = run_deterministic_gate(plan)
    anti = detect_anti_simplification_defects(plan, required_components=required_components)
    asm = analyze_assembly(scene)
    blueprint_eval = _evaluate_blueprint(plan, blueprint)
    scene_hash = canonical_scene_hash(plan)

    gates: dict[str, dict[str, Any]] = {}

    # G0 — Understanding & References
    has_steps = isinstance(plan.get('steps'), list) and len(plan.get('steps') or []) >= 2
    has_reference = bool(isinstance(reference_lock, dict) and (
        _is_sha256(reference_lock.get('primary_image_sha256'))
        or (isinstance(reference_lock.get('verified_sources'), list) and len(reference_lock['verified_sources']) > 0)
    ))
    g0_state = 'FAIL' if not (plan.get('title') and plan.get('summary') and has_steps) else 'PASS' if has_reference else 'UNKNOWN'
    gates['G0_understanding_references'] = {
        'state': g0_state,
        'reference_locked': has_reference,
        'steps_count': len(plan.get('steps') or []),
    }

    # G1 — Anatomy & Coverage
    missing_req = [d for d in anti if d['kind'] in ('missing_required_component', 'missing_functional_anatomy')]
    if isinstance(blueprint, dict):
        g1_state = blueprint_eval['state'] if objs else 'FAIL'
        missing_components = sorted(set(blueprint_eval.get('missing_components', [])))
    else:
        g1_state = 'FAIL' if missing_req or not objs else 'UNKNOWN'
        missing_components = [d.get('component') for d in missing_req]
    gates['G1_anatomy_coverage'] = {
        'state': g1_state,
        'missing_components': missing_components,
        'blueprint': blueprint_eval,
        'object_count': len(objs),
    }

    # G2 — Geometry & Surfaces
    bare_defs = [d for d in anti if d['kind'] in ('oversimplified_primitive', 'bare_primitive_substitution')]
    proc_ratio = det['procedural_ratio']
    geometry_bound = bool(isinstance(geometry_evidence, dict)
                          and geometry_evidence.get('scene_sha256') == scene_hash
                          and _is_sha256(geometry_evidence.get('evidence_sha256'))
                          and geometry_evidence.get('method') in ('reference_comparison', 'cad_inspection'))
    if bare_defs:
        g2_state = 'FAIL'
    elif geometry_bound and geometry_evidence.get('verified') is True:
        g2_state = 'PASS'
    elif requested_quality in ('professional', 'master'):
        g2_state = 'PARTIAL'
    else:
        g2_state = 'PASS'
    gates['G2_geometry_surfaces'] = {
        'state': g2_state,
        'procedural_ratio': proc_ratio,
        'simplification_defects': bare_defs,
        'mesh_topology': det['mesh_topology'],
        'evidence_bound': geometry_bound,
        'evidence_scope': 'reference or CAD inspection' if geometry_bound else 'structural checks only',
        'evidence': geometry_evidence if geometry_bound else None,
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
    elif (isinstance(assembly_evidence, dict)
          and assembly_evidence.get('scene_sha256') == scene_hash
          and assembly_evidence.get('verified') is True
          and assembly_evidence.get('method') in ('solid_mesh_bvh', 'cad_solver')
          and _is_sha256(assembly_evidence.get('artifact_sha256'))
          and assembly_evidence.get('floating_parts') == 0
          and assembly_evidence.get('disconnected_connections') == 0
          and assembly_evidence.get('collisions') == 0):
        g4_state = 'PASS'
    elif floating:
        g4_state = 'PARTIAL'
    else:
        g4_state = 'UNKNOWN'
    gates['G4_assembly_connections'] = {
        'state': g4_state,
        'floating_parts_count': len(floating),
        'blockers': g4_blockers,
        'evidence': assembly_evidence,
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

    # G6 — Actual graphical quality. A score without exact scene/render binding is not evidence.
    sim = scene.get('simulation') or {}
    has_explode = any(o.get('explode') for o in objs)
    visual_bound = bool(
        isinstance(visual_review, dict)
        and visual_review.get('scene_sha256') == scene_hash
        and _is_sha256(visual_review.get('render_sha256'))
        and visual_review.get('source') == 'actual_render'
        and isinstance(visual_review.get('reviewers'), list)
        and len(visual_review['reviewers']) >= 1
    )
    visual_score = visual_review.get('overall', visual_review.get('overall_score', 0)) if isinstance(visual_review, dict) else 0
    if type(visual_score) not in (int, float) or not math.isfinite(visual_score):
        visual_bound = False
    if not visual_bound:
        g6_graphics_state = 'UNKNOWN'
    else:
        critical = visual_review.get('critical_defects') or []
        g6_graphics_state = 'PASS' if visual_score >= 85 and not critical else 'PARTIAL' if visual_score >= 65 and not critical else 'FAIL'
    gates['G6_graphical_quality'] = {
        'state': g6_graphics_state,
        'evidence_bound': visual_bound,
        'visual_review': visual_review,
    }

    # G7 — Functional behavior. Animations alone are illustrative unless separately verified.
    functional_bound = bool(isinstance(functional_evidence, dict)
                            and functional_evidence.get('scene_sha256') == scene_hash
                            and functional_evidence.get('verified') is True
                            and functional_evidence.get('method') in ('kinematic_solver', 'cad_solver', 'domain_model')
                            and _is_sha256(functional_evidence.get('evidence_sha256')))
    functional_required = bool((blueprint or {}).get('functional_required')) or bool(sim.get('channels'))
    if functional_bound:
        g7_function_state = 'PASS' if functional_evidence.get('critical_defects') == [] else 'FAIL'
    elif functional_required:
        g7_function_state = 'PARTIAL' if sim.get('channels') else 'UNKNOWN'
    else:
        g7_function_state = 'NOT_APPLICABLE'
    gates['G7_functionality'] = {
        'state': g7_function_state,
        'simulation_channels': len(sim.get('channels') or []),
        'has_exploded_vectors': has_explode,
        'evidence_bound': functional_bound,
        'evidence': functional_evidence,
    }

    # G8 — Explanation structure; quality remains pending without synchronized evidence.
    steps = plan.get('steps') if isinstance(plan.get('steps'), list) else []
    object_ids = {o.get('id') for o in objs if isinstance(o, dict)}
    valid_steps = bool(2 <= len(steps) <= 32 and all(
        isinstance(s, dict) and all(isinstance(s.get(k), str) and s[k].strip() for k in ('title', 'body', 'narration'))
        and all(fid in object_ids for fid in s.get('focus', [])) for s in steps
    ))
    explanation_bound = bool(isinstance(explanation_evidence, dict)
                             and explanation_evidence.get('scene_sha256') == scene_hash
                             and explanation_evidence.get('synchronized') is True
                             and explanation_evidence.get('source') == 'actual_playback'
                             and _is_sha256(explanation_evidence.get('render_sha256')))
    gates['G8_explanation'] = {
        'state': 'PASS' if valid_steps and explanation_bound else 'PARTIAL' if valid_steps else 'FAIL',
        'steps_count': len(steps), 'structurally_valid': valid_steps,
        'evidence_bound': explanation_bound,
    }

    # G9 — Scoped edit preservation plus measured export round trip.
    export_bound = bool(isinstance(export_receipt, dict)
                        and export_receipt.get('valid') is True
                        and export_receipt.get('scene_sha256') == scene_hash
                        and _is_sha256(export_receipt.get('artifact_sha256'))
                        and export_receipt.get('roundtrip_verified') is True)
    edit_bound = bool(isinstance(edit_evidence, dict)
                      and edit_evidence.get('scene_sha256') == scene_hash
                      and edit_evidence.get('scope_preserved') is True
                      and isinstance(edit_evidence.get('changed_object_ids'), list)
                      and _is_sha256(edit_evidence.get('before_scene_sha256'))
                      and _is_sha256(edit_evidence.get('evidence_sha256')))
    g9_state = 'PASS' if export_bound and edit_bound else 'PARTIAL' if export_bound or edit_bound else 'UNKNOWN'
    gates['G9_edit_export'] = {
        'state': g9_state, 'export_verified': export_bound, 'edit_verified': edit_bound,
        'export_status': export_receipt, 'edit_evidence': edit_evidence,
    }

    # G10 — Measured runtime performance. Estimates and headless fixtures are not a pass.
    perf = performance_evidence if isinstance(performance_evidence, dict) else render_metrics
    perf_bound = bool(isinstance(perf, dict)
                      and perf.get('scene_sha256') == scene_hash
                      and perf.get('measured') is True
                      and perf.get('environment') in ('native_webview2', 'browser_actual')
                      and type(perf.get('p95_frame_ms')) in (int, float)
                      and math.isfinite(perf.get('p95_frame_ms'))
                      and perf.get('p95_frame_ms') >= 0
                      and _is_sha256(perf.get('capture_sha256'))
                      and perf.get('live_after_dispose') == 0)
    gates['G10_performance'] = {
        'state': 'PASS' if perf_bound and perf['p95_frame_ms'] <= 33.4 else 'PARTIAL' if perf_bound else 'UNKNOWN',
        'evidence_bound': perf_bound, 'metrics': perf,
    }

    # Legacy aliases remain readable during migration; they use the same strict evidence binding.
    gates['G6_functionality_interaction'] = {
        'state': g7_function_state, 'simulation_channels': len(sim.get('channels') or []),
        'has_exploded_vectors': has_explode,
    }

    # G7 — Performance & Export (UNKNOWN when not yet rendered/exported!)
    if render_metrics is None and not export_bound:
        g7_state = 'UNKNOWN'
    else:
        glb_ok = export_bound if export_receipt is not None else False
        live_ok = perf_bound if render_metrics is not None else False
        g7_state = 'PASS' if (glb_ok and live_ok) else 'PARTIAL' if glb_ok or live_ok else 'UNKNOWN'
    gates['G7_performance_export'] = {
        'state': g7_state,
        'render_metrics': render_metrics,
        'export_valid': (export_receipt or {}).get('valid') if export_receipt is not None else None,
    }

    # G8 — Final Visual Quality (UNKNOWN until real independent visual review exists!)
    if not visual_bound:
        g8_state = 'UNKNOWN'
    else:
        crit = visual_review.get('critical_defects') or []
        if visual_score >= 85 and not crit:
            g8_state = 'PASS'
        elif visual_score >= 65:
            g8_state = 'PARTIAL'
        else:
            g8_state = 'FAIL'
    gates['G8_visual_quality'] = {
        'state': g8_state,
        'visual_review': visual_review,
    }

    states = [g['state'] for g in gates.values()]
    mandatory_veto = any(gates[k]['state'] == 'FAIL' for k in (
        'G0_understanding_references', 'G1_anatomy_coverage', 'G2_geometry_surfaces',
        'G4_assembly_connections', 'G7_functionality', 'G8_explanation', 'G9_edit_export',
    ))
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
    blueprint: dict[str, Any] | None = None,
    skills_used: list[str] | None = None,
    recipes_used: list[str] | None = None,
    skill_evidence: list[dict[str, Any]] | None = None,
    required_components: list[str] | None = None,
    reference_lock: dict[str, Any] | None = None,
    render_metrics: dict[str, Any] | None = None,
    visual_review: dict[str, Any] | None = None,
    export_receipt: dict[str, Any] | None = None,
    model_provenance: dict[str, Any] | None = None,
    inference_usage: dict[str, Any] | None = None,
    functional_evidence: dict[str, Any] | None = None,
    explanation_evidence: dict[str, Any] | None = None,
    edit_evidence: dict[str, Any] | None = None,
    performance_evidence: dict[str, Any] | None = None,
    assembly_evidence: dict[str, Any] | None = None,
    geometry_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a permanent revision-bound Quality Receipt for a Magic Pen scene."""
    scene_hash = canonical_scene_hash(plan)
    floor = evaluate_quality_floor(
        plan,
        requested_quality=requested_quality,
        blueprint=blueprint,
        required_components=required_components,
        reference_lock=reference_lock,
        render_metrics=render_metrics,
        visual_review=visual_review,
        export_receipt=export_receipt,
        functional_evidence=functional_evidence,
        explanation_evidence=explanation_evidence,
        edit_evidence=edit_evidence,
        performance_evidence=performance_evidence,
        assembly_evidence=assembly_evidence,
        geometry_evidence=geometry_evidence,
    )
    missing = floor['gates']['G1_anatomy_coverage']['missing_components']
    req = list(required_components or [])
    if isinstance(blueprint, dict):
        requirement_results = {r.get('id'): r for r in floor['gates']['G1_anatomy_coverage']['blueprint'].get('requirements', [])}
        verified = [r['name'] for r in blueprint.get('requirements', []) if requirement_results.get(r.get('id'), {}).get('state') == 'PASS']
    else:
        verified = [c for c in req if c not in missing]
    receipt = {
        'schema': 'axx.quality_receipt.v2',
        'generation_id': generation_id,
        'scene_revision': int(scene_revision),
        'scene_hash': scene_hash,
        'created_at': round(time.time(), 2),
        'requested_quality': requested_quality,
        'achieved_quality': floor['achieved_quality'],
        'quality_state': floor['quality_state'],
        'object_domain': object_domain,
        'blueprint_version': blueprint_version,
        'blueprint': blueprint,
        'skills_used': list(skills_used or []),
        'recipes_used': list(recipes_used or []),
        'skill_evidence': copy.deepcopy(skill_evidence or []),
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
    return seal_receipt(receipt)


def seal_receipt(receipt: dict[str, Any]) -> dict[str, Any]:
    """Add a checksum so the persisted quality state cannot be edited independently."""
    result = dict(receipt)
    result.pop('receipt_sha256', None)
    raw = json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    result['receipt_sha256'] = hashlib.sha256(raw.encode('utf-8')).hexdigest()
    return result


def is_receipt_valid_for_plan(receipt: dict[str, Any], plan: dict[str, Any], scene_revision: int | None = None) -> bool:
    """Return True only if the receipt matches the exact current scene_hash (and revision if provided)."""
    if not isinstance(receipt, dict):
        return False
    if receipt.get('schema') != 'axx.quality_receipt.v2' or not isinstance(receipt.get('receipt_sha256'), str):
        return False
    if seal_receipt(receipt).get('receipt_sha256') != receipt.get('receipt_sha256'):
        return False
    if receipt.get('scene_hash') != canonical_scene_hash(plan):
        return False
    if type(receipt.get('scene_revision')) is not int or receipt['scene_revision'] < 1:
        return False
    if scene_revision is not None and (type(scene_revision) is not int or receipt['scene_revision'] != scene_revision):
        return False
    return True
