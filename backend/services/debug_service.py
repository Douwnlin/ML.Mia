from backend.services.decision_service import build_latest_decision
from core.persistence import load_orders, load_sim_state, load_sim_trades


def export_state() -> dict:
    state = load_sim_state()
    trades = load_sim_trades(limit=2000)
    orders = load_orders(limit=200)
    decision = build_latest_decision()

    open_orders = [
        order
        for order in orders
        if str(order.get("status", "")).upper() not in {"FILLED", "CLOSED", "FAILED", "FAILED_FINAL", "CANCELED"}
    ]
    positions = [
        {
            "symbol": str(order.get("symbol", "")),
            "side": str(order.get("side", "")),
            "status": str(order.get("status", "")),
            "filled_price": float(order.get("filled_price") or 0.0),
            "timestamp": str(order.get("timestamp", "")),
        }
        for order in open_orders
    ]

    symbols = state.get("symbols", []) or [state.get("symbol", "BTC-USD")]
    allocations = {}
    if symbols:
        equal_weight = round(1.0 / len(symbols), 4)
        allocations = {str(symbol): equal_weight for symbol in symbols}

    return {
        "equity": float(state.get("equity", 0.0) or 0.0),
        "positions": positions,
        "open_trades": open_orders,
        "scenario": str(decision.get("scenario", "UNKNOWN")),
        "risk_mode": str(state.get("brain_mode", "OFF")),
        "drawdown": float(state.get("drawdown", 0.0) or 0.0),
        "allocations": allocations,
        "volatility": state.get("volatility_snapshot", {}) or {},
        "recent_trades": trades[-10:],
        "selected_assets": symbols,
    }
