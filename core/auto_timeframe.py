"""Resolve execution candle interval from recent 1m action when mode is *auto*."""

from __future__ import annotations

import pandas as pd


def resolve_auto_timeframe(df_1m: pd.DataFrame) -> str:
    """
    Pick 1m / 5m / 15m from recent 1m closes: higher short-term volatility → faster bars
    (more reactive); calmer tape → slower bars (less noise).
    """
    if df_1m is None or len(df_1m) < 30:
        return "5m"
    closes = df_1m["close"].astype(float).tail(120)
    rets = closes.pct_change().dropna()
    if len(rets) < 10:
        return "5m"
    v = float(rets.std())
    # Empirical 1m return std bands on majors (tune if needed)
    if v >= 0.00085:
        return "1m"
    if v >= 0.0004:
        return "5m"
    return "15m"
