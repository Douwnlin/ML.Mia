from datetime import datetime, timezone

from backend.core.state import bot_state
from core.persistence import save_sim_state
from pipeline.sim_runner import run_sim_loop


def run_bot_loop() -> None:
    try:
        save_sim_state(running=True, updated_at=datetime.now(timezone.utc).isoformat())
        run_sim_loop()
    except Exception:
        bot_state["running"] = False
        save_sim_state(running=False, updated_at=datetime.now(timezone.utc).isoformat())
        raise
