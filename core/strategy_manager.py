from datetime import datetime, timedelta, timezone

import pandas as pd


def get_strategy_performance(trades, *, min_trades=1, window_days=None):
    """
    Mean PnL per strategy. With `min_trades` / `window_days`, strategies with too little recent
    evidence are left out, which `is_strategy_allowed` treats as allowed.
    """
    df = pd.DataFrame(trades)

    if df.empty or "strategy" not in df.columns or "pnl" not in df.columns:
        return {}

    if window_days is not None and "timestamp" in df.columns:
        cutoff = datetime.now(timezone.utc) - timedelta(days=float(window_days))
        ts = pd.to_datetime(df["timestamp"], utc=True, errors="coerce", format="ISO8601")
        df = df[ts >= cutoff]

    grouped = df.groupby("strategy")["pnl"]
    perf = grouped.mean()[grouped.count() >= int(min_trades)].to_dict()
    return perf


def is_strategy_allowed(strategy, perf, threshold=-0.001):
    return perf.get(strategy, 0) > threshold
