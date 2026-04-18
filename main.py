import os
import time

from dotenv import load_dotenv
from monitoring.health_http import start_health_server_if_configured
from analysis.performance import performance_by_regime
from pipeline.walk_forward import walk_forward_retrain
from core.ledger import trades
from core import state
from core.logger import log_event
from core.persistence import init_db


def run_once() -> None:
    init_db()

    if not state.bot_running:
        log_event("Bot paused via UI", "INFO")
        return

    if state.kill_switch_triggered:
        log_event("Kill switch active", "WARNING")
        return

    for trade in trades:
        if "scenario" not in trade:
            trade["scenario"] = "UNKNOWN"

    dashboard = performance_by_regime(trades)
    if getattr(dashboard, "empty", True):
        log_event("Performance by regime: no trades yet.", "INFO")
    else:
        log_event(str(dashboard), "INFO")

    # Train / refresh scenario model when missing (heavy retraining should use a scheduled job, not this loop)
    try:
        walk_forward_retrain(symbol="BTC/USD", timeframe="15m", retrain_days=7, trades=trades)
    except Exception as exc:
        log_event(f"Walk-forward model step skipped: {exc}", "WARNING")


def main() -> None:
    load_dotenv()
    start_health_server_if_configured("bot", "BOT_HEALTH_PORT")
    interval = int(os.getenv("BOT_LOOP_INTERVAL_SECONDS", "300"))
    interval = max(interval, 10)
    log_event(f"Bot supervisor started. Loop interval: {interval}s", "INFO")
    while True:
        try:
            run_once()
        except Exception as exc:
            log_event(f"Bot loop error: {exc}", "ERROR")
        time.sleep(interval)


if __name__ == "__main__":
    main()
