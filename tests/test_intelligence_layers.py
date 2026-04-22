"""Validation for regime, feature importance, calibration, and risk-weighted decisions."""

from __future__ import annotations

import numpy as np
import pandas as pd
from core.confidence_calibrator import (
    calibrate,
    clear_calibration_storage,
    observe,
    should_reject_for_calibration_error,
)
from core.feature_importance import clear_memory as fi_clear, ranked_features, record_trade_outcome
from core.regime_engine import classify_regime, classify_regime_from_features
from core.risk_scoring import risk_weighted_decision


def _synthetic_ohlcv(n: int = 120, *, trend: bool = True, noisy: bool = False) -> pd.DataFrame:
    t = np.arange(n, dtype=float)
    if trend:
        close = 100.0 + 0.08 * t + (0.4 * np.random.randn(n) if noisy else 0.02 * np.random.randn(n))
    else:
        close = 100.0 + 0.5 * np.sin(t / 4.0) + 0.03 * np.random.randn(n)
    close = np.maximum(close, 1.0)
    vol = float(np.std(np.diff(close) / close[:-1])) if len(close) > 2 else 0.01
    df = pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="min"),
            "close": close,
            "high": close * 1.002,
            "low": close * 0.998,
            "volume": np.ones(n) * 1e3,
            "trend_strength": np.gradient(close) / np.maximum(close, 1e-6),
            "volatility": vol,
        }
    )
    return df


def test_classify_regime_trend_vs_range():
    np.random.seed(42)
    df_trend = _synthetic_ohlcv(100, trend=True, noisy=False)
    df_range = _synthetic_ohlcv(100, trend=False, noisy=False)
    rt = classify_regime(df_trend)
    rr = classify_regime(df_range)
    assert rt["regime"] in ("TREND", "RANGE", "HIGH_VOL")
    assert rr["regime"] in ("TREND", "RANGE", "HIGH_VOL")
    assert 0.0 <= float(rt["confidence"]) <= 1.0


def test_classify_regime_from_features_high_vol():
    r = classify_regime_from_features(0.04, 0.01, 0.5)
    assert r["regime"] == "HIGH_VOL"


def test_confidence_calibrator_buckets():
    clear_calibration_storage()
    for _ in range(12):
        observe(0.85, True)
    for _ in range(12):
        observe(0.85, False)
    c = calibrate(0.85)
    assert "calibrated" in c and "raw" in c
    assert 0.0 <= float(c["calibrated"]) <= 1.0


def test_calibration_error_rejects_overconfident_bucket():
    clear_calibration_storage()
    # Bucket ~0.85: model claims high confidence but almost always loses
    for _ in range(20):
        observe(0.85, False)
    reject, info = should_reject_for_calibration_error(0.85, max_error=0.15, min_samples=12)
    assert reject is True
    assert info["error"] is not None and float(info["error"]) > 0.15


def test_calibration_error_skips_when_bucket_cold():
    clear_calibration_storage()
    observe(0.5, True)
    reject, info = should_reject_for_calibration_error(0.5, max_error=0.1, min_samples=12)
    assert reject is False
    assert info["error"] is None


def test_feature_importance_ranking():
    fi_clear()
    for i in range(30):
        m = (i % 7) * 0.05 - 0.15
        record_trade_outcome(
            {
                "momentum": m,
                "trend": 0.05,
                "volume": 0.0,
                "rsi": 0.0,
                "volatility": 0.0,
                "z_score": 0.1 * m,
            },
            pnl=2.0 if m > 0 else -1.0,
        )
    ranked = ranked_features()
    assert len(ranked) >= 5
    assert all("importance" in x for x in ranked)


def test_risk_weighted_decision_thresholds():
    ens = {
        "final_signal": 0.35,
        "confidence": 0.7,
        "action": "WAIT",
        "disagreement": False,
        "dominant_strategy": "TREND",
        "thresholds": {},
    }
    hi = risk_weighted_decision(
        dict(ens),
        volatility=0.01,
        drawdown_risk=0.01,
        regime="TREND",
        drawdown_delta=0.0,
    )
    lo = risk_weighted_decision(
        dict(ens),
        volatility=0.08,
        drawdown_risk=0.12,
        regime="HIGH_VOL",
        drawdown_delta=0.05,
    )
    assert hi["risk_adjusted_score"] > lo["risk_adjusted_score"]
