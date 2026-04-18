import numpy as np
import pandas as pd


def compute_metrics(trades, equity_curve):
    df = pd.DataFrame(trades)

    if df.empty:
        return {}

    pnl = df["pnl"].astype(float)

    total_pnl = float(pnl.sum())
    win_rate = float((pnl > 0).mean())

    entry_col = "entry" if "entry" in df.columns else "entry_price"
    entry = pd.to_numeric(df.get(entry_col), errors="coerce").replace(0, np.nan)
    returns = (pnl / entry).replace([np.inf, -np.inf], np.nan).dropna()
    if returns.empty:
        sharpe = 0.0
    else:
        sharpe = float(returns.mean() / (returns.std() + 1e-9) * np.sqrt(252))

    equity = pd.Series(equity_curve, dtype=float)
    if equity.empty:
        max_dd = 0.0
    else:
        peak = equity.cummax()
        drawdown = (equity - peak) / peak.replace(0, np.nan)
        max_dd = float(drawdown.min()) if not drawdown.dropna().empty else 0.0

    return {
        "total_pnl": total_pnl,
        "win_rate": win_rate,
        "sharpe": sharpe,
        "max_drawdown": max_dd,
    }
