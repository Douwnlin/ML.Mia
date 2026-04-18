import numpy as np
from strategies.base import StrategySignal


class MeanReversionStrategy:
    def __init__(self, z_window=20, z_thresh=1.5):
        self.z_window = z_window
        self.z_thresh = z_thresh

    def generate(self, df):
        prices = df["close"]
        mean = prices.rolling(self.z_window).mean()
        std = prices.rolling(self.z_window).std()

        z = (prices.iloc[-1] - mean.iloc[-1]) / std.iloc[-1]

        # Long MR
        if z < -self.z_thresh:
            return StrategySignal("long", abs(z))

        # Short MR (ONLY in ranges)
        if z > self.z_thresh:
            return StrategySignal("short", abs(z))

        return StrategySignal()
