class RiskManager:
    def __init__(
        self,
        max_risk_per_trade=0.01,
        max_daily_loss=0.03,
        max_drawdown=0.10
    ):
        self.max_risk = max_risk_per_trade
        self.max_daily_loss = max_daily_loss
        self.max_drawdown = max_drawdown

        self.daily_pnl = 0
        self.peak_equity = 1.0

    def update_equity(self, equity):
        self.peak_equity = max(self.peak_equity, equity)
        dd = (self.peak_equity - equity) / self.peak_equity
        if dd > self.max_drawdown:
            raise RuntimeError("MAX DRAWDOWN HIT")

    def can_trade(self):
        return abs(self.daily_pnl) < self.max_daily_loss

    def position_size(self, equity):
        return equity * self.max_risk
