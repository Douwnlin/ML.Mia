"""
Paper-trading cycle for the swing engine. Same tables, router and capital checks as `sim_runner`.

Positions live in `runtime_config["swing_positions"]`, so they survive a restart. SIM only: never
places a real order.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from core.capital_guard import capital_snapshot
from core.config_runtime import clamp_runtime_config
from core.logger import log_event
from core.persistence import (
    insert_sim_audit_trade,
    insert_sim_trade,
    load_sim_state,
    save_sim_state,
)
from core.position_management import excursion_metrics_at_close, new_position_id, update_price_excursion
from core.replay import log_step
from core.runtime_health import record_heartbeat, traced
from core.swing_engine import (
    BTC,
    MODEL_PATH,
    SwingDecision,
    closed_daily_bars,
    decide_swing,
    load_swing_model,
    norm_symbol,
)
from core.utils.rounding import round2, round6
from data.candles import load_ohlcv

STRATEGY = "SWING"
CHECK_LOG_SEC = 900.0

# Scalper-only paths that stay quiet while the swing engine trades (health shows IDLE, not OFFLINE).
SCALPER_FUNCTIONS = (
    "Brain.decide",
    "build_latest_decision",
    "fetch_multi_tf",
    "compute_score",
    "apply_multi_tf_to_ensemble",
    "meta_engine.evaluate",
    "ensemble_engine.combine",
    "regime_engine.classify",
    "risk_scoring.risk_weighted_decision",
    "strategy_selector_engine.select",
    "regime_predictor.predict",
    "strategy_blender.blend",
    "strategy_allocator.allocate",
)

_model: dict[str, Any] | None = None
_model_mtime: float | None = None
_daily_cache: dict[str, tuple[str, pd.DataFrame]] = {}
_last_note: dict[str, tuple[str, float]] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def swing_active(state: dict, runtime_config: dict) -> bool:
    """Paper mode only; LIVE and SANDBOX keep their existing path."""
    mode = str(state.get("execution_mode", "SIM") or "SIM").upper()
    return bool(state.get("running")) and mode == "SIM" and bool(runtime_config.get("swing_enabled", True))


def _get_model() -> dict[str, Any] | None:
    """Reload when a retrain replaces the file."""
    global _model, _model_mtime
    mtime = MODEL_PATH.stat().st_mtime if MODEL_PATH.exists() else None
    if _model is None or mtime != _model_mtime:
        _model, _model_mtime = load_swing_model(MODEL_PATH), mtime
    return _model


def _daily(symbol: str) -> pd.DataFrame:
    """Closed daily candles, refetched only until the latest finished day has arrived."""
    now = pd.Timestamp(time.time(), unit="s")
    want = str((now - pd.Timedelta(days=1)).date())
    hit = _daily_cache.get(symbol)
    if hit is not None and hit[0] == want:
        return hit[1]
    raw = load_ohlcv(symbol=symbol.replace("-", "/"), timeframe="1d", limit=300)
    bars = closed_daily_bars(raw, now)
    if len(bars) and str(bars.index[-1].date()) == want:
        _daily_cache[symbol] = (want, bars)
    return bars


def reset_caches() -> None:
    _daily_cache.clear()
    _last_note.clear()


def _note(symbol: str, price: float, d: SwingDecision, action: str) -> None:
    """Replay line on change, or as a periodic CHECK — not every poll."""
    key, now = f"{action}:{d.bar_date}:{d.reason}", time.time()
    prev = _last_note.get(symbol)
    if prev is not None and prev[0] == key and now - prev[1] < CHECK_LOG_SEC:
        return
    _last_note[symbol] = (key, now)
    log_step(
        {
            "time": _now(),
            "symbol": symbol,
            "price": price,
            "scenario": "TREND" if d.trend_on else "NO_TREND",
            "strategy": STRATEGY,
            "confidence": d.trend_score,
            "action": "CHECK" if prev is not None and prev[0] == key else action,
            "reason": d.reason,
        }
    )


class _Book:
    """Cash-basis equity plus open positions; every fill is persisted before the next one."""

    def __init__(self, state: dict, runtime_config: dict, prices: dict[str, pd.DataFrame]):
        self.equity = float(state.get("equity", 0.0) or 0.0)
        self.gain_pot = float(state.get("gain_pot", 0.0) or 0.0)
        self.positions: dict[str, dict] = {
            k: dict(v) for k, v in (runtime_config.get("swing_positions") or {}).items() if isinstance(v, dict)
        }
        self.prices = prices

    def snapshot(self) -> dict[str, float]:
        return capital_snapshot(self.equity, self.gain_pot, self.positions, self.prices)

    def value(self, symbol: str) -> float:
        pos = self.positions.get(symbol)
        return 0.0 if pos is None else float(pos["quantity"]) * float(self.prices[symbol]["close"].iloc[-1])

    def save(self, **extra: Any) -> None:
        rc = clamp_runtime_config(load_sim_state().get("runtime_config") or {})
        rc["swing_positions"] = self.positions
        rc.update(extra.pop("rc", {}))
        save_sim_state(equity=round2(self.equity), runtime_config=rc, updated_at=_now(), **extra)


def _costs(volume_bar: pd.Series, price: float, vol: float | None) -> dict[str, float]:
    return {
        "volatility": float(vol or 0.0) / 365.0**0.5 / 24.0**0.5,
        "candle_volume_notional": max(price * float(volume_bar.get("volume", 0.0) or 0.0), 1e-12),
    }


def _buy(book: _Book, symbol: str, d: SwingDecision, rc: dict, execution: Any, router: Any, sim_ex: Any) -> str | None:
    """Returns a block reason, or None when filled."""
    bar = book.prices[symbol].iloc[-1]
    price = float(bar["close"])
    cap = book.snapshot()
    nav = cap["total_equity"]
    held = sum(book.value(s) for s in book.positions)
    size = d.target_weight * nav
    if float(rc.get("_drawdown", 0.0)) >= float(rc.get("drawdown_protection_threshold", 0.20)):
        size *= 0.5  # deep drawdown: keep trading, at half size
    size = min(size, float(rc.get("swing_max_exposure", 0.95)) * nav - held)
    spendable = cap["available_balance"] - float(rc.get("capital_min_buffer_usd", 0.0))
    size = min(size, spendable / (1.0 + execution.fee_rate) * 0.999)
    if size < max(float(rc.get("sizing_min_trade_usd_sim", 10.0)), 0.03 * nav):
        return f"Not enough free balance ({max(size, 0.0):.2f} USD left for this trade)"
    fill, _ = execution.execute_entry(
        price, "long", size, **_costs(bar, price, d.vol_forecast)
    )
    sim_ex.prepare_fill(fill)
    res = router.execute(
        symbol,
        "buy",
        size / fill,
        fill,
        capital_context={
            "available_balance": cap["available_balance"],
            "fee_usd": execution.apply_fees(size),
            "min_buffer": float(rc.get("capital_min_buffer_usd", 0.0)),
            "min_trade_quantity": float(rc.get("min_trade_quantity", 0.0)),
        },
    )
    if str(res.get("status", "")).lower() != "filled":
        return f"Order not filled: {res.get('reason') or res.get('status')}"
    qty = float(res["size"])
    notional = qty * fill
    fee = execution.apply_fees(notional)
    book.positions[symbol] = {
        "timestamp": _now(),
        "symbol": symbol,
        "scenario": "TREND",
        "strategy": STRATEGY,
        "side": "long",
        "entry": fill,
        "entry_price": fill,
        "quantity": qty,
        "size_usd": notional,
        "remaining_size_usd": notional,
        "invested_amount": notional + fee,
        "entry_fee_remaining": fee,
        "confidence": d.trend_score,
        "position_id": new_position_id(),
        "opened_at_unix": time.time(),
        "excursion_high": fill,
        "excursion_low": fill,
        "vol_forecast": d.vol_forecast,
        "sizing_source": d.sizing_source,
        "edge_prob": d.edge_prob,
        "last_trim_bar": d.bar_date,
    }
    book.save()
    insert_sim_audit_trade(
        {
            "timestamp": _now(),
            "symbol": symbol,
            "action": "BUY",
            "size": qty,
            "price": fill,
            "value": notional,
            "pnl": None,
            "entry_value": notional,
            "scenario": "TREND",
            "strategy": STRATEGY,
        }
    )
    log_step(
        {
            "time": _now(),
            "symbol": symbol,
            "price": fill,
            "scenario": "TREND",
            "strategy": STRATEGY,
            "confidence": d.trend_score,
            "action": "BUY",
            "reason": d.reason,
            "size": round2(notional),
            "allocation": d.target_weight,
        }
    )
    return None


def _sell(
    book: _Book, symbol: str, d: SwingDecision, fraction: float, execution: Any, router: Any, sim_ex: Any
) -> str | None:
    pos = book.positions[symbol]
    bar = book.prices[symbol].iloc[-1]
    price = float(bar["close"])
    full = fraction >= 1.0
    qty_open = float(pos["quantity"])
    qty = qty_open if full else qty_open * fraction
    fill, _ = execution.execute_exit(price, "short", qty * price, **_costs(bar, price, d.vol_forecast))
    sim_ex.prepare_fill(fill)
    res = router.execute(
        symbol,
        "sell",
        qty,
        fill,
        capital_context={"has_open_position": True, "max_sell_quantity": qty_open, "available_balance": 0.0},
    )
    if str(res.get("status", "")).lower() != "filled":
        return f"Exit not filled: {res.get('reason') or res.get('status')}"
    if not full:
        qty = float(res["size"])
    share = qty / qty_open
    entry = float(pos["entry"])
    fee_in = float(pos["entry_fee_remaining"]) * share
    fee_out = execution.apply_fees(qty * fill)
    gross = (fill - entry) * qty
    pnl = gross - fee_in - fee_out
    exc = excursion_metrics_at_close(pos=pos, exit_price=fill, side="long") if full else {}
    reason_tag = "trend_end" if full else "risk_trim"
    trade = {
        "timestamp": pos["timestamp"],
        "symbol": symbol,
        "scenario": pos.get("scenario"),
        "strategy": STRATEGY,
        "side": "long",
        "entry": entry,
        "exit": fill,
        "gross_pnl": gross,
        "fees": fee_in + fee_out,
        "pnl": pnl,
        **exc,
        "duration_sec": time.time() - float(pos["opened_at_unix"]) if full else None,
        "market_regime": "TREND",
        "execution_mode": "SIM",
        "features_json": json.dumps(
            {
                "exit_reason": reason_tag,
                "full_position_close": full,
                "closed_notional_usd": qty * entry,
                "vol_forecast": pos.get("vol_forecast"),
                "sizing_source": pos.get("sizing_source"),
                "edge_prob": pos.get("edge_prob"),
                "predicted_confidence": pos.get("confidence"),
            }
        ),
    }
    book.equity += pnl
    if full:
        book.positions.pop(symbol)
    else:
        for k in ("quantity", "size_usd", "remaining_size_usd", "invested_amount", "entry_fee_remaining"):
            pos[k] = float(pos[k]) * (1.0 - share)
        pos["last_trim_bar"] = d.bar_date
    book.save()
    insert_sim_trade(trade)
    insert_sim_audit_trade(
        {
            "timestamp": _now(),
            "symbol": symbol,
            "action": "SELL",
            "size": qty,
            "price": fill,
            "value": qty * fill,
            "pnl": pnl,
            "entry_value": qty * entry,
            "scenario": pos.get("scenario"),
            "strategy": STRATEGY,
        }
    )
    log_step(
        {
            "time": _now(),
            "symbol": symbol,
            "price": fill,
            "scenario": pos.get("scenario"),
            "strategy": STRATEGY,
            "action": "EXIT",
            "reason": d.reason,
            "pnl": round2(pnl),
            "size": round2(qty * fill),
        }
    )
    return None


def _open_rows(book: _Book) -> list[dict]:
    rows = []
    for sym, p in book.positions.items():
        mark, qty, entry = float(book.prices[sym]["close"].iloc[-1]), float(p["quantity"]), float(p["entry"])
        rows.append(
            {
                "symbol": sym,
                "side": "long",
                "entry": entry,
                "entry_price": entry,
                "mark_price": mark,
                "quantity": qty,
                "size_usd": round2(qty * entry),
                "invested_amount": round2(float(p["invested_amount"])),
                "current_value_usd": round2(qty * mark),
                "unrealized_pnl": round2((mark - entry) * qty - float(p["entry_fee_remaining"])),
                "opened_at": p.get("timestamp"),
                "position_id": p.get("position_id"),
                "stop_loss": None,
                "take_profit": None,
                "trailing_stop": None,
                "highest_price": p.get("excursion_high"),
                "ml_exit": None,
            }
        )
    return rows


@traced("swing_cycle")
def run_swing_cycle(state: dict, *, execution: Any, router: Any, sim_ex: Any, alerts: Any) -> dict[str, Any]:
    rc = clamp_runtime_config(state.get("runtime_config") or {})
    held = list((rc.get("swing_positions") or {}).keys())
    symbols = list(dict.fromkeys([norm_symbol(x) for x in (state.get("symbols") or [])] + held))
    timeframe = str(state.get("timeframe") or "1m")
    timeframe = timeframe if timeframe in ("1m", "5m", "15m") else "1m"

    prices: dict[str, pd.DataFrame] = {}
    warnings: list[str] = []
    for sym in symbols:
        try:
            df = load_ohlcv(symbol=sym.replace("-", "/"), timeframe=timeframe, limit=60)
            if len(df) and float(df["close"].iloc[-1]) > 0:
                prices[sym] = df
        except Exception as exc:
            warnings.append(f"{sym} price: {exc}")
    missing_held = [s for s in held if s not in prices]
    if missing_held:
        # Portfolio value is unknown without every held price; do nothing rather than size on a guess.
        msg = f"No price for open position(s) {', '.join(missing_held)}; waiting"
        alerts.alert("WARNING", msg)
        save_sim_state(risk_warning=msg, updated_at=_now())
        return {"ok": False, "reason": msg}

    book = _Book(state, rc, prices)
    daily: dict[str, pd.DataFrame] = {}
    for sym in dict.fromkeys([BTC, *prices]):
        try:
            daily[sym] = _daily(sym)
        except Exception as exc:
            warnings.append(f"{sym} daily: {exc}")

    nav0 = book.snapshot()["total_equity"]
    peak = max(float(state.get("peak_equity") or 0.0), nav0)
    drawdown = max(0.0, 1.0 - nav0 / peak) if peak > 0 else 0.0
    rc["_drawdown"] = drawdown

    model = _get_model()
    now = pd.Timestamp(time.time(), unit="s")
    decisions: dict[str, SwingDecision] = {}
    for sym in prices:
        if sym in book.positions:
            book.positions[sym] = update_price_excursion(book.positions[sym], float(prices[sym]["close"].iloc[-1]))
        nav = book.snapshot()["total_equity"]
        decisions[sym] = decide_swing(
            sym,
            daily.get(sym),
            daily.get(BTC),
            bundle=model,
            runtime_config=rc,
            held_weight=book.value(sym) / max(nav, 1e-9),
            now=now,
        )

    # Sells first, so freed cash is available to new positions.
    for sym in sorted(decisions, key=lambda s: decisions[s].action not in ("EXIT", "TRIM")):
        d = decisions[sym]
        price = float(prices[sym]["close"].iloc[-1])
        problem: str | None = None
        if d.action == "EXIT":
            problem = _sell(book, sym, d, 1.0, execution, router, sim_ex)
        elif d.action == "TRIM":
            if book.positions[sym].get("last_trim_bar") == d.bar_date:
                d.action, d.reason = "HOLD", "Trend intact (already trimmed today)"
                continue
            nav = book.snapshot()["total_equity"]
            problem = _sell(
                book, sym, d, 1.0 - d.target_weight * nav / book.value(sym), execution, router, sim_ex
            )
        elif d.action == "BUY":
            if not bool(rc.get("trading_enabled", True)):
                problem = "Trading paused"
            else:
                problem = _buy(book, sym, d, rc, execution, router, sim_ex)
        else:
            _note(sym, price, d, d.action if d.action in ("WAIT", "BLOCK") else "CHECK")
        if problem:
            d.action, d.reason = "BLOCK", problem
            _note(sym, price, d, "BLOCK")

    snap = book.snapshot()
    nav = snap["total_equity"]
    exposure = sum(book.value(s) for s in book.positions)
    lead = max(decisions.values(), key=lambda x: (x.symbol in book.positions, x.trend_score), default=None)
    markers = [
        {
            "symbol": s,
            "timestamp": int(pd.Timestamp(prices[s]["timestamp"].iloc[-1]).timestamp()),
            "price": float(prices[s]["close"].iloc[-1]),
            "decision": {"BUY": "buy", "EXIT": "sell", "TRIM": "sell"}[d.action],
        }
        for s, d in decisions.items()
        if d.action in ("BUY", "EXIT", "TRIM")
    ]
    book.save(
        rc={
            "swing_snapshot": {s: d.to_dict() for s, d in decisions.items()},
            "swing_model": None
            if model is None
            else {k: model.get(k) for k in ("trained_at", "data_end", "symbols", "rows")},
            "swing_nav": round2(nav),
            "sim_open_positions_snapshot": _open_rows(book),
            "capital_snapshot": {k: round6(v) for k, v in snap.items()},
            "capital_safe_mode": False,
            "chart_decisions": (list(rc.get("chart_decisions") or []) + markers)[-400:],
        },
        peak_equity=max(peak, nav),
        drawdown=drawdown,
        current_exposure=round2(exposure),
        brain_score=float(sum(d.trend_score for d in decisions.values()) / max(len(decisions), 1)),
        brain_mode="SWING",
        risk_warning="; ".join(warnings)[:500],
        auto_response_snapshot={}
        if lead is None
        else {
            "ensemble": {
                "scenario": "TREND" if lead.trend_on else "RANGE",
                "dominant_strategy": STRATEGY,
                "confidence": lead.trend_score,
                "final_signal": lead.trend_score if lead.trend_on else 0.0,
                "action": "BUY" if lead.action == "BUY" else "SELL" if lead.action == "EXIT" else "WAIT",
            }
        },
        system_status="RUNNING",
        shutdown_reason="",
        failsafe_snapshot={"errors": len(warnings), "status": "RUNNING", "reason": ""},
    )
    record_heartbeat("swing_cycle")
    return {"ok": True, "nav": nav, "decisions": decisions}
