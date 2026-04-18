from datetime import datetime, timezone, timedelta
from collections import defaultdict

class StrategyGuard:
    def __init__(self, pnl_threshold=-0.5, min_trades=10, cooldown_minutes=180):
        self.pnl_threshold = pnl_threshold
        self.min_trades = min_trades
        self.cooldown = timedelta(minutes=cooldown_minutes)
        self.disabled_until = {}  # strategy -> datetime

    def is_enabled(self, strategy_name):
        until = self.disabled_until.get(strategy_name)
        if until is None:
            return True
        return datetime.now(timezone.utc) >= until

    def evaluate(self, trades):
        """
        trades must include "strategy" and "pnl"
        """
        now = datetime.now(timezone.utc)
        pnl = defaultdict(float)
        cnt = defaultdict(int)

        for t in trades[-500:]:
            s = t.get("strategy", "UNKNOWN")
            pnl[s] += float(t.get("pnl", 0.0))
            cnt[s] += 1

        for s in pnl:
            if cnt[s] >= self.min_trades and pnl[s] <= self.pnl_threshold:
                self.disabled_until[s] = now + self.cooldown

    def status(self):
        return {k: v.isoformat() for k, v in self.disabled_until.items()}
