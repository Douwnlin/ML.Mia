from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class Order:
    order_id: str
    symbol: str
    side: str  # "buy" or "sell"
    quantity: float
    order_type: str = "market"
    timestamp: float | None = None
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class Fill:
    order_id: str
    symbol: str
    side: str
    quantity: float
    price: float
    timestamp: float | None = None
    fees: float = 0.0


class SlippageModel(Protocol):
    def apply(self, price: float, order: Order, market_state: dict[str, float]) -> float:
        ...


class LinearSlippageModel:
    def __init__(self, *, base_bps: float = 2.0, vol_bps: float = 5.0) -> None:
        self.base_bps = base_bps
        self.vol_bps = vol_bps

    def apply(self, price: float, order: Order, market_state: dict[str, float]) -> float:
        vol = float(market_state.get("volatility_realized", 0.0))
        bps = self.base_bps + (self.vol_bps * max(0.0, vol))
        slip = price * (bps / 10_000.0)
        return price + slip if order.side == "buy" else price - slip


class ExchangeAdapter(Protocol):
    def submit_order(self, order: Order, price: float, market_state: dict[str, float]) -> Fill:
        ...


class PaperExchange:
    def __init__(
        self,
        *,
        slippage_model: SlippageModel | None = None,
        fee_bps: float = 0.0,
    ) -> None:
        self.slippage_model = slippage_model or LinearSlippageModel()
        self.fee_bps = fee_bps

    def submit_order(self, order: Order, price: float, market_state: dict[str, float]) -> Fill:
        fill_price = self.slippage_model.apply(price, order, market_state)
        fees = abs(order.quantity * fill_price) * (self.fee_bps / 10_000.0)
        return Fill(
            order_id=order.order_id,
            symbol=order.symbol,
            side=order.side,
            quantity=order.quantity,
            price=fill_price,
            timestamp=order.timestamp,
            fees=fees,
        )


class OrderManager:
    def __init__(
        self,
        *,
        exchange: ExchangeAdapter | None = None,
        slippage_model: SlippageModel | None = None,
        paper: bool = True,
    ) -> None:
        if paper:
            if exchange is not None and not isinstance(exchange, PaperExchange):
                raise ValueError("Paper trading requires a PaperExchange adapter.")
            self.exchange = exchange or PaperExchange(slippage_model=slippage_model)
        else:
            if exchange is None:
                raise ValueError("Live trading requires an ExchangeAdapter.")
            self.exchange = exchange

        self._fills: list[Fill] = []

    def execute_order(
        self,
        order: Order,
        *,
        price: float,
        market_state: dict[str, float],
    ) -> Fill:
        if order.quantity <= 0 or price <= 0:
            raise ValueError("Order quantity and price must be positive.")
        if order.side not in {"buy", "sell"}:
            raise ValueError("Order side must be 'buy' or 'sell'.")

        fill = self.exchange.submit_order(order, price, market_state)
        self._fills.append(fill)
        return fill

    def fills(self) -> list[Fill]:
        return list(self._fills)
