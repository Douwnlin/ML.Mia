from datetime import datetime, timezone
import pandas as pd

# --- Data and execution imports ---
from data.candles import load_ohlcv
from state.market_state import MarketStateEngine
from state.scenario_labels import apply_scenario_labels
from ml.scenario_model import load_model, train_scenario_model
from strategies.strategy_selector import StrategySelector
from risk.controls import RiskManager
from risk.pnl_manager import PnLManager
from risk.kill_switch import KillSwitch
from analysis.regime_allocator import regime_weights
from analysis.regime_decay import decayed_regime_stats
from analysis.model_tracking import ModelTracker
from analysis.performance import performance_by_regime
from collections import deque
from core import state
from core.logger import log_event
from core.persistence import save_equity, save_trade, save_status
from core.simulator import open_position, close_position
from core.sizing import confidence_size
from core.filters import uncertainty_filter
from execution.live import place_order
from control.strategy_guard import StrategyGuard
from monitoring.alerts import send_telegram

class LivePipeline:
    def __init__(self, symbol="BTC/USD", timeframe="15m"):
        self.symbol = symbol
        self.timeframe = timeframe

        # Modules
        self.state_engine = MarketStateEngine()
        self.selector = StrategySelector()
        self.risk = RiskManager()
        self.pnl_manager = PnLManager()
        self.kill_switch = KillSwitch()
        self.equity = 1.0  # normalized equity for example
        self.tracker = ModelTracker(window=200)
        self.pending = deque()
        self.guard = StrategyGuard(pnl_threshold=-0.5, min_trades=10, cooldown_minutes=180)

        # Scenario model
        try:
            self.model = load_model()
            log_event("Scenario model loaded", "INFO")
        except Exception:
            log_event("Training new scenario model...", "INFO")
            df = load_ohlcv(symbol=self.symbol, timeframe=self.timeframe)
            df = self.state_engine.compute(df)
            df = apply_scenario_labels(df)
            self.model = train_scenario_model(df)
            log_event("Scenario model trained and saved", "INFO")

    def run(self):
        # --- Step 1: Load latest candles ---
        for symbol in state.portfolio:
            df = load_ohlcv(symbol, self.timeframe)
            df = self.state_engine.compute(df)
            df = apply_scenario_labels(df)

            latest = df.iloc[-1]
            scenario = self.model.predict([[latest["volatility"], latest["trend_strength"]]])[0]

            self.guard.evaluate(state.trades)
            signal = self.selector.select(scenario, df)
            if not signal or not signal.side:
                continue
            conf = float(signal.confidence)
            self.pending.append((latest["timestamp"], scenario, conf))
            if not uncertainty_filter(signal.confidence):
                continue
            strategy_name = (
                "TREND"
                if "TREND" in scenario
                else "MR"
                if "RANGE" in scenario
                else "TREND"
                if signal.side == "long"
                else "MR"
            )
            if strategy_name and not self.guard.is_enabled(strategy_name):
                until = self.guard.disabled_until.get(strategy_name)
                if until is not None:
                    send_telegram(
                        f"⚠️ Mia: Disabled strategy {strategy_name} until {until.isoformat()}."
                    )
                log_event(f"Strategy {strategy_name} disabled. Skipping.", "WARNING")
                continue

            price = latest["close"]
            actual = df.iloc[-1].get("scenario", "UNKNOWN")
            if self.pending:
                old_ts, old_pred, old_conf = self.pending.popleft()
                self.tracker.add(old_pred, actual, old_conf)
                m = self.tracker.metrics()
                if m["n"] >= 50 and m["accuracy"] is not None and m["accuracy"] < 0.30:
                    send_telegram(
                        f"📉 Mia: Model accuracy degraded to {m['accuracy']:.2f}. Consider retraining."
                    )

            # --- position sizing ---
            regime_stats = decayed_regime_stats(state.trades, half_life_days=7)
            weights = regime_weights(regime_stats) if regime_stats else {}
            regime_weight = weights.get(state.current_regime, 0.2)

            position_size = (
                state.equity
                * state.config.max_position_pct
                * regime_weight
            )
            size = confidence_size(position_size, signal.confidence)

            exit_signal = False
            if state.config.live_trading:
                side = "buy" if signal.side == "long" else "sell"
                place_order(symbol, side, size)
            else:
                if signal.side == "long":
                    open_position(price, "long", scenario, strategy_name)
                if signal.side == "short":
                    open_position(price, "short", scenario, strategy_name)
            if exit_signal:
                close_position(price)

            # --- record new trade ---
            timestamp = datetime.utcnow().isoformat()
            entry_price = price
            trade = {
                "timestamp": timestamp,
                "symbol": symbol,
                "scenario": scenario,
                "strategy": strategy_name,
                "side": signal.side,
                "entry_price": entry_price,
                "size": size,
                "exit_price": None,
                "pnl": 0.0
            }
            self.pnl_manager.trades.append(trade)
            save_trade(trade)

            # --- update PnL for all trades ---
            self.pnl_manager.update_pnl(df)

            # --- compute total equity ---
            self.equity = 1.0 + sum([t["pnl"] for t in self.pnl_manager.trades])
            save_equity(timestamp, self.equity)

            # --- update global state ---
            state.performance["equity"].append(self.equity)
            state.performance["pnl_by_regime"][scenario] += trade["pnl"]
            state.trades.append(trade)
            state.current_regime = scenario

            metrics = self.tracker.metrics() if getattr(self, "tracker", None) else {}
            model_accuracy = metrics.get("accuracy") if metrics else None
            save_status(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "symbol": symbol,
                    "regime": scenario,
                    "bot_running": state.bot_running,
                    "kill_switch": state.kill_switch_triggered,
                    "model_accuracy": model_accuracy,
                    "model_conf": float(conf),
                }
            )

            # --- check kill switches ---
            try:
                self.kill_switch.check(self.equity)
            except RuntimeError as e:
                send_telegram("🧯 Mia: Kill switch triggered — trading halted.")
                log_event(str(e), "ERROR")
                return

            log_event(
                f"Trade executed: {signal.side} | Size: {size} | Total Equity: {self.equity:.4f}",
                "INFO",
            )

    def generate_dashboard(self):
        if not self.pnl_manager.trades:
            log_event("No trades to display", "INFO")
            return
        df_trades = pd.DataFrame(self.pnl_manager.trades)
        dashboard = performance_by_regime(df_trades)
        log_event("--- PERFORMANCE DASHBOARD ---", "INFO")
        log_event(str(dashboard), "INFO")
        return dashboard


if __name__ == "__main__":
    pipeline = LivePipeline()
    pipeline.run()
    pipeline.generate_dashboard()
