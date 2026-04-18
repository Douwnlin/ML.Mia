import time

from core.runtime_health import traced_method


class CooldownEngine:
    def __init__(self, per_symbol_cooldown_sec: int = 300, loss_streak_limit: int = 3, streak_cooldown_sec: int = 900):
        self.last_trade_time: dict[str, float] = {}
        self.loss_streak = 0
        self.per_symbol_cooldown_sec = int(per_symbol_cooldown_sec)
        self.loss_streak_limit = int(loss_streak_limit)
        self.streak_cooldown_sec = int(streak_cooldown_sec)
        self.global_cooldown_until = 0.0

    def update_trade(self, symbol: str, pnl: float) -> None:
        now = time.time()
        self.last_trade_time[str(symbol)] = now
        if float(pnl) < 0:
            self.loss_streak += 1
        else:
            self.loss_streak = 0
        if self.loss_streak >= self.loss_streak_limit:
            self.global_cooldown_until = max(self.global_cooldown_until, now + self.streak_cooldown_sec)

    @traced_method("CooldownEngine.is_on_cooldown")
    def is_on_cooldown(self, symbol: str) -> tuple[bool, int, str]:
        now = time.time()
        if self.global_cooldown_until > now:
            remaining = int(self.global_cooldown_until - now)
            return True, max(0, remaining), f"Loss streak cooldown ({self.loss_streak})"
        last_ts = self.last_trade_time.get(str(symbol))
        if last_ts is not None:
            elapsed = now - last_ts
            if elapsed < self.per_symbol_cooldown_sec:
                remaining = int(self.per_symbol_cooldown_sec - elapsed)
                return True, max(0, remaining), "Per-symbol cooldown"
        return False, 0, ""
