"""
Probability / EV helpers (cheat sheet: Bernoulli, EV, logistic confidence).
Used for trade scoring and confidence calibration — not options pricing.
"""

from __future__ import annotations

import math
from typing import Sequence


def expected_value(outcomes: Sequence[float], probabilities: Sequence[float]) -> float:
    """EV = sum(p_i * x_i). Probabilities need not sum to 1; caller should normalize if required."""
    xs = list(outcomes)
    ps = list(probabilities)
    if len(xs) != len(ps) or not xs:
        return 0.0
    return float(sum(float(p) * float(x) for p, x in zip(ps, xs)))


def bernoulli_variance(p: float) -> float:
    """Var[Bernoulli(p)] = p(1-p)."""
    p = max(0.0, min(1.0, float(p)))
    return float(p * (1.0 - p))


def trade_ev_binary(p_win: float, avg_win: float, avg_loss: float) -> float:
    """
    EV of a trade with win prob p, average win W, average loss L (L typically positive magnitude).
    EV = p*W - (1-p)*L
    """
    p = max(0.0, min(1.0, float(p_win)))
    return float(p * float(avg_win) - (1.0 - p) * abs(float(avg_loss)))


def logistic_from_score(x: float, scale: float = 1.0) -> float:
    """Maps unbounded score to (0,1) for confidence / probability-style weighting."""
    s = max(1e-6, float(scale))
    z = float(x) / s
    z = max(-20.0, min(20.0, z))
    return float(1.0 / (1.0 + math.exp(-z)))
