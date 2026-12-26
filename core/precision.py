"""
Per-asset quantity/price precision. Apply only at execution boundaries — never round capital targets upstream.

Default table matches common crypto USD pairs; unknown symbols fall back to 6 dp qty / 2 dp price.
"""

from __future__ import annotations

import math
from typing import Any

# quantity_precision, price_precision
_ASSET_PRECISION: dict[str, tuple[int, int]] = {
    "BTC-USD": (6, 2),
    "BTC/USD": (6, 2),
    "ETH-USD": (6, 2),
    "ETH/USD": (6, 2),
    "SOL-USD": (4, 4),
    "SOL/USD": (4, 4),
    "XRP-USD": (6, 4),
    "XRP/USD": (6, 4),
    "BNB-USD": (6, 2),
    "BNB/USD": (6, 2),
    "DEFAULT": (6, 2),
}


def normalize_symbol(symbol: str) -> str:
    s = str(symbol or "").strip().upper()
    return s.replace("/", "-")


def get_precision(symbol: str) -> tuple[int, int]:
    key = normalize_symbol(symbol)
    if key in _ASSET_PRECISION:
        return _ASSET_PRECISION[key]
    base = key.split("-")[0] if "-" in key else key.split("/")[0]
    guess = f"{base}-USD"
    if guess in _ASSET_PRECISION:
        return _ASSET_PRECISION[guess]
    return _ASSET_PRECISION["DEFAULT"]


def quantity_decimals(symbol: str) -> int:
    return int(get_precision(symbol)[0])


def price_decimals(symbol: str) -> int:
    return int(get_precision(symbol)[1])


def round_price(symbol: str, price: float) -> float:
    d = price_decimals(symbol)
    return round(float(price) + 0.0, d)


def floor_quantity(symbol: str, quantity: float) -> float:
    """Floor asset quantity to allowed decimals (conservative for BUY/SELL — never oversize sells via rounding up)."""
    q = float(quantity)
    if q <= 0.0 or not math.isfinite(q):
        return 0.0
    d = quantity_decimals(symbol)
    fac = 10.0**d
    return math.floor(q * fac + 1e-15) / fac


def cap_quantity(quantity: float, max_qty: float | None) -> float:
    if max_qty is None:
        return float(quantity)
    return min(float(quantity), max(0.0, float(max_qty)))


def normalize_order_quantity(
    symbol: str,
    raw_quantity: float,
    *,
    side: str,
    max_position_quantity: float | None = None,
) -> float:
    """
    Execution-boundary quantity: floor to precision, optionally cap at open position size (SELL/exit).
    """
    side_l = str(side or "").lower()
    q = max(0.0, float(raw_quantity))
    if max_position_quantity is not None:
        q = cap_quantity(q, max_position_quantity)
    q = floor_quantity(symbol, q)
    if side_l == "sell" and max_position_quantity is not None:
        q = min(q, floor_quantity(symbol, float(max_position_quantity)))
    return max(0.0, q)


def rescale_fee_proportional(fee_usd: float, raw_notional: float, effective_notional: float) -> float:
    """Scale fee when execution qty (and thus notional) was reduced vs pre-execution estimate."""
    f = max(0.0, float(fee_usd))
    raw = max(0.0, float(raw_notional))
    eff = max(0.0, float(effective_notional))
    if raw <= 1e-12:
        return f
    return f * (eff / raw)


def register_precision(symbol: str, quantity_precision: int, price_precision: int) -> None:
    """Runtime override (e.g. from exchange metadata)."""
    key = normalize_symbol(symbol)
    _ASSET_PRECISION[key] = (int(quantity_precision), int(price_precision))
