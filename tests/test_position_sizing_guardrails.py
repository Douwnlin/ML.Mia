"""Tests for position sizing guardrails and stability UI helpers."""

from __future__ import annotations

from unittest.mock import patch

from core.position_sizing_guardrails import (
    build_sizing_ui_snapshot,
    merge_sizing_notes,
    stability_sizing_note,
)


def test_stability_note_when_low():
    assert "instability" in stability_sizing_note(0.5).lower()
    assert stability_sizing_note(0.85) == ""


def test_merge_sizing_notes_dedup_empty():
    assert merge_sizing_notes("", "a", "", "b") == "a; b"


def test_build_sizing_ui_snapshot():
    snap = build_sizing_ui_snapshot(
        entry_quality_snap={
            "entry_quality_score": 0.82,
            "entry_quality_pct": 82.0,
            "trade_grade": "A",
            "quality_size_multiplier": 0.82,
        },
        stability_01=0.75,
        equity=1000.0,
        size_usd=280.0,
        quality_mult=0.82,
    )
    assert snap["system_stability_pct"] == 75.0
    assert snap["position_size_pct_portfolio"] == 28.0
    assert "Quality:" in snap["sizing_summary_line"]
    assert "Stability:" in snap["sizing_summary_line"]


@patch("core.position_sizing_guardrails.get_weighted_stability_pct", return_value=30)
def test_get_system_stability_score_01(mock_pct):
    from core.position_sizing_guardrails import get_system_stability_score_01

    assert abs(get_system_stability_score_01() - 0.3) < 1e-9
