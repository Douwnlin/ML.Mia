from __future__ import annotations

import math
from typing import Iterable, Mapping, Sequence


OHLCV_KEYS = ("open", "high", "low", "close", "volume")


def _get_value(candle: object, key: str) -> float:
    if isinstance(candle, Mapping):
        value = candle.get(key)
    else:
        value = getattr(candle, key, None)

    if value is None:
        raise ValueError(f"Missing '{key}' in candle: {candle!r}")

    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"Non-numeric '{key}' in candle: {value!r}")

    if not math.isfinite(value):
        raise ValueError(f"Non-finite '{key}' in candle: {value!r}")

    return float(value)


def extract_series(candles: Sequence[object], key: str) -> list[float]:
    return [_get_value(candle, key) for candle in candles]


def validate_candles(candles: Sequence[object], min_candles: int) -> None:
    if not isinstance(candles, Sequence):
        raise ValueError("Candles must be a sequence.")

    if min_candles < 1:
        raise ValueError("min_candles must be >= 1.")

    if len(candles) < min_candles:
        raise ValueError(
            f"Not enough candles: {len(candles)} provided, "
            f"{min_candles} required."
        )

    for candle in candles:
        for key in OHLCV_KEYS:
            _get_value(candle, key)


def aggregate_candles(candles: Sequence[object], factor: int) -> list[dict[str, float]]:
    if factor < 1:
        raise ValueError("factor must be >= 1.")

    aggregated: list[dict[str, float]] = []
    usable = len(candles) - (len(candles) % factor)
    for idx in range(0, usable, factor):
        window = candles[idx : idx + factor]
        open_price = _get_value(window[0], "open")
        close_price = _get_value(window[-1], "close")
        high_price = max(_get_value(candle, "high") for candle in window)
        low_price = min(_get_value(candle, "low") for candle in window)
        volume = sum(_get_value(candle, "volume") for candle in window)

        aggregated.append(
            {
                "open": open_price,
                "high": high_price,
                "low": low_price,
                "close": close_price,
                "volume": volume,
            }
        )

    return aggregated
