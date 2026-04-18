import pandas as pd

def performance_by_regime(trades: list[dict]):
    if not trades:
        return pd.DataFrame()

    df = pd.DataFrame(trades)

    return df.groupby("scenario").agg(
        trades=("pnl", "count"),
        total_pnl=("pnl", "sum"),
        win_rate=("pnl", lambda x: (x > 0).mean()),
        avg_pnl=("pnl", "mean")
    ).reset_index()
