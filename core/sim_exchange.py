"""No-network exchange stub so OrderManager can record SIM/paper fills for observability + persistence."""

from __future__ import annotations

import uuid


class SimPaperExchange:
    """Minimal surface used by OrderManager.submit_order (create_market_order only)."""

    def __init__(self) -> None:
        self._pending_fill_price: float | None = None

    def prepare_fill(self, price: float) -> None:
        """Call immediately before create_order so the simulated fill matches ExecutionModel slippage/fees path."""
        self._pending_fill_price = float(price) if price and price > 0 else None

    def create_market_order(self, symbol: str, side: str, amount: float) -> dict:
        avg = self._pending_fill_price
        self._pending_fill_price = None
        if avg is None:
            avg = 1.0
        return {
            "id": f"sim-{uuid.uuid4().hex[:16]}",
            "status": "closed",
            "average": float(avg),
            "filled": float(amount),
            "symbol": symbol,
            "side": side,
        }
