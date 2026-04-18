def explain_trade(features, scenario, strategy, confidence, filters):
    explanation = {
        "scenario": scenario,
        "strategy": strategy,
        "confidence": round(float(confidence or 0.0), 2),
        "reasons": [],
        "blocked_by": [],
    }

    if scenario == "TREND":
        explanation["reasons"].append("Market trending")
    elif scenario == "RANGE":
        explanation["reasons"].append("Market ranging")
    else:
        explanation["reasons"].append("Scenario uncertain")

    if float(confidence or 0.0) > 0.7:
        explanation["reasons"].append("High model confidence")

    if features.get("ema_trend") == "up":
        explanation["reasons"].append("EMA confirms uptrend")
    elif features.get("ema_trend") == "down":
        explanation["reasons"].append("EMA confirms downtrend")

    if filters.get("correlation_block"):
        explanation["blocked_by"].append("High correlation")
    if filters.get("risk_block"):
        explanation["blocked_by"].append("Risk limit reached")

    return explanation
