import ccxt, os

exchange = ccxt.coinbase({
    "apiKey": os.getenv("API_KEY"),
    "secret": os.getenv("API_SECRET"),
})

markets = exchange.load_markets()
print("Markets loaded:", len(markets))

ohlcv = exchange.fetch_ohlcv("BTC/USD", timeframe="1h", limit=10)
print("Candles:", len(ohlcv))
