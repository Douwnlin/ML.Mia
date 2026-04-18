"""Dynamic strategy registry + selector smoke tests."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.strategy_performance_tracker import clear_all, record_trade_result
from core.strategy_registry import legacy_allocation_key
from core.strategy_selector_engine import select_strategies_for_ensemble


def _df_trend(n: int = 80) -> pd.DataFrame:
    t = np.arange(n, dtype=float)
    close = 100.0 + 0.15 * t + 0.2 * np.random.randn(n)
    close = np.maximum(close, 1.0)
    return pd.DataFrame(
        {
            "close": close,
            "high": close * 1.001,
            "low": close * 0.999,
            "volume": np.ones(n) * 1e3,
            "trend_strength": np.gradient(close) / np.maximum(close, 1e-6),
            "volatility": float(np.std(np.diff(close) / close[:-1])),
        }
    )


def _df_range(n: int = 80) -> pd.DataFrame:
    t = np.arange(n, dtype=float)
    close = 100.0 + 2.0 * np.sin(t / 5.0) + 0.05 * np.random.randn(n)
    close = np.maximum(close, 1.0)
    return pd.DataFrame(
        {
            "close": close,
            "high": close * 1.001,
            "low": close * 0.999,
            "volume": np.ones(n) * 1e3,
            "trend_strength": np.gradient(close) / np.maximum(close, 1e-6),
            "volatility": 0.012,
        }
    )


def test_trend_regime_prefers_momentum_or_breakout():
    np.random.seed(1)
    df = _df_trend(90)
    feats = {
        "momentum": 0.2,
        "trend": 0.15,
        "volume": 0.0,
        "rsi": 0.0,
        "volatility": 0.01,
        "z_score": 0.0,
    }
    clear_all()
    votes, meta = select_strategies_for_ensemble(
        df=df,
        features=feats,
        scenario="TREND",
        mia_regime="TREND",
        symbol="BTC-USD",
        lock_state={},
        runtime_config={"dynamic_strategy_enabled": True, "strategy_score_floor": 0.05},
        wr_global=0.5,
        drawdown_delta=0.0,
    )
    assert meta.get("dynamic") is True
    assert len(votes) >= 1
    tags = {v.strategy for v in votes}
    assert tags <= {"MOMENTUM", "BREAKOUT"}


def test_range_regime_mean_reversion_only():
    np.random.seed(2)
    df = _df_range(90)
    feats = {
        "momentum": 0.0,
        "trend": 0.0,
        "volume": 0.0,
        "rsi": -0.1,
        "volatility": 0.01,
        "z_score": -0.4,
    }
    votes, meta = select_strategies_for_ensemble(
        df=df,
        features=feats,
        scenario="RANGE",
        mia_regime="RANGE",
        symbol="ETH-USD",
        lock_state={},
        runtime_config={"dynamic_strategy_enabled": True, "strategy_score_floor": 0.05},
        wr_global=0.5,
        drawdown_delta=0.0,
    )
    assert len(votes) >= 1
    assert all(v.strategy == "MEAN_REVERSION" for v in votes)


def test_high_vol_only_volatility_strategy():
    df = _df_range(60)
    feats = {
        "momentum": 0.0,
        "trend": 0.05,
        "volume": 0.0,
        "rsi": 0.0,
        "volatility": 0.05,
        "z_score": 0.0,
    }
    votes, meta = select_strategies_for_ensemble(
        df=df,
        features=feats,
        scenario="TREND",
        mia_regime="HIGH_VOL",
        symbol="SOL-USD",
        lock_state={},
        runtime_config={"dynamic_strategy_enabled": True, "strategy_score_floor": 0.05},
        wr_global=0.5,
        drawdown_delta=0.0,
    )
    assert len(votes) >= 1
    assert votes[0].strategy == "VOLATILITY"


def test_legacy_allocation_key_maps_mr():
    assert legacy_allocation_key("mean_reversion", "MEAN_REVERSION") == "MR"
    assert legacy_allocation_key("momentum", "MOMENTUM") == "TREND"


def test_performance_tracker_boosts_regime():
    clear_all()
    for _ in range(5):
        record_trade_result("momentum", "TREND", 1.0)
    from core.strategy_performance_tracker import performance_score

    s = performance_score("momentum", "TREND")
    assert s > 0.45
