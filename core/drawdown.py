import os


class DrawdownManager:

    def __init__(self, peak_equity=None):
        self.peak_equity = peak_equity

    def update(self, equity):
        if self.peak_equity is None:
            self.peak_equity = equity

        if equity > self.peak_equity:
            self.peak_equity = equity

        if self.peak_equity <= 0:
            return 0.0

        dd = (self.peak_equity - equity) / self.peak_equity
        return float(max(0.0, dd))

    def get_mode(self, drawdown):
        """
        Risk ladder (peak-to-trough drawdown as a positive fraction).
        DEFENSIVE / CRITICAL tighten sizing and confidence instead of halting.
        STOP only at catastrophic depth (env-tunable via FAILSAFE_ABSOLUTE_STOP_DD).
        """
        try:
            abs_stop = float(os.getenv("FAILSAFE_ABSOLUTE_STOP_DD", "0.25") or 0.25)
        except ValueError:
            abs_stop = 0.25
        abs_stop = max(0.10, min(abs_stop, 0.95))

        if drawdown < 0.05:
            return "NORMAL"
        if drawdown < 0.10:
            return "DEFENSIVE"
        if drawdown < abs_stop:
            return "CRITICAL"
        return "STOP"
