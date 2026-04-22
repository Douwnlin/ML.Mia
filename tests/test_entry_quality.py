"""Tests for Entry Quality Score."""

from __future__ import annotations

import pandas as pd

from core.entry_quality import (
    blended_grade_score,
    compute_entry_quality,
    entry_quality_snapshot,
    final_trade_grade,
    quality_position_size_multiplier,
    regime_alignment_score,
    trade_grade_label,
    volatility_quality_score,
)
from core.multi_tf_features import MarketFeatures, MultiTFFeatures


def _feats() -> MultiTFFeatures:
    return MultiTFFeatures(
        tf1m=MarketFeatures(0.02, 0.02, 0.01, 45.0, 1.2),
        tf5m=MarketFeatures(0.01, 0.015, 0.01, 48.0, 1.05),
        tf15m=MarketFeatures(0.005, 0.008, 0.01, 50.0, 1.0),
    )


def _raw() -> dict:
    n = 60
    c = [100.0 + i * 0.05 for i in range(n)]
    df = pd.DataFrame(
        {"open": c, "high": [x * 1.002 for x in c], "low": [x * 0.998 for x in c], "close": c, "volume": [1.0] * n}
    )
    return {"1m": df, "5m": df, "15m": df}


def test_volatility_sweet_spot_high_score():
    assert volatility_quality_score(0.015, 0.016) >= 0.85


def test_volatility_dead_market_lower():
    assert volatility_quality_score(0.002, 0.002) < volatility_quality_score(0.015, 0.016)


def test_regime_trend_trend_high():
    s = regime_alignment_score("TREND", "TREND", 0.8, "TREND_UP", None)
    assert s >= 0.75


def test_regime_mr_range_high():
    s = regime_alignment_score("MR", "RANGE", 0.75, "MR", None)
    assert s >= 0.75


def test_combined_in_range():
    out = compute_entry_quality(
        feats=_feats(),
        raw=_raw(),
        strategy="TREND",
        mia_regime="TREND",
        regime_confidence=0.8,
        scenario="TREND",
        forward_regime={"predicted_regime": "TREND", "confidence": 0.6},
        vol_bar=0.014,
        vol_engine=0.015,
        weights=(0.4, 0.35, 0.25),
    )
    assert 0.0 <= out["entry_quality_score"] <= 1.0
    assert out["entry_quality_bounce"] > 0.2


def test_snapshot_uses_runtime_weights():
    rc = {
        "entry_quality_trade_floor": 0.45,
        "entry_quality_w_bounce": 0.5,
        "entry_quality_w_regime": 0.25,
        "entry_quality_w_volatility": 0.25,
    }
    out = entry_quality_snapshot(
        rc,
        feats=_feats(),
        raw=_raw(),
        strategy="TREND",
        mia_regime="TREND",
        regime_confidence=0.9,
        scenario="TREND",
        forward_regime=None,
        vol_bar=0.02,
        vol_engine=0.02,
        decision_confidence=0.85,
    )
    w = out["entry_quality_weights"]
    assert abs(w["bounce"] - 0.5) < 1e-6
    assert out["trade_grade"] in ("A+", "A", "B")
    assert "quality_size_multiplier" in out
    assert "p_win" in out
    assert 0.0 <= float(out["p_win"]) <= 1.0


def test_snapshot_resolves_pwin_when_learning_mode_set():
    rc = {
        "entry_quality_trade_floor": 0.45,
        "entry_quality_w_bounce": 0.5,
        "entry_quality_w_regime": 0.25,
        "entry_quality_w_volatility": 0.25,
    }
    out = entry_quality_snapshot(
        rc,
        feats=_feats(),
        raw=_raw(),
        strategy="TREND",
        mia_regime="TREND",
        regime_confidence=0.9,
        scenario="TREND",
        forward_regime=None,
        vol_bar=0.02,
        vol_engine=0.02,
        decision_confidence=0.7,
        learning_mode="SIM",
        drawdown_at_entry=0.05,
        system_stability=0.85,
    )
    assert "p_win" in out
    assert 0.0 <= float(out["p_win"]) <= 1.0


def test_trade_grade_labels():
    assert trade_grade_label(0.9) == "A+"
    assert trade_grade_label(0.75) == "A+"
    assert trade_grade_label(0.65) == "A"
    assert trade_grade_label(0.50) == "B"
    assert trade_grade_label(0.40) == "C"


def test_blended_score_and_c_to_b_upgrade():
    # 0.4*0.3 + 0.4*0.55 + 0.2*0.5 (neutral p_win) = 0.44
    assert blended_grade_score(0.3, 0.55) < 0.45
    g, bs = final_trade_grade(0.3, 0.55)
    assert g == "B"
    assert abs(bs - 0.44) < 1e-9
    g2, _ = final_trade_grade(0.3, 0.50)
    assert g2 == "C"


def test_blended_includes_pwin():
    low_pw = blended_grade_score(0.3, 0.5, p_win=0.35)
    high_pw = blended_grade_score(0.3, 0.5, p_win=0.85)
    assert high_pw > low_pw
    g_hi, _ = final_trade_grade(0.3, 0.48, p_win=0.92)
    g_lo, _ = final_trade_grade(0.3, 0.48, p_win=0.25)
    assert g_hi == "B" and g_lo == "C"


def test_smooth_sizing_scales_with_score():
    rc = {"entry_quality_trade_floor": 0.45, "entry_quality_sizing_mode": "smooth"}
    m82, g82, _ = quality_position_size_multiplier(0.82, rc)
    m65, g65, _ = quality_position_size_multiplier(0.65, rc)
    assert m82 > m65
    assert g82 == "A+"
    assert g65 == "A"


def test_tier_sizing_aplus_largest():
    rc = {
        "entry_quality_trade_floor": 0.45,
        "entry_quality_sizing_mode": "tier",
        "entry_quality_tier_mult_aplus": 1.0,
        "entry_quality_tier_mult_a": 0.7,
        "entry_quality_tier_mult_b": 0.3,
    }
    m_hi, _, _ = quality_position_size_multiplier(0.9, rc)
    m_mid, _, _ = quality_position_size_multiplier(0.70, rc)
    m_lo, _, _ = quality_position_size_multiplier(0.50, rc)
    assert m_hi == 1.0
    assert m_mid == 0.7
    assert m_lo == 0.3


def test_grade_c_zero_multiplier():
    rc = {"entry_quality_trade_floor": 0.45}
    m, g, _ = quality_position_size_multiplier(0.40, rc)
    assert m == 0.0
    assert g == "C"


def test_blended_sizing_nonzero_when_entry_weak_but_confidence_strong():
    rc = {"entry_quality_trade_floor": 0.45, "entry_quality_sizing_mode": "smooth"}
    m, g, _ = quality_position_size_multiplier(0.40, rc, decision_confidence=0.72)
    assert g == "B"
    assert m > 0.0
