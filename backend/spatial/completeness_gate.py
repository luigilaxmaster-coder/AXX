"""AXX Magic Pen V5 — Geometric Completeness Gate.

Verifies presence, procedural sufficiency, internal structure, connectivity, and
visibility of essential components against the semantic BOM before an assembly can
be considered complete. Never accepts a model merely because it has many boxes.
"""
from __future__ import annotations

from typing import Any

from backend.spatial.assembly_constraints import analyze_assembly
from backend.spatial.geometry_intelligence import detect_oversimplified_parts
from backend.spatial.recursive_blueprint import HIGH_COMPLEXITY_KEYWORDS, ObjectBlueprint

SIMPLE_SHAPES = {'box', 'cylinder', 'sphere', 'cone', 'ellipsoid', 'plane'}


def _is_transparent_or_cutaway(obj: dict[str, Any]) -> bool:
    pbr = obj.get('pbr') or {}
    if obj.get('material') == 'glass' or float(pbr.get('transmission', 0)) >= 0.3 or float(pbr.get('opacity', 1)) <= 0.7:
        return True
    g = obj.get('geometry') or {}
    op = g.get('op')
    if op == 'shell' and g.get('open'):
        return True
    if op == 'revolve' and float(g.get('angle', 360)) < 340:
        return True
    if op == 'section':
        return True
    if op == 'csg' and g.get('operation') == 'difference':
        return True
    return False


def evaluate_completeness(blueprint: ObjectBlueprint, plan: dict[str, Any]) -> dict[str, Any]:
    """Run deterministic Geometric Completeness Gate against BOM + Presentation 1.1 plan."""
    objs = {o['id']: o for o in plan.get('scene', {}).get('objects', [])}
    blockers: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    localized_defects: list[dict[str, Any]] = []

    # 1. Missing or failed required BOM items
    can_fin, missing = blueprint.can_finalize()
    for m in missing:
        d = {
            'kind': 'missing_required_component',
            'bom_item_id': m['id'],
            'component': m['name'],
            'state': m['state'],
            'reason': f"Componente obligatorio '{m['name']}' sin geometría compilada (estado={m['state']}).",
        }
        blockers.append(d)
        localized_defects.append(d)

    # 2. Complex required BOM items represented by a single primitive placeholder
    for it in blueprint.leaf_work_items():
        if not it.required or not it.object_ids:
            continue
        present = [objs[oid] for oid in it.object_ids if oid in objs]
        if not present:
            continue
        low_name = it.name.lower()
        is_complex = any(k in low_name for k in HIGH_COMPLEXITY_KEYWORDS) or it.depth_target >= 5
        all_simple = all(o.get('shape') in SIMPLE_SHAPES for o in present)
        if is_complex and len(present) == 1 and all_simple:
            d = {
                'kind': 'primitive_substitute',
                'bom_item_id': it.id,
                'object_ids': [o['id'] for o in present],
                'component': it.name,
                'reason': f"Componente complejo '{it.name}' sustituido por una única primitiva ({present[0].get('shape')}).",
            }
            blockers.append(d)
            localized_defects.append(d)
        elif is_complex and len(present) < 2 and all(o.get('shape') != 'procedural' for o in present):
            warnings.append({
                'kind': 'low_internal_structure',
                'bom_item_id': it.id,
                'object_ids': [o['id'] for o in present],
                'reason': f"Componente complejo '{it.name}' tiene baja descomposición interna ({len(present)} pieza).",
            })

    # 3. Semantic oversimplified parts across the entire scene
    oversimplified = detect_oversimplified_parts(plan)
    for ov in oversimplified:
        warnings.append({'kind': 'oversimplified_part', **ov})

    # 4. Assembly connectivity, floating parts, disconnected connections
    assembly = analyze_assembly(plan.get('scene', {}))
    floating = assembly.get('floating_parts', [])
    disconnected = assembly.get('disconnected_connections', [])
    if floating:
        blockers.append({
            'kind': 'floating_parts',
            'object_ids': floating,
            'reason': f'{len(floating)} piezas desconectadas/flotando: {floating[:10]}',
        })
    if disconnected:
        blockers.append({
            'kind': 'disconnected_connections',
            'connections': disconnected,
            'reason': f'{len(disconnected)} conexiones sin extremos válidos.',
        })

    # 5. Occlusion check: opaque solid enclosure completely hiding required internal parts
    enclosure_objs = [
        o for o in objs.values()
        if any(k in (o.get('label', '') + ' ' + o.get('group', '')).lower()
               for k in ('chasis', 'gabinete', 'carcasa', 'caja', 'góndola', 'housing', 'case', 'enclosure'))
    ]
    internal_count = max(0, len(objs) - len(enclosure_objs))
    if enclosure_objs and internal_count >= 4:
        has_opening = any(_is_transparent_or_cutaway(o) for o in enclosure_objs)
        # Also allow open-frame chassis built from multiple frame bars/panels (>= 4 parts)
        if not has_opening and len(enclosure_objs) <= 2:
            blockers.append({
                'kind': 'opaque_occluding_enclosure',
                'object_ids': [o['id'] for o in enclosure_objs],
                'reason': 'La carcasa/chasis principal es un sólido opaco cerrado sin apertura, corte ni cristal que oculta los componentes internos.',
            })

    # Compute deterministic completeness score (0..100)
    total_req = max(1, sum(1 for it in blueprint.leaf_work_items() if it.required))
    compiled_req = sum(
        1 for it in blueprint.leaf_work_items()
        if it.required and it.object_ids and it.state not in ('planned', 'generating', 'failed')
    )
    procedural_ratio = (
        sum(1 for o in objs.values() if o.get('shape') == 'procedural') / max(1, len(objs))
    )
    score = round(
        max(0.0, min(100.0,
            60.0 * (compiled_req / total_req)
            + 25.0 * procedural_ratio
            + (15.0 if not floating else max(0.0, 15.0 - 3.0 * len(floating)))
            - 12.0 * len(blockers)
        )),
        1,
    )

    return {
        'passed': len(blockers) == 0 and can_fin,
        'score': score,
        'required_compiled': compiled_req,
        'required_total': total_req,
        'total_objects': len(objs),
        'procedural_objects': sum(1 for o in objs.values() if o.get('shape') == 'procedural'),
        'floating_parts': floating,
        'disconnected_connections': disconnected,
        'oversimplified_parts': oversimplified,
        'blockers': blockers,
        'warnings': warnings,
        'localized_defects': localized_defects,
    }
