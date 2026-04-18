from strategies.trend import TrendStrategy
from strategies.mean_reversion import MeanReversionStrategy


class StrategySelector:
    def __init__(self):
        self.trend = TrendStrategy()
        self.mr = MeanReversionStrategy()

    def select(self, scenario, df):
        if "TREND" in scenario:
            return self.trend.generate(df)

        if "RANGE" in scenario:
            return self.mr.generate(df)

        return None
