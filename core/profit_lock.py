class ProfitLockEngine:
    def __init__(self, base_capital: float):
        self.base_capital = float(base_capital)
        self.thresholds = [
            (0.05, 0.20),  # 5% -> lock 20%
            (0.10, 0.30),  # 10% -> lock 30%
            (0.20, 0.50),  # 20% -> lock 50%
        ]

    def reset_base(self, new_base: float) -> None:
        self.base_capital = float(new_base)

    def check_and_lock(
        self,
        total_equity: float,
        current_equity: float,
        gain_pot: float,
        triggered_levels: set[float],
    ) -> tuple[float, float, set[float], list[dict]]:
        if self.base_capital <= 0:
            return current_equity, gain_pot, triggered_levels, []

        gain_pct = (float(total_equity) - self.base_capital) / self.base_capital
        events: list[dict] = []
        next_equity = float(current_equity)
        next_gain_pot = float(gain_pot)
        next_triggered = set(float(x) for x in triggered_levels)

        for threshold, lock_ratio in self.thresholds:
            if gain_pct >= threshold and threshold not in next_triggered:
                profit = max(0.0, float(total_equity) - self.base_capital)
                lock_amount = max(0.0, profit * lock_ratio)
                if lock_amount <= 0:
                    next_triggered.add(threshold)
                    continue
                extracted = min(lock_amount, next_equity)
                if extracted <= 0:
                    continue
                next_equity -= extracted
                next_gain_pot += extracted
                next_triggered.add(threshold)
                events.append(
                    {
                        "threshold": float(threshold),
                        "lock_ratio": float(lock_ratio),
                        "amount": float(extracted),
                    }
                )

        return next_equity, next_gain_pot, next_triggered, events
