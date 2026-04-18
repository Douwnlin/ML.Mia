from __future__ import annotations

from collections import defaultdict

import numpy as np


def compute_performance_metrics(logs: list[dict[str, object]]) -> dict[str, object]:
    if not logs:
        return {
            "sharpe": 0.0,
            "max_drawdown": 0.0,
            "win_rate": 0.0,
            "by_scenario": {},
        }

    pnls = np.array([float(item.get("pnl", 0.0)) for item in logs], dtype=float)
    equities = np.array([float(item.get("equity", 0.0)) for item in logs], dtype=float)
    prev_equities = np.concatenate(([equities[0]], equities[:-1]))
    returns = np.divide(
        pnls,
        np.where(prev_equities == 0, 1.0, prev_equities),
    )

    sharpe = 0.0
    if returns.size > 1 and np.std(returns, ddof=0) != 0:
        sharpe = float(np.sqrt(returns.size) * np.mean(returns) / np.std(returns, ddof=0))

    running_peak = np.maximum.accumulate(equities)
    drawdowns = np.where(running_peak == 0, 0.0, (running_peak - equities) / running_peak)
    max_drawdown = float(np.max(drawdowns)) if drawdowns.size else 0.0

    win_rate = float(np.mean(pnls > 0)) if pnls.size else 0.0

    by_scenario: dict[str, dict[str, float]] = {}
    grouped: dict[str, list[int]] = defaultdict(list)
    for idx, entry in enumerate(logs):
        grouped[str(entry.get("scenario"))].append(idx)

    for scenario, indices in grouped.items():
        scenario_pnls = pnls[indices]
        scenario_returns = returns[indices]
        scenario_sharpe = 0.0
        if scenario_returns.size > 1 and np.std(scenario_returns, ddof=0) != 0:
            scenario_sharpe = float(
                np.sqrt(scenario_returns.size)
                * np.mean(scenario_returns)
                / np.std(scenario_returns, ddof=0)
            )
        by_scenario[scenario] = {
            "count": float(len(indices)),
            "avg_pnl": float(np.mean(scenario_pnls)) if scenario_pnls.size else 0.0,
            "win_rate": float(np.mean(scenario_pnls > 0))
            if scenario_pnls.size
            else 0.0,
            "sharpe": scenario_sharpe,
        }

    return {
        "sharpe": sharpe,
        "max_drawdown": max_drawdown,
        "win_rate": win_rate,
        "by_scenario": by_scenario,
    }
