"""
Unified ML-oriented feature dict from a close-price series.
Returns-first: all core features derived from log-returns; price only enters via close series.
"""

from __future__ import annotations

import math
from typing import Any

from quant.feature_engine import (
    ewma_volatility,
    kurtosis_excess_fisher,
    max_drawdown,
    momentum_score,
    returns_from_closes,
    rolling_mean,
    rolling_volatility,
    sample_skewness,
    sharpe_ratio,
    z_score_last,
)


def build_ml_feature_vector(
    closes: list[float],
    *,
    rf_per_period: float = 0.0,
    sharpe_annualization: float = 252.0,
    ewma_lam: float = 0.94,
) -> dict[str, float]:
    """
    CORE (PDF-aligned): return_1m, return_5m, volatility, z_score, sharpe, drawdown, trend_strength
    ADVANCED: skewness, kurtosis, rolling_mean, ewma_volatility
    """
    xs = [float(c) for c in closes if c is not None and math.isfinite(float(c)) and float(c) > 0]
    out: dict[str, float] = {
        "return_1m": 0.0,
        "return_5m": 0.0,
        "volatility": 0.0,
        "z_score": 0.0,
        "sharpe": 0.0,
        "drawdown": 0.0,
        "trend_strength": 0.0,
        "skewness": 0.0,
        "kurtosis": 0.0,
        "rolling_mean": 0.0,
        "ewma_volatility": 0.0,
    }
    if len(xs) < 6:
        return out

    rets = returns_from_closes(xs, log_returns=True)
    if len(rets) < 2:
        return out

    out["return_1m"] = float(rets[-1])
    out["return_5m"] = float(sum(rets[-5:])) if len(rets) >= 5 else float(sum(rets))

    w = min(20, len(rets))
    out["volatility"] = rolling_volatility(rets, window=w)
    out["z_score"] = z_score_last(rets, window=min(19, len(rets) - 1))
    out["sharpe"] = sharpe_ratio(rets, annualization_factor=sharpe_annualization, rf_per_period=rf_per_period)
    out["drawdown"] = max_drawdown(xs)
    out["trend_strength"] = momentum_score(xs, short=5, long=min(20, len(xs) - 1))

    out["skewness"] = sample_skewness(rets[-w:])
    out["kurtosis"] = kurtosis_excess_fisher(rets[-w:])
    out["rolling_mean"] = rolling_mean(rets, window=min(10, len(rets)))
    out["ewma_volatility"] = ewma_volatility(rets, lam=ewma_lam, annualization_factor=sharpe_annualization)

    out["sharpe_norm"] = float(math.tanh(out["sharpe"] / 3.0))
    out["volatility_norm"] = float(math.tanh(out["volatility"] * 50.0))
    out["ewma_vol_norm"] = float(math.tanh(out["ewma_volatility"] * 15.0))
    return out


def feature_vector_to_list(fv: dict[str, Any]) -> list[float]:
    """Order-stable list for numpy/sklearn pipelines."""
    keys = [
        "return_1m",
        "return_5m",
        "volatility",
        "z_score",
        "sharpe_norm",
        "drawdown",
        "trend_strength",
        "skewness",
        "kurtosis",
        "rolling_mean",
        "ewma_vol_norm",
    ]
    return [float(fv.get(k, 0.0) or 0.0) for k in keys]
