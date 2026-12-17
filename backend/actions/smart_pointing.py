"""Semantic UIA + local OCR target resolution prior to visual grounding.

Adapted cleanly from Opensky's pointing cascade: never dispatches input on its
own, abstains on duplicate/ambiguous/disabled/offscreen controls, and formats
annotations compatible with Magic Pen and LiveGuide overlays.
"""
from __future__ import annotations

import math
import unicodedata
from typing import Any


def _clean_label(text: Any) -> str:
    value = unicodedata.normalize('NFKD', str(text or '').casefold())
    value = ''.join(c for c in value if not unicodedata.combining(c))
    cleaned = ''.join(ch if ch.isalnum() else ' ' for ch in value)
    return ' '.join(cleaned.split())


def _query_variants(query: str) -> list[str]:
    base = _clean_label(query)
    if not base:
        return []
    prefixes = ('el ', 'la ', 'los ', 'las ', 'boton ', 'botón ', 'enlace ', 'pestana ', 'pestaña ', 'campo ', 'the ')
    suffixes = (' boton', ' botón', ' button', ' tab', ' link', ' enlace', ' field', ' campo')
    variants = [base]
    stripped = base
    for p in prefixes:
        if stripped.startswith(p):
            stripped = stripped[len(p):].strip()
    for s in suffixes:
        if stripped.endswith(s):
            stripped = stripped[:-len(s)].strip()
    if stripped and stripped not in variants:
        variants.append(stripped)
    return [v for v in variants if len(v) >= 2]


def _center_from_bounds(bounds: dict[str, Any] | None) -> dict[str, int] | None:
    if not isinstance(bounds, dict):
        return None
    try:
        x, y, w, h = int(bounds['x']), int(bounds['y']), int(bounds['width']), int(bounds['height'])
    except (KeyError, TypeError, ValueError):
        return None
    if w < 1 or h < 1:
        return None
    return {'x': x + w // 2, 'y': y + h // 2}


def overlay_annotation(result: dict[str, Any]) -> dict[str, Any] | None:
    """Build a LiveGuide/Magic Pen overlay annotation from a resolved target."""
    if result.get('status') != 'found' or not result.get('point'):
        return None
    return {
        'kind': 'highlight',
        'source': result['source'],
        'label': result.get('label') or '',
        'control_id': result.get('control_id'),
        'bounds': result.get('bounds'),
        'point': dict(result['point']),
        'verified_target': True,
    }


def _control_summary(ctrl: dict[str, Any]) -> dict[str, Any]:
    return {
        'control_id': ctrl.get('control_id'),
        'name': ctrl.get('name') or ctrl.get('label') or '',
        'control_type': ctrl.get('control_type') or '',
        'bounds': ctrl.get('bounds'),
        'enabled': ctrl.get('enabled'),
        'offscreen': bool(ctrl.get('offscreen')),
    }


def _match_ocr_lines(
    ocr_lines: list[dict[str, Any]],
    variants: list[str],
    transform: dict[str, Any] | None = None,
    *,
    min_score: float = 0.70,
) -> dict[str, Any] | None:
    tx = transform or {}
    scale_x = float(tx.get('scale_x', 1.0))
    scale_y = float(tx.get('scale_y', 1.0))
    offset_x = float(tx.get('offset_x', 0.0))
    offset_y = float(tx.get('offset_y', 0.0))
    exact_hits: list[dict[str, Any]] = []
    partial_hits: list[dict[str, Any]] = []

    for row in ocr_lines:
        if not isinstance(row, dict):
            continue
        score = float(row.get('recognizer_score', 1.0))
        if not math.isfinite(score) or score < min_score:
            continue
        cleaned = _clean_label(row.get('text'))
        if not cleaned:
            continue
        box = row.get('box')
        if not isinstance(box, list) or len(box) != 4:
            continue
        try:
            xs = [float(pt[0]) for pt in box]
            ys = [float(pt[1]) for pt in box]
        except (TypeError, ValueError, IndexError):
            continue
        if any(not math.isfinite(v) for v in xs + ys):
            continue
        left, right = min(xs), max(xs)
        top, bottom = min(ys), max(ys)
        phys_bounds = {
            'x': int(round(offset_x + left * scale_x)),
            'y': int(round(offset_y + top * scale_y)),
            'width': max(1, int(round((right - left) * scale_x))),
            'height': max(1, int(round((bottom - top) * scale_y))),
        }
        entry = {
            'text': str(row.get('text') or '')[:200],
            'score': score,
            'bounds': phys_bounds,
            'point': {'x': phys_bounds['x'] + phys_bounds['width'] // 2,
                      'y': phys_bounds['y'] + phys_bounds['height'] // 2},
        }
        if cleaned in variants:
            exact_hits.append(entry)
        elif any(v in cleaned.split() or (len(v) >= 4 and v in cleaned) for v in variants):
            partial_hits.append(entry)

    hits = exact_hits or partial_hits
    if not hits:
        return None
    if len(hits) > 1:
        return {
            'status': 'ambiguous',
            'source': 'ocr',
            'reason': 'duplicate_ocr_matches',
            'label': variants[0],
            'control_id': None,
            'bounds': None,
            'point': None,
            'candidates': [{'label': h['text'], 'bounds': h['bounds'], 'score': h['score']} for h in hits[:8]],
            'overlay_annotation': None,
        }
    hit = hits[0]
    res = {
        'status': 'found',
        'source': 'ocr',
        'reason': 'unique_ocr_match',
        'label': hit['text'],
        'control_id': None,
        'bounds': hit['bounds'],
        'point': hit['point'],
        'candidates': [],
    }
    res['overlay_annotation'] = overlay_annotation(res)
    return res


_GENERIC_SKIP_NAMES = frozenset({
    'minimizar', 'minimize', 'maximizar', 'maximize', 'restaurar', 'restore',
    'cerrar', 'close', 'salir', 'exit',
})
_GENERIC_TYPE_PRIORITY = {
    'ControlType.Button': 0,
    'ControlType.Hyperlink': 1,
    'ControlType.TabItem': 2,
    'ControlType.Edit': 3,
    'ControlType.ComboBox': 4,
    'ControlType.CheckBox': 5,
    'ControlType.RadioButton': 6,
    'ControlType.ListItem': 7,
    'ControlType.MenuItem': 8,
    'ControlType.TreeItem': 9,
    'ControlType.Text': 10,
}


def resolve_generic_target(observed: dict[str, Any] | None) -> dict[str, Any]:
    """Pick one concrete visible, enabled semantic element when the user asks
    to point at 'an element' without naming it. Deterministic and identity-bound
    to the observed UIA tree; never invents coordinates or guesses offscreen."""
    controls = (observed or {}).get('controls') or []
    truncated = bool((observed or {}).get('truncated'))
    obs = (observed or {}).get('observation') or {}
    window_bounds = obs.get('window_bounds') if isinstance(obs.get('window_bounds'), dict) else {}
    top_limit = None
    if isinstance(window_bounds.get('y'), (int, float)) and isinstance(window_bounds.get('height'), (int, float)):
        top_limit = float(window_bounds['y']) + min(48.0, float(window_bounds['height']) * 0.12)
    ranked: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    for index, ctrl in enumerate(controls):
        if not isinstance(ctrl, dict):
            continue
        if ctrl.get('enabled') is False or bool(ctrl.get('offscreen')):
            continue
        name = str(ctrl.get('name') or ctrl.get('label') or ctrl.get('text') or '').strip()
        if not name:
            continue
        pt = _center_from_bounds(ctrl.get('bounds'))
        if pt is None:
            continue
        clean_name = _clean_label(name)
        ctype = str(ctrl.get('control_type') or '')
        bounds = ctrl.get('bounds') or {}
        y = float(bounds.get('y', 0))
        x = float(bounds.get('x', 0))
        near_titlebar = top_limit is not None and y < top_limit
        if near_titlebar and (clean_name in _GENERIC_SKIP_NAMES or ctype not in ('ControlType.TabItem', 'ControlType.Edit')):
            continue
        priority = _GENERIC_TYPE_PRIORITY.get(ctype, 12)
        outside = 0
        if window_bounds:
            wx, wy = float(window_bounds.get('x', 0)), float(window_bounds.get('y', 0))
            ww, wh = float(window_bounds.get('width', 0)), float(window_bounds.get('height', 0))
            if ww > 0 and wh > 0 and not (wx <= pt['x'] <= wx + ww and wy <= pt['y'] <= wy + wh):
                outside = 1
        ranked.append(((priority, outside, 0 if near_titlebar is False else 1, y, x, index), ctrl))
    if not ranked:
        return {
            'status': 'not_found',
            'source': 'none',
            'reason': 'no_visible_semantic_element',
            'control_id': None,
            'label': '',
            'bounds': None,
            'point': None,
            'candidates': [],
            'overlay_annotation': None,
            'tree_truncated': truncated,
        }
    ranked.sort(key=lambda item: item[0])
    ctrl = ranked[0][1]
    pt = _center_from_bounds(ctrl.get('bounds'))
    res = {
        'status': 'found',
        'source': 'uia',
        'reason': 'deterministic_generic_element',
        'control_id': ctrl.get('control_id'),
        'label': ctrl.get('name') or ctrl.get('label') or ctrl.get('text') or 'elemento',
        'bounds': ctrl.get('bounds'),
        'point': pt,
        'candidates': [_control_summary(c) for _, c in ranked[1:5]],
        'tree_truncated': truncated,
    }
    res['overlay_annotation'] = overlay_annotation(res)
    return res


def resolve_semantic_target(
    observed: dict[str, Any] | None,
    query: str,
    *,
    ocr_lines: list[dict[str, Any]] | None = None,
    ocr_transform: dict[str, Any] | None = None,
    allow_visual_grounding: bool = False,
) -> dict[str, Any]:
    """Resolve a target via UIA first, then local OCR, then explicit grounding signal."""
    variants = _query_variants(query)
    if not variants:
        raise ValueError('Indica el nombre del control o elemento a localizar.')

    controls = (observed or {}).get('controls') or []
    truncated = bool((observed or {}).get('truncated'))

    visible_enabled: list[dict[str, Any]] = []
    disabled_matches: list[dict[str, Any]] = []
    offscreen_matches: list[dict[str, Any]] = []

    def _matches(ctrl: dict[str, Any], *, partial: bool = False) -> bool:
        auto_id = _clean_label(ctrl.get('automation_id'))
        name = _clean_label(ctrl.get('name') or ctrl.get('label') or ctrl.get('text'))
        if not partial:
            return any(v == name or (auto_id and v == auto_id) for v in variants)
        return any(len(v) >= 3 and (v in name or (auto_id and v in auto_id)) for v in variants)

    for ctrl in controls:
        if not isinstance(ctrl, dict):
            continue
        is_offscreen = bool(ctrl.get('offscreen'))
        is_enabled = ctrl.get('enabled') is not False
        if not is_offscreen and is_enabled:
            visible_enabled.append(ctrl)
        elif not is_offscreen and not is_enabled:
            if _matches(ctrl, partial=False) or _matches(ctrl, partial=True):
                disabled_matches.append(ctrl)
        elif is_offscreen:
            if _matches(ctrl, partial=False) or _matches(ctrl, partial=True):
                offscreen_matches.append(ctrl)

    exact_uia = [c for c in visible_enabled if _matches(c, partial=False)]
    partial_uia = [] if exact_uia else [c for c in visible_enabled if _matches(c, partial=True)]
    uia_hits = exact_uia or partial_uia

    if len(uia_hits) == 1 and not truncated:
        ctrl = uia_hits[0]
        pt = _center_from_bounds(ctrl.get('bounds'))
        if pt is not None:
            res = {
                'status': 'found',
                'source': 'uia',
                'reason': 'unique_uia_match',
                'control_id': ctrl.get('control_id'),
                'label': ctrl.get('name') or ctrl.get('label') or variants[0],
                'bounds': ctrl.get('bounds'),
                'point': pt,
                'candidates': [],
                'tree_truncated': truncated,
            }
            res['overlay_annotation'] = overlay_annotation(res)
            return res
    if len(uia_hits) > 1 or (uia_hits and truncated):
        return {
            'status': 'ambiguous',
            'source': 'uia',
            'reason': 'tree_truncated' if truncated and len(uia_hits) <= 1 else 'duplicate_controls',
            'control_id': None,
            'label': variants[0],
            'bounds': None,
            'point': None,
            'candidates': [_control_summary(c) for c in uia_hits[:8]],
            'overlay_annotation': None,
            'tree_truncated': truncated,
        }

    if disabled_matches:
        return {
            'status': 'disabled',
            'source': 'uia',
            'reason': 'control_disabled',
            'control_id': disabled_matches[0].get('control_id'),
            'label': disabled_matches[0].get('name') or variants[0],
            'bounds': disabled_matches[0].get('bounds'),
            'point': None,
            'candidates': [_control_summary(c) for c in disabled_matches[:4]],
            'overlay_annotation': None,
            'tree_truncated': truncated,
        }

    if offscreen_matches:
        return {
            'status': 'offscreen',
            'source': 'uia',
            'reason': 'control_offscreen',
            'control_id': offscreen_matches[0].get('control_id'),
            'label': offscreen_matches[0].get('name') or variants[0],
            'bounds': offscreen_matches[0].get('bounds'),
            'point': None,
            'candidates': [_control_summary(c) for c in offscreen_matches[:4]],
            'overlay_annotation': None,
            'tree_truncated': truncated,
        }

    if ocr_lines:
        ocr_result = _match_ocr_lines(ocr_lines, variants, ocr_transform)
        if ocr_result is not None:
            ocr_result['tree_truncated'] = truncated
            return ocr_result

    return {
        'status': 'needs_visual_grounding' if allow_visual_grounding else 'not_found',
        'source': 'none',
        'reason': 'requires_visual_grounding' if allow_visual_grounding else 'target_not_found',
        'control_id': None,
        'label': variants[0],
        'bounds': None,
        'point': None,
        'candidates': [],
        'overlay_annotation': None,
        'tree_truncated': truncated,
    }
