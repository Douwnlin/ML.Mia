"""Heuristic market regime labels for reward shaping (TREND / RANGE / HIGH_VOL)."""

from __future__ import annotations

from typing import Any, Literal

Regime = Literal["TREND", "RANGE", "HIGH_VOL"]


def detect_market_regime(df: Any, bar_volatility: float) -> Regime:
    """
    HIGH_VOL: elevated recent volatility.
    RANGE: flat price action (low absolute momentum).
    TREND: default directional environment.
    """
    bv = abs(float(bar_volatility))
    if bv > 0.025:
        return "HIGH_VOL"
    if df is None or len(df) < 25:
        return "TREND"
    close = df["close"].astype(float)
    c0 = float(close.iloc[-1])
    c20 = float(close.iloc[-20])
    if abs(c20) > 1e-12:
        mom = abs(c0 / c20 - 1.0)
    else:
        mom = 0.0
    if mom < 0.004:
        return "RANGE"
    return "TREND"


def regime_drawdown_coef(regime: str) -> float:
    if regime == "TREND":
        return 0.3
    if regime == "RANGE":
        return 0.7
    return 1.0
