from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from ..ohlcv import extract_series


MIN_CANDLES = 2


def _trend_direction_strength(candles: Sequence[object]) -> tuple[float, float]:
    closes = np.asarray(extract_series(candles, "close"), dtype=float)
    if closes.size < 2:
        return 0.0, 0.0
    delta = closes[-1] - closes[0]
    direction = float(np.sign(delta))
    strength = 0.0 if closes[0] == 0 else float(abs(delta / closes[0]))
    return direction, strength


def compute(candles: object) -> dict[str, float]:
    if isinstance(candles, Mapping):
        tf_list = list(candles.values())
    else:
        tf_list = [candles]

    directions = []
    strengths = []
    for tf_candles in tf_list:
        direction, strength = _trend_direction_strength(tf_candles)
        directions.append(direction)
        strengths.append(strength)

    directions_arr = np.asarray(directions, dtype=float)
    strengths_arr = np.asarray(strengths, dtype=float)
    total_strength = float(np.sum(strengths_arr))

    if total_strength == 0.0:
        alignment_score = 0.0
        alignment_confidence = 0.0
    else:
        weighted = float(np.sum(directions_arr * strengths_arr) / total_strength)
        alignment_score = float(np.clip(weighted, -1.0, 1.0))
        nonzero = float(np.mean(strengths_arr > 0))
        alignment_confidence = float(min(1.0, abs(alignment_score) * nonzero))

    return {
        "mtf_alignment_score": alignment_score,
        "mtf_alignment_confidence": alignment_confidence,
    }
