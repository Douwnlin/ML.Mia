"""POST /api/external/decision response shape: entryQuality, tradeGrade, positionSize always present."""

from __future__ import annotations

from core.decision_api_fields import default_api_quality_fields, merge_api_quality_fields
from core.external_decision import safe_external_decision
from core.external_decision_contract import MIA_EXTERNAL_DECISION_API_VERSION


def test_safe_external_decision_includes_quality_fields():
    out = safe_external_decision(
        {
            "symbol": "BTC-USD",
            "price": 50000.0,
            "indicators": {"rsi": 55.0, "macd": 0.01, "macdSignal": 0.0},
        }
    )
    for k in (
        "signal",
        "confidence",
        "pwin",
        "regime",
        "reasoning",
        "entryQuality",
        "tradeGrade",
        "positionSize",
        "tp",
        "sl",
        "metadata",
        "version",
    ):
        assert k in out
    assert isinstance(out["metadata"], dict)
    assert (
        "pwin" in out["metadata"]
        and "regime" in out["metadata"]
        and "config_used" in out["metadata"]
        and "strategy_agent" in out["metadata"]
    )
    assert out["signal"] in ("BUY", "SELL", "WAIT")
    assert isinstance(out["entryQuality"], (int, float))
    assert 0.0 <= float(out["entryQuality"]) <= 1.0
    assert isinstance(out["tradeGrade"], str)
    assert isinstance(out["positionSize"], (int, float))
    assert 0.0 <= float(out["positionSize"]) <= 1.0
    assert out["entryQuality"] is not None
    assert out["tradeGrade"] is not None
    assert out["positionSize"] is not None
    assert 0.0 <= float(out["tp"]) <= 0.5
    assert 0.001 <= float(out["sl"]) <= 0.35
    assert out["version"] == MIA_EXTERNAL_DECISION_API_VERSION


def test_merge_api_quality_fields_defaults():
    d = merge_api_quality_fields("ETH-USD", None)
    assert d == default_api_quality_fields()


def test_merge_api_quality_fields_from_slim_map():
    state = {
        "runtime_config": {
            "latest_ensemble_by_symbol_api": {
                "ETH-USD": {
                    "entry_quality": {
                        "entry_quality_score": 0.82,
                        "trade_grade": "A",
                        "position_size_pct_portfolio": 15.0,
                    },
                    "drawdown_stability": {},
                }
            }
        }
    }
    d = merge_api_quality_fields("ETH-USD", state)
    assert abs(float(d["entryQuality"]) - 0.82) < 1e-6
    assert d["tradeGrade"] == "A"
    assert abs(float(d["positionSize"]) - 0.15) < 1e-6
