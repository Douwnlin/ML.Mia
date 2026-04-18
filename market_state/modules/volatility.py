from __future__ import annotations

import numpy as np

from ..ohlcv import extract_series


ATR_PERIOD = 14
RV_PERIOD = 20
RV_LONG_PERIOD = 60
MIN_CANDLES = max(ATR_PERIOD, RV_PERIOD, RV_LONG_PERIOD) + 1


def compute(candles: list[object]) -> dict[str, float]:
    highs = np.asarray(extract_series(candles, "high"), dtype=float)
    lows = np.asarray(extract_series(candles, "low"), dtype=float)
    closes = np.asarray(extract_series(candles, "close"), dtype=float)

    prev_closes = closes[:-1]
    tr_components = np.stack(
        [
            highs[1:] - lows[1:],
            np.abs(highs[1:] - prev_closes),
            np.abs(lows[1:] - prev_closes),
        ],
        axis=0,
    )
    true_ranges = np.max(tr_components, axis=0)
    atr = float(np.mean(true_ranges[-ATR_PERIOD:]))
    last_close = closes[-1]
    atr_pct = 0.0 if last_close == 0 else float((atr / last_close) * 100.0)

    log_returns = np.diff(np.log(np.where(closes == 0, 1.0, closes)))
    recent_returns = log_returns[-RV_PERIOD:]
    long_returns = log_returns[-RV_LONG_PERIOD:]
    realized_vol = float(np.std(recent_returns, ddof=0))
    long_vol = float(np.std(long_returns, ddof=0))

    if long_vol == 0:
        regime = 0.0
    else:
        ratio = realized_vol / long_vol
        if ratio < 0.8:
            regime = -1.0
        elif ratio > 1.2:
            regime = 1.0
        else:
            regime = 0.0

    return {
        "volatility_atr_pct": atr_pct,
        "volatility_realized": realized_vol,
        "volatility_regime": regime,
    }
