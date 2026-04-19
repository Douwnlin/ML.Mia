"""
Deep pipeline checks: validate wiring with read-only / SIM-only smoke tests (no live orders).
"""

from __future__ import annotations

from typing import Any


def run_deep_scan() -> str:
    """Return a multi-section text report for the unified system scan."""
    sections: list[str] = []

    sections.append(_section_pipeline_validation())
    sections.append("")
    sections.append(_section_decision_stack())
    sections.append("")
    sections.append(_section_execution_simulation())
    sections.append("")
    sections.append(_section_risk_and_ws())
    return "\n".join(sections).strip()


def _section_pipeline_validation() -> str:
    lines: list[str] = ["--- Pipeline validation ---"]
    try:
        from core.persistence import init_db, load_sim_state

        init_db()
        st: dict[str, Any] = load_sim_state()
        sym = str(st.get("symbol") or "BTC-USD")
        em = str(st.get("execution_mode") or "SIM")
        rc = st.get("runtime_config") or {}
        lines.append(f"DB / sim state: OK (symbol={sym}, execution_mode={em})")
        if isinstance(rc, dict) and rc.get("pipeline_restarted_at"):
            lines.append(f"Last pipeline restart: {rc.get('pipeline_restarted_at')}")
    except Exception as exc:
        lines.append(f"DB / sim state: FAIL — {exc}")

    try:
        from core.runtime_health import get_pipeline_hint

        hint = get_pipeline_hint() or "OK"
        lines.append(f"Pipeline hint: {hint}")
    except Exception as exc:
        lines.append(f"Pipeline hint: FAIL — {exc}")

    return "\n".join(lines)


def _section_decision_stack() -> str:
    lines: list[str] = ["--- Decision stack (smoke) ---"]
    try:
        from core.brain import Brain

        sig = Brain().decide({"trend": "up"})
        lines.append(f"Brain.decide: OK -> {sig!r}")
    except Exception as exc:
        lines.append(f"Brain.decide: FAIL — {exc}")

    try:
        from backend.services.decision_service import build_latest_decision

        d = build_latest_decision(symbol=None)
        ea = d.get("ensemble_action", "?")
        lines.append(f"build_latest_decision: OK (ensemble_action={ea})")
    except Exception as exc:
        lines.append(f"build_latest_decision: FAIL — {exc}")

    try:
        from core.ensemble_engine import StandardSignal, combine

        out = combine([StandardSignal("TREND", 0.4, 0.6)], "TREND")
        lines.append(f"ensemble_engine.combine: OK (action={out.get('action')})")
    except Exception as exc:
        lines.append(f"ensemble_engine.combine: FAIL — {exc}")

    return "\n".join(lines)


def _section_execution_simulation() -> str:
    lines: list[str] = ["--- Execution simulation (SIM only) ---"]
    try:
        from core.execution_router import ExecutionRouter

        router = ExecutionRouter(mode="SIM")
        out = router.execute(
            "BTC-USD",
            "buy",
            10.0,
            100.0,
            capital_context={
                "available_balance": 1e12,
                "fee_usd": 0.0,
                "min_buffer": 0.0,
                "capital_safe_mode": False,
            },
        )
        status = out.get("status")
        reason = out.get("reason")
        lines.append(f"ExecutionRouter.execute: {status}" + (f" ({reason})" if reason else ""))
        if status not in ("filled", "skipped"):
            lines.append("Note: skipped is OK if safe mode or system stability HALT is active.")
    except Exception as exc:
        lines.append(f"ExecutionRouter.execute: FAIL — {exc}")

    try:
        from core.execution import ExecutionModel

        fill, fee = ExecutionModel().execute_entry(100.0, "long", 50.0, volatility=0.01, candle_volume_notional=1e9)
        lines.append(f"ExecutionModel.execute_entry: OK (fill≈{fill:.4f}, fee={fee:.4f})")
    except Exception as exc:
        lines.append(f"ExecutionModel.execute_entry: FAIL — {exc}")

    return "\n".join(lines)


def _section_risk_and_ws() -> str:
    lines: list[str] = ["--- Risk & WebSocket ---"]
    try:
        from core.risk import can_open_position

        ok = can_open_position(10_000.0, {}, max_total_exposure=0.1)
        lines.append(f"risk.can_open_position: OK -> {ok}")
    except Exception as exc:
        lines.append(f"risk.can_open_position: FAIL — {exc}")

    try:
        from core.execution_gate import micro_structure_ok

        mo, note = micro_structure_ok(None, {"close": 1.0, "volume": 1.0, "trend_strength": 0.0, "volatility": 0.0})
        lines.append(f"execution_gate.micro_structure_ok: OK -> {mo} ({note})")
    except Exception as exc:
        lines.append(f"execution_gate.micro_structure_ok: FAIL — {exc}")

    try:
        import backend.ws as ws

        n = len(getattr(ws, "clients", set()))
        lines.append(f"WebSocket: {n} client(s) connected (broadcast loop may still be idle until first tick)")
    except Exception as exc:
        lines.append(f"WebSocket inspect: FAIL — {exc}")

    return "\n".join(lines)
