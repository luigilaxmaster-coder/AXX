"""Multi-signal pre/post verification engine (DeskDive verify pattern).

Distinguishes CONFIRMED, CONTRADICTED, and UNCERTAIN verdicts, and separates
local action_effect from overall goal_status. Pixel changes alone NEVER
confirm overall goal satisfaction.
"""
from __future__ import annotations

from typing import Any, Callable

VERDICT_CONFIRMED = 'CONFIRMED'
VERDICT_CONTRADICTED = 'CONTRADICTED'
VERDICT_UNCERTAIN = 'UNCERTAIN'
VALID_VERDICTS = frozenset({VERDICT_CONFIRMED, VERDICT_CONTRADICTED, VERDICT_UNCERTAIN})


def _signal_record(source: str, verdict: str, detail: str, **extra: Any) -> dict[str, Any]:
    if verdict not in VALID_VERDICTS:
        raise ValueError(f'Veredicto inválido: {verdict!r}')
    return {'source': source, 'verdict': verdict, 'detail': detail, **extra}


class VerificationEngine:
    """Evaluate multi-signal postconditions with explicit action vs goal separation."""

    @staticmethod
    def verify(
        *,
        os_check: Callable[[], tuple[str, str]] | None = None,
        uia_check: Callable[[], tuple[str, str]] | None = None,
        dom_api_check: Callable[[], tuple[str, str]] | None = None,
        region_diff: dict[str, Any] | None = None,
        ocr_check: Callable[[], tuple[str, str]] | None = None,
        visual_verifier: Callable[[], tuple[str, str]] | None = None,
    ) -> dict[str, Any]:
        signals: list[dict[str, Any]] = []

        for name, fn in (
            ('os_state', os_check),
            ('uia', uia_check),
            ('dom_api', dom_api_check),
            ('local_ocr', ocr_check),
            ('visual_verifier', visual_verifier),
        ):
            if fn is None:
                continue
            verdict, detail = fn()
            signals.append(_signal_record(name, verdict, str(detail)[:300]))

        if region_diff is not None:
            changed = bool(region_diff.get('changed'))
            ratio = float(region_diff.get('change_ratio', 0.0))
            signals.append(_signal_record(
                'region_diff',
                VERDICT_UNCERTAIN if changed else VERDICT_CONTRADICTED,
                f'Cambio visual en región ({ratio:.3f}); insuficiente por sí solo para acreditar objetivo.'
                if changed else 'Sin cambios visibles en la región verificada.',
                change_ratio=ratio,
                changed=changed,
            ))

        semantic_signals = [s for s in signals if s['source'] != 'region_diff']
        if any(s['verdict'] == VERDICT_CONTRADICTED for s in semantic_signals):
            goal_status = VERDICT_CONTRADICTED
        elif any(s['verdict'] == VERDICT_CONFIRMED for s in semantic_signals):
            goal_status = VERDICT_CONFIRMED
        else:
            goal_status = VERDICT_UNCERTAIN

        # Action effect: OS/UIA/API/OCR/visual confirmed -> CONFIRMED;
        # contradiction in semantic signals or zero pixel change -> CONTRADICTED;
        # pixel-only change without semantic confirmation -> UNCERTAIN.
        if any(s['verdict'] == VERDICT_CONTRADICTED for s in semantic_signals):
            action_effect = VERDICT_CONTRADICTED
        elif any(s['verdict'] == VERDICT_CONFIRMED for s in semantic_signals):
            action_effect = VERDICT_CONFIRMED
        elif region_diff is not None and not region_diff.get('changed'):
            action_effect = VERDICT_CONTRADICTED
        else:
            action_effect = VERDICT_UNCERTAIN

        return {
            'action_effect': action_effect,
            'goal_status': goal_status,
            'pixel_only_never_confirms_goal': True,
            'signals': signals,
        }
