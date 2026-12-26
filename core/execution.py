import time

from core.runtime_health import traced_method


class ExecutionModel:

    def __init__(self):
        # realistic defaults
        self.fee_rate = 0.001      # 0.1% per trade (e.g. Coinbase)
        self.slippage_pct = 0.0005  # 0.05%
        self.spread_pct = 0.0004    # 0.04% bid/ask spread
        self.latency_ms = 200       # 200ms delay
        self.vol_slippage_mult = 8.0
        self.volume_impact_mult = 0.25

    def apply_latency(self):
        time.sleep(self.latency_ms / 1000)

    def _normalized_vol(self, volatility):
        if volatility is None:
            return 0.0
        try:
            vol = max(0.0, float(volatility))
        except (TypeError, ValueError):
            return 0.0
        return min(vol * self.vol_slippage_mult, 2.0)

    def _volume_ratio(self, size_usd, candle_volume_notional):
        if candle_volume_notional is None:
            return 0.0
        try:
            denom = max(float(candle_volume_notional), 1e-12)
            return max(0.0, float(size_usd) / denom)
        except (TypeError, ValueError):
            return 0.0

    def apply_spread(self, price, side):
        half_spread = price * (self.spread_pct / 2.0)
        if side == "long":
            return price + half_spread  # buy at ask
        return price - half_spread      # sell at bid

    def apply_slippage(self, price, side, *, volatility=None, size_usd=0.0, candle_volume_notional=None):
        vol_adj = self._normalized_vol(volatility)
        vol_impact = self._volume_ratio(size_usd, candle_volume_notional) * self.volume_impact_mult
        effective_slippage_pct = self.slippage_pct * (1.0 + vol_adj + vol_impact)
        slip = price * effective_slippage_pct

        if side == "long":
            return price + slip  # worse fill
        else:
            return price - slip

    def apply_fees(self, size_usd):
        return size_usd * self.fee_rate

    def round_trip_cost(self):
        """Fees + spread + base slippage for buying and selling once, as a fraction of notional."""
        return 2.0 * (self.fee_rate + self.slippage_pct) + self.spread_pct

    @traced_method("ExecutionModel.execute_entry")
    def execute_entry(self, price, side, size_usd, *, volatility=None, candle_volume_notional=None):
        self.apply_latency()

        px = self.apply_spread(price, side)
        fill_price = self.apply_slippage(
            px,
            side,
            volatility=volatility,
            size_usd=size_usd,
            candle_volume_notional=candle_volume_notional,
        )
        fee = self.apply_fees(size_usd)

        return fill_price, fee

    def execute_exit(self, price, side, size_usd, *, volatility=None, candle_volume_notional=None):
        self.apply_latency()

        px = self.apply_spread(price, side)
        fill_price = self.apply_slippage(
            px,
            side,
            volatility=volatility,
            size_usd=size_usd,
            candle_volume_notional=candle_volume_notional,
        )
        fee = self.apply_fees(size_usd)

        return fill_price, fee


def apply_costs(price, side, slippage, fee):
    # Backward-compatible helper used by legacy simulator paths.
    slip = price * slippage
    exec_price = price + slip if side == "long" else price - slip
    cost = exec_price * fee
    return exec_price, cost
