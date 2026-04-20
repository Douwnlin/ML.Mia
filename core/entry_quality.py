"""
Entry Quality Score: combines microstructure bounce, regime/strategy fit, and volatility regime.
Used to filter for top-tier long entries when `entry_quality_enabled` is True.
"""

from __future__ import annotations

import math
from typing import Any

from core.multi_tf_features import MultiTFFeatures
from core.reentry_gate import compute_bounce_confidence


def _clamp01(x: float) -> float:
    if not math.isfinite(x):
        return 0.0
    return float(max(0.0, min(1.0, x)))


def volatility_quality_score(
    vol_bar: float,
    vol_engine: float,
    *,
    dead_below: float = 0.006,
    high_above: float = 0.038,
) -> float:
    """
    Prefer actionable but not chaotic volatility. Penalize dead markets and extreme noise.
    vol_bar: execution-timeframe volatility from feature row (aligned with regime_engine scale).
    vol_engine: realized vol from VolatilityEngine (log-return std).
    """
    v = max(float(vol_bar or 0.0), float(vol_engine or 0.0), 1e-12)
    if v < dead_below:
        return _clamp01(0.35 + 0.65 * (v / dead_below))
    if v <= 0.012:
        return 1.0
    if v <= 0.028:
        return _clamp01(1.0 - (v - 0.012) / 0.016 * 0.12)
    if v <= high_above:
        return _clamp01(0.88 - (v - 0.028) / (high_above - 0.028) * 0.48)
    return _clamp01(max(0.12, 0.4 - (v - high_above) * 4.0))


def regime_alignment_score(
    strategy: str,
    mia_regime: str,
    regime_confidence: float,
    scenario: str,
    forward_regime: dict[str, Any] | None,
) -> float:
    """How well the chosen strategy and scenario match classified + predicted regime."""
    st = str(strategy or "TREND").upper()
    reg = str(mia_regime or "TREND").upper()
    sc = str(scenario or "").upper()
    rc = _clamp01(float(regime_confidence or 0.0))

    if st == "TREND" and reg == "TREND":
        base = 0.9
    elif st == "MR" and reg == "RANGE":
        base = 0.9
    elif st == "TREND" and reg == "RANGE":
        base = 0.52
    elif st == "MR" and reg == "TREND":
        base = 0.55
    elif reg == "HIGH_VOL":
        base = 0.42
    else:
        base = 0.62

    if "MR" in sc or "MEAN" in sc or "RANGE" in sc:
        base += 0.07 if reg == "RANGE" else -0.04
    elif "TREND" in sc:
        base += 0.06 if reg == "TREND" else -0.03

    base = _clamp01(base)
    out = 0.62 * base + 0.38 * rc

    fr = forward_regime if isinstance(forward_regime, dict) else None
    if fr:
        pr = str(fr.get("predicted_regime") or "").upper()
        pc = float(fr.get("confidence") or 0.0)
        if pr and pr == reg and pc > 0.45:
            out = min(1.0, out + 0.05 + 0.06 * _clamp01(pc))
        elif pr and pr != reg and pc > 0.55:
            out = max(0.0, out - 0.06 * _clamp01(pc))

    return _clamp01(out)


def compute_entry_quality(
    *,
    feats: MultiTFFeatures | None,
    raw: dict[str, Any] | None,
    strategy: str,
    mia_regime: str,
    regime_confidence: float,
    scenario: str,
    forward_regime: dict[str, Any] | None,
    vol_bar: float,
    vol_engine: float,
    weights: tuple[float, float, float],
) -> dict[str, Any]:
    """
    Combined score in [0, 1] with diagnostic components.
    weights: (bounce, regime, volatility) — normalized if sum != 1.
    """
    wb, wr, wv = float(weights[0]), float(weights[1]), float(weights[2])
    s = wb + wr + wv
    if s > 1e-12:
        wb, wr, wv = wb / s, wr / s, wv / s
    else:
        wb, wr, wv = 1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0

    bounce = _clamp01(compute_bounce_confidence(feats, raw if isinstance(raw, dict) else None))
    reg_s = regime_alignment_score(
        strategy, mia_regime, regime_confidence, scenario, forward_regime
    )
    vol_s = volatility_quality_score(vol_bar, vol_engine)

    score = wb * bounce + wr * reg_s + wv * vol_s
    return {
        "entry_quality_score": _clamp01(score),
        "entry_quality_bounce": bounce,
        "entry_quality_regime": reg_s,
        "entry_quality_volatility": vol_s,
        "entry_quality_weights": {"bounce": wb, "regime": wr, "volatility": wv},
    }


def trade_grade_label(score: float) -> str:
    s = _clamp01(float(score))
    if s >= 0.85:
        return "A+"
    if s >= 0.70:
        return "A"
    if s >= 0.60:
        return "B"
    return "C"


def quality_position_size_multiplier(score: float, runtime_config: dict[str, Any] | None) -> tuple[float, str, str]:
    """
    Maps EntryQualityScore to position size multiplier and display grade.
    Returns (multiplier, trade_grade, sizing_note). Multiplier 0 for grade C (reject before sizing).
    """
    rc = runtime_config or {}
    s = _clamp01(float(score))
    floor = float(rc.get("entry_quality_trade_floor", 0.60))
    if s < floor:
        return 0.0, "C", "Trade grade C — below minimum quality"

    grade = trade_grade_label(s)
    mode = str(rc.get("entry_quality_sizing_mode", "smooth")).lower()
    note = ""

    if mode == "tier":
        aplus = float(rc.get("entry_quality_grade_aplus_min", 0.85))
        amin = float(rc.get("entry_quality_grade_a_min", 0.70))
        if s >= aplus:
            mult = float(rc.get("entry_quality_tier_mult_aplus", 1.0))
        elif s >= amin:
            mult = float(rc.get("entry_quality_tier_mult_a", 0.7))
        else:
            mult = float(rc.get("entry_quality_tier_mult_b", 0.3))
        if grade != "A+":
            note = "Reduced size due to lower confidence"
    else:
        mn = float(rc.get("entry_quality_smooth_min_mult", 0.2))
        mx = float(rc.get("entry_quality_smooth_max_mult", 1.0))
        mult = max(mn, min(mx, s))
        if mult < mx - 1e-9:
            note = "Reduced size due to lower confidence"

    mult = float(max(0.0, min(1.0, mult)))
    return mult, grade, note


def entry_quality_snapshot(
    runtime_config: dict[str, Any] | None,
    *,
    feats: MultiTFFeatures | None,
    raw: dict[str, Any] | None,
    strategy: str,
    mia_regime: str,
    regime_confidence: float,
    scenario: str,
    forward_regime: dict[str, Any] | None,
    vol_bar: float,
    vol_engine: float,
) -> dict[str, Any]:
    rc = runtime_config or {}
    w = (
        float(rc.get("entry_quality_w_bounce", 0.4)),
        float(rc.get("entry_quality_w_regime", 0.35)),
        float(rc.get("entry_quality_w_volatility", 0.25)),
    )
    snap = compute_entry_quality(
        feats=feats,
        raw=raw,
        strategy=strategy,
        mia_regime=mia_regime,
        regime_confidence=regime_confidence,
        scenario=scenario,
        forward_regime=forward_regime,
        vol_bar=vol_bar,
        vol_engine=vol_engine,
        weights=w,
    )
    score = float(snap.get("entry_quality_score", 0.0) or 0.0)
    mult, grade, note = quality_position_size_multiplier(score, rc)
    snap["trade_grade"] = grade
    snap["quality_size_multiplier"] = float(mult)
    snap["entry_quality_pct"] = round(score * 100.0, 1)
    snap["quality_sizing_note"] = note
    snap["entry_quality_sizing_mode"] = str(rc.get("entry_quality_sizing_mode", "smooth")).lower()
    return snap
