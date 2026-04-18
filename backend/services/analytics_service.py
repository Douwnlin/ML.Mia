"""Aggregate trade analytics for dashboard / meta-learning feedback."""

from __future__ import annotations

import statistics
from typing import Any

from core.persistence import load_sim_trades


def compute_trade_metrics(trades: list[dict]) -> dict[str, Any]:
    if not trades:
        return {
            "pnl": 0.0,
            "win_rate": 0.0,
            "avg_win": 0.0,
            "avg_loss": 0.0,
            "sharpe": 0.0,
            "max_drawdown": 0.0,
            "trades": 0,
            "by_strategy": {},
        }
    pnls = [float(t.get("pnl", 0) or 0) for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    total_pnl = float(sum(pnls))
    win_rate = float(len(wins) / len(pnls)) if pnls else 0.0
    avg_win = float(sum(wins) / len(wins)) if wins else 0.0
    avg_loss = float(sum(losses) / len(losses)) if losses else 0.0

    if len(pnls) > 1:
        stdev = statistics.pstdev(pnls)
        mu = statistics.mean(pnls)
        sharpe = float(mu / stdev) if stdev > 1e-12 else 0.0
    else:
        sharpe = 0.0

    eq = 0.0
    peak = 0.0
    max_dd = 0.0
    for p in pnls:
        eq += p
        peak = max(peak, eq)
        max_dd = max(max_dd, peak - eq)

    by_strategy: dict[str, dict[str, float]] = {}
    for t in trades:
        st = str(t.get("strategy") or "UNKNOWN")
        p = float(t.get("pnl", 0) or 0)
        if st not in by_strategy:
            by_strategy[st] = {"trades": 0, "pnl": 0.0, "wins": 0}
        by_strategy[st]["trades"] += 1
        by_strategy[st]["pnl"] += p
        if p > 0:
            by_strategy[st]["wins"] += 1
    for st, row in by_strategy.items():
        n = max(1, int(row["trades"]))
        row["win_rate"] = float(row["wins"]) / n

    return {
        "pnl": total_pnl,
        "win_rate": win_rate,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "sharpe": sharpe,
        "max_drawdown": float(max_dd),
        "trades": len(trades),
        "by_strategy": by_strategy,
    }


def get_analytics_snapshot(limit: int = 2000) -> dict[str, Any]:
    trades = load_sim_trades(limit=limit)
    metrics = compute_trade_metrics(trades)
    return {"metrics": metrics, "recent_trades": trades[-50:]}
