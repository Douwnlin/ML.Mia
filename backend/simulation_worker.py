"""
Runs `pipeline.sim_runner.run_sim_loop` in a background thread so the FastAPI process
actually executes paper/live logic when `sim_state.running` or live session flags are on.

Without this, POST /sim/start only flips DB flags and no trades or chart decisions occur.
"""

from __future__ import annotations

import logging
import os
import threading

logger = logging.getLogger("uvicorn.error")

_thread: threading.Thread | None = None
_lock = threading.Lock()


def start_simulation_worker() -> None:
    """Idempotent: start one daemon thread running the long-running sim loop."""
    if os.getenv("MIA_DISABLE_SIM_WORKER", "").strip().lower() in ("1", "true", "yes"):
        logger.info("Mia simulation worker disabled (MIA_DISABLE_SIM_WORKER)")
        return

    global _thread
    with _lock:
        if _thread is not None and _thread.is_alive():
            logger.info("Mia simulation worker already running")
            return

        def _run() -> None:
            try:
                from pipeline.sim_runner import run_sim_loop

                logger.info("Mia simulation worker: starting run_sim_loop()")
                run_sim_loop()
            except Exception:
                logger.exception("Mia simulation worker crashed (run_sim_loop exited)")

        _thread = threading.Thread(target=_run, name="mia-sim-loop", daemon=True)
        _thread.start()
        logger.info("Mia simulation worker thread started")
