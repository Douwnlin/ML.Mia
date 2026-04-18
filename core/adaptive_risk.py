"""
Scale position size by weighted system stability (pairs with auto-healing).
"""

from __future__ import annotations

from core.system_stability import get_weighted_stability_pct


def adjust_risk_usd(size_usd: float) -> float:
    """
    Reduce notional when runtime health degrades; zero when stability is in HALT band.
    Thresholds align with get_stability_mode().
    """
    try:
        base = float(size_usd)
    except (TypeError, ValueError):
        return 0.0
    if base <= 0:
        return 0.0

    score = get_weighted_stability_pct()
    if score > 85:
        return base
    if score > 65:
        return base * 0.7
    if score > 40:
        return base * 0.4
    return 0.0
