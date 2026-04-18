from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Mapping

from .engine import MarketStateEngine
from .kill_switches import KillSwitch
from .meta_classifier import MetaClassifier, STRATEGIES
from .position_sizing import ConservativePositionSizer
from .scenario_generator import ScenarioGenerator
from .scenario_model import ScenarioModel
from .strategy_mapping import map_scenario_to_strategies


class WalkForwardBacktester:
    def __init__(
        self,
        *,
        engine: MarketStateEngine | None = None,
        scenario_generator: ScenarioGenerator | None = None,
        meta_classifier: MetaClassifier | None = None,
        position_sizer: ConservativePositionSizer | None = None,
        kill_switch: KillSwitch | None = None,
        performance_window: int = 20,
        initial_equity: float = 10_000.0,
    ) -> None:
        self.engine = engine or MarketStateEngine()
        self.scenario_generator = scenario_generator or ScenarioGenerator()
        self.meta_classifier = meta_classifier or MetaClassifier()
        self.position_sizer = position_sizer or ConservativePositionSizer()
        self.kill_switch = kill_switch or KillSwitch()
        self.performance_window = performance_window
        self.initial_equity = initial_equity

    def run(
        self,
        candles: list[object],
        *,
        train_window: int = 400,
        test_window: int = 100,
        retrain_step: int = 100,
        export_path: str | None = None,
    ) -> dict[str, object]:
        min_required = self.engine.required_candles()
        if len(candles) < train_window + test_window + min_required:
            raise ValueError("Not enough candles for walk-forward backtest.")

        equity = self.initial_equity
        peak_equity = equity
        consecutive_losses = 0
        strategy_returns: dict[str, list[float]] = defaultdict(list)

        logs: list[dict[str, object]] = []
        start = 0
        while start + train_window + test_window < len(candles):
            train_end = start + train_window
            test_end = train_end + test_window

            model = ScenarioModel(engine=self.engine)
            model.fit(candles[:train_end])
            self.scenario_generator.model = model

            for idx in range(
                max(min_required - 1, train_end), test_end - 1
            ):
                history = candles[: idx + 1]
                market_state = self.engine.compute(history)

                scenario_probs = self.scenario_generator.predict_proba(market_state)
                top_scenario = max(scenario_probs.items(), key=lambda item: item[1])[0]

                performance_snapshot = self._build_performance_snapshot(
                    equity=equity,
                    peak_equity=peak_equity,
                    consecutive_losses=consecutive_losses,
                    scenario_probs=scenario_probs,
                    strategy_returns=strategy_returns,
                )

                blocked, reasons = self.kill_switch.should_block(
                    performance=performance_snapshot,
                    market_state=market_state,
                )

                selected_strategy = None
                if not blocked:
                    selected_strategy = self.meta_classifier.select_strategy(
                        scenario_probs,
                        performance_snapshot.get("strategy_performance", {}),
                    )
                    if selected_strategy:
                        allowed = map_scenario_to_strategies(
                            top_scenario, market_state
                        )
                        if not allowed.get(selected_strategy, False):
                            selected_strategy = None

                entry_price = self._get_value(candles[idx], "close")
                exit_price = self._get_value(candles[idx + 1], "close")

                pnl = 0.0
                position_pct = 0.0
                units = 0.0
                if selected_strategy:
                    direction = self._strategy_direction(
                        selected_strategy, market_state
                    )
                    if direction != 0:
                        sizing = self.position_sizer.size_position(
                            equity=equity,
                            price=entry_price,
                            market_state=market_state,
                        )
                        units = sizing["units"] * direction
                        position_pct = sizing["position_pct"]
                        pnl = units * (exit_price - entry_price)

                equity += pnl
                if equity > peak_equity:
                    peak_equity = equity

                if pnl < 0:
                    consecutive_losses += 1
                elif pnl > 0:
                    consecutive_losses = 0

                if selected_strategy:
                    strategy_returns[selected_strategy].append(
                        pnl / max(1.0, equity)
                    )
                    if len(strategy_returns[selected_strategy]) > self.performance_window:
                        strategy_returns[selected_strategy].pop(0)

                drawdown = (
                    0.0
                    if peak_equity == 0
                    else (peak_equity - equity) / peak_equity
                )

                logs.append(
                    {
                        "index": idx,
                        "timestamp": self._get_optional(candles[idx], "timestamp"),
                        "scenario_probs": scenario_probs,
                        "scenario": top_scenario,
                        "strategy": selected_strategy,
                        "blocked": blocked,
                        "block_reasons": reasons,
                        "pnl": pnl,
                        "equity": equity,
                        "drawdown": drawdown,
                        "position_pct": position_pct,
                        "units": units,
                        "window_start": start,
                        "train_end": train_end,
                        "test_end": test_end,
                    }
                )

            start += retrain_step

        regime_metrics = self._evaluate_by_regime(logs)
        result = {
            "initial_equity": self.initial_equity,
            "final_equity": equity,
            "logs": logs,
            "regime_metrics": regime_metrics,
        }

        if export_path:
            self._export_logs(export_path, logs)

        return result

    def _build_performance_snapshot(
        self,
        *,
        equity: float,
        peak_equity: float,
        consecutive_losses: int,
        scenario_probs: Mapping[str, float],
        strategy_returns: Mapping[str, list[float]],
    ) -> dict[str, object]:
        drawdown = (
            0.0 if peak_equity == 0 else (peak_equity - equity) / peak_equity
        )
        regime_instability = (
            1.0 - max(scenario_probs.values()) if scenario_probs else 1.0
        )

        strategy_perf: dict[str, dict[str, float]] = {}
        for strategy in STRATEGIES:
            returns = strategy_returns.get(strategy, [])
            if not returns:
                continue
            avg_return = sum(returns) / len(returns)
            cum = 0.0
            peak = 0.0
            max_dd = 0.0
            for ret in returns:
                cum += ret
                peak = max(peak, cum)
                max_dd = max(max_dd, peak - cum)
            strategy_perf[strategy] = {"return": avg_return, "drawdown": max_dd}

        return {
            "drawdown": drawdown,
            "consecutive_losses": consecutive_losses,
            "regime_instability": regime_instability,
            "strategy_performance": strategy_perf,
        }

    @staticmethod
    def _evaluate_by_regime(
        logs: list[dict[str, object]]
    ) -> dict[str, dict[str, float]]:
        regime_stats: dict[str, dict[str, float]] = {}
        grouped: dict[str, list[dict[str, object]]] = defaultdict(list)
        for entry in logs:
            grouped[str(entry.get("scenario"))].append(entry)

        for regime, entries in grouped.items():
            pnls = [float(item.get("pnl", 0.0)) for item in entries]
            wins = sum(1 for pnl in pnls if pnl > 0)
            regime_stats[regime] = {
                "count": float(len(pnls)),
                "avg_pnl": float(sum(pnls) / len(pnls)) if pnls else 0.0,
                "win_rate": float(wins / len(pnls)) if pnls else 0.0,
            }
        return regime_stats

    @staticmethod
    def _export_logs(path: str, logs: list[dict[str, object]]) -> None:
        if not logs:
            return
        fieldnames = [
            "index",
            "timestamp",
            "scenario",
            "strategy",
            "blocked",
            "block_reasons",
            "pnl",
            "equity",
            "drawdown",
            "position_pct",
            "units",
            "window_start",
            "train_end",
            "test_end",
        ]
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for entry in logs:
                writer.writerow({key: entry.get(key) for key in fieldnames})

    @staticmethod
    def _strategy_direction(strategy: str, market_state: Mapping[str, float]) -> int:
        if strategy.endswith("_short"):
            return -1
        if strategy.endswith("_long"):
            return 1
        if strategy == "breakout":
            direction = float(market_state.get("structure_trend_direction", 0.0))
            return 1 if direction > 0 else -1 if direction < 0 else 0
        return 0

    @staticmethod
    def _get_optional(candle: object, key: str) -> float | None:
        if isinstance(candle, Mapping):
            return candle.get(key)
        return getattr(candle, key, None)

    @staticmethod
    def _get_value(candle: object, key: str) -> float:
        if isinstance(candle, Mapping):
            value = candle.get(key)
        else:
            value = getattr(candle, key, None)
        if value is None:
            raise ValueError(f"Missing '{key}' in candle: {candle!r}")
        return float(value)
