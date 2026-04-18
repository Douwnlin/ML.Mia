from datetime import datetime, timezone

from core.persistence import load_sim_state


def shutdown_bot(
    reason: str,
    *,
    alert_fn=None,
    save_state_fn=None,
    persist_extra: dict | None = None,
) -> None:
    """Disarm simulation + live session flags and mark system STOPPED."""
    message = f"SYSTEM STOPPED: {reason}"
    if alert_fn is not None:
        try:
            alert_fn("CRITICAL", message)
        except Exception:
            pass
    if save_state_fn is None:
        return
    try:
        s = load_sim_state()
        rc = dict(s.get("runtime_config") or {})
        rc["live_session_running"] = False
        payload = {
            "running": False,
            "runtime_config": rc,
            "system_status": "STOPPED",
            "shutdown_reason": reason,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if persist_extra:
            payload.update(persist_extra)
        save_state_fn(**payload)
    except Exception:
        pass
