def check_performance(equity: float, peak: float, pnl: float) -> list[dict]:
    alerts: list[dict] = []
    safe_peak = max(float(peak or 0.0), 1e-12)
    drawdown = (float(equity) - safe_peak) / safe_peak

    if float(pnl) > 100:
        alerts.append({"message": "Strong profit day", "level": "TRADE", "meta": {"pnl": float(pnl)}})
    if drawdown < -0.20:
        alerts.append({"message": "Drawdown exceeded -20%", "level": "WARNING", "meta": {"drawdown": drawdown}})
    elif drawdown < -0.10:
        alerts.append({"message": "Drawdown exceeded -10%", "level": "WARNING", "meta": {"drawdown": drawdown}})

    return alerts
