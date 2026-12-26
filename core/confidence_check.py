"""
Does the ML's confidence deserve to choose trades?

Every entry stores how far the ML win chance was above the model's own average. Once enough of those
trades have finished, this compares it with chance. It only reports; it never changes a trade.
"""

from __future__ import annotations

from typing import Any

import numpy as np

MIN_TRADES = 40
SHUFFLES = 2000


def confidence_gap(decision: Any) -> float | None:
    """ML win chance minus the model's average, so crypto and funds can be compared."""
    if decision.edge_prob is None or decision.edge_base is None:
        return None
    return round(float(decision.edge_prob) - float(decision.edge_base), 4)


def _top_minus_bottom(order: np.ndarray, returns: np.ndarray) -> float:
    half = len(returns) // 2
    return float(returns[order[-half:]].mean() - returns[order[:half]].mean())


def check_confidence(pairs: list[tuple[float, float]]) -> dict[str, Any]:
    """
    `pairs`: (confidence gap at entry, final return) per finished trend trade. Compares the more
    confident half with the less confident half, against the same trades in shuffled order.
    """
    n = len(pairs)
    out: dict[str, Any] = {"trades": n, "needed": MIN_TRADES, "status": "collecting", "advantage": None, "luck": None}
    if n < 10:
        return out
    x, r = np.array(pairs, dtype=float).T
    r = np.clip(r, -0.5, 0.5)  # one huge winner must not decide the verdict
    out["advantage"] = round(_top_minus_bottom(np.argsort(x, kind="stable"), r), 4)
    rng = np.random.default_rng(0)
    random_runs = np.array([_top_minus_bottom(rng.permutation(n), r) for _ in range(SHUFFLES)])
    out["luck"] = round(float((random_runs >= out["advantage"]).mean()), 3)  # chance that random does as well
    if n >= MIN_TRADES:
        out["status"] = "proven" if out["advantage"] > 0 and out["luck"] < 0.05 else "no better than random"
    return out
