"""Last trade price from Coinbase (ccxt) — aligns with chart and bot symbol format."""

from __future__ import annotations

import ccxt


def _exchange() -> ccxt.coinbase:
    return ccxt.coinbase({"enableRateLimit": True})


def get_last_price(symbol: str) -> float:
    """
    symbol: BTC-USD or BTC/USD (ccxt unified).
    """
    ex = _exchange()
    sym = symbol.replace("-", "/") if "-" in symbol else symbol
    ticker = ex.fetch_ticker(sym)
    last = ticker.get("last") or ticker.get("close")
    if last is None:
        raise ValueError(f"No last price for {sym}")
    return float(last)
