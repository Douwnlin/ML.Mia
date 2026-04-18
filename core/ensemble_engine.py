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
def combine(signals: list[StandardSignal], scenario: str, calibration: dict | None = None) -> dict:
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
        regime_boost = 1.0
        if "TREND" in scenario_name and "TREND" in s.strategy:
            regime_boost = 1.2
        elif "RANGE" in scenario_name and ("MR" in s.strategy or "MEAN_REVERSION" in s.strategy):
            regime_boost = 1.2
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
