"""Heuristic market regime labels for reward shaping (TREND / RANGE / HIGH_VOL)."""

from __future__ import annotations

from typing import Any, Literal

from core.regime_engine import classify_regime

Regime = Literal["TREND", "RANGE", "HIGH_VOL"]


def detect_market_regime(df: Any, bar_volatility: float) -> Regime:
    """
    Delegates to core.regime_engine (trend strength, MA slope, z dispersion) with a
    hard HIGH_VOL override from bar volatility.
    """
    bv = abs(float(bar_volatility))
    if bv > 0.028:
        return "HIGH_VOL"
    label = str(classify_regime(df).get("regime", "TREND")).upper()
    if label in ("TREND", "RANGE", "HIGH_VOL"):
        return label  # type: ignore[return-value]
    return "TREND"


def regime_drawdown_coef(regime: str) -> float:
    if regime == "TREND":
        return 0.3
    if regime == "RANGE":
        return 0.7
    return 1.0
