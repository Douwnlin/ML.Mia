from core.persistence import clear_replay_steps, load_replay_steps, log_replay_step
from core.logger import clear_alerts, clear_logs, log_event


def log_step(step: dict) -> None:
    log_replay_step(step)
    action = str(step.get("action", "EVENT") or "EVENT").upper()
    symbol = str(step.get("symbol", "") or "")
    scenario = str(step.get("scenario", "") or "")
    reason = str(step.get("reason", "") or "")
    pnl = step.get("pnl")

    level = "INFO"
    if action in {"BUY", "SELL", "EXIT"}:
        level = "TRADE"
    elif action in {"FAILSAFE_STOP"}:
        level = "CRITICAL"
    elif action in {"BLOCK", "PROFIT_LOCK"}:
        level = "WARNING"
    if "failed" in reason.lower() or "error" in reason.lower():
        level = "ERROR"

    message = action
    if symbol:
        message += f" {symbol}"
    if scenario:
        message += f" [{scenario}]"
    if reason:
        message += f" - {reason}"
    if pnl is not None:
        message += f" | pnl={float(pnl):.4f}"
    log_event(
        message,
        level,
        meta={
            "action": action,
            "symbol": symbol,
            "scenario": scenario,
            "size": float(step.get("size", 0.0) or 0.0),
            "pnl": float(pnl) if pnl is not None else None,
        },
    )


def get_replay(limit: int = 1000) -> list[dict]:
    return load_replay_steps(limit=limit)


def clear_replay() -> None:
    clear_replay_steps()
    clear_logs()
    clear_alerts()
