from strategies.base import StrategySignal


class TrendStrategy:
    def generate(self, df):
        latest = df.iloc[-1]

        if latest["trend_strength"] > 0.01:
            return StrategySignal("long", abs(latest["trend_strength"]))
        if latest["trend_strength"] < -0.01:
            return StrategySignal("short", abs(latest["trend_strength"]))

        return StrategySignal()
