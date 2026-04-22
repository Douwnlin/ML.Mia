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


def blended_grade_score(
    entry_quality: float,
    confidence: float,
    *,
    p_win: float | None = None,
) -> float:
    """
    Grade blend: entry quality, decision confidence, and P(win) when available.
    Weights: 0.4 EQ + 0.4 confidence + 0.2 p_win. If p_win is omitted, uses 0.5 (neutral).
    """
    pw = _clamp01(float(p_win)) if p_win is not None else 0.5
    return (
        0.4 * _clamp01(entry_quality)
        + 0.4 * _clamp01(confidence)
        + 0.2 * pw
    )


def trade_grade_from_blended_score(blended: float) -> str:
    """Letter grade from blended score — soft thresholds."""
    s = _clamp01(float(blended))
    if s >= 0.75:
        return "A+"
    if s >= 0.60:
        return "A"
    if s >= 0.45:
        return "B"
    return "C"


# Minimum confidence for C→B uplift (must stay aligned with product safety).
_MIN_CONFIDENCE_FOR_C_TO_B = 0.55
_MIN_ENTRY_QUALITY_FOR_C_TO_B = 0.25


def final_trade_grade(
    entry_quality: float,
    confidence: float,
    p_win: float | None = None,
) -> tuple[str, float]:
    """
    Blended grade (EQ + confidence + optional P(win)) plus conditional uplift:
    C → B when entry and confidence are both adequate.
    Returns (grade, blended_score).
    """
    eq = _clamp01(float(entry_quality))
    conf = _clamp01(float(confidence))
    pw = _clamp01(float(p_win)) if p_win is not None else None
    bs = blended_grade_score(eq, conf, p_win=pw)
    g = trade_grade_from_blended_score(bs)
    if g == "C" and eq >= _MIN_ENTRY_QUALITY_FOR_C_TO_B and conf >= _MIN_CONFIDENCE_FOR_C_TO_B:
        g = "B"
    return g, bs


def trade_grade_label(score: float) -> str:
    """Entry-only letter grade (same soft thresholds as blended mapping, on raw entry score)."""
    return trade_grade_from_blended_score(_clamp01(float(score)))


def quality_position_size_multiplier(
    score: float,
    runtime_config: dict[str, Any] | None,
    decision_confidence: float | None = None,
    p_win: float | None = None,
) -> tuple[float, str, str]:
    """
    Maps entry quality (and optional decision confidence / P(win)) to size multiplier and trade grade.
    When confidence is set, grade and sizing use the 0.4/0.4/0.2 blend; grade C → zero multiplier.
    When confidence is omitted, uses entry score only vs entry_quality_trade_floor.
    """
    rc = runtime_config or {}
    s_entry = _clamp01(float(score))
    floor = float(rc.get("entry_quality_trade_floor", 0.45))
    mode = str(rc.get("entry_quality_sizing_mode", "smooth")).lower()
    note = ""

    if decision_confidence is None:
        if s_entry < floor:
            return 0.0, "C", "Trade grade C — below minimum quality"
        grade = trade_grade_label(s_entry)
        s_for_mult = s_entry
    else:
        conf = _clamp01(float(decision_confidence))
        grade, _bs = final_trade_grade(s_entry, conf, p_win)
        if grade == "C":
            return 0.0, "C", "Trade grade C — blended entry quality + confidence below threshold"
        s_for_mult = blended_grade_score(s_entry, conf, p_win=p_win)

    if mode == "tier":
        aplus = float(rc.get("entry_quality_grade_aplus_min", 0.75))
        amin = float(rc.get("entry_quality_grade_a_min", 0.60))
        if s_for_mult >= aplus:
            mult = float(rc.get("entry_quality_tier_mult_aplus", 1.0))
        elif s_for_mult >= amin:
            mult = float(rc.get("entry_quality_tier_mult_a", 0.7))
        else:
            mult = float(rc.get("entry_quality_tier_mult_b", 0.3))
        if grade != "A+":
            note = "Reduced size due to lower confidence"
    else:
        mn = float(rc.get("entry_quality_smooth_min_mult", 0.2))
        mx = float(rc.get("entry_quality_smooth_max_mult", 1.0))
        mult = max(mn, min(mx, s_for_mult))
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
    decision_confidence: float | None = None,
    p_win: float | None = None,
    learning_mode: str | None = None,
    drawdown_at_entry: float = 0.0,
    system_stability: float = 0.5,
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

    p_resolved: float | None = p_win
    if p_resolved is None and learning_mode is not None:
        from core.agent_learning import normalize_learning_mode, predict_pwin_probability

        pred_reg: str | None = None
        if isinstance(forward_regime, dict):
            pr = forward_regime.get("predicted_regime")
            if pr is not None and str(pr).strip():
                pred_reg = str(pr).strip()
        if not pred_reg and mia_regime:
            pred_reg = str(mia_regime).strip()

        vol_proxy = max(0.0, min(1.0, abs(float(vol_bar)) * 6.0))
        p_resolved = predict_pwin_probability(
            mode=normalize_learning_mode(learning_mode),
            entry_quality=score,
            predicted_regime=pred_reg,
            strategy=str(strategy),
            volatility_proxy=vol_proxy,
            drawdown_proxy=max(0.0, min(1.0, float(drawdown_at_entry))),
            stability_proxy=max(0.0, min(1.0, float(system_stability))),
        )

    p_eff = float(p_resolved) if p_resolved is not None else 0.5
    snap["p_win"] = round(p_eff, 6)

    mult, grade, note = quality_position_size_multiplier(score, rc, decision_confidence, p_resolved)
    snap["trade_grade"] = grade
    if decision_confidence is not None:
        _, bs = final_trade_grade(score, float(decision_confidence), p_resolved)
        snap["grade_blend_score"] = round(bs, 6)
    snap["quality_size_multiplier"] = float(mult)
    snap["entry_quality_pct"] = round(score * 100.0, 1)
    snap["quality_sizing_note"] = note
    snap["entry_quality_sizing_mode"] = str(rc.get("entry_quality_sizing_mode", "smooth")).lower()
    return snap
