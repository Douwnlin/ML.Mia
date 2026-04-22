"""
Self-optimising TP/SL: learn from per-trade MFE/MAE, regime, and grade; refresh suggestions periodically.

Opt-in via runtime_config `tpsl_adaptive_enabled`. Does not replace risk / trailing / ML exit — only suggests
`take_profit_pct` / `stop_loss_pct` for new entries (and optionally writes base config when enabled).
"""

from __future__ import annotations

import json
import time
from typing import Any


def _num(x: Any, default: float = 0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    q = max(0.0, min(1.0, float(q)))
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    idx = q * (len(sorted_vals) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    w = idx - lo
    return float(sorted_vals[lo]) * (1.0 - w) + float(sorted_vals[hi]) * w


def _trade_mfe_mae(t: dict[str, Any]) -> tuple[float, float] | None:
    if t.get("mfe_pct") is not None and t.get("mae_pct") is not None:
        return _num(t["mfe_pct"]), _num(t["mae_pct"])
    fj = t.get("features_json")
    if isinstance(fj, str) and fj:
        try:
            d = json.loads(fj)
            if isinstance(d, dict) and d.get("mfe_pct") is not None and d.get("mae_pct") is not None:
                return _num(d["mfe_pct"]), _num(d["mae_pct"])
        except json.JSONDecodeError:
            pass
    return None


def _actual_return_pct(t: dict[str, Any]) -> float:
    entry = _num(t.get("entry"), 0.0)
    ex = _num(t.get("exit"), 0.0)
    if entry <= 0:
        return 0.0
    side = str(t.get("side", "long")).lower()
    if side == "long":
        return (ex - entry) / entry
    return (entry - ex) / entry


def _bucket_key(grade: str | None, regime: str | None) -> str:
    g = (grade or "UNK").strip().upper() or "UNK"
    r = (regime or "UNK").strip().upper() or "UNK"
    return f"{g}|{r}"


def _regime_shape_tp_sl(tp: float, sl: float, regime: str) -> tuple[float, float]:
    r = regime.upper()
    if "RANGE" in r:
        return max(1e-4, tp * 0.88), max(1e-4, sl * 0.92)
    if "TREND" in r:
        return max(1e-4, tp * 1.06), max(1e-4, sl * 1.06)
    return tp, sl


def expectancy_for_tpsl(trades: list[dict[str, Any]], tp: float, sl: float) -> float:
    """
    Per-trade hypothetical return in entry % space: cap win at +tp if MFE allowed, loss at -sl if MAE breached,
    else use actual exit return. Mean = proxy for expectancy in % per trade.
    """
    rets: list[float] = []
    for t in trades:
        mm = _trade_mfe_mae(t)
        if mm is None:
            continue
        mfe, mae = mm
        act = _actual_return_pct(t)
        if mfe >= tp:
            r = tp
        elif mae >= sl:
            r = -sl
        else:
            r = act
        rets.append(r)
    if not rets:
        return -1e9
    return sum(rets) / len(rets)


def grid_search_expectancy(
    trades: list[dict[str, Any]],
    *,
    tp_min: float,
    tp_max: float,
    sl_min: float,
    sl_max: float,
    tp_step: float,
    sl_step: float,
) -> tuple[float, float, float] | None:
    best_ex = -1e9
    best_tp = tp_min
    best_sl = sl_min
    tp = tp_min
    while tp <= tp_max + 1e-9:
        sl = sl_min
        while sl <= sl_max + 1e-9:
            ex = expectancy_for_tpsl(trades, tp, sl)
            if ex > best_ex:
                best_ex, best_tp, best_sl = ex, tp, sl
            sl += sl_step
        tp += tp_step
    if best_ex <= -1e8:
        return None
    return best_tp, best_sl, best_ex


def percentile_suggestion(
    trades: list[dict[str, Any]],
    *,
    mfe_q: float,
    mae_q: float,
    tp_scale: float,
    sl_scale: float,
) -> tuple[float, float] | None:
    mfes: list[float] = []
    maes: list[float] = []
    for t in trades:
        mm = _trade_mfe_mae(t)
        if mm is None:
            continue
        mfes.append(mm[0])
        maes.append(mm[1])
    if len(mfes) < 5:
        return None
    mfes.sort()
    maes.sort()
    tp = max(1e-4, _percentile(mfes, mfe_q) * tp_scale)
    sl = max(1e-4, _percentile(maes, mae_q) * sl_scale)
    return tp, sl


def _build_suggestion_payload(
    runtime_config: dict[str, Any],
    trades: list[dict[str, Any]],
) -> dict[str, Any]:
    min_n = max(5, int(runtime_config.get("tpsl_adaptive_min_trades", 20)))
    if len(trades) < min_n:
        return {
            "ok": False,
            "reason": "insufficient_trades",
            "n": len(trades),
            "min_n": min_n,
            "updated_at": time.time(),
        }

    usable = [t for t in trades if _trade_mfe_mae(t) is not None]
    if len(usable) < min_n:
        return {
            "ok": False,
            "reason": "insufficient_excursion_rows",
            "n": len(usable),
            "min_n": min_n,
            "updated_at": time.time(),
        }

    mfe_q = float(runtime_config.get("tpsl_mfe_quantile", 0.75))
    mae_q = float(runtime_config.get("tpsl_mae_quantile", 0.85))
    tp_scale = float(runtime_config.get("tpsl_tp_of_mfe_scale", 0.78))
    sl_scale = float(runtime_config.get("tpsl_sl_of_mae_scale", 0.88))

    perc = percentile_suggestion(
        usable,
        mfe_q=mfe_q,
        mae_q=mae_q,
        tp_scale=tp_scale,
        sl_scale=sl_scale,
    )

    grid_tp_min = float(runtime_config.get("tpsl_grid_tp_min", 0.01))
    grid_tp_max = float(runtime_config.get("tpsl_grid_tp_max", 0.03))
    grid_sl_min = float(runtime_config.get("tpsl_grid_sl_min", 0.005))
    grid_sl_max = float(runtime_config.get("tpsl_grid_sl_max", 0.02))
    grid_step = float(runtime_config.get("tpsl_grid_step", 0.0025))

    grid = None
    if bool(runtime_config.get("tpsl_expectancy_grid_enabled", True)):
        grid = grid_search_expectancy(
            usable,
            tp_min=grid_tp_min,
            tp_max=grid_tp_max,
            sl_min=grid_sl_min,
            sl_max=grid_sl_max,
            tp_step=grid_step,
            sl_step=grid_step,
        )

    take_profit_pct: float | None = None
    stop_loss_pct: float | None = None
    expectancy: float | None = None
    method = "percentile"

    if grid is not None:
        g_tp, g_sl, g_ex = grid
        take_profit_pct, stop_loss_pct, expectancy = g_tp, g_sl, g_ex
        method = "expectancy_grid"
        if perc is not None:
            p_tp, p_sl = perc
            p_ex = expectancy_for_tpsl(usable, p_tp, p_sl)
            if p_ex > g_ex + 1e-6:
                take_profit_pct, stop_loss_pct, expectancy = p_tp, p_sl, p_ex
                method = "percentile_better_than_grid"

    elif perc is not None:
        take_profit_pct, stop_loss_pct = perc
        expectancy = expectancy_for_tpsl(usable, take_profit_pct, stop_loss_pct)

    if take_profit_pct is None or stop_loss_pct is None:
        return {"ok": False, "reason": "no_suggestion", "updated_at": time.time()}

    buckets: dict[str, Any] = {}
    min_b = max(4, int(runtime_config.get("tpsl_adaptive_min_per_bucket", 8)))
    by: dict[str, list[dict[str, Any]]] = {}
    for t in usable:
        g = str(t.get("trade_grade") or "").strip().upper() or "UNK"
        r = str(t.get("market_regime") or t.get("scenario") or "").strip().upper() or "UNK"
        by.setdefault(_bucket_key(g, r), []).append(t)

    for bk, rows in by.items():
        if len(rows) < min_b:
            continue
        sub_grid = grid_search_expectancy(
            rows,
            tp_min=grid_tp_min,
            tp_max=grid_tp_max,
            sl_min=grid_sl_min,
            sl_max=grid_sl_max,
            tp_step=grid_step,
            sl_step=grid_step,
        )
        if sub_grid is None:
            continue
        b_tp, b_sl, b_ex = sub_grid
        _, regime = (bk.split("|", 1) + ["UNK"])[:2]
        b_tp2, b_sl2 = _regime_shape_tp_sl(b_tp, b_sl, regime)
        buckets[bk] = {
            "take_profit_pct": round(b_tp2, 6),
            "stop_loss_pct": round(b_sl2, 6),
            "expectancy_pct": round(b_ex, 6),
            "n": len(rows),
        }

    out = {
        "ok": True,
        "method": method,
        "take_profit_pct": round(take_profit_pct, 6),
        "stop_loss_pct": round(stop_loss_pct, 6),
        "expectancy_pct": round(float(expectancy or 0.0), 6) if expectancy is not None else None,
        "n_trades": len(usable),
        "buckets": buckets,
        "updated_at": time.time(),
    }
    return out


def resolve_adaptive_tpsl_for_entry(
    runtime_config: dict[str, Any],
    *,
    trade_grade: str | None,
    market_regime: str | None,
) -> tuple[float | None, float | None]:
    """Returns (take_profit_pct, stop_loss_pct) overrides when adaptive is on and a suggestion exists."""
    if not bool(runtime_config.get("tpsl_adaptive_enabled", False)):
        return None, None
    if not bool(runtime_config.get("tpsl_adaptive_apply_on_entry", True)):
        return None, None
    sug = runtime_config.get("tpsl_adaptive_suggestion")
    if not isinstance(sug, dict) or not sug.get("ok"):
        return None, None
    buckets = sug.get("buckets")
    if isinstance(buckets, dict):
        bk = _bucket_key(trade_grade, market_regime)
        row = buckets.get(bk)
        if isinstance(row, dict) and row.get("take_profit_pct") is not None:
            return _num(row.get("take_profit_pct"), 0.0), _num(row.get("stop_loss_pct"), 0.0)
    tp = sug.get("take_profit_pct")
    sl = sug.get("stop_loss_pct")
    if tp is None or sl is None:
        return None, None
    r = str(market_regime or "").upper()
    tpf, slf = _regime_shape_tp_sl(_num(tp), _num(sl), r)
    return tpf, slf


def on_trade_closed_update_adaptive_tpsl(
    runtime_config: dict[str, Any],
    trades: list[dict[str, Any]],
) -> dict[str, Any]:
    """Call after a trade is persisted; every N closes refreshes `tpsl_adaptive_suggestion`."""
    rc = dict(runtime_config)
    if not bool(rc.get("tpsl_adaptive_enabled", False)):
        return rc
    n_every = max(1, int(rc.get("tpsl_adaptive_every_n_trades", 50)))
    cnt = int(rc.get("_tpsl_adaptive_close_count", 0)) + 1
    rc["_tpsl_adaptive_close_count"] = cnt
    if cnt % n_every != 0:
        return rc

    payload = _build_suggestion_payload(rc, trades)
    rc["tpsl_adaptive_suggestion"] = payload

    if bool(rc.get("tpsl_adaptive_write_config", False)) and payload.get("ok"):
        rc["take_profit_pct"] = float(payload["take_profit_pct"])
        rc["stop_loss_pct"] = float(payload["stop_loss_pct"])

    return rc
