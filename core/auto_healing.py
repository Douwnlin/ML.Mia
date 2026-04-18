"""
Background health checks: restart pipeline or individual functions when rows go ERROR/OFFLINE.
"""

from __future__ import annotations

from core.restart_pipeline import restart_function, restart_pipeline
from core.runtime_health import get_runtime_health


def run_auto_healing() -> dict[str, object]:
    """Best-effort recovery; safe to call on a timer."""
    actions: list[str] = []
    for row in get_runtime_health():
        st = str(row.get("status") or "")
        if st not in ("ERROR", "OFFLINE"):
            continue
        name = str(row.get("name") or "")
        if name in ("broadcast_loop", "broadcast_decisions_per_client"):
            restart_pipeline(reset_sim_state=False)
            actions.append("restart_pipeline(ws)")
            continue
        restart_function(name)
        actions.append(f"restart_function:{name}")
    return {"ok": True, "actions": actions}
