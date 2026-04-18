class KillSwitch:
    def __init__(self, max_drawdown=0.10, max_daily_loss=0.03):
        self.max_drawdown = max_drawdown
        self.max_daily_loss = max_daily_loss
        self.peak_equity = 1.0
        self.daily_loss = 0.0

    def check(self, equity):
        self.peak_equity = max(self.peak_equity, equity)
        dd = (self.peak_equity - equity) / self.peak_equity
        if dd >= self.max_drawdown:
            raise RuntimeError("KILL SWITCH: Max drawdown reached")

        if self.daily_loss >= self.max_daily_loss:
            raise RuntimeError("KILL SWITCH: Daily loss limit reached")
