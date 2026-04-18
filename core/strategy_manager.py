import pandas as pd


def get_strategy_performance(trades):
    df = pd.DataFrame(trades)

    if df.empty or "strategy" not in df.columns or "pnl" not in df.columns:
        return {}

    perf = df.groupby("strategy")["pnl"].mean().to_dict()
    return perf


def is_strategy_allowed(strategy, perf, threshold=-0.001):
    return perf.get(strategy, 0) > threshold
