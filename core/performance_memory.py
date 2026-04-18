from collections import defaultdict
import pandas as pd


class PerformanceMemory:

    def __init__(self, decay=0.95):
        self.decay = decay
        self.memory = defaultdict(lambda: {"score": 0.0, "trades": 0})
        self._processed_count = 0

    def update(self, trades):
        df = pd.DataFrame(trades)
        if df.empty:
            return

        # Handle resets where history is cleared.
        if len(df) < self._processed_count:
            self.memory = defaultdict(lambda: {"score": 0.0, "trades": 0})
            self._processed_count = 0

        if self._processed_count >= len(df):
            return

        new_rows = df.iloc[self._processed_count:]
        for _, row in new_rows.iterrows():
            symbol = row.get("symbol")
            strategy = row.get("strategy")
            scenario = row.get("scenario")
            if symbol is None or strategy is None or scenario is None:
                continue

            key = (symbol, strategy, scenario)
            pnl = float(row.get("pnl", 0.0))
            prev = self.memory[key]["score"]
            new_score = (prev * self.decay) + pnl
            self.memory[key]["score"] = new_score
            self.memory[key]["trades"] += 1

        self._processed_count = len(df)

    def get_score(self, symbol, strategy, scenario):
        key = (symbol, strategy, scenario)
        return self.memory[key]["score"]

    def get_weight(self, symbol, strategy, scenario):
        score = self.get_score(symbol, strategy, scenario)
        weight = 1 / (1 + abs(score)) if score < 0 else 1 + score
        return max(0.2, min(weight, 2.0))
