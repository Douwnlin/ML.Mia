"""
Trading cycle for the swing engine. Same tables, router and capital checks as `sim_runner`.

Positions and resting orders live in the `swing_book` table and change in one transaction with the
balance and trade records, so a crash, restart or simultaneous settings change cannot lose a trade.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from core.capital_guard import capital_snapshot
from core.config_runtime import clamp_runtime_config
from core.logger import log_event
from core.persistence import (
    SwingBookChanged,
    commit_swing_book,
    load_sim_state,
    load_sim_trades,
    load_swing_book,
    log_nav,
    save_sim_state,
    update_runtime_config,
)
from core import backup, learning, phone, self_check, trial as trials
from core.confidence_check import check_confidence, confidence_gap
from core.core_holding import decide_core, wanted_share
from core.markets import CRYPTO, FUND, MAX_SYMBOLS, is_fund, market_open, market_type
from core.position_management import excursion_metrics_at_close, new_position_id, update_price_excursion
from core.reality_check import reality_check
from core.replay import log_step
from core.runtime_health import record_heartbeat, traced
from core.swing_engine import (
    Signals,
    SwingDecision,
    closed_daily_bars,
    compute_signals,
    crypto_room,
    decide_dip,
    decide_swing,
    norm_symbol,
    profit_target,
)
from core.utils.rounding import round2, round6
from data.candles import load_ohlcv

STRATEGY = "SWING"
DIP_STRATEGY = "SWING_DIP"
DIP = "#DIP"
CORE_STRATEGY = "SWING_CORE"  # money that stays invested; never counted as a trade
CORE = "#CORE"
THROUGH = 0.0005  # a resting order fills only when price trades this far beyond it
CHECK_LOG_SEC = 900.0
MODEL_STALE_DAYS = 180
MAX_PRICE_JUMP = 0.5  # live price this far from the last daily close means a bad feed, not a trade
DIP_REVIEW = 8  # finished dip trades needed before they can be benched
DIP_BENCH_DAYS = 90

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

_models: dict[str, tuple[Any, dict[str, Any] | None]] = {}
_daily_cache: dict[str, tuple[str, pd.DataFrame]] = {}
_last_note: dict[str, tuple[str, float]] = {}
_signal_cache: dict[str, tuple[tuple, Signals]] = {}
_stats_cache: dict[str, Any] = {}
_failures = {"count": 0}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def swing_active(state: dict, runtime_config: dict) -> bool:
    """Paper mode only; LIVE and SANDBOX keep their existing path."""
    mode = str(state.get("execution_mode", "SIM") or "SIM").upper()
    return bool(state.get("running")) and mode == "SIM" and bool(runtime_config.get("swing_enabled", True))


def _get_model(kind: str) -> dict[str, Any] | None:
    """One model file per market type; reloaded when MIA has learned a new one."""
    version = learning.current_model(kind)
    hit = _models.get(kind)
    if hit is None or hit[0] != version:
        hit = (version, learning.load_current(kind))
        _models[kind] = hit
    return hit[1]


def _daily(symbol: str) -> pd.DataFrame:
    """Closed daily candles, refetched only until the latest finished day has arrived."""
    now = pd.Timestamp(time.time(), unit="s")
    want = str((now - pd.Timedelta(days=1)).date())
    hit = _daily_cache.get(symbol)
    if hit is not None and hit[0] == want:
        return hit[1]
    raw = load_ohlcv(symbol=symbol.replace("-", "/"), timeframe="1d", limit=300)
    bars = closed_daily_bars(raw, now, symbol)
    # Funds have no candle on weekends and holidays; their feed keeps its own short cache.
    if not is_fund(symbol) and len(bars) and str(bars.index[-1].date()) == want:
        _daily_cache[symbol] = (want, bars)
    return bars


def reset_caches() -> None:
    _daily_cache.clear()
    _last_note.clear()
    _signal_cache.clear()
    _stats_cache.clear()


def _signals(symbol: str, daily: pd.DataFrame | None, btc: pd.DataFrame | None, model: Any, now: pd.Timestamp) -> Signals:
    """Model scores change once a day; reuse them between polls."""
    last = lambda d: None if d is None or d.empty else (d.index[-1], float(d["close"].iloc[-1]))  # noqa: E731
    key = (last(daily), last(btc), id(model), now.date())
    hit = _signal_cache.get(symbol)
    if hit is None or hit[0] != key:
        try:
            sig = compute_signals(symbol, daily, btc, bundle=model, now=now)
        except Exception as exc:  # one broken coin must not stop the others
            log_event(f"swing signals {symbol}: {exc}", "ERROR")
            return Signals(symbol, problem="Signals unavailable")
        hit = (key, sig)
        _signal_cache[symbol] = hit
    return hit[1]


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
            "symbol": _symbol(symbol),
            "price": price,
            "scenario": "TREND" if d.trend_on else "NO_TREND",
            "strategy": _strategy(symbol),
            "confidence": d.trend_score,
            "action": "CHECK" if prev is not None and prev[0] == key else action,
            "reason": d.reason,
        }
    )


def _symbol(key: str) -> str:
    return key.split("#")[0]


def _strategy(key: str) -> str:
    return DIP_STRATEGY if key.endswith(DIP) else CORE_STRATEGY if key.endswith(CORE) else STRATEGY


class _Book:
    """
    Cash-basis equity, open positions and resting orders; every fill is persisted before the next one.

    Keys: "BTC-USD" is the trend position, "BTC-USD#DIP" the dip position in the same coin,
    "SPY#CORE" the part of a fund that stays invested.
    """

    def __init__(self, state: dict, stored: dict, prices: dict[str, pd.DataFrame]):
        self.equity = float(state.get("equity", 0.0) or 0.0)
        self.gain_pot = float(state.get("gain_pot", 0.0) or 0.0)
        self.epoch = int(stored["epoch"])
        self.positions: dict[str, dict] = stored["positions"]
        self.orders: dict[str, dict] = stored["orders"]
        self.prices = prices

    def price(self, key: str) -> float:
        return float(self.prices[_symbol(key)]["close"].iloc[-1])

    def is_open(self, key: str) -> bool:
        sym = _symbol(key)
        now = pd.Timestamp(time.time(), unit="s")
        return market_open(sym, now, pd.Timestamp(self.prices[sym]["timestamp"].iloc[-1]))

    def snapshot(self) -> dict[str, float]:
        return capital_snapshot(
            self.equity, self.gain_pot, self.positions, {k: self.prices[_symbol(k)] for k in self.positions}
        )

    def value(self, key: str) -> float:
        pos = self.positions.get(key)
        return 0.0 if pos is None else float(pos["quantity"]) * self.price(key)

    def pending_buys(self) -> float:
        return sum(float(o["size"]) for o in self.orders.values() if o["kind"] == "BUY")

    def commit(self, *, pnl: float = 0.0, trade: dict | None = None, audit: dict | None = None) -> None:
        commit_swing_book(self.epoch, self.positions, self.orders, pnl=pnl, trade=trade, audit=audit)
        self.equity += round2(pnl)


@dataclass
class _Desk:
    """Paper fills go through ExecutionModel; with a `broker`, only confirmed exchange fills are booked."""

    execution: Any
    router: Any
    sim_ex: Any
    rc: dict
    broker: Any = None  # execution.coinbase_live.CoinbaseLive in LIVE, None for paper

    def fee(self, symbol: str, notional: float, maker: bool) -> float:
        if is_fund(symbol):
            return notional * float(self.rc["fund_fee_rate"])
        return notional * float(self.rc["exec_maker_fee_rate"]) if maker else self.execution.apply_fees(notional)

    def price(self, bar: pd.Series, vol: float | None, side: str, size: float) -> float:
        px = float(bar["close"])
        kw = {
            "volatility": float(vol or 0.0) / 365.0**0.5 / 24.0**0.5,
            "candle_volume_notional": max(px * float(bar.get("volume", 0.0) or 0.0), 1e-12),
        }
        fn = self.execution.execute_entry if side == "buy" else self.execution.execute_exit
        return float(fn(px, "long" if side == "buy" else "short", size, **kw)[0])

    def route(self, symbol: str, side: str, qty: float, fill: float, ctx: dict) -> dict:
        self.sim_ex.prepare_fill(fill)
        return self.router.execute(symbol, side, qty, fill, capital_context=ctx)


def _in_trades(book: _Book) -> float:
    """Money in trades and on its way into them. The core makes room for trades, so it does not count here."""
    waiting = sum(float(o["size"]) for k, o in book.orders.items() if o["kind"] == "BUY" and not k.endswith(CORE))
    return sum(book.value(k) for k in book.positions if not k.endswith(CORE)) + waiting


def _crypto_risk(book: _Book, rc: dict, nav: float) -> float:
    """Share x volatility of all coins held or being bought, as if they were one position."""
    vols, total = rc.get("_vols") or {}, 0.0
    for key, p in book.positions.items():
        if not is_fund(_symbol(key)):
            total += book.value(key) * float(vols.get(_symbol(key)) or p.get("vol_forecast") or 0.0)
    for key, o in book.orders.items():
        if o["kind"] == "BUY" and not is_fund(_symbol(key)):
            total += float(o["size"]) * float(vols.get(_symbol(key)) or o.get("vol") or 0.0)
    return total / max(nav, 1e-9)


def _buy_size(book: _Book, d: SwingDecision, rc: dict) -> tuple[float, str | None]:
    cap = book.snapshot()
    nav = cap["total_equity"]
    held = _in_trades(book)
    size, small = d.target_weight * nav, 1.0
    if float(rc.get("_drawdown", 0.0)) >= float(rc.get("drawdown_protection_threshold", 0.20)) or rc.get("_below_normal"):
        small = 0.5  # deep drawdown, or results worse than normal: keep trading, at half size
    size *= small
    if not is_fund(d.symbol) and d.vol_forecast:
        room = crypto_room(rc, _crypto_risk(book, rc, nav), d.vol_forecast) * nav
        if room < 0.02 * nav * small:
            return 0.0, "Crypto risk limit reached: coins tend to fall together"
        size = min(size, room)
    size = min(size, float(rc.get("swing_max_exposure", 0.95)) * nav - held)
    spendable = cap["available_balance"] - book.pending_buys() - float(rc.get("capital_min_buffer_usd", 0.0))
    if rc.get("_exchange_cash") is not None:
        spendable = min(spendable, float(rc["_exchange_cash"]))
    size = min(size, spendable / (1.0 + float(rc["exec_fee_rate"])) * 0.995)
    if size < max(float(rc.get("sizing_min_trade_usd_sim", 10.0)), 0.02 * nav * small):
        return 0.0, f"Not enough free balance ({max(size, 0.0):.2f} USD left for this trade)"
    return size, None


def _audit(symbol: str, action: str, qty: float, fill: float, pnl: float | None, cost: float, strategy: str) -> dict:
    return {
        "timestamp": _now(),
        "symbol": symbol,
        "action": action,
        "size": qty,
        "price": fill,
        "value": qty * fill,
        "pnl": pnl,
        "entry_value": cost,
        "scenario": "TREND",
        "strategy": strategy,
    }


def _fill_buy(
    book: _Book, key: str, order: dict, desk: _Desk, limit: float | None, real: dict | None = None
) -> str | None:
    """Returns a problem, or None when filled. `limit` set → maker fill; `real` set → fill reported by the exchange."""
    symbol, size, maker = _symbol(key), float(order["size"]), limit is not None
    if real is not None:
        fill, qty, fee = real["price"], real["qty"], real["fee"]
        notional = qty * fill
    else:
        fill = limit if maker else desk.price(book.prices[symbol].iloc[-1], order.get("vol"), "buy", size)
        res = desk.route(
            symbol,
            "buy",
            size / fill,
            fill,
            {
                "available_balance": book.snapshot()["available_balance"],
                "fee_usd": desk.fee(symbol, size, maker),
                "min_buffer": float(desk.rc.get("capital_min_buffer_usd", 0.0)),
                "min_trade_quantity": float(desk.rc.get("min_trade_quantity", 0.0)),
            },
        )
        if str(res.get("status", "")).lower() != "filled":
            return f"Order not filled: {res.get('reason') or res.get('status')}"
        qty = float(res["size"])
        notional = qty * fill
        fee = desk.fee(symbol, notional, maker)
    old = book.positions.get(key)
    if old is not None:  # the core grows; trades never add to a position
        total = float(old["quantity"]) + qty
        old["entry"] = old["entry_price"] = (float(old["quantity"]) * float(old["entry"]) + notional) / total
        old["quantity"] = total
        for k, more in (("size_usd", notional), ("remaining_size_usd", notional), ("invested_amount", notional + fee), ("entry_fee_remaining", fee), ("cost_usd", notional + fee)):
            old[k] = float(old[k]) + more
    book.positions[key] = old or {
        "timestamp": _now(),
        "symbol": symbol,
        "scenario": "TREND",
        "strategy": _strategy(key),
        "side": "long",
        "entry": fill,
        "entry_price": fill,
        "quantity": qty,
        "size_usd": notional,
        "remaining_size_usd": notional,
        "invested_amount": notional + fee,
        "entry_fee_remaining": fee,
        "booked_pnl": 0.0,
        "confidence": order.get("confidence"),
        "position_id": new_position_id(),
        "opened_at_unix": time.time(),
        "excursion_high": fill,
        "excursion_low": fill,
        "vol_forecast": order.get("vol"),
        "sizing_source": order.get("sizing_source"),
        "edge_prob": order.get("edge_prob"),
        "confidence_gap": order.get("confidence_gap"),
        "cost_usd": notional + fee,
        "dip_prob": order.get("dip_prob"),
        "take_profit": None if key.endswith((DIP, CORE)) else profit_target(fill, order.get("vol"), desk.rc, symbol),
        "last_trim_bar": order["bar_date"],
    }
    book.orders.pop(key, None)
    book.commit(audit=_audit(symbol, "BUY", qty, fill, None, notional, book.positions[key]["strategy"]))
    log_step(
        {
            "time": _now(),
            "symbol": symbol,
            "price": fill,
            "scenario": "TREND",
            "strategy": book.positions[key]["strategy"],
            "confidence": order.get("confidence"),
            "action": "BUY",
            "reason": order["reason"],
            "size": round2(notional),
            "order": "limit" if maker else "market",
        }
    )
    return None


def _fill_sell(
    book: _Book, key: str, order: dict, desk: _Desk, limit: float | None, real: dict | None = None
) -> str | None:
    symbol, pos, maker = _symbol(key), book.positions[key], limit is not None
    full = order["kind"] == "EXIT"
    qty_open = float(pos["quantity"])
    if real is not None:
        qty, fill = min(qty_open, real["qty"]), real["price"]
        # Sold in part only: the rest stays a position and is decided again next time.
        full = full and desk.broker.is_dust(symbol, qty_open - qty, fill)
    else:
        qty = qty_open if full else min(qty_open, float(order["quantity"]))
        fill = limit if maker else desk.price(book.prices[symbol].iloc[-1], order.get("vol"), "sell", qty * book.price(key))
        res = desk.route(
            symbol,
            "sell",
            qty,
            fill,
            {"has_open_position": True, "max_sell_quantity": qty_open, "available_balance": 0.0},
        )
        if str(res.get("status", "")).lower() != "filled":
            return f"Exit not filled: {res.get('reason') or res.get('status')}"
        if not full:
            qty = float(res["size"])
    share = 1.0 if full else qty / qty_open
    entry = float(pos["entry"])
    fee_in = float(pos["entry_fee_remaining"]) * share
    fee_out = real["fee"] if real is not None else desk.fee(symbol, qty * fill, maker)
    gross = (fill - entry) * qty
    pnl = gross - fee_in - fee_out
    booked = float(pos.get("booked_pnl", 0.0)) + pnl
    exc = excursion_metrics_at_close(pos=pos, exit_price=fill, side="long") if full else {}
    trade = {
        "timestamp": pos["timestamp"],
        "symbol": symbol,
        "scenario": pos.get("scenario"),
        "strategy": pos["strategy"],
        "side": "long",
        "entry": entry,
        "exit": fill,
        "gross_pnl": gross,
        "fees": fee_in + fee_out,
        "pnl": pnl,
        **exc,
        "duration_sec": time.time() - float(pos["opened_at_unix"]) if full else None,
        "market_regime": "TREND",
        "execution_mode": "LIVE" if desk.broker else "SIM",
        "features_json": json.dumps(
            {
                "exit_reason": order["tag"],
                "full_position_close": full,
                "position_id": pos.get("position_id"),
                "position_pnl": round2(booked),
                "closed_notional_usd": qty * entry,
                "vol_forecast": pos.get("vol_forecast"),
                "sizing_source": pos.get("sizing_source"),
                "edge_prob": pos.get("edge_prob"),
                "confidence_gap": pos.get("confidence_gap"),
                "position_return": round6(booked / float(pos["cost_usd"])) if pos.get("cost_usd") else None,
                "dip_prob": pos.get("dip_prob"),
                "predicted_confidence": pos.get("confidence"),
                "order": "limit" if maker else "market",
            }
        ),
    }
    if full:
        book.positions.pop(key)
    else:
        for k in ("quantity", "size_usd", "remaining_size_usd", "invested_amount", "entry_fee_remaining"):
            pos[k] = float(pos[k]) * (1.0 - share)
        pos["booked_pnl"] = booked
        if order["tag"] == "profit_target":
            pos["take_profit"] = None
        else:
            pos["last_trim_bar"] = order["bar_date"]
    book.orders.pop(key, None)
    book.commit(pnl=pnl, trade=trade, audit=_audit(symbol, "SELL", qty, fill, pnl, qty * entry, pos["strategy"]))
    _stats_cache.clear()
    log_step(
        {
            "time": _now(),
            "symbol": symbol,
            "price": fill,
            "scenario": pos.get("scenario"),
            "strategy": pos["strategy"],
            "action": "EXIT",
            "reason": order["reason"],
            "pnl": round2(pnl),
            "size": round2(qty * fill),
            "order": "limit" if maker else "market",
        }
    )
    return None


def _fill(
    book: _Book, key: str, order: dict, desk: _Desk, limit: float | None, real: dict | None = None
) -> str | None:
    return (_fill_buy if order["kind"] == "BUY" else _fill_sell)(book, key, order, desk, limit, real)


# ---- real orders -----------------------------------------------------------

LIVE_SLIP = 0.01  # orders that must fill now accept at most this much worse than the last price


def _live_submit(book: _Book, key: str, order: dict, desk: _Desk, limit: float, now_or_never: bool = False) -> str | None:
    """Store the order first, then send it. A crash in between is repaired by `work_live_orders`."""
    sym, buy = _symbol(key), order["kind"] == "BUY"
    if order["kind"] == "EXIT":
        want = float(book.positions[key]["quantity"])
    else:
        want = float(order["size"]) / limit if buy else float(order["quantity"])
    problem = desk.broker.size_problem(sym, want, limit)
    if problem and order["kind"] == "EXIT" and sym in desk.broker.products:
        # Worth less than Coinbase's smallest order: close it in the books, the crumbs stay on Coinbase.
        order = {**order, "reason": "Too small to sell on Coinbase"}
        return _fill(book, key, order, desk, None, {"qty": want, "price": limit, "fee": 0.0})
    if problem:
        return problem
    book.orders[key] = {
        **order,
        "limit": limit,
        "base": desk.broker.round_qty(sym, want),
        "stage": "now" if now_or_never else "limit",
        "client_id": str(uuid.uuid4()),
        "exchange_id": None,
        "placed_unix": time.time(),
        "fills": [],
    }
    book.commit()
    _live_send(book, key, desk)
    return None


def _live_send(book: _Book, key: str, desk: _Desk) -> None:
    from execution.coinbase_live import Rejected, Unclear

    o = book.orders[key]
    until = None
    if o["stage"] == "limit":
        until = float(o["placed_unix"]) + float(desk.rc["swing_limit_wait_hours"]) * 3600.0
    try:
        o["exchange_id"] = desk.broker.place(
            o["client_id"], _symbol(key), "buy" if o["kind"] == "BUY" else "sell", o["base"], o["limit"], until
        )
        book.commit()
    except Unclear as exc:
        log_event(f"LIVE {o['kind']} {key}: {exc}; checking again", "WARNING")
    except Rejected as exc:
        log_event(f"LIVE {o['kind']} {key} refused: {exc}", "ERROR")
        o["refused"] = str(exc)
        _live_finish(book, key, o, desk)


def _live_finish(book: _Book, key: str, o: dict, desk: _Desk) -> None:
    """Book what the exchange really filled, across both stages of the order."""
    qty = sum(f["qty"] for f in o["fills"])
    if qty > 0:
        real = {
            "qty": qty,
            "price": sum(f["qty"] * f["price"] for f in o["fills"]) / qty,
            "fee": sum(f["fee"] for f in o["fills"]),
        }
        _fill(book, key, o, desk, None, real)
        return
    book.orders.pop(key, None)
    book.commit()
    log_step(
        {
            "time": _now(),
            "symbol": _symbol(key),
            "price": o["limit"],
            "action": "BLOCK",
            "reason": f"Coinbase refused the order: {o['refused']}" if o.get("refused") else "Order ended without a fill",
        }
    )


def work_live_orders(book: _Book, desk: _Desk, *, wind_down: bool = False) -> None:
    """
    Follow every real order to its end. `wind_down`: MIA was stopped, so cancel what is still waiting and
    start nothing new.
    """
    from execution.coinbase_live import Rejected, Unclear

    for key in list(book.orders):
        o = book.orders[key]
        if not o.get("exchange_id"):
            # Sent without a confirmed answer: the same ID returns the original order if it exists.
            _live_send(book, key, desk)
            if key not in book.orders or not o.get("exchange_id"):
                continue
        try:
            st = desk.broker.order(o["exchange_id"])
            if not st["done"]:
                waited = time.time() - float(o["placed_unix"])
                late = waited >= float(desk.rc["swing_limit_wait_hours"]) * 3600.0
                paused = o["kind"] == "BUY" and not bool(desk.rc.get("trading_enabled", True))
                hurry = o["kind"] != "BUY" and bool(desk.rc.get("live_sell_all"))
                if wind_down or late or paused or hurry:
                    desk.broker.cancel(o["exchange_id"])
                    o["ended_by_mia"] = True
                    book.commit()
                continue
        except (Unclear, Rejected) as exc:
            log_event(f"LIVE order check {key}: {exc}", "WARNING")
            continue
        if st["qty"] > 0:
            o["fills"].append({k: st[k] for k in ("qty", "price", "fee")})
        rest = float(o["base"]) - st["qty"]
        paused = o["kind"] == "BUY" and not bool(desk.rc.get("trading_enabled", True))
        # Follow up at market only right after the wait. An order the user cancelled on Coinbase, or one that
        # ended while MIA was closed, gets a fresh decision instead of a stale purchase.
        ours = o.get("ended_by_mia") or st["status"] == "EXPIRED"
        recent = time.time() - float(o["placed_unix"]) < float(desk.rc["swing_limit_wait_hours"]) * 3600.0 + 1800.0
        retry = o["stage"] == "limit" and ours and recent and not (wind_down or paused)
        if retry and _symbol(key) in book.prices:
            last = book.price(key)
            if not desk.broker.is_dust(_symbol(key), rest, last):
                o.update(
                    stage="now",
                    base=desk.broker.round_qty(_symbol(key), rest),
                    limit=last * (1.0 + LIVE_SLIP if o["kind"] == "BUY" else 1.0 - LIVE_SLIP),
                    client_id=str(uuid.uuid4()),
                    exchange_id=None,
                )
                book.commit()
                _live_send(book, key, desk)
                continue
        _live_finish(book, key, o, desk)


def _live_mismatch(book: _Book, desk: _Desk, balances: dict) -> str | None:
    """Coins MIA recorded but Coinbase does not hold, for example after a manual sale."""
    need: dict[str, float] = {}
    for key, p in book.positions.items():
        need[_symbol(key)] = need.get(_symbol(key), 0.0) + float(p["quantity"])
    busy = {_symbol(k) for k in book.orders}
    for sym, qty in need.items():
        have = balances.get(sym.split("-")[0], {"available": 0.0, "hold": 0.0})
        if sym not in busy and have["available"] + have["hold"] < qty * 0.999:
            coin = sym.split("-")[0]
            return (
                f"Coinbase holds {have['available'] + have['hold']:.6g} {coin}, but MIA recorded {qty:.6g}. "
                "MIA has paused so it cannot sell the wrong amount."
            )
    return None


def _range_since(book: _Book, key: str, since_unix: float) -> tuple[float, float]:
    """Lowest/highest price traded after a moment: whole candles that opened later, plus the last price."""
    df, px = book.prices[_symbol(key)], book.price(key)
    later = df[pd.to_datetime(df["timestamp"]) >= pd.Timestamp(since_unix, unit="s")]
    if later.empty:
        return px, px
    return min(px, float(later["low"].min())), max(px, float(later["high"].max()))


def _work_orders(book: _Book, desk: _Desk) -> None:
    """Fill resting orders the market traded through; send the rest to market once the wait is over."""
    if desk.broker is not None:
        work_live_orders(book, desk)
        return
    for key, o in list(book.orders.items()):
        orphan = o["kind"] != "BUY" and key not in book.positions
        paused = o["kind"] == "BUY" and not bool(desk.rc.get("trading_enabled", True))
        if orphan or paused:
            book.orders.pop(key)
            book.commit()
            continue
        if not book.is_open(key):
            continue  # stays in the book until the market opens again
        low, high = _range_since(book, key, float(o["placed_unix"]))
        limit = float(o["limit"])
        # Touching the price is not enough: other orders were queued there first.
        hit = low < limit * (1.0 - THROUGH) if o["kind"] == "BUY" else high > limit * (1.0 + THROUGH)
        expired = time.time() - float(o["placed_unix"]) >= float(desk.rc["swing_limit_wait_hours"]) * 3600.0
        if hit or expired:
            problem = _fill(book, key, o, desk, limit if hit else None)
            if problem:
                book.orders.pop(key, None)
                book.commit()
                log_event(f"swing order {o['kind']} {key}: {problem}", "WARNING")


def _work_targets(book: _Book, desk: _Desk) -> None:
    for key, pos in list(book.positions.items()):
        target = pos.get("take_profit")
        if not target or key in book.orders or not book.is_open(key):
            continue
        if desk.broker is not None:
            high = book.price(key)  # sell only when the target price is really there now
        else:
            _, high = _range_since(book, key, float(pos["opened_at_unix"]))
        if high > float(target) * (1.0 + THROUGH):
            part = float(desk.rc["swing_target_fraction"])
            order = {
                "kind": "TRIM",
                "tag": "profit_target",
                "quantity": float(pos["quantity"]) * part,
                "reason": f"Profit target reached: {part:.0%} sold, rest keeps running",
                "bar_date": pos["last_trim_bar"],
            }
            if desk.broker is not None:
                order.update(vol=pos.get("vol_forecast"), confidence=pos.get("confidence"))
                problem = _live_submit(book, key, order, desk, float(target))
                if problem:  # half is too small to sell: let the whole position run
                    pos["take_profit"] = None
                    book.commit()
            else:
                problem = _fill(book, key, order, desk, float(target))
            if problem:
                log_event(f"swing target {key}: {problem}", "WARNING")


def _submit(book: _Book, key: str, d: SwingDecision, kind: str, tag: str, desk: _Desk, now: bool = False, **qty: float) -> str | None:
    order = {
        "kind": kind,
        "tag": tag,
        "reason": d.reason,
        "bar_date": d.bar_date,
        "vol": d.vol_forecast,
        "confidence": d.dip_prob if key.endswith(DIP) else d.trend_score,
        "sizing_source": d.sizing_source,
        "edge_prob": d.edge_prob,
        "confidence_gap": confidence_gap(d),
        "dip_prob": d.dip_prob,
        **qty,
    }
    if desk.broker is not None:
        urgent = tag == "sell_all"
        limit = book.price(key) * (1.0 - LIVE_SLIP if urgent else 1.0)
        return _live_submit(book, key, order, desk, limit, now_or_never=urgent)
    if now or not bool(desk.rc.get("swing_limit_orders", True)):
        return _fill(book, key, order, desk, None)
    book.orders[key] = {**order, "limit": book.price(key), "placed_unix": time.time()}
    book.commit()
    return None


def _work_core(book: _Book, sigs: dict[str, Signals], decisions: dict[str, SwingDecision], chosen: list[str], desk: _Desk) -> dict[str, str]:
    """Paper only: look after the part that stays invested. Returns the month of the last look per fund."""
    rc = desk.rc
    reviewed = dict(rc.get("swing_core_month") or {})
    funds = [s for s in chosen if is_fund(s)]
    held = [_symbol(k) for k in book.positions if k.endswith(CORE)]
    ready = all(s in sigs and not sigs[s].problem and book.is_open(s) for s in {*funds, *held})
    if not (funds or held) or not ready or any(k.endswith(CORE) for k in book.orders):
        return reviewed
    nav = book.snapshot()["total_equity"]
    share = {s: book.value(s + CORE) / nav for s in held}
    paused = not bool(rc.get("trading_enabled", True))
    buys = [
        (d.symbol, d.target_weight, d.vol_forecast)
        for k, d in decisions.items()
        if d.action == "BUY" and not paused and not k.endswith(DIP) and k not in book.orders and book.is_open(k)
    ]
    look = dict(reviewed)
    month = max(sigs[s].bar_date for s in {*funds, *held})[:7]
    orders = decide_core(
        rc, {s: sigs[s].vol for s in funds}, share, _in_trades(book) / nav, wanted_share(rc, buys, _crypto_risk(book, rc, nav)), look, month
    )
    for s in held:
        if s not in funds:
            orders = [o for o in orders if o.symbol != s]
            d = SwingDecision(s, "EXIT", "You no longer trade this market", bar_date=sigs[s].bar_date, vol_forecast=sigs[s].vol)
            _submit(book, s + CORE, d, "EXIT", "core", desk)
    for o in orders:
        key, sig = o.symbol + CORE, sigs[o.symbol]
        d = SwingDecision(o.symbol, o.kind, o.reason, bar_date=sig.bar_date, vol_forecast=sig.vol)
        if o.kind == "BUY":
            if paused:
                look.pop(o.symbol, None)  # looked at again as soon as MIA may buy
                continue
            spendable = book.snapshot()["available_balance"] - book.pending_buys() - float(rc.get("capital_min_buffer_usd", 0.0))
            size = min(o.share * nav, spendable * 0.99)
            if size < float(rc.get("sizing_min_trade_usd_sim", 10.0)):
                continue
            problem = _submit(book, key, d, "BUY", "core", desk, size=size)
        else:
            problem = _submit(book, key, d, o.kind, "core", desk, now=o.now, quantity=o.share * nav / book.price(key))
        if problem:
            look.pop(o.symbol, None)
            log_event(f"core {o.kind} {o.symbol}: {problem}", "WARNING")
    return look


def dips_benched(trades: list[dict], now_unix: float) -> bool:
    """
    Pause new dip trades after a losing run. The dip model's skill has faded before, so it has to keep
    earning its place: the last DIP_REVIEW finished dips must not lose money overall.
    """
    done = []
    for t in trades:  # newest first
        if t.get("strategy") != DIP_STRATEGY:
            continue
        try:
            f = json.loads(t.get("features_json") or "{}")
        except (TypeError, ValueError):
            continue
        if f.get("full_position_close"):
            ended = pd.Timestamp(t["timestamp"]).timestamp() + float(t.get("duration_sec") or 0.0)
            done.append((ended, float(t["pnl"])))
    recent = done[:DIP_REVIEW]
    if len(recent) < DIP_REVIEW or sum(x[1] for x in recent) >= 0:
        return False
    return now_unix - recent[0][0] < DIP_BENCH_DAYS * 86400.0


def confidence_pairs(trades: list[dict]) -> list[tuple[float, float]]:
    """(ML confidence at entry, final return) for every finished trend position."""
    out = []
    for t in trades:
        try:
            f = json.loads(t.get("features_json") or "{}")
        except (TypeError, ValueError):
            continue
        if t.get("strategy") == STRATEGY and f.get("full_position_close"):
            if f.get("confidence_gap") is not None and f.get("position_return") is not None:
                out.append((float(f["confidence_gap"]), float(f["position_return"])))
    return out


def position_returns(trades: list[dict]) -> list[float]:
    """Result of every finished trade, newest first. The core is not a trade."""
    out = []
    for t in trades:
        if t.get("strategy") == CORE_STRATEGY:
            continue
        try:
            f = json.loads(t.get("features_json") or "{}")
        except (TypeError, ValueError):
            continue
        if f.get("full_position_close") and f.get("position_return") is not None:
            out.append(float(f["position_return"]))
    return out


def _history(epoch: int) -> dict[str, Any]:
    """Trade-derived numbers, recomputed only after a sale or an account reset."""
    if _stats_cache.get("epoch") != epoch:
        trades = load_sim_trades(limit=2000)
        _stats_cache.update(epoch=epoch, stats=closed_position_stats(trades), trades=trades, confidence=check_confidence(confidence_pairs(trades)))
    return _stats_cache


def _price_problem(df: pd.DataFrame, daily: pd.DataFrame | None) -> str | None:
    px = float(df["close"].iloc[-1]) if len(df) else 0.0
    if not (px > 0 and px < float("inf")):
        return "no valid price"
    if daily is not None and len(daily):
        ref = float(daily["close"].iloc[-1])
        if abs(px / ref - 1.0) > MAX_PRICE_JUMP:
            return f"price {px:.6g} is far from the last daily close {ref:.6g}"
    return None


def swing_backoff(ok: bool, alerts: Any, error: str = "") -> float:
    """Extra seconds to wait after repeated failures; alerts once per outage."""
    if ok:
        if _failures["count"] >= 5:
            alerts.alert("INFO", "Swing engine recovered")
        _failures["count"] = 0
        return 0.0
    _failures["count"] += 1
    if _failures["count"] == 5:
        alerts.alert("CRITICAL", f"Swing engine failed 5 times in a row: {error}")
        phone.tell("failing", "MIA cannot check the markets. She keeps trying. Look at MIA if this lasts.")
    return float(min(300, 10 * 2 ** min(_failures["count"], 5)))


def closed_position_stats(trades: list[dict]) -> dict[str, Any]:
    """
    Win rate per finished position, not per sale: partial profit sales would otherwise count as extra
    wins and hide a losing remainder.
    """
    results = []
    for t in trades:
        if t.get("strategy") == CORE_STRATEGY:
            continue
        try:
            f = json.loads(t.get("features_json") or "{}")
        except (TypeError, ValueError):
            continue
        if f.get("full_position_close") and f.get("position_pnl") is not None:
            results.append(float(f["position_pnl"]))
    wins, losses = [x for x in results if x > 0], [x for x in results if x <= 0]
    return {
        "positions": len(results),
        "win_rate": round(len(wins) / len(results), 4) if results else None,
        "avg_win_usd": round2(sum(wins) / len(wins)) if wins else None,
        "avg_loss_usd": round2(sum(losses) / len(losses)) if losses else None,
        "net_usd": round2(sum(results)),
    }


def _open_rows(book: _Book) -> list[dict]:
    rows = []
    for key, p in book.positions.items():
        mark, qty, entry = book.price(key), float(p["quantity"]), float(p["entry"])
        rows.append(
            {
                "symbol": _symbol(key),
                "strategy": p.get("strategy"),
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
                "take_profit": p.get("take_profit"),
                "trailing_stop": None,
                "highest_price": p.get("excursion_high"),
                "ml_exit": None,
            }
        )
    return rows


@traced("swing_cycle")
def run_swing_cycle(
    state: dict,
    *,
    execution: Any,
    router: Any,
    sim_ex: Any,
    alerts: Any,
    broker: Any = None,
    sell_all: bool = False,
) -> dict[str, Any]:
    """One decision round. Paper by default; with `broker`, orders are real and in the broker's currency."""
    rc = clamp_runtime_config(state.get("runtime_config") or {})
    stored = load_swing_book()
    if not stored["positions"] and (rc.get("swing_positions") or rc.get("swing_orders")):
        # First run after the upgrade: move the book out of the settings blob.
        stored["positions"], stored["orders"] = rc.get("swing_positions") or {}, rc.get("swing_orders") or {}
        commit_swing_book(stored["epoch"], stored["positions"], stored["orders"])
        update_runtime_config(lambda c: {k: v for k, v in c.items() if k not in ("swing_positions", "swing_orders")})
    held = list(dict.fromkeys(_symbol(k) for k in [*stored["positions"], *stored["orders"]]))
    symbols = list(dict.fromkeys([norm_symbol(x) for x in (state.get("symbols") or [])] + held))
    timeframe = str(state.get("timeframe") or "1m")
    timeframe = timeframe if timeframe in ("1m", "5m", "15m") else "1m"

    symbols = symbols[: max(MAX_SYMBOLS, len(held))]
    rc["_markets"] = len(symbols)
    kinds = {sym: market_type(sym) for sym in symbols}
    contexts = [k.context for k in (CRYPTO, FUND) if k in kinds.values()]

    prices: dict[str, pd.DataFrame] = {}
    warnings: list[str] = []
    daily: dict[str, pd.DataFrame] = {}
    for sym in dict.fromkeys([*contexts, *symbols]):
        try:
            daily[sym] = _daily(sym)
        except Exception as exc:
            warnings.append(f"{sym} daily: {exc}")
    for sym in symbols:
        try:
            pair = sym.replace("-", "/") if broker is None else f"{sym.split('-')[0]}/{broker.quote}"
            df = load_ohlcv(symbol=pair, timeframe=timeframe, limit=300)
            bad = _price_problem(df, daily.get(sym))
        except Exception as exc:
            bad = str(exc)
        if bad:
            warnings.append(f"{sym} price: {bad}")
        else:
            prices[sym] = df
    missing_held = [s for s in held if s not in prices]
    if missing_held:
        # Portfolio value is unknown without every held price; do nothing rather than size on a guess.
        msg = f"No price for open position(s) {', '.join(missing_held)}; waiting"
        alerts.alert("WARNING", msg)
        save_sim_state(risk_warning=msg, updated_at=_now())
        return {"ok": False, "reason": msg}

    book = _Book(state, stored, prices)
    # Money taken out is not a loss: count withdrawals when judging the drawdown.
    withdrawn = float(rc.get("cumulative_withdrawals", 0.0) or 0.0)
    nav0 = book.snapshot()["total_equity"] + withdrawn
    peak = max(float(state.get("peak_equity") or 0.0), nav0)
    drawdown = max(0.0, 1.0 - nav0 / peak) if peak > 0 else 0.0
    rc["_drawdown"] = drawdown

    if sell_all:
        rc["trading_enabled"] = False  # also cancels purchases that are still waiting
    desk = _Desk(execution, router, sim_ex, rc, broker)
    _work_orders(book, desk)
    if broker is not None:
        balances = broker.balances()
        rc["_exchange_cash"] = balances.get(broker.quote, {}).get("available", 0.0)
        mismatch = _live_mismatch(book, desk, balances)
        if mismatch:
            save_sim_state(risk_warning=mismatch, updated_at=_now())
            phone.tell("mismatch", "MIA paused: Coinbase holds less than she recorded. Open MIA to see what is missing.")
            return {"ok": False, "reason": mismatch}
    base, worth = float(state.get("starting_capital") or 0.0), nav0 - withdrawn
    if broker is None:
        base, worth = float(rc.get("loss_base") or 0.0) or base, nav0
    if rc.get("live_loss_stop") or worth < base * (1.0 - float(rc.get("live_max_loss", 0.2))):
        if not rc.get("live_loss_stop"):
            update_runtime_config(lambda c: {**c, "live_loss_stop": True})
            alerts.alert("CRITICAL", f"{'SIM' if broker is None else 'LIVE'} loss limit reached: no new purchases")
            phone.tell("loss", "The loss limit was reached. MIA buys nothing new until you press START.")
        rc["trading_enabled"] = False
        warnings.append("Loss limit reached. MIA buys nothing new and only manages what it holds.")
    normal = reality_check(position_returns(_history(book.epoch)["trades"]), rc["swing_profile"], not any(map(is_fund, symbols)))
    rc["_below_normal"] = normal["status"] == "below"
    if rc["_below_normal"]:
        phone.tell("below", "The latest trades did worse than normal bad luck. New purchases are half size for now.")
        warnings.append("The latest trades did worse than normal bad luck. New purchases are half size until a later check is better.")
    _work_targets(book, desk)

    models = {k: _get_model(k) for k in {x.name for x in kinds.values()}}
    now = pd.Timestamp(time.time(), unit="s")
    sigs = {s: _signals(s, daily.get(s), daily.get(kinds[s].context), models[kinds[s].name], now) for s in prices}
    rc["_vols"] = {s: x.vol for s, x in sigs.items()}
    for key in book.positions:
        book.positions[key] = update_price_excursion(book.positions[key], book.price(key))
    decisions: dict[str, SwingDecision] = {}
    nav = book.snapshot()["total_equity"]
    for sym, sig in sigs.items():
        decisions[sym] = decide_swing(sig, rc, book.value(sym) / max(nav, 1e-9))
        opened = None
        if sym + DIP in book.positions:
            opened = pd.Timestamp(float(book.positions[sym + DIP]["opened_at_unix"]), unit="s").normalize()
        held_bars = 0 if opened is None or sym not in daily else int((daily[sym].index >= opened).sum())
        decisions[sym + DIP] = decide_dip(sig, rc, None if opened is None else str(opened.date()), held_bars)

    if sell_all:
        for key, d in decisions.items():
            d.action, d.reason = ("EXIT", "You chose to sell everything") if key in book.positions else ("WAIT", "Selling everything")

    core_month = rc.get("swing_core_month") or {}
    if broker is None and not sell_all:
        core_month = _work_core(book, sigs, decisions, [norm_symbol(x) for x in (state.get("symbols") or [])], desk)

    # Sells first, so freed cash is available; then trends; then the best-scored dips.
    rank = {"EXIT": 0, "TRIM": 0}
    order = sorted(
        decisions,
        key=lambda k: (rank.get(decisions[k].action, 1), k.endswith(DIP), -(decisions[k].dip_prob or 0.0)),
    )
    for key in order:
        d, price = decisions[key], book.price(key)
        if key in book.orders:
            d.action, d.reason = "HOLD", f"{book.orders[key]['kind']} order resting at {book.orders[key]['limit']:.6g}"
            continue
        if d.action in ("BUY", "TRIM", "EXIT") and not book.is_open(key):
            d.reason = f"{d.action.capitalize()} when the market opens: {d.reason}"
            d.action = "WAIT" if d.action == "BUY" else "HOLD"
            _note(key, price, d, d.action if d.action == "WAIT" else "CHECK")
            continue
        problem: str | None = None
        if d.action == "EXIT":
            tag = "sell_all" if sell_all else "dip_exit" if key.endswith(DIP) else "trend_end"
            problem = _submit(book, key, d, "EXIT", tag, desk)
        elif d.action == "TRIM":
            if book.positions[key].get("last_trim_bar") == d.bar_date:
                d.action, d.reason = "HOLD", "Trend intact (already trimmed today)"
                continue
            keep = d.target_weight * book.snapshot()["total_equity"] / price
            problem = _submit(
                book, key, d, "TRIM", "risk_trim", desk, quantity=float(book.positions[key]["quantity"]) - keep
            )
        elif d.action == "BUY":
            dips = {k for k in [*book.positions, *book.orders] if k.endswith(DIP)}
            if not bool(rc.get("trading_enabled", True)):
                problem = "Trading paused"
            elif key.endswith(DIP) and dips_benched(_history(book.epoch)["trades"], time.time()):
                problem = f"Dip trades paused: last {DIP_REVIEW} lost money overall"
            elif key.endswith(DIP) and len(dips) >= int(rc["swing_dip_max_open"]):
                problem = "Dip limit reached: one open at a time" if len(dips) == 1 else "Dip limit reached"
            else:
                size, problem = _buy_size(book, d, rc)
                if problem is None:
                    problem = _submit(book, key, d, "BUY", "entry", desk, size=size)
        elif not key.endswith(DIP) or d.action != "WAIT":
            _note(key, price, d, d.action if d.action in ("WAIT", "BLOCK") else "CHECK")
        if problem:
            d.action, d.reason = "BLOCK", problem
            _note(key, price, d, "BLOCK")

    snap = book.snapshot()
    nav = snap["total_equity"]
    exposure = sum(book.value(s) for s in book.positions)
    lead = max(decisions.values(), key=lambda x: (x.action == "BUY", x.symbol in book.positions, x.trend_score), default=None)
    markers = [
        {
            "symbol": _symbol(s),
            "timestamp": int(pd.Timestamp(prices[_symbol(s)]["timestamp"].iloc[-1]).timestamp()),
            "price": book.price(s),
            "decision": {"BUY": "buy", "EXIT": "sell", "TRIM": "sell"}[d.action],
        }
        for s, d in decisions.items()
        if d.action in ("BUY", "EXIT", "TRIM")
    ]
    for kind, model in models.items():
        if model is None:
            warnings.append(f"No {kind} model: sizing uses recent volatility, no dip trades")
        elif (now - pd.Timestamp(model.get("data_end") or now)).days > MODEL_STALE_DAYS:
            warnings.append(f"The {kind} model is out of date: learning has not worked for months")
    if broker is None:
        trial = trials.follow(rc.get("trial"), rc["swing_profile"], list(state.get("symbols") or symbols), nav + withdrawn, time.time())
        if rc.get("live_loss_stop") or worth < base * (1.0 - float(rc.get("live_max_loss", 0.2))):
            trials.note(trial, "Loss limit reached")
        if rc["_below_normal"]:
            trials.note(trial, "Trades worse than normal bad luck")
        result = trials.verdict(trial, _history(book.epoch)["trades"], self_check.latest(), time.time())
        trials.save(result)
    patch = {
        "swing_snapshot": {s: d.to_dict() for s, d in decisions.items()},
        "swing_model": {
            kind: None if m is None else {k: m.get(k) for k in ("trained_at", "data_end", "symbols", "rows", "size_with_ml")}
            for kind, m in models.items()
        },
        "swing_nav": round2(nav),
        "swing_stats": _history(book.epoch)["stats"],
        "swing_confidence_check": _history(book.epoch)["confidence"],
        "swing_reality_check": normal,
        "swing_core_month": core_month,
        **({"trial": trial, "trial_result": result} if broker is None else {}),
        "sim_open_positions_snapshot": _open_rows(book),
        "capital_snapshot": {k: round6(v) for k, v in snap.items()},
        "capital_safe_mode": False,
        "chart_decisions": (list(rc.get("chart_decisions") or []) + markers)[-400:],
    }
    if load_swing_book()["epoch"] != book.epoch:
        raise SwingBookChanged("paper account was reset; cycle abandoned")
    commit_swing_book(book.epoch, book.positions, book.orders)
    update_runtime_config(lambda c: {**clamp_runtime_config(c), **patch})
    save_sim_state(
        updated_at=_now(),
        peak_equity=max(peak, nav + withdrawn),
        drawdown=drawdown,
        current_exposure=round2(exposure),
        brain_score=float(sum(x.trend_score for x in sigs.values()) / max(len(sigs), 1)),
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
        failsafe_snapshot={"errors": len(warnings), "status": "RUNNING", "reason": ""},
    )
    log_nav(time.time(), nav)
    record_heartbeat("swing_cycle")
    learning.tick()
    backup.tick()
    phone.offline_soon()
    if broker is None:
        self_check.tick(trial)
    return {"ok": True, "nav": nav, "decisions": decisions}
