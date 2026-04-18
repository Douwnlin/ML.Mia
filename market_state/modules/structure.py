from __future__ import annotations

import numpy as np

from ..ohlcv import extract_series


RECENT_WINDOW = 10
MIN_CANDLES = 2


def compute(candles: list[object]) -> dict[str, float]:
    closes = np.asarray(extract_series(candles, "close"), dtype=float)
    highs = np.asarray(extract_series(candles, "high"), dtype=float)
    lows = np.asarray(extract_series(candles, "low"), dtype=float)

    trend_change = closes[-1] - closes[0]
    trend_direction = float(np.sign(trend_change))
    trend_strength = 0.0 if closes[0] == 0 else float(trend_change / abs(closes[0]))

    diffs = np.diff(closes)
    if diffs.size == 0 or trend_direction == 0:
        trend_age = 0.0
    else:
        mismatch = np.where(diffs * trend_direction < 0)[0]
        last_mismatch = int(mismatch.max()) if mismatch.size else -1
        trend_age = float((closes.size - 1) - last_mismatch)

    range_width = float(np.max(highs) - np.min(lows))
    range_ref = closes[-1] if closes[-1] != 0 else np.max(highs)
    range_width_pct = 0.0 if range_ref == 0 else float((range_width / range_ref) * 100.0)

    recent_window = min(RECENT_WINDOW, closes.size)
    recent_std = float(np.std(closes[-recent_window:], ddof=0))
    long_std = float(np.std(closes, ddof=0))
    compression_ratio = 0.0 if long_std == 0 else float(recent_std / long_std)

    return {
        "structure_trend_direction": trend_direction,
        "structure_trend_strength": trend_strength,
        "structure_trend_age": trend_age,
        "structure_range_width_pct": range_width_pct,
        "structure_compression_ratio": compression_ratio,
    }
