from __future__ import annotations

import numpy as np

from .ohlcv import extract_series


LOOKAHEAD = 20
TREND_RETURN_PCT = 0.01
PULLBACK_PCT = 0.004
RANGE_PCT = 0.006
RANGE_RETURN_PCT = 0.003
VOL_EXPANSION_PCT = 0.02
REVERSAL_RETURN_PCT = 0.006


def label_scenarios(
    candles: list[object],
    lookahead: int = LOOKAHEAD,
) -> list[str | None]:
    """
    Label each candle using ONLY future behavior within a fixed window.
    Returns a list the same length as candles; last `lookahead` labels are None.
    """
    if lookahead < 1:
        raise ValueError("lookahead must be >= 1.")
    if len(candles) < lookahead + 1:
        raise ValueError("Not enough candles for labeling window.")

    highs = np.asarray(extract_series(candles, "high"), dtype=float)
    lows = np.asarray(extract_series(candles, "low"), dtype=float)
    closes = np.asarray(extract_series(candles, "close"), dtype=float)

    future_highs = np.lib.stride_tricks.sliding_window_view(highs[1:], lookahead)
    future_lows = np.lib.stride_tricks.sliding_window_view(lows[1:], lookahead)
    future_closes = np.lib.stride_tricks.sliding_window_view(closes[1:], lookahead)

    current_close = closes[: -lookahead]
    future_max_high = future_highs.max(axis=1)
    future_min_low = future_lows.min(axis=1)
    future_end_close = future_closes[:, -1]

    safe_close = np.where(current_close == 0, 1.0, current_close)
    future_return_pct = (future_end_close - current_close) / safe_close
    range_pct = (future_max_high - future_min_low) / safe_close

    bullish_adverse = (current_close - future_min_low) / safe_close
    bearish_adverse = (future_max_high - current_close) / safe_close
    trend_dir = np.sign(future_return_pct)
    adverse_pct = np.where(trend_dir >= 0, bullish_adverse, bearish_adverse)

    half_idx = max(1, lookahead // 2) - 1
    early_close = future_closes[:, half_idx]
    early_return_pct = (early_close - current_close) / safe_close

    trend_strength = np.abs(future_return_pct) >= TREND_RETURN_PCT
    pullback = adverse_pct >= PULLBACK_PCT
    range_rotation = (range_pct <= RANGE_PCT) & (
        np.abs(future_return_pct) <= RANGE_RETURN_PCT
    )
    volatility_expansion = range_pct >= VOL_EXPANSION_PCT
    reversal_risk = (
        (np.sign(early_return_pct) != 0)
        & (np.sign(early_return_pct) != np.sign(future_return_pct))
        & (np.abs(future_return_pct) >= REVERSAL_RETURN_PCT)
    )

    labels = np.full(current_close.shape, "range_rotation", dtype=object)
    labels[trend_strength & ~pullback] = "trend_continuation"
    labels[trend_strength & pullback] = "pullback_then_continue"
    labels[reversal_risk] = "reversal_risk"
    labels[volatility_expansion] = "volatility_expansion"
    labels[range_rotation] = "range_rotation"

    result = labels.tolist()
    result.extend([None] * lookahead)
    return result
