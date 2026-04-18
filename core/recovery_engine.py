class RecoveryEngine:
    def __init__(self):
        self.equity_curve: list[float] = []
        self.current_mode = "NORMAL"

    def update(self, equity: float) -> None:
        self.equity_curve.append(float(equity))
        if len(self.equity_curve) > 5000:
            self.equity_curve = self.equity_curve[-5000:]

    def drawdown(self) -> float:
        if not self.equity_curve:
            return 0.0
        peak = max(self.equity_curve)
        current = self.equity_curve[-1]
        if peak <= 0:
            return 0.0
        return float((current - peak) / peak)

    def mode(self) -> str:
        dd = self.drawdown()
        if self.current_mode != "NORMAL" and dd > -0.03:
            self.current_mode = "NORMAL"
            return self.current_mode
        if dd < -0.20:
            self.current_mode = "RECOVERY"
        elif dd < -0.10:
            self.current_mode = "DEFENSIVE"
        elif dd < -0.05:
            self.current_mode = "CAUTIOUS"
        else:
            self.current_mode = "NORMAL"
        return self.current_mode
