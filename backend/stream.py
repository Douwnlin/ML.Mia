import asyncio
from datetime import datetime, timezone

from core.persistence import load_sim_state
from execution.exchange import get_exchange

from backend.ws import broadcast


def _exchange_symbol(symbol: str) -> str:
    return symbol.replace("-", "/")


def _target_symbol() -> str:
    state = load_sim_state()
    symbol = str(state.get("symbol") or "BTC-USD")
    return _exchange_symbol(symbol)


async def stream_prices(interval_seconds: float = 1.0) -> None:
    exchange = get_exchange()
    fallback_symbol = "BTC/USD"
    while True:
        symbol = _target_symbol()
        ticker = None
        used_symbol = symbol
        try:
            ticker = await asyncio.to_thread(exchange.fetch_ticker, symbol)
        except Exception:
            used_symbol = fallback_symbol
            try:
                ticker = await asyncio.to_thread(exchange.fetch_ticker, fallback_symbol)
            except Exception:
                ticker = None

        if ticker:
            last_price = ticker.get("last")
            if last_price is not None:
                payload = {
                    "type": "price",
                    "symbol": used_symbol,
                    "price": float(last_price),
                    "time": int(ticker.get("timestamp") or datetime.now(timezone.utc).timestamp() * 1000),
                }
                await broadcast(payload)
        await asyncio.sleep(interval_seconds)
