from __future__ import annotations

from core.external_decision_contract import (
    MIA_EXTERNAL_DECISION_API_VERSION,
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


def test_validate_fills_missing_and_clamps_grade():
    d = validate_external_decision({"signal": "BUY", "confidence": 2.0, "reasoning": []})
    assert d["signal"] == "BUY"
    assert d["confidence"] == 1.0
    assert d["tradeGrade"] == "C"
    assert d["entryQuality"] == 0.0
    assert len(d["reasoning"]) >= 1
    assert d["version"] == MIA_EXTERNAL_DECISION_API_VERSION
