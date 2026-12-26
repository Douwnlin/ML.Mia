"""
Loop for the LIVE account: real spot orders on Coinbase, crypto only.

Runs in its own process with its own database, never beside the paper loop. Stopping cancels waiting
orders and keeps the coins; "sell everything" closes all positions first and then stops.
"""

from __future__ import annotations

from typing import Any, Callable

from core import wake
from core.config_runtime import clamp_runtime_config
from core.execution import ExecutionModel
from core.logger import log_event
from core.persistence import SwingBookChanged, load_sim_state, load_swing_book, save_sim_state, update_runtime_config
from pipeline.swing_runner import _Book, _Desk, run_swing_cycle, swing_backoff, work_live_orders


class _Alerts:
    def alert(self, level: str, message: str, *_: Any) -> None:
        log_event(message, level)


def live_step(broker: Any, execution: Any, alerts: Any) -> dict[str, Any]:
    """One round: trade when running, otherwise bring open orders to an end."""
    state = load_sim_state()
    rc = clamp_runtime_config(state.get("runtime_config") or {})
    selling = bool(rc.get("live_sell_all"))
    if not broker.products:
        broker.load_products()
    if state.get("running"):
        out = run_swing_cycle(
            state, execution=execution, router=None, sim_ex=None, alerts=alerts, broker=broker, sell_all=selling
        )
        stored = load_swing_book()
        if selling and not stored["positions"] and not stored["orders"]:
            save_sim_state(running=False)
            update_runtime_config(lambda c: {**c, "live_sell_all": False})
            log_event("LIVE: everything sold, MIA stopped", "INFO")
        return out
    stored = load_swing_book()
    if stored["orders"]:
        work_live_orders(_Book(state, stored, {}), _Desk(execution, None, None, rc, broker), wind_down=True)
    return {"ok": True, "stopped": True}


def run_live_loop(connect: Callable[[], Any | None], poll_seconds: float = 20.0) -> None:
    """`connect` returns a broker, or None until the user has set up LIVE."""
    execution, alerts = ExecutionModel(), _Alerts()
    broker = None
    while True:
        wait = poll_seconds
        try:
            fresh = connect()
            if fresh is not broker:
                broker = fresh
            if broker is not None:
                live_step(broker, execution, alerts)
                swing_backoff(True, alerts)
            else:
                wait = 3.0
        except SwingBookChanged as exc:
            log_event(str(exc), "INFO")
        except Exception as exc:
            log_event(f"LIVE round failed: {exc}", "ERROR")
            save_sim_state(risk_warning=f"Last check failed: {str(exc)[:200]}")
            wait += swing_backoff(False, alerts, str(exc))
        wake.wait(wait)
