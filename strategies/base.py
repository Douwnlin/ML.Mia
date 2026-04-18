class StrategySignal:
    def __init__(self, side=None, confidence=0.0):
        self.side = side      # "long", "short", or None
        self.confidence = confidence


class BaseStrategy:
    def generate(self, df):
        raise NotImplementedError
