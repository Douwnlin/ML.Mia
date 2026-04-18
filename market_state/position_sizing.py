from __future__ import annotations

from collections.abc import Mapping


class ConservativePositionSizer:
    def __init__(
        self,
        *,
        risk_per_trade: float = 0.005,
        max_position_pct: float = 0.1,
        min_volatility: float = 1e-6,
        volatility_feature: str = "volatility_atr_pct",
    ) -> None:
        self.risk_per_trade = risk_per_trade
        self.max_position_pct = max_position_pct
        self.min_volatility = min_volatility
        self.volatility_feature = volatility_feature

    def size_position(
        self,
        equity: float,
        price: float,
        market_state: Mapping[str, float],
        stop_distance_pct: float | None = None,
    ) -> dict[str, float]:
        if equity <= 0 or price <= 0:
            return {"units": 0.0, "notional": 0.0, "position_pct": 0.0}

        risk_budget = equity * self.risk_per_trade

        if stop_distance_pct is None:
            vol_pct = float(market_state.get(self.volatility_feature, 0.0))
            stop_distance_pct = max(self.min_volatility, vol_pct / 100.0)
        else:
            stop_distance_pct = max(self.min_volatility, stop_distance_pct)

        stop_distance = price * stop_distance_pct
        if stop_distance <= 0:
            return {"units": 0.0, "notional": 0.0, "position_pct": 0.0}

        units = risk_budget / stop_distance
        notional = units * price
        position_pct = notional / equity

        if position_pct > self.max_position_pct:
            position_pct = self.max_position_pct
            notional = equity * position_pct
            units = notional / price

        return {
            "units": float(units),
            "notional": float(notional),
            "position_pct": float(position_pct),
        }
