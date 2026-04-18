from __future__ import annotations

from collections.abc import Mapping


class KillSwitch:
    def __init__(
        self,
        *,
        max_drawdown: float = 0.1,
        volatility_spike_threshold: float = 0.03,
        regime_instability_threshold: float = 0.6,
        max_consecutive_losses: int = 3,
    ) -> None:
        self.max_drawdown = max_drawdown
        self.volatility_spike_threshold = volatility_spike_threshold
        self.regime_instability_threshold = regime_instability_threshold
        self.max_consecutive_losses = max_consecutive_losses

    def should_block(
        self,
        *,
        performance: Mapping[str, float],
        market_state: Mapping[str, float],
    ) -> tuple[bool, list[str]]:
        """
        Returns (block, reasons). Any triggered rule blocks execution immediately.
        Expected performance keys: drawdown, consecutive_losses, regime_instability.
        Expected market_state keys: volatility_realized, volatility_atr_pct.
        """
        reasons: list[str] = []

        drawdown = float(performance.get("drawdown", 0.0))
        if drawdown >= self.max_drawdown:
            reasons.append("max_drawdown")

        consecutive_losses = int(performance.get("consecutive_losses", 0))
        if consecutive_losses >= self.max_consecutive_losses:
            reasons.append("consecutive_losses")

        regime_instability = float(performance.get("regime_instability", 0.0))
        if regime_instability >= self.regime_instability_threshold:
            reasons.append("regime_instability")

        realized_vol = float(market_state.get("volatility_realized", 0.0))
        atr_pct = float(market_state.get("volatility_atr_pct", 0.0))
        vol_spike = max(realized_vol, atr_pct / 100.0)
        if vol_spike >= self.volatility_spike_threshold:
            reasons.append("volatility_spike")

        return bool(reasons), reasons
