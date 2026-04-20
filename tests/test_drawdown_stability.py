"""Drawdown → stability mapping, modes, and EMA smoothing."""

from __future__ import annotations

from core.drawdown_stability import (
    drawdown_sizing_mode,
    drawdown_sizing_note,
    smooth_drawdown_stability,
    stability_from_drawdown,
)


def test_stability_curve():
    assert stability_from_drawdown(0.0) == 1.0
    assert abs(stability_from_drawdown(0.05) - 0.8) < 1e-9
    assert abs(stability_from_drawdown(0.10) - 0.6) < 1e-9
    assert abs(stability_from_drawdown(0.15) - 0.4) < 1e-9
    assert stability_from_drawdown(0.20) == 0.2
    assert stability_from_drawdown(0.50) == 0.2


def test_sizing_mode_thresholds():
    assert drawdown_sizing_mode(0.10) == "NORMAL"
    assert drawdown_sizing_mode(0.15) == "DEFENSIVE"
    assert drawdown_sizing_mode(0.20) == "PROTECTION"
    assert drawdown_sizing_mode(0.25) == "PROTECTION"


def test_ema_smoothing_recovers_gradually():
    s1 = smooth_drawdown_stability(0.6, None, alpha=0.25)
    s2 = smooth_drawdown_stability(1.0, s1, alpha=0.25)
    assert s2 > s1
    assert s2 < 1.0


def test_drawdown_note_when_elevated_dd():
    assert "drawdown" in drawdown_sizing_note(0.08, 0.9).lower()


def test_drawdown_note_clear_at_flat():
    assert drawdown_sizing_note(0.0, 1.0) == ""
