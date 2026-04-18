from strategies.trend import TrendStrategy
from strategies.mean_reversion import MeanReversionStrategy


class StrategySelector:
    def __init__(self):
        self.trend = TrendStrategy()
        self.mr = MeanReversionStrategy()
        self._strategies = {
            "TREND": self.trend,
            "TREND_STRATEGY": self.trend,
            "MR": self.mr,
            "MR_STRATEGY": self.mr,
            "MEAN_REVERSION": self.mr,
            "MEAN_REVERSION_STRATEGY": self.mr,
        }

    def select_by_name(self, strategy_name, df):
        key = str(strategy_name or "").upper()
        impl = self._strategies.get(key)
        if impl is None:
            return None
        return impl.generate(df)

    def select(self, scenario, df):
        if "TREND" in scenario:
            return self.trend.generate(df)

        if "RANGE" in scenario:
            return self.mr.generate(df)

        return None
