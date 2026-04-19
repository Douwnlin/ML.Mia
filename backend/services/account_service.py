from core.currency_display import account_money_fields_for_display
from core.drawdown import DrawdownManager
from core.execution_timeframe import candle_timeframe_for_data, normalize_execution_timeframe
from core.persistence import load_sim_state, load_transactions, log_transaction, save_sim_state
from core.utils.rounding import round2


def _ledger_withdrawal_totals() -> tuple[float, float]:
    """Sum withdrawals from the transaction log (covers sessions before runtime_config counters)."""
    cw = 0.0
    cgw = 0.0
    for t in load_transactions(limit=10000):
        typ = str(t.get("type", "")).lower()
        amt = float(t.get("amount", 0.0) or 0.0)
        if typ == "withdraw":
            cw += amt
            cgw += amt
        elif typ in ("withdraw_capital", "withdraw_invested"):
            cw += amt
    return cw, cgw


def _withdrawal_counters(state: dict) -> tuple[float, float]:
    """Cumulative withdrawals (all) and from locked gains — max(runtime_config, transaction log)."""
    rc = state.get("runtime_config") or {}
    if not isinstance(rc, dict):
        rc = {}
    cw = float(rc.get("cumulative_withdrawals", 0) or 0)
    cgw = float(rc.get("cumulative_gain_withdrawals", 0) or 0)
    lw, lgw = _ledger_withdrawal_totals()
    return max(cw, lw), max(cgw, lgw)


def _sim_unrealized_open(state: dict) -> float:
    op = (state.get("runtime_config") or {}).get("sim_open_positions_snapshot") or []
    if not isinstance(op, list):
        return 0.0
    return sum(float(x.get("unrealized_pnl", 0.0) or 0.0) for x in op if isinstance(x, dict))


def _session_risk_metrics(state: dict, sk: str) -> dict:
    """
    Recompute drawdown / recovery / PnL from balances + cumulative withdrawals.
    Same basis as sim_runner risk_nav so metrics stay correct between sim ticks
    and after a withdraw (persisted drawdown was often stale).
    """
    cw, cgw = _withdrawal_counters(state)
    if sk == "home":
        eq = float(
            state.get("home_equity") if state.get("home_equity") is not None else state.get("equity", 0.0) or 0.0
        )
        gp = float(
            state.get("home_gain_pot") if state.get("home_gain_pot") is not None else state.get("gain_pot", 0.0) or 0.0
        )
        base = float(
            state.get("home_starting_capital")
            if state.get("home_starting_capital") is not None
            else state.get("starting_capital", 0.0) or 0.0
        )
        peak_raw = state.get("home_peak_equity")
        if peak_raw is None:
            peak_raw = eq
    else:
        eq = float(state.get("equity", 0.0) or 0.0)
        gp = float(state.get("gain_pot", 0.0) or 0.0)
        base = float(state.get("starting_capital", 0.0) or 0.0)
        peak_raw = state.get("peak_equity")
        if peak_raw is None:
            peak_raw = eq
    peak_stored = float(peak_raw or 0.0)
    unreal = 0.0 if sk == "home" else _sim_unrealized_open(state)
    total = float(eq + gp + unreal)
    risk_nav = float(total + cw)
    effective_peak = max(peak_stored, risk_nav)
    if effective_peak <= 0:
        dd = 0.0
    else:
        dd = float(max(0.0, (effective_peak - risk_nav) / effective_peak))
    pnl_total = float(total - base + cgw)
    recovery_drawdown = float(-dd)
    return {
        "total": total,
        "risk_nav": risk_nav,
        "effective_peak": effective_peak,
        "drawdown": dd,
        "recovery_drawdown": recovery_drawdown,
        "pnl_total": pnl_total,
    }


def _recovery_mode_from_dd(dd: float) -> str:
    """Align with RecoveryEngine thresholds using session drawdown as positive fraction."""
    r = -float(dd)
    if r > -0.03:
        return "NORMAL"
    if r < -0.20:
        return "RECOVERY"
    if r < -0.10:
        return "DEFENSIVE"
    if r < -0.05:
        return "CAUTIOUS"
    return "NORMAL"


def _persist_reconciled_risk(sk: str) -> None:
    """Write reconciled drawdown / peak to DB so sim and API agree after withdraw or manual reconcile."""
    s = load_sim_state()
    m = _session_risk_metrics(s, sk)
    dd = float(m["drawdown"])
    dm = DrawdownManager().get_mode(dd)
    rec_mode = _recovery_mode_from_dd(dd)
    if sk == "home":
        save_sim_state(
            home_peak_equity=float(m["effective_peak"]),
            drawdown=dd,
            drawdown_mode=dm,
            recovery_drawdown=float(m["recovery_drawdown"]),
            recovery_mode=rec_mode,
        )
    else:
        save_sim_state(
            peak_equity=float(m["effective_peak"]),
            drawdown=dd,
            drawdown_mode=dm,
            recovery_drawdown=float(m["recovery_drawdown"]),
            recovery_mode=rec_mode,
        )


def _normalize_scope(scope: str) -> str:
    s = (scope or "simulation").lower().strip()
    if s in ("home", "live"):
        return "home"
    return "simulation"


def _account_payload(scope: str = "simulation") -> dict:
    state = load_sim_state()
    sk = _normalize_scope(scope)
    if sk == "home":
        equity = float(
            state.get("home_equity") if state.get("home_equity") is not None else state.get("equity", 0.0) or 0.0
        )
        gain_pot = float(
            state.get("home_gain_pot") if state.get("home_gain_pot") is not None else state.get("gain_pot", 0.0) or 0.0
        )
        base = float(
            state.get("home_starting_capital")
            if state.get("home_starting_capital") is not None
            else state.get("starting_capital", 0.0) or 0.0
        )
        peak_equity = float(
            state.get("home_peak_equity") if state.get("home_peak_equity") is not None else equity or 0.0
        )
    else:
        equity = float(state.get("equity", 0.0) or 0.0)
        gain_pot = float(state.get("gain_pot", 0.0) or 0.0)
        base = float(state.get("starting_capital", 0.0) or 0.0)
        peak_equity = float(state.get("peak_equity", equity) or equity)
    m = _session_risk_metrics(state, sk)
    total = float(m["total"])
    pnl_total = float(m["pnl_total"])
    peak_equity = float(m["effective_peak"])
    gains = gain_pot
    triggered = {float(v) for v in state.get("profit_lock_triggered", [])}
    levels = [
        {"threshold": 0.05, "ratio": 0.2, "triggered": 0.05 in triggered},
        {"threshold": 0.10, "ratio": 0.3, "triggered": 0.10 in triggered},
        {"threshold": 0.20, "ratio": 0.5, "triggered": 0.20 in triggered},
    ]
    symbols = state.get("symbols", []) or [state.get("symbol", "BTC-USD")]
    volatility_snapshot = state.get("volatility_snapshot", {}) or {}
    if not volatility_snapshot:
        volatility_snapshot = {
            str(sym): {"value": 0.0, "adjustment": 1.0, "level": "LOW"}
            for sym in symbols
        }
    correlation_snapshot = state.get("correlation_snapshot", {}) or {}
    if not correlation_snapshot:
        values = {
            str(s1): {str(s2): (1.0 if str(s1) == str(s2) else 0.0) for s2 in symbols}
            for s1 in symbols
        }
        correlation_snapshot = {"symbols": [str(s) for s in symbols], "values": values}
    cooldown_snapshot = state.get("cooldown_snapshot", {}) or {}
    if not cooldown_snapshot:
        cooldown_snapshot = {"active": False, "remaining_sec": 0, "reason": "", "loss_streak": 0}
    execution_snapshot = state.get("execution_snapshot", {}) or {}
    if not execution_snapshot:
        execution_snapshot = {"mode": "LIMIT", "slippage_bps": 0.0, "fill_ratio": 1.0, "note": ""}
    exchange_sync_snapshot = state.get("exchange_sync_snapshot", {}) or {}
    failsafe_snapshot = state.get("failsafe_snapshot", {}) or {}
    runtime_config = state.get("runtime_config", {}) or {}
    auto_response_snapshot = state.get("auto_response_snapshot", {}) or {}
    if not failsafe_snapshot:
        failsafe_snapshot = {"errors": 0, "status": "RUNNING", "reason": ""}
    tf = normalize_execution_timeframe(state.get("timeframe", "1m"))
    eff = candle_timeframe_for_data(state)
    rc_in = runtime_config if isinstance(runtime_config, dict) else {}
    payload = {
        "total": round2(total),
        "base": round2(base),
        "pnl_total": round2(pnl_total),
        "gains": round2(gains),
        "live_equity": round2(equity),
        "peak_equity": round2(peak_equity),
        "drawdown": round2(float(m["drawdown"])),
        "last_lock_amount": round2(float(state.get("last_lock_amount", 0.0) or 0.0)),
        "recovery_mode": _recovery_mode_from_dd(float(m["drawdown"])),
        "recovery_drawdown": round2(float(m["recovery_drawdown"])),
        "volatility_snapshot": volatility_snapshot,
        "correlation_snapshot": correlation_snapshot,
        "risk_warning": str(state.get("risk_warning", "") or ""),
        "cooldown_snapshot": cooldown_snapshot,
        "execution_snapshot": execution_snapshot,
        "execution_mode": str(state.get("execution_mode", "SIM")),
        "execution_daily_count": int(state.get("execution_daily_count", 0) or 0),
        "execution_daily_date": str(state.get("execution_daily_date", "") or ""),
        "exchange_sync_snapshot": exchange_sync_snapshot,
        "failsafe_snapshot": failsafe_snapshot,
        "runtime_config": runtime_config,
        "auto_response_snapshot": auto_response_snapshot,
        "system_status": str(state.get("system_status", "RUNNING") or "RUNNING"),
        "shutdown_reason": str(state.get("shutdown_reason", "") or ""),
        "profit_locks": levels,
        "logs": load_transactions(limit=200),
        "funds_scope": sk,
        "timeframe": tf,
        "effective_timeframe": eff,
        "multi_tf_scanner": runtime_config.get("multi_tf_scanner") or [],
    }
    return account_money_fields_for_display(payload, rc_in)


def get_account_overview(scope: str = "simulation") -> dict:
    return _account_payload(scope)


def deposit_funds(amount: float, scope: str = "simulation") -> dict:
    sk = _normalize_scope(scope)
    state = load_sim_state()
    if sk == "home":
        current_total = float(state.get("home_equity", 0.0) or 0.0)
        current_base = float(state.get("home_starting_capital", 0.0) or 0.0)
        current_peak = float(state.get("home_peak_equity", current_total) or current_total)
        next_total = current_total + amount
        next_base = current_base + amount
        save_sim_state(
            home_equity=next_total,
            home_starting_capital=next_base,
            home_peak_equity=max(current_peak, next_total),
        )
    else:
        current_total = float(state.get("equity", 0.0) or 0.0)
        current_base = float(state.get("starting_capital", 0.0) or 0.0)
        current_peak = float(state.get("peak_equity", current_total) or current_total)
        next_total = current_total + amount
        next_base = current_base + amount
        save_sim_state(
            equity=next_total,
            starting_capital=next_base,
            peak_equity=max(current_peak, next_total),
            running=True,
        )
    log_transaction("deposit", amount)
    return _account_payload(sk)


def withdraw_funds(amount: float, source: str = "gains", scope: str = "simulation") -> dict:
    sk = _normalize_scope(scope)
    amount = round2(amount)
    state = load_sim_state()
    src = (source or "gains").lower().strip()
    rc = dict(state.get("runtime_config") or {})
    if not isinstance(rc, dict):
        rc = {}
    cw = float(rc.get("cumulative_withdrawals", 0) or 0) + float(amount)
    cgw = float(rc.get("cumulative_gain_withdrawals", 0) or 0)
    if src in ("gains", "locked_gains", "locked"):
        cgw += float(amount)
    rc["cumulative_withdrawals"] = cw
    rc["cumulative_gain_withdrawals"] = cgw

    if sk == "home":
        equity = float(state.get("home_equity", 0.0) or 0.0)
        gain_pot = float(state.get("home_gain_pot", 0.0) or 0.0)
        starting_capital = float(state.get("home_starting_capital", 0.0) or 0.0)
    else:
        equity = float(state.get("equity", 0.0) or 0.0)
        gain_pot = float(state.get("gain_pot", 0.0) or 0.0)
        starting_capital = float(state.get("starting_capital", 0.0) or 0.0)
    if src in ("gains", "locked_gains", "locked"):
        if amount > gain_pot:
            raise ValueError("Withdrawal exceeds available locked gains.")
        if sk == "home":
            save_sim_state(home_gain_pot=gain_pot - amount, runtime_config=rc)
        else:
            save_sim_state(gain_pot=gain_pot - amount, runtime_config=rc)
        log_transaction("withdraw", amount)
    elif src in ("capital", "invested", "invested_capital"):
        cap = min(equity, starting_capital)
        if amount > cap:
            raise ValueError("Withdrawal exceeds available invested capital.")
        if sk == "home":
            save_sim_state(home_equity=equity - amount, home_starting_capital=starting_capital - amount, runtime_config=rc)
        else:
            save_sim_state(equity=equity - amount, starting_capital=starting_capital - amount, runtime_config=rc)
        log_transaction("withdraw_capital", amount)
    else:
        raise ValueError("Invalid withdrawal source.")
    _persist_reconciled_risk(sk)
    return _account_payload(sk)


def reconcile_account_metrics(scope: str = "simulation") -> dict:
    """Recompute and persist risk metrics from current balances + withdrawal counters (fixes stale DB)."""
    sk = _normalize_scope(scope)
    s = load_sim_state()
    cw_m, cgw_m = _withdrawal_counters(s)
    rc = dict(s.get("runtime_config") or {})
    if not isinstance(rc, dict):
        rc = {}
    rc["cumulative_withdrawals"] = cw_m
    rc["cumulative_gain_withdrawals"] = cgw_m
    save_sim_state(runtime_config=rc)
    _persist_reconciled_risk(sk)
    return _account_payload(sk)
