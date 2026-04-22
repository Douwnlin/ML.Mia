from __future__ import annotations

from core.external_decision import safe_external_decision
from core.external_decision_config import (
    apply_external_config_overlay,
    apply_external_position_cap,
    clamp_external_request_config,
)


def test_clamp_external_config_accepts_camel_case_and_clamps():
    c = clamp_external_request_config(
        {
            "maxPositionSize": 2.0,
            "scoreThreshold": 0.9,
            "meanReversionZ": 10.0,
            "rsiOversold": 50.0,
            "takeProfitPct": 0.6,
            "stopLossPct": 0.5,
            "blockBuys": True,
        }
    )
    assert c["max_position_size"] == 1.0
    assert c["score_threshold"] == 0.5
    assert c["mean_reversion_z"] == 3.5
    assert c["rsi_oversold"] < c["rsi_overbought"]
    assert c["take_profit_pct"] == 0.5
    assert c["stop_loss_pct"] == 0.35
    assert c["block_buys"] is True


def test_apply_overlay_merges_tp_sl_into_runtime():
    st = {"runtime_config": {"take_profit_pct": 0.01, "stop_loss_pct": 0.02}}
    ext = clamp_external_request_config({"takeProfitPct": 0.04, "stopLossPct": 0.03})
    out = apply_external_config_overlay(st, ext)
    assert out["runtime_config"]["take_profit_pct"] == 0.04
    assert out["runtime_config"]["stop_loss_pct"] == 0.03


def test_position_cap_and_multiplier():
    iq = {"entryQuality": 0.5, "tradeGrade": "B", "positionSize": 0.5}
    ext = clamp_external_request_config({"maxPositionSize": 0.2, "positionSizeMultiplier": 0.5})
    out = apply_external_position_cap(iq, ext)
    assert abs(out["positionSize"] - 0.1) < 1e-6


def test_block_buys_suppresses_direction():
    out = safe_external_decision(
        {
            "symbol": "BTC-USD",
            "price": 100.0,
            "indicators": {"rsi": 80, "macd": 0.1, "macdSignal": 0.0},
            "config": {"blockBuys": True},
        }
    )
    assert out["signal"] != "BUY"
