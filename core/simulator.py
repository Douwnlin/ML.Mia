from datetime import datetime
from core import state
from core.persistence import save_trade
from core.execution import apply_costs

def _infer_strategy(scenario, side):
    scenario_text = str(scenario or "")
    if "TREND" in scenario_text:
        return "TREND"
    if "RANGE" in scenario_text:
        return "MR"
    return "TREND" if side == "long" else "MR"


def open_position(price, side, scenario, strategy=None):
    if state.position is not None:
        return

    size = state.equity * state.config.max_position_pct

    entry_price, entry_fee = apply_costs(
        price,
        side,
        state.config.slippage,
        state.config.fee
    )

    strategy_name = strategy or _infer_strategy(scenario, side)
    state.position = {
        "entry_price": entry_price,
        "entry_fee": entry_fee,
        "side": side,
        "size": size,
        "scenario": scenario,
        "strategy": strategy_name,
        "timestamp": datetime.utcnow().isoformat()
    }


def close_position(price):
    if state.position is None:
        return

    pos = state.position

    exit_price, exit_fee = apply_costs(
        price,
        pos["side"],
        state.config.slippage,
        state.config.fee
    )
    pnl = (
        (exit_price - pos["entry_price"])
        if pos["side"] == "long"
        else (pos["entry_price"] - exit_price)
    ) * (pos["size"] / pos["entry_price"])
    pnl -= (pos.get("entry_fee", 0.0) + exit_fee)

    trade = {
        "timestamp": pos["timestamp"],
        "symbol": state.config.symbol,
        "scenario": pos["scenario"],
        "strategy": pos.get("strategy") or _infer_strategy(pos.get("scenario"), pos.get("side")),
        "side": pos["side"],
        "entry": pos["entry_price"],
        "exit": exit_price,
        "pnl": pnl
    }

    state.equity += pnl
    state.performance["equity"].append(state.equity)
    state.trades.append(trade)

    save_trade(trade)

    state.position = None


def update_drawdown(price):
    if state.position is None:
        return

    pos = state.position
    adverse_move = (
        price - pos["entry_price"]
        if pos["side"] == "short"
        else pos["entry_price"] - price
    )

    drawdown_pct = adverse_move / pos["entry_price"]

    if drawdown_pct > 0.01:  # 1% stop
        close_position(price)
