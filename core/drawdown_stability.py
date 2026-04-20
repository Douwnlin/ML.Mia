"""
Drawdown → stability mapping and risk mode labels for adaptive position sizing.
"""

from __future__ import annotations

import math


def stability_from_drawdown(drawdown: float) -> float:
    """
    Smooth mapping: higher drawdown → lower stability.
    drawdown: peak-to-trough fraction in [0, 1] (e.g. 0.1 = 10%).
    Returns stability in [0.2, 1.0].
    """
    d = max(0.0, float(drawdown))
    if not math.isfinite(d):
        return 1.0
    return float(max(0.2, min(1.0, 1.0 - d * 4.0)))


def drawdown_sizing_mode(
    drawdown: float,
    *,
    defensive_threshold: float = 0.15,
    protection_threshold: float = 0.20,
) -> str:
    """NORMAL | DEFENSIVE | PROTECTION for UI and gating."""
    d = max(0.0, float(drawdown))
    if not math.isfinite(d):
        return "NORMAL"
    pt = float(protection_threshold)
    dt = float(defensive_threshold)
    if pt <= dt:
        pt = dt + 0.01
    if d >= pt:
        return "PROTECTION"
    if d >= dt:
        return "DEFENSIVE"
    return "NORMAL"


def smooth_drawdown_stability(
    instantaneous: float,
    prev_smoothed: float | None,
    *,
    alpha: float = 0.25,
) -> float:
    """EMA toward instantaneous; caps in [0.2, 1.0]. Slower recovery when alpha is small."""
    inst = float(max(0.2, min(1.0, float(instantaneous))))
    if not math.isfinite(inst):
        inst = 1.0
    a = max(0.05, min(0.95, float(alpha)))
    if prev_smoothed is None or not math.isfinite(float(prev_smoothed)):
        return inst
    prev = float(max(0.2, min(1.0, float(prev_smoothed))))
    out = a * inst + (1.0 - a) * prev
    return float(max(0.2, min(1.0, out)))


def drawdown_sizing_note(
    drawdown: float,
    smoothed_stability: float,
    *,
    eps: float = 1e-6,
) -> str:
    if float(smoothed_stability) < 1.0 - eps or float(drawdown) > eps:
        return "Reduced size due to drawdown"
    return ""
