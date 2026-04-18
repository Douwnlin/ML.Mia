"""
Strategy-style signals → { action, confidence, reasoning } with BUY | SELL | HOLD.
"""

from __future__ import annotations

import math
from typing import Any, Literal

Action = Literal["BUY", "SELL", "HOLD"]


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def mean_reversion_signal(z_score: float, *, entry: float = 2.0, exit_band: float = 0.5) -> dict[str, Any]:
    """
    Classic band: z < -entry -> BUY (oversold vs mean); z > +entry -> SELL; else HOLD.
    """
    z = float(z_score)
    reasons: list[str] = []
    if not math.isfinite(z):
        return {"action": "HOLD", "confidence": 0.0, "reasoning": ["MR: invalid z-score."]}
    if z < -entry:
        conf = _clamp01((-z - entry) / max(entry, 0.5))
        reasons.append(f"Mean reversion: z={z:.3f} < -{entry} (stretched below mean).")
        return {"action": "BUY", "confidence": conf, "reasoning": reasons}
    if z > entry:
        conf = _clamp01((z - entry) / max(entry, 0.5))
        reasons.append(f"Mean reversion: z={z:.3f} > +{entry} (stretched above mean).")
        return {"action": "SELL", "confidence": conf, "reasoning": reasons}
    reasons.append(f"Mean reversion: |z|={abs(z):.3f} inside neutral band (<{entry}).")
    return {"action": "HOLD", "confidence": _clamp01(1.0 - abs(z) / max(entry, 0.5)), "reasoning": reasons}


def momentum_signal(
    return_short: float,
    return_long: float,
    *,
    threshold: float = 0.001,
) -> dict[str, Any]:
    """Momentum: strong positive short vs long -> BUY; negative -> SELL."""
    rs = float(return_short)
    rl = float(return_long)
    if not all(math.isfinite(x) for x in (rs, rl)):
        return {"action": "HOLD", "confidence": 0.0, "reasoning": ["Momentum: non-finite returns."]}
    diff = rs - rl
    reasons: list[str] = [f"Momentum: r_short={rs:.6f}, r_long={rl:.6f}, diff={diff:.6f}."]
    if diff > threshold:
        return {"action": "BUY", "confidence": _clamp01(abs(diff) / (threshold * 5)), "reasoning": reasons}
    if diff < -threshold:
        return {"action": "SELL", "confidence": _clamp01(abs(diff) / (threshold * 5)), "reasoning": reasons}
    return {"action": "HOLD", "confidence": 0.35, "reasoning": reasons}


def volatility_regime_signal(
    vol_current: float,
    vol_baseline: float,
    breakout_up: bool,
    *,
    vol_spike_ratio: float = 1.35,
) -> dict[str, Any]:
    """
    Rising vol + upside breakout -> mild BUY; rising vol + no direction -> reduce confidence (HOLD).
    """
    vc = max(float(vol_current), 0.0)
    vb = max(float(vol_baseline), 1e-12)
    ratio = vc / vb
    reasons = [f"Vol regime: current={vc:.6f}, baseline={vb:.6f}, ratio={ratio:.3f}, breakout_up={breakout_up}."]
    if ratio >= vol_spike_ratio and breakout_up:
        return {"action": "BUY", "confidence": _clamp01((ratio - 1.0) / 2.0), "reasoning": reasons}
    if ratio >= vol_spike_ratio and not breakout_up:
        return {"action": "HOLD", "confidence": 0.4, "reasoning": reasons + ["Elevated vol without clear upside breakout."]}
    return {"action": "HOLD", "confidence": 0.25, "reasoning": reasons}


def combine_quant_signals(
    signals: list[dict[str, Any]],
    *,
    weights: list[float] | None = None,
) -> dict[str, Any]:
    """Weighted vote of BUY=+1, SELL=-1, HOLD=0 → action + confidence."""
    if not signals:
        return {"action": "HOLD", "confidence": 0.0, "reasoning": ["No quant signals combined."]}
    w = weights if weights and len(weights) == len(signals) else [1.0] * len(signals)
    score = 0.0
    tw = 0.0
    reasons: list[str] = []
    for sig, wt in zip(signals, w):
        act = str(sig.get("action", "HOLD")).upper()
        conf = _clamp01(float(sig.get("confidence", 0.0) or 0.0))
        v = wt * conf
        if act == "BUY":
            score += v
        elif act == "SELL":
            score -= v
        tw += abs(wt)
        for r in sig.get("reasoning") or []:
            if r not in reasons:
                reasons.append(str(r))
    if tw < 1e-12:
        return {"action": "HOLD", "confidence": 0.0, "reasoning": reasons}
    norm = score / tw
    if norm > 0.25:
        return {"action": "BUY", "confidence": _clamp01(abs(norm)), "reasoning": reasons[:12]}
    if norm < -0.25:
        return {"action": "SELL", "confidence": _clamp01(abs(norm)), "reasoning": reasons[:12]}
    return {"action": "HOLD", "confidence": _clamp01(1.0 - abs(norm)), "reasoning": reasons[:12]}
