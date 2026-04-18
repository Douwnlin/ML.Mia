import numpy as np


class MarketStateEngine:
    def __init__(self, vol_window=20, trend_window=50):
        self.vol_window = vol_window
        self.trend_window = trend_window

    def compute(self, df):
        returns = df["close"].pct_change()

        # Volatility (annualized-ish, relative)
        vol = returns.rolling(self.vol_window).std()

        # Trend strength (slope of price)
        ma = df["close"].rolling(self.trend_window).mean()
        trend_strength = (df["close"] - ma) / ma

        # Direction
        direction = np.sign(trend_strength)

        df["volatility"] = vol
        df["trend_strength"] = trend_strength
        df["trend_dir"] = direction

        return df
