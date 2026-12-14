"""Bounded paired statistical evaluation for AXX Genesis Evolution Engine (X04).

Clean-room implementation of paired exact sign test, seeded paired bootstrap confidence intervals,
practical effect thresholds, non-inferiority checks, and multiplicity tracking.
Zero MLX, Torch, or CUDA dependencies.
"""
from __future__ import annotations

import math
import random
from typing import Any


def paired_sign_test(candidate_only: int, champion_only: int) -> float:
    """One-sided exact sign test; ties do not establish an improvement."""
    if (type(candidate_only) is not int or type(champion_only) is not int
            or min(candidate_only, champion_only) < 0 or candidate_only + champion_only > 2048):
        raise ValueError('Invalid paired outcome counts')
    total = candidate_only + champion_only
    if not total:
        return 1.0
    return sum(math.comb(total, i) for i in range(candidate_only, total + 1)) / 2**total


def _quantile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def paired_bootstrap_ci(
    baseline_scores: list[float],
    candidate_scores: list[float],
    *,
    n_resamples: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> dict[str, Any]:
    """Deterministic seeded paired bootstrap CI on (candidate - baseline) differences."""
    if len(baseline_scores) != len(candidate_scores) or not baseline_scores:
        raise ValueError('Baseline and candidate must have equal non-empty sample counts')
    if any(not math.isfinite(float(x)) for x in baseline_scores + candidate_scores):
        raise ValueError('All samples must be finite numbers')
    n = len(baseline_scores)
    diffs = [float(c) - float(b) for b, c in zip(baseline_scores, candidate_scores)]
    sorted_diffs = sorted(diffs)
    mean_diff = sum(diffs) / n
    median_diff = _quantile(sorted_diffs, 0.5)
    p95_diff = _quantile(sorted_diffs, 0.95)
    if n < 2:
        return {
            'n': n,
            'mean_delta': round(mean_diff, 6),
            'median_delta': round(median_diff, 6),
            'p95_delta': round(p95_diff, 6),
            'ci_low': None,
            'ci_high': None,
            'sufficient_samples': False,
        }
    rng = random.Random(int(seed))
    boot_means: list[float] = []
    for _ in range(max(100, min(5000, int(n_resamples)))):
        total = 0.0
        for _ in range(n):
            total += diffs[rng.randrange(n)]
        boot_means.append(total / n)
    boot_means.sort()
    ci_low = _quantile(boot_means, alpha / 2.0)
    ci_high = _quantile(boot_means, 1.0 - alpha / 2.0)
    return {
        'n': n,
        'mean_delta': round(mean_diff, 6),
        'median_delta': round(median_diff, 6),
        'p95_delta': round(p95_diff, 6),
        'ci_low': round(ci_low, 6),
        'ci_high': round(ci_high, 6),
        'alpha': alpha,
        'seed': int(seed),
        'sufficient_samples': True,
    }


def evaluate_paired_rigor(
    baseline_scores: list[float],
    candidate_scores: list[float],
    *,
    min_practical_delta: float = 0.01,
    non_inferiority_tol: float = 0.0,
    alpha: float = 0.05,
    seed: int = 42,
    multiplicity_count: int = 1,
    min_samples: int = 3,
) -> dict[str, Any]:
    """Rigorous paired decision: KEEP_CANDIDATE | REJECT | INCONCLUSIVE (never promotes automatically)."""
    stats = paired_bootstrap_ci(baseline_scores, candidate_scores, alpha=alpha / max(1, int(multiplicity_count)), seed=seed)
    n = stats['n']
    wins = sum(1 for b, c in zip(baseline_scores, candidate_scores) if c > b + 1e-12)
    losses = sum(1 for b, c in zip(baseline_scores, candidate_scores) if b > c + 1e-12)
    sign_p = paired_sign_test(wins, losses)
    adj_alpha = alpha / max(1, int(multiplicity_count))

    if n < min_samples or not stats['sufficient_samples']:
        verdict = 'INCONCLUSIVE'
        reason = f'Insufficient paired samples (n={n} < {min_samples}); single peaks never prove improvement'
    elif stats['ci_high'] is not None and stats['ci_high'] < -abs(non_inferiority_tol):
        verdict = 'REJECT'
        reason = 'Candidate is significantly inferior to baseline'
    elif stats['mean_delta'] < 0 and losses > wins:
        verdict = 'REJECT'
        reason = 'Candidate underperforms baseline on paired samples'
    elif (stats['ci_low'] is not None and stats['ci_low'] >= min_practical_delta
          and stats['mean_delta'] >= min_practical_delta):
        verdict = 'KEEP_CANDIDATE'
        reason = 'Paired bootstrap lower bound exceeds practical minimum improvement'
    else:
        verdict = 'INCONCLUSIVE'
        reason = 'Observed delta does not meet practical/statistical confidence threshold'

    return {
        **stats,
        'wins': wins,
        'losses': losses,
        'ties': n - wins - losses,
        'paired_sign_p': round(sign_p, 8),
        'multiplicity_count': max(1, int(multiplicity_count)),
        'adjusted_alpha': round(adj_alpha, 6),
        'min_practical_delta': min_practical_delta,
        'verdict': verdict,
        'reason': reason,
        'auto_promoted': False,
    }
