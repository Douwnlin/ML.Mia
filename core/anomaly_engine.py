def detect_anomalies(state: dict) -> list[dict]:
    alerts: list[dict] = []

    time_since_trade = float(state.get("time_since_trade", 0.0) or 0.0)
    trade_count = int(state.get("trade_count", 0) or 0)
    pnl_change = float(state.get("pnl_change", 0.0) or 0.0)
    data_feed_ok = bool(state.get("data_feed_ok", True))

    if time_since_trade > 3600:
        alerts.append({"message": "No trades for 1h", "level": "WARNING", "meta": {"time_since_trade": time_since_trade}})
    if trade_count > 15:
        alerts.append({"message": "Too many trades", "level": "WARNING", "meta": {"trade_count": trade_count}})
    if pnl_change < -200:
        alerts.append({"message": "Sudden loss spike", "level": "CRITICAL", "meta": {"pnl_change": pnl_change}})
    if not data_feed_ok:
        alerts.append({"message": "Data feed missing", "level": "ERROR", "meta": {"data_feed_ok": False}})

    return alerts
