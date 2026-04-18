from __future__ import annotations

import itertools
from collections.abc import Mapping
from datetime import datetime, timezone

from .engine import MarketStateEngine
from .kill_switches import KillSwitch
from .meta_classifier import MetaClassifier
from .order_manager import Order, OrderManager
from .position_sizing import ConservativePositionSizer
from .scenario_generator import ScenarioGenerator
from .strategy_mapping import map_scenario_to_strategies


class LivePipeline:
    def __init__(
        self,
        *,
        engine: MarketStateEngine | None = None,
        scenario_generator: ScenarioGenerator | None = None,
        meta_classifier: MetaClassifier | None = None,
        position_sizer: ConservativePositionSizer | None = None,
        kill_switch: KillSwitch | None = None,
        order_manager: OrderManager | None = None,
    ) -> None:
        self.engine = engine or MarketStateEngine()
        self.scenario_generator = scenario_generator or ScenarioGenerator()
        self.meta_classifier = meta_classifier or MetaClassifier()
        self.position_sizer = position_sizer or ConservativePositionSizer()
        self.kill_switch = kill_switch or KillSwitch()
        self.order_manager = order_manager or OrderManager(paper=True)
        self._id_counter = itertools.count(1)

    def run(
        self,
        *,
        candles: list[object],
        price: float,
        symbol: str,
        equity: float,
        performance: Mapping[str, float],
        strategy_performance: Mapping[str, float | Mapping[str, float]] | None = None,
    ) -> dict[str, object]:
        log: dict[str, object] = {
            "symbol": symbol,
            "price": price,
            "equity": equity,
            "errors": [],
        }

        market_state: dict[str, float] | None = None
        scenario_probs: dict[str, float] | None = None
        scenario: str | None = None
        strategy: str | None = None

        try:
            market_state = self.engine.compute(candles)
            log["market_state"] = market_state
        except Exception as exc:
            log["errors"].append(f"market_state:{exc}")
            return log

        try:
            scenario_probs = self.scenario_generator.predict_proba(market_state)
            log["scenario_probs"] = scenario_probs
            scenario = max(scenario_probs.items(), key=lambda item: item[1])[0]
            log["scenario"] = scenario
        except Exception as exc:
            log["errors"].append(f"scenario:{exc}")
            scenario_probs = {}

        eligibility = {}
        if scenario:
            try:
                eligibility = map_scenario_to_strategies(scenario, market_state)
                log["strategy_eligibility"] = eligibility
            except Exception as exc:
                log["errors"].append(f"eligibility:{exc}")

        try:
            strategy = self.meta_classifier.select_strategy(
                scenario_probs or {},
                strategy_performance or {},
            )
            if strategy and eligibility and not eligibility.get(strategy, False):
                strategy = None
            log["strategy"] = strategy
        except Exception as exc:
            log["errors"].append(f"meta:{exc}")
            strategy = None

        try:
            blocked, reasons = self.kill_switch.should_block(
                performance=performance,
                market_state=market_state,
            )
            log["blocked"] = blocked
            log["block_reasons"] = reasons
            if blocked:
                return log
        except Exception as exc:
            log["errors"].append(f"kill_switch:{exc}")
            return log

        if not strategy:
            return log

        try:
            sizing = self.position_sizer.size_position(
                equity=equity,
                price=price,
                market_state=market_state,
            )
            log["position_sizing"] = sizing
            if sizing["units"] <= 0:
                return log
        except Exception as exc:
            log["errors"].append(f"sizing:{exc}")
            return log

        side = "buy" if strategy.endswith("_long") else "sell"
        order = Order(
            order_id=str(next(self._id_counter)),
            symbol=symbol,
            side=side,
            quantity=abs(float(sizing["units"])),
            metadata={"strategy": strategy},
        )
        try:
            fill = self.order_manager.execute_order(
                order,
                price=price,
                market_state=market_state,
            )
            log["order"] = order
            log["fill"] = fill
            timestamp = self._normalize_timestamp(self._get_optional(candles[-1], "timestamp"))
            if timestamp is None:
                timestamp = datetime.now(timezone.utc).isoformat()
            strategy_name = "TREND"
            if "mean_reversion" in (strategy or ""):
                strategy_name = "MR"
            trade = {
                "timestamp": timestamp,
                "symbol": symbol,
                "scenario": scenario,
                "strategy": strategy_name,
                "side": "long" if side == "buy" else "short",
                "entry_price": price,
                "size": float(sizing["units"]),
                "exit_price": None,
                "pnl": 0.0,
            }
            log["trade"] = trade
        except Exception as exc:
            log["errors"].append(f"order:{exc}")

        return log

    @staticmethod
    def _get_optional(candle: object, key: str) -> float | None:
        if isinstance(candle, Mapping):
            return candle.get(key)
        return getattr(candle, key, None)

    @staticmethod
    def _normalize_timestamp(value: object) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            return value
        if isinstance(value, (int, float)):
            try:
                return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat()
            except (OSError, OverflowError, ValueError):
                return None
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.isoformat()
        return None
