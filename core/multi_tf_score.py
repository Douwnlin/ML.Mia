"""
Multi-TF scoring, alignment, and soft decision hints for integration with ensemble.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from core.multi_tf_features import MarketFeatures, MultiTFFeatures
from core.runtime_health import record_heartbeat, traced
from core.timeframe_weights import RegimeMode, get_timeframe_weights


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


def _norm_to_unit(x: float, scale: float = 1.0) -> float:
    """Map roughly unbounded feature to 0..1 via tanh."""
    import math

    return 0.5 + 0.5 * math.tanh(float(x) * scale)


def score_tf(f: MarketFeatures) -> float:
    """Scalar score ~0..1 from single-TF features (spec-shaped blend)."""
    rsi_term = 1.0 - abs(f.rsi - 50.0) / 50.0
    rsi_term = _clamp(rsi_term, 0.0, 1.0)
    m = _norm_to_unit(f.momentum, 80.0)
    t = _norm_to_unit(f.trend_strength, 80.0)
    # volume_spike: 1 = average; map to 0..1
    vs = _clamp((f.volume_spike - 0.5) / 2.5, 0.0, 1.0)
    return _clamp(m * 0.3 + t * 0.3 + rsi_term * 0.2 + vs * 0.2, 0.0, 1.0)


@traced("compute_score")
def compute_score(f: MultiTFFeatures) -> tuple[float, dict[str, float], RegimeMode]:
    weights, mode = get_timeframe_weights(f)
    s1 = score_tf(f.tf1m)
    s5 = score_tf(f.tf5m)
    s15 = score_tf(f.tf15m)
    combined = weights["tf1m"] * s1 + weights["tf5m"] * s5 + weights["tf15m"] * s15
    # Quant risk temper: extreme 5m RSI raises effective vol / uncertainty (quant/risk_models.json)
    rsi_ex = abs(float(f.tf5m.rsi) - 50.0) / 50.0
    combined = _clamp(combined * (1.0 - 0.12 * rsi_ex), 0.0, 1.0)
    return combined, weights, mode


def get_alignment(f: MultiTFFeatures) -> dict[str, bool]:
    up = f.tf1m.trend_strength > 0 and f.tf5m.trend_strength > 0
    down = f.tf1m.trend_strength < 0 and f.tf5m.trend_strength < 0
    return {"up": bool(up), "down": bool(down)}


TradeAction = Literal["BUY", "SELL", "WAIT"]


@dataclass
class MultiTFDecision:
    action: TradeAction
    confidence: float
    combined_score: float
    weights: dict[str, float]
    mode: RegimeMode
    alignment: dict[str, bool]

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "confidence": self.confidence,
            "combined_score": self.combined_score,
            "weights": dict(self.weights),
            "mode": self.mode,
            "alignment": dict(self.alignment),
        }


def decide(features: MultiTFFeatures) -> MultiTFDecision:
    combined, weights, mode = compute_score(features)
    align = get_alignment(features)
    if combined > 0.75 and align["up"]:
        out = MultiTFDecision("BUY", combined, combined, weights, mode, align)
    elif combined < 0.25 and align["down"]:
        out = MultiTFDecision("SELL", 1.0 - combined, combined, weights, mode, align)
    else:
        out = MultiTFDecision("WAIT", 0.0, combined, weights, mode, align)
    # Extra tick: @traced compute_score already records; refresh so long MTF loops stay within STALE_MS.
    record_heartbeat("compute_score", success=True, latency_ms=0.0)
    return out


@traced("apply_multi_tf_to_ensemble")
def apply_multi_tf_to_ensemble(ensemble: dict[str, Any], mtf: MultiTFDecision) -> dict[str, Any]:
    """
    Soft layer: nudge final_signal using multi-TF score; attenuate on structural misalignment.
    Does not replace ensemble — blends ~15–30% from MTF context.
    """
    out = dict(ensemble)
    fs = float(out.get("final_signal", 0.0) or 0.0)
    cs = float(mtf.combined_score)
    bias = (cs - 0.5) * 0.36
    align = mtf.alignment
    act = str(out.get("action", "WAIT")).upper()

    conflict = (act == "BUY" and align.get("down")) or (act == "SELL" and align.get("up"))
    if conflict:
        fs *= 0.82
        bias *= 0.45

    if not align.get("up") and not align.get("down"):
        bias *= 0.55

    fs = _clamp(fs + bias, -1.0, 1.0)
    out["final_signal"] = fs

    th = out.get("thresholds") or {}
    bt = float(th.get("buy_threshold", 0.18))
    st = float(th.get("sell_threshold", -0.14))
    if fs > bt:
        out["action"] = "BUY"
    elif fs < st:
        out["action"] = "SELL"
    else:
        out["action"] = "WAIT"

    out["multi_tf"] = {
        "combined_score": cs,
        "weights": mtf.weights,
        "mode": mtf.mode,
        "alignment": align,
        "hint_action": mtf.action,
        "hint_confidence": mtf.confidence,
    }
    return out
