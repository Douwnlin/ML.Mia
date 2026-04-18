import time


class ExecutionEngine:
    def __init__(self, slippage: float = 0.001, latency_seconds: float = 0.1):
        self.slippage = float(slippage)
        self.latency_seconds = float(latency_seconds)

    def choose_order_type(self, volatility: float) -> str:
        return "market" if float(volatility or 0.0) > 0.02 else "limit"

    def adjust_price(self, price: float, side: str, order_type: str) -> tuple[float, float]:
        # Limit orders are modeled with lower adverse price move than market orders.
        slip_mult = 1.0 if order_type == "market" else 0.6
        effective_slippage = self.slippage * slip_mult
        if side == "buy":
            return float(price * (1.0 + effective_slippage)), float(effective_slippage)
        if side == "sell":
            return float(price * (1.0 - effective_slippage)), float(effective_slippage)
        return float(price), 0.0

    def simulate_latency(self) -> None:
        time.sleep(max(0.0, self.latency_seconds))

    def fill_ratio(self, order_type: str) -> float:
        if order_type == "limit":
            return 0.85
        return 1.0
