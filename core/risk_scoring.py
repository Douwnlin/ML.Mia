"""
Risk-weighted decision: reward vs volatility and drawdown, regime-aware.
"""

from __future__ import annotations

from typing import Any

from core.runtime_health import traced


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


@traced("risk_scoring.risk_weighted_decision")
def risk_weighted_decision(
    ensemble: dict[str, Any],
    *,
    expected_return: float | None = None,
    confidence: float | None = None,
    volatility: float,
    drawdown_risk: float,
    sharpe: float = 0.0,
    regime: str = "TREND",
    drawdown_delta: float = 0.0,
    buy_threshold: float = 0.2,
    sell_threshold: float = -0.2,
) -> dict[str, Any]:
    """
    risk_adjusted_score = (expected_return * confidence) / (volatility + drawdown_risk)
    Enhancements: HIGH_VOL and rising drawdown penalize the score.
    """
    out = dict(ensemble)
    exp_ret = float(expected_return if expected_return is not None else out.get("final_signal", 0.0) or 0.0)
    conf = float(confidence if confidence is not None else out.get("confidence", 0.0) or 0.0)
    conf = _clamp(conf, 0.0, 1.0)
    vol = max(abs(float(volatility)), 1e-6)
    ddr = max(abs(float(drawdown_risk)), 0.0)
    denom = vol + ddr + 2e-4

    numer = exp_ret * conf
    # Mild Sharpe tilt: positive Sharpe expands score slightly
    sharpe_adj = 1.0 + _clamp(float(sharpe), -2.0, 2.0) * 0.04
    score = (numer / denom) * sharpe_adj

    reg = str(regime or "TREND").upper()
    if reg == "HIGH_VOL":
        score *= 0.72
    if drawdown_delta > 0.001:
        score *= max(0.55, 1.0 - 2.2 * drawdown_delta)

    score = _clamp(score, -4.0, 4.0)

    if score > buy_threshold:
        action = "BUY"
    elif score < sell_threshold:
        action = "SELL"
    else:
        action = "WAIT"

    out["risk_adjusted_score"] = round(score, 5)
    out["action"] = action
    out["risk_context"] = {
        "volatility": vol,
        "drawdown_risk": ddr,
        "sharpe": float(sharpe),
        "regime": reg,
        "drawdown_delta": float(drawdown_delta),
        "thresholds": {"buy": buy_threshold, "sell": sell_threshold},
    }
    # Preserve directional signal from the ensemble; scale confidence by risk score magnitude.
    out["final_signal"] = _clamp(exp_ret, -1.0, 1.0)
    conf_scale = min(1.0, abs(score) / 1.8)
    out["confidence"] = _clamp((0.2 + 0.8 * conf_scale) * conf, 0.0, 1.0)
    return out
