from __future__ import annotations

from core.external_decision_contract import (
    MIA_EXTERNAL_DECISION_API_VERSION,
    external_directional_confident,
    format_safe_fallback_reason,
    resolve_external_tp_sl_for_api,
    validate_external_decision,
)


def test_validate_maps_hold_to_wait():
    d = validate_external_decision(
        {
            "signal": "HOLD",
            "confidence": 0.5,
            "entryQuality": 0.1,
            "tradeGrade": "B",
            "positionSize": 0.2,
            "tp": 0.03,
            "sl": 0.015,
            "reasoning": ["x"],
            "version": MIA_EXTERNAL_DECISION_API_VERSION,
        }
    )
    assert d["signal"] == "WAIT"
    assert "metadata" in d and "pwin" in d["metadata"]


def test_validate_fills_missing_and_clamps_grade():
    d = validate_external_decision({"signal": "BUY", "confidence": 2.0, "reasoning": []})
    assert d["signal"] == "BUY"
    assert d["confidence"] == 1.0
    assert d["tradeGrade"] == "C"
    assert d["entryQuality"] == 0.0
    assert len(d["reasoning"]) >= 1
    assert d["version"] == MIA_EXTERNAL_DECISION_API_VERSION
    assert "metadata" in d


def test_format_safe_fallback_reason_idempotent():
    a = format_safe_fallback_reason("bad input")
    assert a.startswith("safe fallback:")
    b = format_safe_fallback_reason(a)
    assert a == b


def test_external_directional_confident_and_tpsl_defer():
    assert not external_directional_confident("WAIT", 1.0)
    assert not external_directional_confident("HOLD", 1.0)
    assert not external_directional_confident("BUY", 0.05)
    assert external_directional_confident("BUY", 0.12)
    assert not external_directional_confident("BUY", 0.119999)

    tp, sl, full = resolve_external_tp_sl_for_api(
        None, None, trade_grade="C", signal="WAIT", confidence=0.0
    )
    assert tp == 0.0
    assert full is False
    assert 0.001 <= sl <= 0.35
