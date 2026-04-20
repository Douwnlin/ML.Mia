"""Validation tests for post-sell re-entry gate (dip + bounce + alignment)."""

from __future__ import annotations

import pandas as pd

from core.multi_tf_features import MarketFeatures, MultiTFFeatures
from core.reentry_gate import (
    evaluate_reentry,
    mark_wait_after_sell,
    reset_after_buy,
    STATE_NORMAL,
    STATE_WAIT,
)


def _rc(**overrides):
    base = {
        "reentry_dip_base_threshold": 0.015,
        "reentry_vol_threshold_multiplier": 0.0,
        "reentry_vol_threshold_cap": 0.04,
        "reentry_bounce_confidence_threshold": 0.72,
        "reentry_downtrend_15m_threshold": -0.35,
        "reentry_chop_block_enabled": False,
        "reentry_chop_range_ratio_max": 0.006,
    }
    base.update(overrides)
    return base


def _feats(
    m1_mom: float,
    m1_trend: float,
    m5_trend: float,
    m15_trend: float,
    vol_1m: float = 0.002,
    vol_spike: float = 1.0,
) -> MultiTFFeatures:
    return MultiTFFeatures(
        tf1m=MarketFeatures(m1_mom, m1_trend, vol_1m, 50.0, vol_spike),
        tf5m=MarketFeatures(0.0, m5_trend, 0.002, 50.0, 1.0),
        tf15m=MarketFeatures(0.0, m15_trend, 0.002, 50.0, 1.0),
    )


def _ohlcv_climb(n: int = 80, start: float = 100.0, step: float = 0.0) -> pd.DataFrame:
    """Flat or gently climbing closes for RSI / higher-low helpers."""
    closes = [start + i * step for i in range(n)]
    return pd.DataFrame(
        {
            "open": closes,
            "high": [c * 1.001 for c in closes],
            "low": [c * 0.999 for c in closes],
            "close": closes,
            "volume": [1.0] * n,
        }
    )


def test_case1_flat_after_sell_no_entry():
    states: dict = {}
    mark_wait_after_sell(states, "BTC/USD", 100.0)
    out = evaluate_reentry(
        states=states,
        symbol="BTC/USD",
        price=100.0,
        feats=_feats(0.02, 0.02, 0.02, 0.0),
        raw={"1m": _ohlcv_climb(), "5m": _ohlcv_climb(80, 100, 0), "15m": _ohlcv_climb(80, 100, 0)},
        runtime_config=_rc(),
    )
    assert out["state"] == STATE_WAIT
    assert out["allow_entry"] is False
    assert "no dip" in out["reason"].lower()


def test_case2_dip_weak_bounce_hold():
    states: dict = {}
    mark_wait_after_sell(states, "ETH/USD", 100.0)
    # Deep dip but bearish micro structure → bounce score stays low
    out = evaluate_reentry(
        states=states,
        symbol="ETH/USD",
        price=91.0,
        feats=_feats(-0.02, -0.02, -0.05, -0.01, vol_spike=1.0),
        raw={"1m": _ohlcv_climb(40, 91, -0.05), "5m": _ohlcv_climb(40, 91, -0.05), "15m": _ohlcv_climb(40, 91, -0.02)},
        runtime_config=_rc(),
    )
    assert out["dip_detected"] is True
    assert out["allow_entry"] is False
    assert out["bounce_confidence"] < 0.72


def test_case3_dip_strong_reversal_buy():
    states: dict = {}
    mark_wait_after_sell(states, "BTC/USD", 100.0)
    raw1 = _ohlcv_climb(80, 88.0, 0.08)
    raw5 = _ohlcv_climb(80, 88.0, 0.05)
    raw15 = _ohlcv_climb(80, 90.0, 0.02)
    out = evaluate_reentry(
        states=states,
        symbol="BTC/USD",
        price=88.0,
        feats=_feats(0.04, 0.03, 0.04, -0.01, vol_spike=1.25),
        raw={"1m": raw1, "5m": raw5, "15m": raw15},
        runtime_config=_rc(reentry_bounce_confidence_threshold=0.55),
    )
    assert out["dip_detected"] is True
    assert out["alignment_up"] is True
    assert out["strong_downtrend_15m"] is False
    assert out["allow_entry"] is True


def test_case4_downtrend_continues_no_buy():
    states: dict = {}
    mark_wait_after_sell(states, "SOL/USD", 100.0)
    out = evaluate_reentry(
        states=states,
        symbol="SOL/USD",
        price=90.0,
        feats=_feats(0.05, 0.05, 0.05, -0.5),
        raw={"1m": _ohlcv_climb(80, 90, 0.02), "5m": _ohlcv_climb(80, 90, 0.02), "15m": _ohlcv_climb(80, 90, 0.01)},
        runtime_config=_rc(),
    )
    assert out["strong_downtrend_15m"] is True
    assert out["allow_entry"] is False
    assert "downtrend" in out["reason"].lower()


def test_normal_state_not_waiting():
    states: dict = {}
    out = evaluate_reentry(
        states=states,
        symbol="BTC/USD",
        price=100.0,
        feats=None,
        raw={},
        runtime_config=_rc(),
    )
    assert out["state"] == STATE_NORMAL
    assert out["allow_entry"] is True


def test_reset_after_buy_clears_wait():
    states: dict = {}
    mark_wait_after_sell(states, "BTC/USD", 100.0)
    reset_after_buy(states, "BTC/USD")
    assert "BTC/USD" not in states
