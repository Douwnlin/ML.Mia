"""
Market regime classification: TREND | RANGE | HIGH_VOL.

Uses volatility, trend strength, moving-average slope, and return z-score dispersion.
"""

from __future__ import annotations

from typing import Any, Literal

from core.runtime_health import traced

RegimeLabel = Literal["TREND", "RANGE", "HIGH_VOL"]


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


def _ma_slope(close: Any, fast: int = 20, slow: int = 50) -> float:
    try:
        s = close.astype(float)
        if len(s) < slow + 1:
            return 0.0
        ma_f = float(s.iloc[-fast:].mean())
        ma_s = float(s.iloc[-slow:].mean())
        if abs(ma_s) < 1e-12:
            return 0.0
        return (ma_f - ma_s) / abs(ma_s)
    except Exception:
        return 0.0


def _z_score_spread(close: Any, window: int = 20) -> float:
    """Dispersion of simple return z-scores over the window (mean |z|)."""
    try:
        s = close.astype(float)
        if len(s) < window + 2:
            return 0.0
        tail = s.iloc[-window - 1 :]
        rets = tail.pct_change().dropna()
        if len(rets) < 5:
            return 0.0
        mu = float(rets.mean())
        sig = float(rets.std()) or 1e-12
        z_last = abs(float((rets.iloc[-1] - mu) / sig))
        return z_last
    except Exception:
        return 0.0


@traced("regime_engine.classify")
def classify_regime(df: Any) -> dict[str, Any]:
    """
    Returns:
      regime: TREND | RANGE | HIGH_VOL
      confidence: 0..1 (how decisive the classification is)
    """
    if df is None or len(df) < 30:
        return {"regime": "TREND", "confidence": 0.35, "details": {"note": "short_history"}}

    latest = df.iloc[-1]
    vol = abs(float(latest.get("volatility", 0.0) or 0.0))
    ts = float(latest.get("trend_strength", 0.0) or 0.0)
    ts_abs = abs(ts)
    close = df["close"]
    slope = _ma_slope(close)
    slope_abs = abs(slope)
    z_spread = _z_score_spread(close)

    # Oscillation / mean-reversion proxy: weak trend + moderate z noise
    range_hint = ts_abs < 0.008 and z_spread < 1.15 and vol < 0.022
    trend_hint = ts_abs > 0.014 and slope_abs > 0.004 and vol <= 0.028
    high_vol = vol > 0.025 or z_spread > 2.0

    scores = {"TREND": 0.0, "RANGE": 0.0, "HIGH_VOL": 0.0}
    if high_vol:
        scores["HIGH_VOL"] += 0.55 + _clamp(vol / 0.06, 0.0, 0.35)
    if trend_hint and not high_vol:
        scores["TREND"] += 0.45 + _clamp(ts_abs * 18.0, 0.0, 0.35) + _clamp(slope_abs * 8.0, 0.0, 0.25)
    if range_hint and not high_vol:
        scores["RANGE"] += 0.4 + _clamp((0.022 - vol) * 10.0, 0.0, 0.3)
    if not trend_hint and not range_hint and not high_vol:
        scores["TREND"] += 0.25
        scores["RANGE"] += 0.2

    regime: RegimeLabel = max(scores, key=lambda k: scores[k])
    raw_conf = scores[regime]
    total = sum(scores.values()) or 1.0
    confidence = _clamp(raw_conf / total, 0.0, 1.0)
    confidence = _clamp(0.45 + 0.55 * confidence, 0.0, 1.0)

    return {
        "regime": regime,
        "confidence": round(confidence, 4),
        "details": {
            "volatility": vol,
            "trend_strength": ts,
            "ma_slope": slope,
            "z_score_dispersion": z_spread,
            "scores": scores,
        },
    }


def regime_momentum_bias(regime: str) -> float:
    """>1 prioritizes momentum / trend strategies in ensemble weighting."""
    r = str(regime or "").upper()
    if r == "TREND":
        return 1.18
    if r == "RANGE":
        return 0.88
    if r == "HIGH_VOL":
        return 0.92
    return 1.0


def regime_mr_bias(regime: str) -> float:
    """>1 prioritizes mean-reversion."""
    r = str(regime or "").upper()
    if r == "RANGE":
        return 1.2
    if r == "TREND":
        return 0.92
    if r == "HIGH_VOL":
        return 1.05
    return 1.0


def position_size_multiplier(regime: str) -> float:
    if str(regime or "").upper() == "HIGH_VOL":
        return 0.65
    return 1.0


def classify_regime_from_features(volatility: float, trend_strength: float, z_score: float) -> dict[str, Any]:
    """Lightweight regime for external / snapshot paths (no OHLCV frame)."""
    vol = abs(float(volatility))
    ts = abs(float(trend_strength))
    z = abs(float(z_score))
    scores = {"TREND": 0.0, "RANGE": 0.0, "HIGH_VOL": 0.0}
    if vol > 0.025 or z > 2.0:
        scores["HIGH_VOL"] += 0.55 + _clamp(vol / 0.08, 0.0, 0.35)
    range_hint = ts < 0.012 and z < 1.1 and vol < 0.022
    trend_hint = ts > 0.015 and vol <= 0.028
    if trend_hint and scores["HIGH_VOL"] < 0.35:
        scores["TREND"] += 0.45 + _clamp(ts * 12.0, 0.0, 0.35)
    if range_hint and scores["HIGH_VOL"] < 0.35:
        scores["RANGE"] += 0.42
    if sum(scores.values()) < 0.18:
        scores["TREND"] += 0.28
    regime: RegimeLabel = max(scores, key=lambda k: scores[k])
    tot = sum(scores.values()) or 1.0
    confidence = _clamp(0.42 + 0.58 * _clamp(scores[regime] / tot, 0.0, 1.0), 0.0, 1.0)
    return {"regime": regime, "confidence": round(confidence, 4), "details": scores}
