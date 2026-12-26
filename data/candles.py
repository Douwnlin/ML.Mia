import pandas as pd
from core.markets import is_fund
from execution.exchange import get_exchange


def load_ohlcv(
    symbol="BTC/USD",
    timeframe="1m",
    limit=500
):
    if is_fund(symbol):
        from data.fund_candles import load_fund_ohlcv

        return load_fund_ohlcv(symbol, timeframe, limit)
    exchange = get_exchange()
    ohlcv = exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)

    df = pd.DataFrame(
        ohlcv,
        columns=["timestamp", "open", "high", "low", "close", "volume"]
    )
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
    return df
