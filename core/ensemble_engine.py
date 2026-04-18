from dataclasses import dataclass

from core.runtime_health import traced


@dataclass
class StandardSignal:
    strategy: str
    signal: float
    confidence: float
    performance_weight: float = 1.0


def _clamp(v: float, lo: float, hi: float) -> float:
    return float(max(lo, min(hi, float(v))))


def _regime_boost(scenario_name: str, strategy: str, market_regime: str | None) -> float:
    s = str(strategy or "").upper()
    m = str(market_regime or "").upper()
    scen = str(scenario_name or "").upper()
    if m == "HIGH_VOL" and ("VOL" in s or "VOLATILITY" in s):
        return 1.2
    if m == "TREND" and any(x in s for x in ("MOMENTUM", "BREAKOUT", "TREND")):
        return 1.2
    if m == "RANGE" and any(x in s for x in ("MR", "MEAN", "REVERSION")):
        return 1.2
    if "TREND" in scen and any(x in s for x in ("TREND", "MOMENTUM", "BREAKOUT")):
        return 1.2
    if "RANGE" in scen and ("MR" in s or "MEAN_REVERSION" in s or "MEAN" in s):
        return 1.2
    return 1.0


def standardize_signal(strategy_name: str, side: str | None, confidence: float) -> StandardSignal:
    c = _clamp(abs(float(confidence or 0.0)), 0.0, 1.0)
    side_norm = str(side or "").lower()
    if side_norm == "long":
        sig = c
    elif side_norm == "short":
        sig = -c
    else:
        sig = 0.0
    return StandardSignal(strategy=str(strategy_name or "").upper(), signal=_clamp(sig, -1.0, 1.0), confidence=c)


@traced("ensemble_engine.combine")
def combine(
    signals: list[StandardSignal],
    scenario: str,
    calibration: dict | None = None,
    market_regime: str | None = None,
) -> dict:
    # Live sim applies core.risk_scoring.risk_weighted_decision after meta + multi-TF (see pipeline.sim_runner).
    if not signals:
        return {"final_signal": 0.0, "confidence": 0.0, "action": "WAIT", "disagreement": False, "dominant_strategy": "TREND"}

    scenario_name = str(scenario or "").upper()
    tuning = calibration or {}
    buy_threshold = _clamp(float(tuning.get("buy_threshold", 0.18)), 0.05, 0.6)
    sell_threshold = _clamp(float(tuning.get("sell_threshold", -0.14)), -0.6, -0.05)
    disagreement_threshold = _clamp(float(tuning.get("disagreement_threshold", 1.85)), 0.5, 2.0)
    weighted_sum = 0.0
    total_weight = 0.0
    values = []
    contributions = []
    for s in signals:
        regime_boost = _regime_boost(scenario_name, s.strategy, market_regime)
        w = max(0.0, float(s.confidence) * float(s.performance_weight) * regime_boost)
        contrib = float(s.signal) * w
        weighted_sum += contrib
        total_weight += w
        values.append(float(s.signal))
        contributions.append((s.strategy, contrib))

    disagreement = (max(values) - min(values)) > disagreement_threshold if len(values) > 1 else False
    final_signal = 0.0 if total_weight <= 0 else float(weighted_sum / total_weight)
    if disagreement:
        final_signal *= 0.55
    final_signal = _clamp(final_signal, -1.0, 1.0)
    conf = _clamp(abs(final_signal), 0.0, 1.0)
    if final_signal > buy_threshold:
        action = "BUY"
    elif final_signal < sell_threshold:
        action = "SELL"
    else:
        action = "WAIT"
    dominant_strategy = "TREND"
    if contributions:
        dominant_strategy = max(contributions, key=lambda x: abs(x[1]))[0]
    return {
        "final_signal": final_signal,
        "confidence": conf,
        "action": action,
        "disagreement": disagreement,
        "dominant_strategy": dominant_strategy,
        "thresholds": {
            "buy_threshold": buy_threshold,
            "sell_threshold": sell_threshold,
            "disagreement_threshold": disagreement_threshold,
        },
    }
