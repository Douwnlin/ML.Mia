"""Multi-agent strategy stack: agents, scoring, regime boost, selection."""

from __future__ import annotations

import json
from pathlib import Path

from core.external_decision import compute_external_decision
from core.persistence import init_db
from core.strategy_agent_performance import (
    AGENT_IDS,
    load_agent_stats,
    record_agent_trade_outcome,
    recent_performance_score,
    selected_agent_from_trade,
)
from core.strategy_agents import StrategyAgentContext, breakout_agent, run_multi_agent_stack, trend_agent


def _ctx(**kwargs):
    base = dict(
        price=100.0,
        rsi=52.0,
        macd=0.02,
        macd_sig=0.01,
        sma20=99.0,
        sma50=98.0,
        bu=105.0,
        bl=95.0,
        fv={
            "volatility": 0.02,
            "trend_strength": 0.15,
            "z_score": -0.5,
            "return_1m": 0.0004,
            "return_5m": 0.001,
        },
        hist=[100.0 - i * 0.01 for i in range(20, 0, -1)],
        regime_label="TREND",
    )
    base.update(kwargs)
    return StrategyAgentContext(**base)


def test_trend_agent_buy_when_sma_stack_bullish():
    d = trend_agent(_ctx())
    assert d.agent_id == "trend_agent"
    assert d.signal == "BUY"
    assert d.confidence >= 0.35


def test_breakout_agent_can_fire_in_high_vol():
    d = breakout_agent(_ctx(fv={"volatility": 0.03, "trend_strength": 0.12, "return_1m": 0.0005}))
    assert d.agent_id == "breakout_agent"
    assert d.signal in ("BUY", "SELL", "HOLD")


def test_run_multi_agent_stack_returns_structured_result():
    payload = {"symbol": "BTC-USD", "price": 100.0, "indicators": {}}
    ext = {
        "multi_agent_mode": "best",
        "multi_agent_min_agent_confidence": 0.12,
        "multi_agent_min_selection_score": 0.15,
    }
    mar = run_multi_agent_stack(
        payload=payload,
        ext=ext,
        ctx=_ctx(),
        exe_mode="SIM",
        pred_regime_agent="TREND",
        regime_uncertain=False,
        p_win_override=None,
        entry_q_est_base=0.5,
        vol_proxy=0.2,
    )
    assert mar.signal in ("BUY", "SELL", "HOLD")
    assert 0.0 <= mar.selection_score <= 1.0
    assert mar.primary_agent_id in AGENT_IDS or mar.signal == "HOLD"
    assert 0.05 <= mar.position_size_factor <= 1.0


def test_strategy_agent_stats_roundtrip(tmp_path, monkeypatch):
    import core.persistence as pers

    monkeypatch.setattr(pers, "DB_PATH", tmp_path / "t.db")
    init_db()
    record_agent_trade_outcome("SIM", "trend_agent", pnl=10.0, won=True, dd_proxy=1.0)
    st = load_agent_stats("SIM", "trend_agent")
    assert st["trades"] == 1
    assert st["wins"] == 1
    rp = recent_performance_score("SIM", "trend_agent")
    assert 0.0 <= rp <= 1.0


def test_selected_agent_from_trade_features_json():
    t = {
        "features_json": json.dumps({"selected_strategy_agent": "momentum_agent"}),
        "pnl": -1.0,
    }
    assert selected_agent_from_trade(t) == "momentum_agent"


def test_compute_external_decision_multi_agent_reasoning():
    hist = [100.0 + 0.05 * i for i in range(25)]
    out = compute_external_decision(
        {
            "symbol": "ETH-USD",
            "price": hist[-1],
            "indicators": {"rsi": 55.0, "macd": 0.02, "macdSignal": 0.005, "sma20": 101.0, "sma50": 99.0},
            "closes": hist,
            "config": {"multiAgentEnabled": True, "multiAgentMode": "best"},
        }
    )
    assert "signal" in out
    assert any("Multi-agent" in str(x) or "multi_agent" in str(x).lower() for x in out.get("reasoning", []))


def test_compute_external_decision_classic_when_multi_disabled():
    hist = [100.0 + 0.02 * i for i in range(25)]
    out = compute_external_decision(
        {
            "symbol": "ETH-USD",
            "price": hist[-1],
            "indicators": {"rsi": 50.0, "macd": 0.0, "macdSignal": 0.0},
            "closes": hist,
            "config": {"multiAgentEnabled": False},
        }
    )
    assert out["signal"] in ("BUY", "SELL", "HOLD")
    assert any("Brain.decide" in str(x) for x in out.get("reasoning", []))
