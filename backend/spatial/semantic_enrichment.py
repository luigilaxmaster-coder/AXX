"""Experimental, bounded geometric feature enrichment for trusted skill output.

This module changes candidate geometry only. It does not establish physical
contact, engineering tolerances or visual acceptance.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def enrich_mounting_holes(objects, requirement):
    """Cut explicitly specified through-holes into a convex extruded panel.

    Coordinates and radii use the geometry profile's local units, not the
    possibly fitted display size. No hole placement is inferred from a label.
    The operation is transactional; topology and mechanical strength remain
    unverified. Existing holes must exactly match, or the object is untouched.
    """
    from backend.spatial.visual_intelligence import validate_geometry

    result = copy.deepcopy(objects)
    trace = {'rule': 'panel.mounting_holes.v1', 'status': 'not_applicable',
             'affected_ids': [], 'engineering_verified': False}
    if not isinstance(requirement, dict) or requirement.get('feature') != 'mounting_holes':
        return result, trace
    try:
        if set(requirement) != {'feature', 'object_id', 'holes'}:
            raise ValueError('mounting_holes requires object_id and holes only')
        object_id = requirement['object_id']
        matches = [obj for obj in result if obj.get('id') == object_id]
        if len(matches) != 1:
            raise ValueError('object ID must identify one existing object')
        obj = matches[0]
        geom = obj.get('geometry')
        if not isinstance(geom, dict) or geom.get('op') != 'extrude':
            trace['status'] = 'unchanged_existing_or_unsupported'
            return result, trace
        geom, _ = validate_geometry(copy.deepcopy(geom))
        if geom.get('hole_pattern') or geom.get('corner_radius', 0):
            trace['status'] = 'unchanged_existing_or_unsupported'
            return result, trace
        profile = geom['profile']
        edges = list(zip(profile, profile[1:] + profile[:1]))
        signed_area = sum(a[0]*b[1] - b[0]*a[1] for a, b in edges)
        sign = 1 if signed_area > 0 else -1
        cross = lambda a, b, p: (b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0])
        # A convex profile lets a circle be proven inside by checking each edge.
        if any(sign * cross(a, b, profile[(i+2) % len(profile)]) <= 1e-10
               for i, (a, b) in enumerate(edges)):
            trace['status'] = 'unchanged_existing_or_unsupported'
            return result, trace
        holes = requirement['holes']
        if not isinstance(holes, list) or not 1 <= len(holes) <= 12:
            raise ValueError('expected 1..12 mounting holes')
        parsed = []
        for hole in holes:
            if not isinstance(hole, dict) or set(hole) != {'center', 'radius'}:
                raise ValueError('each hole needs center and radius')
            center, radius = hole['center'], hole['radius']
            if (not isinstance(center, list) or len(center) != 2 or
                    any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 20 for v in center) or
                    type(radius) not in (int, float) or not math.isfinite(radius) or not .005 <= radius <= 2):
                raise ValueError('invalid hole center or radius')
            radius = float(radius)
            # A bevel reduces usable face area, so leave it clear of the hole.
            margin = max(.001, radius * .05) + geom.get('bevel', 0)
            if any(sign*cross(a, b, center)/math.dist(a, b) <= radius+margin for a, b in edges):
                raise ValueError('hole touches or crosses the panel boundary')
            if any(math.dist(center, other) <= radius + other_r + max(.001, .05*min(radius, other_r))
                   for other, other_r in parsed):
                raise ValueError('mounting holes overlap or have insufficient clearance')
            parsed.append((center, radius))
        contours = []
        for center, radius in parsed:
            points = [[center[0]+radius*math.cos(2*math.pi*i/24),
                       center[1]+radius*math.sin(2*math.pi*i/24)] for i in range(24)]
            # Three.js accepts either winding, but use the opposite of the outline.
            contours.append(list(reversed(points)) if sign > 0 else points)
        if geom.get('holes'):
            trace['status'] = ('unchanged_existing' if geom['holes'] == contours
                               else 'unchanged_existing_or_unsupported')
            return result, trace
        before = _digest(geom)
        geom['holes'] = contours
        candidate, _ = validate_geometry(geom)
        obj['geometry'] = candidate
        trace.update(status='applied', affected_ids=[object_id], hole_count=len(contours),
                     before_geometry_sha256=before, after_geometry_sha256=_digest(candidate),
                     validation='convex_outline_and_hole_clearance; mesh topology and strength unknown')
        return result, trace
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        trace.update(status='reverted', reason=str(exc)[:200])
        return copy.deepcopy(objects), trace


def enrich_bearing_raceways(objects, execution):
    """Add illustrative recessed raceway profiles to verified bearing-skill output.

    The geometry is a bounded cross-sectional approximation, not an involute,
    load model or a mechanically validated contact. Only the two race profiles
    change; all other objects and the input remain unchanged.
    """
    from backend.spatial.visual_intelligence import validate_geometry

    result = copy.deepcopy(objects)
    trace = {'rule': 'bearing.raceway_recess.v1', 'status': 'not_applicable',
             'affected_ids': [], 'engineering_verified': False}
    if not isinstance(execution, dict) or execution.get('skill_id') != 'bearing_assembly':
        return result, trace
    params = execution.get('params')
    ids = execution.get('generated_ids')
    if not isinstance(params, dict) or not isinstance(ids, list) or len(ids) != 5:
        trace['status'] = 'unknown'
        return result, trace
    try:
        outer, inner, width = (float(params[k]) for k in ('outer_r', 'inner_r', 'width'))
        if not all(math.isfinite(v) and v > 0 for v in (outer, inner, width)) or outer <= inner:
            raise ValueError('invalid bearing dimensions')
        by_id = {obj['id']: obj for obj in result}
        races = [by_id[ids[0]], by_id[ids[1]]]
        pitch = (inner + outer) / 2
        radius = min((outer - inner) * .22, width * .28)
        clearance = radius * .025
        y_span, depth, half = radius * .82, radius * .35, width / 2
        outside_boundary, inside_boundary = pitch + radius + clearance, pitch - radius - clearance
        if outside_boundary + depth >= outer or inside_boundary - depth <= inner or y_span >= half:
            raise ValueError('insufficient race material for a recess')
        # Do not overwrite an already modified profile or a different recipe.
        expected = [
            [[outside_boundary, -half], [outer, -half], [outer, half], [outside_boundary, half]],
            [[inner, -half], [inside_boundary, -half], [inside_boundary, half], [inner, half]],
        ]
        for obj, rectangle in zip(races, expected):
            geometry = obj.get('geometry', {})
            profile = geometry.get('profile', [])
            if geometry.get('op') != 'revolve' or len(profile) not in (4, 5):
                trace['status'] = 'unchanged_existing_or_unsupported'
                return result, trace
            if any(not math.isclose(a, b, abs_tol=1e-8, rel_tol=1e-8)
                   for p, q in zip(profile[:4], rectangle) for a, b in zip(p, q)):
                trace['status'] = 'unchanged_existing_or_unsupported'
                return result, trace
        # Smoothly join the recess to its straight sides: cosine's slope is
        # zero at both ends, unlike the previous half-ellipse with vertical
        # tangents. This is still illustrative, not a bearing contact profile.
        samples = [(-y_span + 2*y_span*i/16) for i in range(17)]
        groove = lambda y: depth * .5 * (1 + math.cos(math.pi*y/y_span))
        outer_profile = [[outside_boundary, -half], [outer, -half], [outer, half], [outside_boundary, half]]
        outer_profile += [[outside_boundary + groove(y), y] for y in reversed(samples)]
        inner_profile = [[inner, -half], [inside_boundary, -half]]
        inner_profile += [[inside_boundary - groove(y), y] for y in samples]
        inner_profile += [[inside_boundary, half], [inner, half]]
        before = [_digest(obj['geometry']) for obj in races]
        candidates = []
        for obj, profile in zip(races, (outer_profile, inner_profile)):
            new = copy.deepcopy(obj['geometry'])
            new['profile'] = profile
            validated, _ = validate_geometry(new)
            candidates.append(validated)
        for obj, geometry in zip(races, candidates):
            obj['geometry'] = geometry
        trace.update(status='applied', affected_ids=ids[:2], before_geometry_sha256=before,
                     after_geometry_sha256=[_digest(g) for g in candidates],
                     validation='declarative_profile_only; topology and contacts unknown')
        return result, trace
    except (KeyError, TypeError, ValueError) as exc:
        trace.update(status='reverted', reason=str(exc)[:200])
        return copy.deepcopy(objects), trace
