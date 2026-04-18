"""
Adaptive weights across 1m / 5m / 15m from higher-TF regime hints.
"""

from __future__ import annotations

from typing import Literal

from core.multi_tf_features import MultiTFFeatures

RegimeMode = Literal["CHOPPY", "TREND", "RANGE"]


def get_timeframe_weights(f: MultiTFFeatures) -> tuple[dict[str, float], RegimeMode]:
    """
    Regime on 15m structure:
    - Choppy: low realized vol on 15m closes → favour fast TF.
    - Trending: strong 15m drift → favour 5m/15m confirmation.
    """
    t15 = f.tf15m.trend_strength
    # Relative vol: std of 15m closes (last 20 samples worth ~ use feature volatility)
    rel_vol = float(f.tf15m.volatility)
    is_trending = abs(t15) > 0.015
    is_choppy = rel_vol < 0.002 and abs(t15) < 0.008

    if is_choppy:
        return {"tf1m": 0.65, "tf5m": 0.25, "tf15m": 0.1}, "CHOPPY"
    if is_trending:
        return {"tf1m": 0.2, "tf5m": 0.5, "tf15m": 0.3}, "TREND"
    return {"tf1m": 0.4, "tf5m": 0.4, "tf15m": 0.2}, "RANGE"
