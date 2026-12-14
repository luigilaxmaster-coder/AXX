"""Bounded paired comparison used by the existing evolution evaluators."""
from __future__ import annotations

import math


def paired_sign_test(candidate_only: int, champion_only: int) -> float:
    """One-sided exact sign test; ties do not establish an improvement."""
    if (type(candidate_only) is not int or type(champion_only) is not int
            or min(candidate_only, champion_only) < 0 or candidate_only + champion_only > 2048):
        raise ValueError('Invalid paired outcome counts')
    total = candidate_only + champion_only
    if not total:
        return 1.0
    return sum(math.comb(total, i) for i in range(candidate_only, total + 1)) / 2**total
