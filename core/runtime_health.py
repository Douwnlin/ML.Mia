"""
Real-time observability for the Mia execution pipeline — strict allowlist only.
"""

from __future__ import annotations

import functools
import math
import time
from typing import Any, Callable, Literal, TypeVar

from core.function_profiles import get_profile

DisplayStatus = Literal["ONLINE", "IDLE", "OFFLINE", "ERROR"]

# Legacy raw activity window (continuous paths must tick within this).
STALE_MS = 45_000
# For idle_allowed paths: show ONLINE when the function ran within this window (recent activity).
FRESH_ONLINE_MS = 10_000

# (function_key, UI group label) — order is stable for dashboard rendering.
CORE_RUNTIME_ROWS: tuple[tuple[str, str], ...] = (
    ("Brain.decide", "Brain"),
    ("build_latest_decision", "Brain"),
    ("scan_markets", "Scanner + Data"),
    ("fetch_multi_tf", "Scanner + Data"),
    ("compute_score", "Scanner + Data"),
    ("apply_multi_tf_to_ensemble", "Decision stack"),
    ("meta_engine.evaluate", "Decision stack"),
    ("ensemble_engine.combine", "Decision stack"),
    ("regime_engine.classify", "Decision stack"),
    ("risk_scoring.risk_weighted_decision", "Decision stack"),
    ("strategy_selector_engine.select", "Decision stack"),
    ("strategy_performance_tracker.record", "Decision stack"),
    ("regime_predictor.predict", "Decision stack"),
    ("strategy_blender.blend", "Decision stack"),
    ("strategy_allocator.allocate", "Decision stack"),
    ("ExecutionRouter.execute", "Execution"),
    ("OrderManager.submit_order", "Execution"),
    ("ExecutionModel.execute_entry", "Execution"),
    ("risk.can_open_position", "Risk"),
    ("CooldownEngine.is_on_cooldown", "Risk"),
    ("execution_gate.micro_structure_ok", "Risk"),
    ("broadcast_loop", "WebSocket / UI sync"),
    ("broadcast_decisions_per_client", "WebSocket / UI sync"),
)

CORE_KEYS: tuple[str, ...] = tuple(k for k, _ in CORE_RUNTIME_ROWS)

_registry: dict[str, dict[str, Any]] = {}
_dormant: frozenset[str] = frozenset()


def set_dormant_functions(names: Any) -> None:
    """Functions the active trading engine does not use: quiet is IDLE for these, not OFFLINE."""
    global _dormant
    _dormant = frozenset(str(n) for n in names)


def _ensure(name: str) -> None:
    if name not in _registry:
        _registry[name] = {
            "name": name,
            "lastCalled": 0,
            "success": True,
            "error": None,
            "latency": None,
        }


def _record(name: str, success: bool, latency_ms: float, error: str | None = None) -> None:
    _ensure(name)
    _registry[name] = {
        "name": name,
        "lastCalled": int(time.time() * 1000),
        "success": bool(success),
        "error": error,
        "latency": round(latency_ms, 2),
    }


def classify_display_status(name: str, row: dict[str, Any]) -> DisplayStatus:
    """
    ONLINE  → recently active as expected for its profile.
    IDLE    → allowed to be quiet (per-trade / event / conditional), or not yet needed.
    OFFLINE → should be running for its profile but is stale or never invoked.
    ERROR   → last invocation failed.
    """
    if not row.get("success", True):
        return "ERROR"
    last = int(row.get("lastCalled") or 0)
    now_ms = time.time() * 1000
    prof = get_profile(name)
    idle_allowed = name in _dormant or (bool(prof["idle_allowed"]) if prof else False)

    if last <= 0:
        return "IDLE" if idle_allowed else "OFFLINE"

    age_ms = now_ms - last

    if idle_allowed:
        if age_ms <= FRESH_ONLINE_MS:
            return "ONLINE"
        return "IDLE"

    if age_ms <= STALE_MS:
        return "ONLINE"
    return "OFFLINE"


def get_runtime_health() -> list[dict[str, Any]]:
    """One row per core function with display status + group label."""
    out: list[dict[str, Any]] = []
    group_by_key = dict(CORE_RUNTIME_ROWS)
    for key in CORE_KEYS:
        _ensure(key)
        row = dict(_registry[key])
        lat = row.get("latency")
        if lat is not None:
            try:
                lf = float(lat)
                row["latency"] = None if not math.isfinite(lf) else round(lf, 2)
            except (TypeError, ValueError):
                row["latency"] = None
        row["group"] = group_by_key.get(key, "")
        prof = get_profile(key)
        if prof:
            row["expected_frequency"] = prof["expected_frequency"]
            row["idle_allowed"] = key in _dormant or prof["idle_allowed"]
        else:
            row["expected_frequency"] = "continuous"
            row["idle_allowed"] = False
        row["status"] = classify_display_status(key, row)
        out.append(row)
    return out


def get_pipeline_hint() -> str | None:
    """
    High-signal: brain path alive but execution path stale — typical wiring / runner issue.
    Per-trade execution may be IDLE in SIM; only OFFLINE is treated as broken.
    """
    rows = {r["name"]: r for r in get_runtime_health()}
    brain_ok = rows.get("Brain.decide", {}).get("status") == "ONLINE"
    exec_st = rows.get("ExecutionRouter.execute", {}).get("status")
    if brain_ok and exec_st == "OFFLINE":
        return "PIPELINE_BROKEN"
    return None


def get_runtime_health_snapshot() -> dict[str, Any]:
    from core.system_stability import get_stability_snapshot

    snap: dict[str, Any] = {
        "functions": get_runtime_health(),
        "pipeline": get_pipeline_hint() or "OK",
        "stale_ms": STALE_MS,
        "fresh_online_ms": FRESH_ONLINE_MS,
        "now_ms": int(time.time() * 1000),
    }
    snap.update(get_stability_snapshot())
    return snap


def clear_function_metrics(name: str) -> None:
    """Reset observability row for one core function (control panel / auto-heal restart)."""
    _registry.pop(name, None)
    _ensure(name)


def record_heartbeat(name: str, *, success: bool = True, latency_ms: float = 0.0) -> None:
    """Manual tick for long-running loops (e.g. WebSocket broadcast) when decorators never return."""
    _record(name, success, max(0.0, float(latency_ms)))


F = TypeVar("F", bound=Callable[..., Any])


def _disabled_short_circuit(name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    from core.system_control import NOT_RUN, try_run_disabled_stub

    stub = try_run_disabled_stub(name, args, kwargs)
    if stub is not NOT_RUN:
        return stub
    return NOT_RUN


def traced(name: str) -> Callable[[F], F]:
    """Sync function wrapper."""

    def deco(fn: F) -> F:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            t0 = time.perf_counter()
            try:
                stub = _disabled_short_circuit(name, args, kwargs)
                from core.system_control import NOT_RUN

                if stub is not NOT_RUN:
                    _record(name, True, (time.perf_counter() - t0) * 1000)
                    return stub
                result = fn(*args, **kwargs)
                _record(name, True, (time.perf_counter() - t0) * 1000)
                return result
            except Exception as exc:
                _record(name, False, (time.perf_counter() - t0) * 1000, str(exc))
                raise

        return wrapper  # type: ignore[return-value]

    return deco


def traced_method(name: str) -> Callable[[F], F]:
    """Instance method wrapper (first arg is self)."""

    def deco(fn: F) -> F:
        @functools.wraps(fn)
        def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
            t0 = time.perf_counter()
            try:
                stub = _disabled_short_circuit(name, (self,) + args, kwargs)
                from core.system_control import NOT_RUN

                if stub is not NOT_RUN:
                    _record(name, True, (time.perf_counter() - t0) * 1000)
                    return stub
                result = fn(self, *args, **kwargs)
                _record(name, True, (time.perf_counter() - t0) * 1000)
                return result
            except Exception as exc:
                _record(name, False, (time.perf_counter() - t0) * 1000, str(exc))
                raise

        return wrapper  # type: ignore[return-value]

    return deco


def traced_async(name: str) -> Callable[[F], F]:
    """Async function wrapper."""

    def deco(fn: F) -> F:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            t0 = time.perf_counter()
            try:
                stub = _disabled_short_circuit(name, args, kwargs)
                from core.system_control import NOT_RUN

                if stub is not NOT_RUN:
                    _record(name, True, (time.perf_counter() - t0) * 1000)
                    return stub
                result = await fn(*args, **kwargs)
                _record(name, True, (time.perf_counter() - t0) * 1000)
                return result
            except Exception as exc:
                _record(name, False, (time.perf_counter() - t0) * 1000, str(exc))
                raise

        return wrapper  # type: ignore[return-value]

    return deco
