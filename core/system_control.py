"""
Global system control: mode (SIM/LIVE), safe mode, per-function disable flags.
Persisted in sim_state.runtime_config where noted.
"""

from __future__ import annotations

import threading
from typing import Any, Literal

# Sentinel: traced wrappers treat this as "run the real function".
NOT_RUN = object()

from core.persistence import load_sim_state, save_sim_state

_thread_lock = threading.Lock()

Mode = Literal["SIM", "LIVE"]

# In LIVE these cannot be disabled (risk / sync).
LIVE_LOCKED_FUNCTIONS: frozenset[str] = frozenset(
    {
        "ExecutionRouter.execute",
        "OrderManager.submit_order",
        "ExecutionModel.execute_entry",
        "broadcast_loop",
        "broadcast_decisions_per_client",
    }
)


def _runtime() -> dict[str, Any]:
    s = load_sim_state()
    rc = dict(s.get("runtime_config") or {})
    if not isinstance(rc, dict):
        rc = {}
    return rc


def _merge_runtime(**kwargs: Any) -> dict[str, Any]:
    rc = _runtime()
    rc.update(kwargs)
    return rc


def _persist_runtime(rc: dict[str, Any]) -> None:
    save_sim_state(runtime_config=rc)


def get_execution_mode_upper() -> str:
    s = load_sim_state()
    return str(s.get("execution_mode", "SIM") or "SIM").upper()


def get_system_state() -> dict[str, Any]:
    """Mode from persisted execution_mode; safe_mode + disabled from runtime_config."""
    with _thread_lock:
        mode = get_execution_mode_upper()
        if mode == "SANDBOX":
            ui_mode: Mode = "SIM"
        elif mode == "LIVE":
            ui_mode = "LIVE"
        else:
            ui_mode = "SIM"
        rc = _runtime()
        safe = bool(rc.get("system_safe_mode", False))
        disabled = list(rc.get("disabled_core_functions") or [])
        if not isinstance(disabled, list):
            disabled = []
        return {
            "mode": ui_mode,
            "execution_mode": mode,
            "safeMode": safe,
            "capitalSafeMode": bool(rc.get("capital_safe_mode", False)),
            "displayCurrency": str(rc.get("display_currency") or "GBP").upper()[:3],
            "disabled_functions": [str(x) for x in disabled],
        }


def is_safe_mode() -> bool:
    with _thread_lock:
        return bool(_runtime().get("system_safe_mode", False))


def is_capital_safe_mode() -> bool:
    """True when available capital is depleted — BUY must be blocked globally (runtime_config)."""
    with _thread_lock:
        return bool(_runtime().get("capital_safe_mode", False))


def set_safe_mode(enabled: bool) -> dict[str, Any]:
    mode = get_execution_mode_upper()
    if enabled and mode == "LIVE":
        raise ValueError("Safe mode cannot be enabled in LIVE.")
    with _thread_lock:
        rc = _merge_runtime(system_safe_mode=bool(enabled))
        _persist_runtime(rc)
    return get_system_state()


def toggle_safe_mode() -> dict[str, Any]:
    st = get_system_state()
    return set_safe_mode(not bool(st.get("safeMode")))


def is_live_execution() -> bool:
    return get_execution_mode_upper() == "LIVE"


def function_is_locked(name: str) -> bool:
    return is_live_execution() and name in LIVE_LOCKED_FUNCTIONS


def is_function_disabled(name: str) -> bool:
    with _thread_lock:
        raw = _runtime().get("disabled_core_functions") or []
        if not isinstance(raw, list):
            return False
        return name in {str(x) for x in raw}


def get_control_state() -> dict[str, dict[str, Any]]:
    """Per tracked function: enabled + locked (cannot disable in LIVE)."""
    from core.runtime_health import CORE_KEYS

    out: dict[str, dict[str, Any]] = {}
    for key in CORE_KEYS:
        locked = function_is_locked(key)
        enabled = not is_function_disabled(key)
        out[key] = {"enabled": enabled, "locked": locked}
    return out


def set_function_disabled(name: str, disabled: bool) -> None:
    if disabled and is_live_execution() and name in LIVE_LOCKED_FUNCTIONS:
        raise ValueError(f"Cannot disable {name} in LIVE mode.")
    with _thread_lock:
        rc = _runtime()
        cur = list(rc.get("disabled_core_functions") or [])
        if not isinstance(cur, list):
            cur = []
        sset = {str(x) for x in cur}
        if disabled:
            sset.add(name)
        else:
            sset.discard(name)
        rc = _merge_runtime(disabled_core_functions=sorted(sset))
        _persist_runtime(rc)


def apply_control_action(name: str, action: str) -> dict[str, Any]:
    action = str(action or "").lower().strip()
    if action == "enable":
        set_function_disabled(name, False)
    elif action == "disable":
        set_function_disabled(name, True)
    elif action == "restart":
        from core.runtime_health import clear_function_metrics

        clear_function_metrics(name)
        from core.restart_pipeline import restart_function

        restart_function(name)
    else:
        raise ValueError("action must be enable, disable, or restart.")
    return {"ok": True, "name": name, "action": action}


def try_run_disabled_stub(name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    """
    When a core function is disabled (SIM), return a safe no-op result instead of running it.
    Long-running WebSocket tasks use `is_function_disabled` inside their loops — not this hook.
    """
    if not is_function_disabled(name):
        return NOT_RUN

    if name == "Brain.decide":
        return "hold"

    if name == "build_latest_decision":
        sym = str(kwargs.get("symbol") or (args[0] if args else "") or "BTC-USD").strip().replace("/", "-") or "BTC-USD"
        return {
            "symbol": sym,
            "ensemble_action": "WAIT",
            "final_signal": 0.0,
            "disagreement": False,
            "candle_decision": "hold",
            "scenario": "UNKNOWN",
            "strategy": "WAIT",
            "reasons": ["function_disabled"],
            "blocked_by": ["build_latest_decision"],
        }

    if name == "scan_markets":
        return {"assets": [], "ranked": []}

    if name == "fetch_multi_tf":
        import pandas as pd

        return {"1m": pd.DataFrame(), "5m": pd.DataFrame(), "15m": pd.DataFrame()}

    if name == "compute_score":
        from core.timeframe_weights import RegimeMode

        mode: RegimeMode = "CHOPPY"
        return (0.5, {"tf1m": 0.34, "tf5m": 0.33, "tf15m": 0.33}, mode)

    if name == "apply_multi_tf_to_ensemble":
        ens = args[0] if args else kwargs.get("ensemble") or {}
        return dict(ens) if isinstance(ens, dict) else {}

    if name == "meta_engine.evaluate":
        return {}

    if name == "ensemble_engine.combine":
        return {
            "final_signal": 0.0,
            "confidence": 0.0,
            "action": "WAIT",
            "disagreement": False,
            "dominant_strategy": "TREND",
        }

    if name == "ExecutionRouter.execute":
        self = args[0]
        mode = getattr(self, "mode", "SIM")
        return {"status": "skipped", "reason": "function_disabled", "mode": str(mode)}

    if name == "OrderManager.submit_order":
        self = args[0]
        order_id = args[1] if len(args) > 1 else kwargs.get("order_id")
        order = getattr(self, "orders", {}).get(order_id)
        if order:
            out = dict(order)
            out["status"] = "FAILED"
            out["error"] = "function_disabled"
            return out
        return {"id": order_id, "status": "FAILED", "error": "function_disabled"}

    if name == "ExecutionModel.execute_entry":
        price = float(args[1]) if len(args) > 1 else float(kwargs.get("price", 0.0) or 0.0)
        return (price, 0.0)

    if name == "risk.can_open_position":
        return False

    if name == "CooldownEngine.is_on_cooldown":
        return (False, 0, "")

    if name == "execution_gate.micro_structure_ok":
        return (True, "function_disabled")

    if name in ("broadcast_loop", "broadcast_decisions_per_client"):
        return NOT_RUN

    return NOT_RUN

