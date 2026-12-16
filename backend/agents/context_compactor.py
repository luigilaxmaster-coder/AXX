"""Intelligent context compaction, plan reuse, request deduplication, complexity tiering, and structured handoffs."""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from typing import Any


def _normalize_intent(text: str) -> str:
    cleaned = re.sub(r'\s+', ' ', str(text or '').strip().casefold())
    return cleaned[:400]


def estimate_task_complexity(goal: str, *, act_name: str = '') -> str:
    """Classify task complexity ('low' | 'medium' | 'high') to avoid over-spending on simple turns."""
    low_txt = str(goal or '').casefold()
    act = str(act_name or '').upper()
    if act in ('FORGE', 'PRISM') or any(k in low_txt for k in ('código', 'python', 'bug', 'defecto', 'cad', '3d', 'paramétr', 'mobiliario', 'arquitect')):
        return 'high'
    if act in ('ATLAS', 'SCOUT', 'MUSE', 'OPERATOR') or len(low_txt) > 220:
        return 'medium'
    return 'low'


def select_model_for_complexity(act_name: str, complexity: str, packs: dict[str, dict[str, Any]]) -> tuple[str, str]:
    """Select (primary, fallback) model based on real task complexity while preserving specialist strengths."""
    act = str(act_name or 'ATLAS').upper()
    pack = packs.get(act, packs.get('ATLAS', {'primary': 'mimo-v2.6-flash', 'secondary': 'deepseek-v4.1-flash'}))
    if complexity == 'low' and act in ('LEDGER', 'SENTINEL', 'PULSE', 'CHRONOS', 'ARCHIVE', 'FLOW'):
        return ('mimo-v2.6-flash', pack.get('primary', 'minimax-m3.1-flash'))
    return (pack.get('primary', 'mimo-v2.6-flash'), pack.get('secondary', 'deepseek-v4.1-flash'))


def build_compact_act_context(
    *,
    mission_goal: str,
    act_name: str,
    role_brief: str,
    constraints: list[str] | tuple[str, ...] = (),
    upstream_handoffs: list[dict[str, Any]] | None = None,
    workspace_files: list[str] | None = None,
    prior_error: str | None = None,
    memory_snippets: list[str] | None = None,
) -> str:
    """Build a minimal, high-signal prompt containing ONLY the active Act's brief, constraints, and artifact refs."""
    parts = [f'[{act_name}] {role_brief[:160]}', f'Meta: {mission_goal.strip()[:420]}']
    if constraints:
        parts.append('Reglas: ' + '; '.join(str(c)[:100] for c in constraints[:5]))
    if workspace_files:
        parts.append('Archivos: ' + ', '.join(str(f) for f in workspace_files[:10]))
    if memory_snippets:
        parts.append('Memoria: ' + ' | '.join(str(m)[:120] for m in memory_snippets[:3]))
    if upstream_handoffs:
        compact_hops = []
        for h in upstream_handoffs[:5]:
            compact_hops.append({
                'act': h.get('act'),
                'status': h.get('status'),
                'res': str(h.get('result', ''))[:160],
                'ref': h.get('artifact_ref'),
            })
        parts.append('Previos: ' + json.dumps(compact_hops, ensure_ascii=False, separators=(',', ':')))
    if prior_error:
        parts.append('Corregir: ' + str(prior_error)[:280])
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
        'objective': str(objective)[:200],
        'status': str(status),
        'result': str(result)[:240],
        'evidence': str(evidence)[:180],
        'artifact_ref': str(artifact_ref) if artifact_ref else None,
        'blocker': str(blocker)[:180] if blocker else None,
        'next_action': str(next_action)[:180] if next_action else None,
    }


def frame_fingerprint(image_bytes: bytes) -> str:
    return hashlib.sha256(image_bytes).hexdigest()[:24]


def should_send_visual_frame(seen_cache: dict[str, str], scope_key: str, image_bytes: bytes) -> tuple[bool, str]:
    fp = frame_fingerprint(image_bytes)
    if seen_cache.get(scope_key) == fp:
        return False, fp
    seen_cache[scope_key] = fp
    return True, fp


class ScopedInferenceCache:
    """Privacy-isolated (workspace/scope-bound) cache for plan reuse and duplicate-prompt deduplication."""

    def __init__(self, *, max_entries: int = 128, ttl_sec: float = 1800.0):
        self._lock = threading.Lock()
        self._entries: dict[str, tuple[float, Any]] = {}
        self._max_entries = max(16, int(max_entries))
        self._ttl_sec = max(30.0, float(ttl_sec))
        self.hits = 0
        self.misses = 0

    @staticmethod
    def make_key(scope: str, kind: str, payload: Any) -> str:
        raw = json.dumps({'s': scope, 'k': kind, 'p': payload}, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        return hashlib.sha256(raw.encode('utf-8')).hexdigest()

    def get(self, key: str) -> Any | None:
        now = time.monotonic()
        with self._lock:
            item = self._entries.get(key)
            if item is None:
                self.misses += 1
                return None
            exp, val = item
            if now > exp:
                self._entries.pop(key, None)
                self.misses += 1
                return None
            self.hits += 1
            return json.loads(json.dumps(val))

    def put(self, key: str, value: Any) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._entries) >= self._max_entries:
                oldest = min(self._entries.items(), key=lambda kv: kv[1][0])[0]
                self._entries.pop(oldest, None)
            self._entries[key] = (now + self._ttl_sec, json.loads(json.dumps(value)))

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {'entries': len(self._entries), 'hits': self.hits, 'misses': self.misses}
