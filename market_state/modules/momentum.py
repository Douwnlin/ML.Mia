from __future__ import annotations

import numpy as np

from ..ohlcv import extract_series


ROC_PERIOD = 5
RSI_PERIOD = 14
MIN_CANDLES = max(ROC_PERIOD + 1, RSI_PERIOD + 1, 3)


def compute(candles: list[object]) -> dict[str, float]:
    closes = np.asarray(extract_series(candles, "close"), dtype=float)

    roc_base = closes[-1 - ROC_PERIOD]
    rate_of_change = 0.0 if roc_base == 0 else float((closes[-1] - roc_base) / roc_base)

    deltas = np.diff(closes)
    gains = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)
    avg_gain = gains[-RSI_PERIOD:].mean()
    avg_loss = losses[-RSI_PERIOD:].mean()
    if avg_loss == 0:
        rsi = 100.0
    else:
        rs = avg_gain / avg_loss
        rsi = float(100.0 - (100.0 / (1.0 + rs)))

    momentum_acceleration = float(closes[-1] - 2 * closes[-2] + closes[-3])

    return {
        "momentum_rate_of_change": rate_of_change,
        "momentum_rsi": rsi,
        "momentum_acceleration": momentum_acceleration,
    }
