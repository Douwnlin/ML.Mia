"""
Forward-looking regime estimate from feature dynamics (anticipatory, not only current label).
"""

from __future__ import annotations

import math
from typing import Any

from core.runtime_health import traced


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


def _safe_series(df: Any, col: str) -> Any:
    try:
        if df is None or col not in df.columns or len(df) < 30:
            return None
        return df[col].astype(float)
    except Exception:
        return None


@traced("regime_predictor.predict")
def predict_forward_regime(df: Any, features: dict[str, float] | None = None) -> dict[str, Any]:
    """
    Outputs predicted NEXT regime bias + confidence using deltas / acceleration proxies.
    """
    fv = features or {}
    reasoning: list[str] = []

    if df is None or len(df) < 40:
        return {
            "predicted_regime": "TREND",
            "confidence": 0.35,
            "details": {"note": "short_history"},
            "reasoning": ["insufficient history → weak default TREND"],
        }

    close = df["close"].astype(float)
    rets = close.pct_change().dropna()
    if len(rets) < 20:
        return {
            "predicted_regime": "TREND",
            "confidence": 0.35,
            "details": {},
            "reasoning": ["short returns window"],
        }

    vol_short = float(rets.iloc[-8:].std() or 1e-8)
    vol_long = float(rets.iloc[-35:-8].std() or 1e-8)
    delta_vol = (vol_short - vol_long) / max(vol_long, 1e-8)
    reasoning.append(f"delta_vol={delta_vol:.3f}")

    ts = _safe_series(df, "trend_strength")
    if ts is not None and len(ts) >= 15:
        d_mom = float(ts.iloc[-1] - ts.iloc[-6])
        accel = float((ts.iloc[-1] - ts.iloc[-3]) - (ts.iloc[-4] - ts.iloc[-7]))
    else:
        mom_feat = float(fv.get("momentum", 0.0) or 0.0)
        d_mom = mom_feat * 0.08
        accel = mom_feat * 0.02
    reasoning.append(f"delta_momentum≈{d_mom:.4f}, accel≈{accel:.4f}")

    sma20 = close.rolling(20).mean()
    sma50 = close.rolling(50).mean() if len(close) >= 55 else sma20
    slope_now = float(sma20.iloc[-1] - sma20.iloc[-6]) / max(abs(float(close.iloc[-1])), 1e-9)
    slope_prev = float(sma20.iloc[-8] - sma20.iloc[-14]) / max(abs(float(close.iloc[-8])), 1e-9)
    slope_change = slope_now - slope_prev
    reasoning.append(f"ma_slope_change={slope_change:.5f}")

    osc = float(close.iloc[-1] - close.iloc[-20:].mean()) / max(float(close.iloc[-20:].std() or 1e-9), 1e-9)
    vol_cluster = 1.0 if delta_vol > 0.35 and vol_short > vol_long * 1.15 else 0.0
    reasoning.append(f"osc_z={osc:.2f}, vol_cluster={vol_cluster}")

    scores = {"TREND": 0.0, "RANGE": 0.0, "HIGH_VOL": 0.0}

    if delta_vol > 0.42 or vol_cluster > 0.5 or vol_short > vol_long * 1.35:
        scores["HIGH_VOL"] += 0.55 + _clamp(delta_vol * 0.35, 0.0, 0.35)
    if d_mom > 0.004 and slope_change > 0.0 and delta_vol < 0.55:
        scores["TREND"] += 0.48 + _clamp(d_mom * 12.0, 0.0, 0.32) + _clamp(accel * 25.0, 0.0, 0.2)
    if delta_vol < -0.08 and abs(osc) < 1.0 and abs(d_mom) < 0.006:
        scores["RANGE"] += 0.45 + _clamp((-delta_vol) * 0.5, 0.0, 0.25)
    if abs(osc) > 1.2 and delta_vol < 0.25:
        scores["RANGE"] += 0.18

    if sum(scores.values()) < 0.25:
        scores["TREND"] += 0.3

    label = max(scores, key=lambda k: scores[k])
    tot = sum(scores.values()) or 1.0
    confidence = _clamp(0.38 + 0.62 * (scores[label] / tot), 0.0, 1.0)

    return {
        "predicted_regime": label,
        "confidence": round(confidence, 4),
        "details": {
            "delta_volatility": round(delta_vol, 4),
            "delta_momentum": round(d_mom, 5),
            "trend_acceleration": round(accel, 5),
            "ma_slope_change": round(slope_change, 6),
            "volatility_clustering": vol_cluster,
            "oscillation_z": round(osc, 4),
            "scores": scores,
        },
        "reasoning": reasoning,
    }
