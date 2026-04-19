import threading
from datetime import datetime, timezone

from backend.core.state import bot_state
from core.currency_display import capital_snapshot_for_display, resolve_display_fx_per_usd
from core.execution_router import ExecutionRouter
from core.logger import log_event
from core.utils.rounding import round2
from execution.exchange import get_exchange
from core.execution_timeframe import candle_timeframe_for_data, normalize_execution_timeframe
from core.persistence import load_sim_state, save_sim_state


_thread_lock = threading.Lock()


def _merge_runtime(**kwargs) -> dict:
    s = load_sim_state()
    rc = dict(s.get("runtime_config") or {})
    rc.update(kwargs)
    return rc


def start_bot():
    """Arm the Home (live) trading session only — does not start/stop the simulation runner."""
    with _thread_lock:
        rc = _merge_runtime(live_session_running=True)
        save_sim_state(
            runtime_config=rc,
            system_status="RUNNING",
            shutdown_reason="",
            failsafe_snapshot={"errors": 0, "status": "RUNNING", "reason": ""},
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
        log_event("Live session started (Home)", "INFO")


def stop_bot():
    """Disarm the Home (live) session only — simulation uses /sim/stop."""
    with _thread_lock:
        rc = _merge_runtime(live_session_running=False)
        save_sim_state(
            runtime_config=rc,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
        log_event("Live session stopped (Home)", "INFO")


def _safe_symbol_list(sim_state: dict) -> list[str]:
    raw = sim_state.get("symbols")
    out: list[str] = []
    if isinstance(raw, list):
        for x in raw:
            s = str(x).strip() if x is not None else ""
            if s:
                out.append(s.replace("/", "-"))
    sym_one = sim_state.get("symbol")
    if not out and sym_one:
        s = str(sym_one).strip().replace("/", "-")
        if s:
            out = [s]
    return out or ["BTC-USD"]


def get_status():
    """Always JSON-serializable and BotStatus-safe (avoids 500 on response validation)."""
    try:
        sim_state = load_sim_state() or {}
        rc = sim_state.get("runtime_config") or {}
        if not isinstance(rc, dict):
            rc = {}
        live_running = bool(rc.get("live_session_running", False))
        simulation_running = bool(sim_state.get("running", False))
        symbols = _safe_symbol_list(sim_state)
        tf = normalize_execution_timeframe(sim_state.get("timeframe", "1m"))
        eff = candle_timeframe_for_data(sim_state)
        try:
            eq = float(sim_state.get("equity", 0.0) or 0.0)
        except (TypeError, ValueError):
            eq = 0.0
        try:
            rdd = float(sim_state.get("recovery_drawdown", 0.0) or 0.0)
        except (TypeError, ValueError):
            rdd = 0.0
        _cap_snap = rc.get("capital_snapshot") if isinstance(rc.get("capital_snapshot"), dict) else {}
        _dc, _fx, _sym = resolve_display_fx_per_usd(rc)
        eq_book = float(eq)
        eq_disp = round2(float(eq_book) * float(_fx)) if _fx != 1.0 else eq_book
        return {
            "running": live_running or simulation_running,
            "live_running": live_running,
            "simulation_running": simulation_running,
            "mode": str(bot_state.get("mode", "SIMULATION")),
            "execution_mode": str(sim_state.get("execution_mode", "SIM")),
            "system_status": str(sim_state.get("system_status", "RUNNING")),
            "shutdown_reason": str(sim_state.get("shutdown_reason", "") or ""),
            "user_stop_requested": bool(rc.get("user_stop_requested", False)),
            "symbols": symbols,
            "timeframe": tf,
            "effective_timeframe": eff,
            "equity": eq_disp,
            "equity_book_usd": eq_book,
            "recovery_mode": str(sim_state.get("recovery_mode", "NORMAL")),
            "recovery_drawdown": rdd,
            "capital_safe_mode": bool(rc.get("capital_safe_mode", False)),
            "capital_snapshot": capital_snapshot_for_display(_cap_snap, _fx),
            "display_currency": _dc,
            "display_currency_symbol": _sym,
            "display_fx_per_usd": float(_fx),
            "book_currency": "USD",
        }
    except Exception:
        return {
            "running": False,
            "live_running": False,
            "simulation_running": False,
            "mode": "SIMULATION",
            "execution_mode": "SIM",
            "system_status": "RUNNING",
            "shutdown_reason": "",
            "user_stop_requested": False,
            "symbols": ["BTC-USD"],
            "timeframe": "1m",
            "effective_timeframe": "1m",
            "equity": 0.0,
            "equity_book_usd": 0.0,
            "recovery_mode": "NORMAL",
            "recovery_drawdown": 0.0,
            "capital_safe_mode": False,
            "capital_snapshot": {},
            "display_currency": "GBP",
            "display_currency_symbol": "£",
            "display_fx_per_usd": 0.79,
            "book_currency": "USD",
        }


def set_execution_mode(mode: str) -> dict:
    safe_mode = str(mode or "SIM").upper()
    if safe_mode not in {"SIM", "SANDBOX", "LIVE"}:
        raise ValueError("Invalid execution mode.")
    save_sim_state(execution_mode=safe_mode, updated_at=datetime.now(timezone.utc).isoformat())
    return {"mode": safe_mode}


def get_execution_mode() -> dict:
    sim_state = load_sim_state()
    return {
        "mode": str(sim_state.get("execution_mode", "SIM")),
        "daily_count": int(sim_state.get("execution_daily_count", 0) or 0),
        "daily_date": str(sim_state.get("execution_daily_date", "") or ""),
    }


def sync_exchange_state() -> dict:
    exchange = get_exchange()
    router = ExecutionRouter(mode="LIVE", exchange=exchange, oms=None)
    sync = router.sync()
    save_sim_state(exchange_sync_snapshot=sync, updated_at=datetime.now(timezone.utc).isoformat())
    return sync
