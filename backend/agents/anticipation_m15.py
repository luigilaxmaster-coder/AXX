"""Anticipation engine (Discreto / Copiloto / Full) and M15 / SOURCE_PLANNING_READY gate."""
from __future__ import annotations

from typing import Any

PROFILES = ('Discreto', 'Copiloto', 'Full')

OPPORTUNITY_KINDS = frozenset({
    'recover_project',
    'continue_mission',
    'review_agent',
    'forgotten_requirement',
    'prepare_verification',
    'avoid_conflict',
    'reuse_learned_strategy',
    'anticipate_error',
})


def evaluate_anticipation(
    *,
    profile: str,
    signals: list[dict[str, Any]],
    min_utility: float = 0.65,
) -> list[dict[str, Any]]:
    """Filter and rank proactive opportunities according to profile and utility policy.

    Note: 'Full' permits preparing authorized continuations, NEVER bypassing authorizations.
    """
    if profile not in PROFILES:
        raise ValueError(f'Unknown anticipation profile: {profile}')
    threshold = {'Discreto': 0.85, 'Copiloto': max(0.65, min_utility), 'Full': min_utility}[profile]
    proposals = []
    for sig in signals:
        kind = sig.get('kind')
        if kind not in OPPORTUNITY_KINDS:
            continue
        utility = float(sig.get('utility', 0.0) or 0.0)
        if utility < threshold:
            continue
        mode = 'notify_only' if profile == 'Discreto' else ('suggest_plan' if profile == 'Copiloto' else 'prepare_authorized')
        proposals.append({
            'kind': kind,
            'utility': round(utility, 3),
            'profile': profile,
            'action_mode': mode,
            'requires_explicit_authorization': True,
            'summary': str(sig.get('summary') or '')[:240],
            'evidence_ref': sig.get('evidence_ref'),
        })
    proposals.sort(key=lambda item: item['utility'], reverse=True)
    return proposals[:10]


def evaluate_m15_source_planning_ready(state: dict[str, Any]) -> dict[str, Any]:
    """Strict M15 gate evaluator: never opens SOURCE_PLANNING_READY artificially."""
    checks = {
        'sentinel_observation_fresh': bool(state.get('sentinel_observation_fresh')),
        'source_grant_active': bool(state.get('source_grant_active')),
        'guardian_verified_prefix': bool(state.get('guardian_verified_prefix')),
        'budget_within_cap': bool(state.get('budget_within_cap')),
        'no_unresolved_unknown_effects': int(state.get('unresolved_unknown_effects', 1)) == 0,
        'preparation_and_execution_separated': bool(state.get('preparation_and_execution_separated')),
    }
    blocking = [name for name, ok in checks.items() if not ok]
    return {
        'm15_ready': len(blocking) == 0,
        'source_planning_ready': len(blocking) == 0,
        'checks': checks,
        'blocking_reasons': blocking,
    }
