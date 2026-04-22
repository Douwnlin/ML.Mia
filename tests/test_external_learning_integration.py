from __future__ import annotations

from core.external_decision import safe_external_decision
from core.external_decision_config import clamp_external_request_config, effective_min_confidence_to_buy


def _bullish_body() -> dict:
    return {
        "symbol": "BTC-USD",
        "price": 100.0,
        "indicators": {
            "rsi": 62.0,
            "macd": 0.08,
            "macdSignal": 0.01,
            "sma20": 99.0,
            "sma50": 96.0,
        },
    }


def test_clamp_accepts_auto_config_keys():
    c = clamp_external_request_config(
        {
            "minConfidenceToBuyPaper": 0.4,
            "minConfidenceToBuyLive": 0.55,
            "autoConfigAggressiveness": 3.0,
            "autoConfigEnabled": True,
        }
    )
    assert c["min_confidence_to_buy_paper"] == 0.4
    assert c["min_confidence_to_buy_live"] == 0.55
    assert c["auto_config_aggressiveness"] == 2.0
    assert c["auto_config_enabled"] is True


def test_effective_min_confidence_prefers_max_of_mode_and_legacy():
    ext = clamp_external_request_config(
        {"minConfidenceToBuyPaper": 0.3, "minTradeConfidence": 0.5}
    )
    assert effective_min_confidence_to_buy(ext, "SIM") == 0.5
    ext2 = clamp_external_request_config({"minTradeConfidence": 0.2})
    assert effective_min_confidence_to_buy(ext2, "LIVE") == 0.2


def test_auto_config_disabled_forces_wait():
    out = safe_external_decision(
        {
            **_bullish_body(),
            "config": {"autoConfigEnabled": False},
        }
    )
    assert out["signal"] == "WAIT"
    assert out["confidence"] == 0.0


def test_p_win_influences_output_confidence():
    base = _bullish_body()
    low = safe_external_decision({**base, "config": {"pWin": 0.02}})
    high = safe_external_decision({**base, "config": {"pWin": 0.98}})
    assert abs(float(low["confidence"]) - float(high["confidence"])) > 0.1


def test_predicted_regime_null_does_not_crash():
    out = safe_external_decision(
        {
            **_bullish_body(),
            "predictedRegime": None,
            "config": {"pWin": 0.5},
        }
    )
    assert out["signal"] in ("BUY", "SELL", "WAIT")
    assert 0.0 <= float(out["confidence"]) <= 1.0
    assert any("regime" in str(r).lower() for r in out["reasoning"])


def test_high_min_confidence_paper_blocks_or_lowers_signal():
    base = _bullish_body()
    relaxed = safe_external_decision(
        {
            **base,
            "executionMode": "PAPER",
            "config": {"minConfidenceToBuyPaper": 0.01},
        }
    )
    strict = safe_external_decision(
        {
            **base,
            "executionMode": "PAPER",
            "config": {"minConfidenceToBuyPaper": 0.999},
        }
    )
    if relaxed["signal"] in ("BUY", "SELL"):
        assert strict["signal"] == "WAIT"
