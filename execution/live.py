import ccxt
import os

exchange = ccxt.coinbase({
    "apiKey": os.getenv("COINBASE_API_KEY"),
    "secret": os.getenv("COINBASE_API_SECRET"),
})

def place_order(symbol, side, size):
    return exchange.create_market_order(
        symbol.replace("-", "/"),
        side,
        size
    )
