"""The SIM loop: one swing round after the other, on paper. The old short-term trader cannot be reached from here."""

from __future__ import annotations

from typing import Any

from core import wake
from core.config_runtime import clamp_runtime_config
from core.execution import ExecutionModel
from core.execution_router import ExecutionRouter
from core.logger import log_event
from core.oms import OrderManager
from core.persistence import SwingBookChanged, init_db, load_sim_state, save_order
from core.sim_exchange import SimPaperExchange
from pipeline.swing_runner import run_swing_cycle, swing_backoff


class Alerts:
    def alert(self, level: str, message: str, *_: Any) -> None:
        log_event(message, level)


def paper_step(execution: Any, router: Any, sim_ex: Any, alerts: Any) -> bool:
    """One round. False when the paper account is stopped."""
    state = load_sim_state()
    if not state.get("running"):
        return False
    execution.fee_rate = float(clamp_runtime_config(state.get("runtime_config") or {})["exec_fee_rate"])
    run_swing_cycle(state, execution=execution, router=router, sim_ex=sim_ex, alerts=alerts)
    return True


def run_paper_loop(poll_seconds: float = 20.0) -> None:
    init_db()
    execution, alerts, sim_ex = ExecutionModel(), Alerts(), SimPaperExchange()
    router = ExecutionRouter(mode="SIM", exchange=sim_ex, oms=OrderManager(sim_ex, on_update=save_order, alert_fn=alerts.alert))
    while True:
        wait = poll_seconds
        try:
            if paper_step(execution, router, sim_ex, alerts):
                swing_backoff(True, alerts)
            else:
                wait = 2.0
        except SwingBookChanged as exc:
            log_event(str(exc), "INFO")
        except Exception as exc:
            log_event(f"swing cycle failed: {exc}", "ERROR")
            wait += swing_backoff(False, alerts, str(exc))
        wake.wait(wait)
