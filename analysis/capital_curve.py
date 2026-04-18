from core.utils.rounding import round2


def get_capital_curve(
    equity_history: list[float],
    gain_history: list[float],
    base_capital: float,
    times: list[str | int] | None = None,
) -> list[dict]:
    data: list[dict] = []
    for idx in range(len(equity_history)):
        data.append(
            {
                "time": times[idx] if times and idx < len(times) else idx,
                "equity": round2(float(equity_history[idx])),
                "gain": round2(float(gain_history[idx])),
                "base": round2(float(base_capital)),
            }
        )
    return data


def build_capital_curve_from_trades(base_capital: float, trades: list[dict]) -> list[dict]:
    base_capital = round2(float(base_capital))
    equity_history: list[float] = [base_capital]
    gain_history: list[float] = [0.0]
    times: list[str | int] = [0]
    running_equity = base_capital

    for idx, trade in enumerate(trades, start=1):
        running_equity = round2(running_equity + float(trade.get("pnl", 0.0) or 0.0))
        equity_history.append(running_equity)
        gain_history.append(max(0.0, running_equity - float(base_capital)))
        times.append(trade.get("timestamp") or idx)

    return get_capital_curve(
        equity_history=equity_history,
        gain_history=gain_history,
        base_capital=base_capital,
        times=times,
    )
