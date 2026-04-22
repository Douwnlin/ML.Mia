from __future__ import annotations

import json

import pytest

from core.learning_features import (
    MIA_LEARNING_FEATURE_DIM,
    build_feature_vector,
    build_feature_vector_from_closed_trade,
    entry_causal_dict_from_trade,
)
from core.persistence import init_db


@pytest.fixture
def isolated_db(monkeypatch, tmp_path):
    p = tmp_path / "mia_feat.db"
    monkeypatch.setattr("core.persistence.DB_PATH", p)
    init_db()
    yield p


def test_build_feature_vector_fixed_length_and_deterministic():
    d = {
        "rsi": 55.0,
        "macd": 0.02,
        "macd_signal": 0.01,
        "price": 100.0,
        "sma20": 101.0,
        "sma50": 99.0,
        "regime": "TREND",
        "symbol": "BTC-USD",
        "strategy": "EXT",
        "entry_quality_score": 0.6,
        "signal_hint": "BUY",
    }
    a = build_feature_vector(d)
    b = build_feature_vector(d)
    assert len(a) == MIA_LEARNING_FEATURE_DIM
    assert a == b


def test_entry_causal_strips_leakage_keys():
    trade = {
        "symbol": "ETH-USD",
        "side": "long",
        "pnl": 12.0,
        "mfe_pct": 0.05,
        "features_json": json.dumps(
            {
                "entry_quality_score": 0.55,
                "mfe_pct": 0.05,
                "mae_pct": 0.02,
                "pnl_at_exit": 12.0,
                "rsi": 48.0,
            }
        ),
    }
    v = build_feature_vector_from_closed_trade(trade)
    assert len(v) == MIA_LEARNING_FEATURE_DIM
    flat = entry_causal_dict_from_trade(trade)
    assert "mfe_pct" not in flat
    assert flat.get("rsi") == 48.0


def test_on_trade_close_alias(isolated_db):
    from core.agent_learning import get_pwin_model_summary, on_trade_close

    base = {
        "symbol": "BTC-USD",
        "strategy": "TREND",
        "scenario": "TREND",
        "market_regime": "TREND",
        "side": "long",
        "features_json": json.dumps({"entry_quality_score": 0.7}),
        "execution_mode": "SIM",
    }
    rc = on_trade_close({**base, "pnl": 1.0}, mode="SIM", full_close=True, runtime_config={})
    rc = on_trade_close({**base, "pnl": -1.0}, mode="SIM", full_close=True, runtime_config=rc)
    assert isinstance(rc, dict)
    s = get_pwin_model_summary("SIM")
    assert s["sampleCount"] >= 2
