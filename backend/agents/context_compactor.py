"""Intelligent context compaction, selective Act specialization, and structured inter-Act handoffs."""
from __future__ import annotations

import hashlib
import json
from typing import Any


def build_compact_act_context(
    *,
    mission_goal: str,
    act_name: str,
    role_brief: str,
    constraints: list[str] | tuple[str, ...] = (),
    upstream_handoffs: list[dict[str, Any]] | None = None,
    workspace_files: list[str] | None = None,
    prior_error: str | None = None,
) -> str:
    """Build a dense prompt containing ONLY the active Act's brief, constraints, and upstream artifact refs."""
    parts = [f'[{act_name}] {role_brief}', f'Objetivo: {mission_goal.strip()[:600]}']
    if constraints:
        parts.append('Restricciones: ' + '; '.join(str(c)[:140] for c in constraints[:6]))
    if workspace_files:
        parts.append('Archivos relevantes: ' + ', '.join(str(f) for f in workspace_files[:12]))
    if upstream_handoffs:
        compact_hops = []
        for h in upstream_handoffs[:6]:
            compact_hops.append({
                'act': h.get('act'),
                'status': h.get('status'),
                'result': str(h.get('result', ''))[:240],
                'evidence': str(h.get('evidence', ''))[:160],
                'artifact_ref': h.get('artifact_ref'),
            })
        parts.append('Handoffs previos: ' + json.dumps(compact_hops, ensure_ascii=False))
    if prior_error:
        parts.append('Error previo a corregir: ' + str(prior_error)[:350])
    return '\n'.join(parts)


def build_structured_handoff(
    *,
    act: str,
    objective: str,
    status: str,
    result: str,
    evidence: str,
    artifact_ref: str | None = None,
    blocker: str | None = None,
    next_action: str | None = None,
) -> dict[str, Any]:
    """Structured inter-Act message replacing full conversational transcript dumps."""
    return {
        'act': str(act),
        'objective': str(objective)[:240],
        'status': str(status),
        'result': str(result)[:320],
        'evidence': str(evidence)[:240],
        'artifact_ref': str(artifact_ref) if artifact_ref else None,
        'blocker': str(blocker)[:200] if blocker else None,
        'next_action': str(next_action)[:200] if next_action else None,
    }


def frame_fingerprint(image_bytes: bytes) -> str:
    return hashlib.sha256(image_bytes).hexdigest()[:24]


def should_send_visual_frame(seen_cache: dict[str, str], scope_key: str, image_bytes: bytes) -> tuple[bool, str]:
    fp = frame_fingerprint(image_bytes)
    if seen_cache.get(scope_key) == fp:
        return False, fp
    seen_cache[scope_key] = fp
    return True, fp
