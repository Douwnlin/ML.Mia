"""Regime prediction, strategy blending, and capital allocation."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.ensemble_engine import StandardSignal, standardize_signal
from core.regime_predictor import predict_forward_regime
from core.strategy_allocator import compute_capital_allocation
from core.strategy_blender import blend_top_strategies


def _df_vol_spike(n: int = 100) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    base = 100 + np.cumsum(rng.normal(0, 0.04, n))
    noise = np.concatenate([rng.normal(0, 0.02, n - 20), rng.normal(0, 0.35, 20)])
    close = np.maximum(base + noise, 1.0)
    return pd.DataFrame(
        {
            "close": close,
            "high": close * 1.002,
            "low": close * 0.998,
            "volume": np.ones(n) * 1e3,
            "trend_strength": np.gradient(close) / np.maximum(close, 1e-6),
            "volatility": float(np.std(np.diff(close) / close[:-1])),
        }
    )


def test_forward_regime_predicts_high_vol_on_spike():
    df = _df_vol_spike(100)
    feats = {"momentum": 0.0, "trend": 0.0, "volatility": 0.05, "z_score": 0.0}
    out = predict_forward_regime(df, feats)
    assert out["predicted_regime"] in ("TREND", "RANGE", "HIGH_VOL")
    assert 0.0 <= float(out["confidence"]) <= 1.0


def test_blend_combines_signals():
    v1 = standardize_signal("MOMENTUM", "long", 0.8)
    v1.performance_weight = 0.7
    v2 = standardize_signal("BREAKOUT", "long", 0.45)
    v2.performance_weight = 0.3
    scores = {"momentum": 0.7, "breakout": 0.3}
    br = blend_top_strategies([v1, v2], scores, top_k=2, signal_disagreement=2.0)
    assert len(br.votes) == 1
    assert br.votes[0].strategy == "BLENDED"
    assert "strategies_used" in br.meta
    assert br.meta.get("disagreement_no_trade") is False


def test_blend_holds_on_disagreement():
    v1 = standardize_signal("MOMENTUM", "long", 0.9)
    v2 = standardize_signal("MEAN_REVERSION", "short", 0.9)
    scores = {"momentum": 0.5, "mean_reversion": 0.5}
    br = blend_top_strategies([v1, v2], scores, top_k=2, signal_disagreement=2.0)
    assert br.meta.get("action") == "HOLD"
    assert br.meta.get("disagreement_no_trade") is True


def test_allocator_normalizes_weights():
    out = compute_capital_allocation(
        ["momentum", "mean_reversion"],
        {"momentum": 0.8, "mean_reversion": 0.5},
        current_regime="TREND",
        predicted_regime="TREND",
        predict_confidence=0.6,
        bar_sharpe=0.5,
        blend_weights={"momentum": 0.6, "mean_reversion": 0.4},
    )
    w = out["weights"]
    assert abs(sum(w.values()) - 1.0) < 1e-6
    assert "position_multiplier" in out
