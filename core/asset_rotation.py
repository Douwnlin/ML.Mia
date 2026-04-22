"""
Dynamic asset selection: rank configured symbols by performance, trend, volatility; enforce cooldowns;
reserve one exploration slot; gate new entries while exits remain unrestricted.
"""

from __future__ import annotations

import math
import time
from datetime import datetime, timezone
from typing import Any, Callable

from core.runtime_health import traced


def _norm_sym(s: str) -> str:
    return str(s or "").strip().replace("/", "-")


def _sigmoid(x: float) -> float:
    try:
        return 1.0 / (1.0 + math.exp(-float(x)))
    except OverflowError:
        return 1.0 if x > 0 else 0.0


def _per_symbol_trade_stats(trades: list[dict], lookback: int) -> dict[str, dict[str, Any]]:
    """Recent trades per symbol: pnl sum, counts, win rate, loss streak (from most recent), equity drawdown proxy."""
    by: dict[str, list[dict]] = {}
    for t in trades[: max(1, lookback)]:
        sym = _norm_sym(str(t.get("symbol", "")))
        if not sym:
            continue
        by.setdefault(sym, []).append(t)

    out: dict[str, dict[str, Any]] = {}
    for sym, rows in by.items():
        pnls = [float(r.get("pnl", 0.0) or 0.0) for r in rows]
        n = len(pnls)
        wins = sum(1 for p in pnls if p > 0)
        losses = sum(1 for p in pnls if p <= 0)
        wr = wins / n if n else 0.5
        streak = 0
        for p in pnls:
            if p <= 0:
                streak += 1
            else:
                break
        eq = 0.0
        peak = 0.0
        max_dd = 0.0
        for p in reversed(pnls):
            eq += p
            peak = max(peak, eq)
            max_dd = max(max_dd, peak - eq)
        dd_pct = float(max_dd / max(abs(peak), 1e-9)) if peak else 0.0
        recent_sum = sum(pnls[: min(8, n)])
        out[sym] = {
            "n": n,
            "win_rate": wr,
            "pnl_sum": sum(pnls),
            "recent_pnl_sum": recent_sum,
            "loss_streak": streak,
            "drawdown_proxy": min(1.0, dd_pct),
        }
    return out


def _vol_term(vol: float, target: float, span: float) -> float:
    """Peak near target volatility (moderate preference)."""
    v = max(0.0, float(vol))
    t = max(1e-6, float(target))
    sp = max(1e-6, float(span))
    return math.exp(-abs(v - t) / sp)


def _raw_asset_score(
    sym: str,
    stats: dict[str, Any] | None,
    vol: float,
    trend_strength: float,
    rc: dict[str, Any],
    *,
    sticky_bonus: float,
    currently_active: bool,
) -> tuple[float, dict[str, float]]:
    st = stats or {"n": 0, "win_rate": 0.5, "pnl_sum": 0.0, "recent_pnl_sum": 0.0, "loss_streak": 0, "drawdown_proxy": 0.0}
    n = int(st.get("n", 0))
    wr = float(st.get("win_rate", 0.5))
    wr_norm = max(0.0, min(1.0, (wr - 0.35) / 0.45))
    mean_pnl = float(st.get("pnl_sum", 0.0)) / max(n, 1)
    pnl_norm = _sigmoid(mean_pnl / max(float(rc.get("asset_rotation_pnl_scale", 15.0)), 1e-6))
    perf = 0.55 * wr_norm + 0.45 * pnl_norm
    if n < int(rc.get("asset_rotation_min_trades_for_perf", 3)):
        perf = 0.35 + 0.4 * perf

    trend = max(0.0, min(1.0, abs(float(trend_strength)) / 1.2))
    v_term = _vol_term(vol, float(rc.get("asset_rotation_vol_target", 0.018)), float(rc.get("asset_rotation_vol_span", 0.025)))
    dd = float(st.get("drawdown_proxy", 0.0))
    dd_pen = min(1.0, dd * float(rc.get("asset_rotation_dd_scale", 2.5)))
    ls = int(st.get("loss_streak", 0))
    ls_pen = min(1.0, ls * float(rc.get("asset_rotation_loss_streak_scale", 0.14)))

    w_p = float(rc.get("asset_rotation_w_performance", 0.42))
    w_t = float(rc.get("asset_rotation_w_trend", 0.28))
    w_v = float(rc.get("asset_rotation_w_vol", 0.15))
    w_d = float(rc.get("asset_rotation_w_drawdown_pen", 0.20))
    w_l = float(rc.get("asset_rotation_w_loss_streak", 0.12))

    raw = w_p * perf + w_t * trend + w_v * v_term - w_d * dd_pen - w_l * ls_pen
    if currently_active and sticky_bonus > 0:
        raw += sticky_bonus
    details = {
        "performance": perf,
        "trend": trend,
        "vol_term": v_term,
        "dd_pen": dd_pen,
        "ls_pen": ls_pen,
        "raw": raw,
    }
    return raw, details


def _minmax_norm(scores: dict[str, float]) -> dict[str, float]:
    if not scores:
        return {}
    vals = list(scores.values())
    lo, hi = min(vals), max(vals)
    if hi - lo < 1e-12:
        return {k: 0.5 for k in scores}
    return {k: max(0.0, min(1.0, (float(v) - lo) / (hi - lo))) for k, v in scores.items()}


def _should_disable(
    sym: str,
    stats: dict[str, Any] | None,
    score_norm: float,
    rc: dict[str, Any],
) -> tuple[bool, str]:
    if not stats:
        return False, ""
    n = int(stats.get("n", 0))
    ls = int(stats.get("loss_streak", 0))
    wr = float(stats.get("win_rate", 0.5))
    recent = float(stats.get("recent_pnl_sum", 0.0))
    if ls >= int(rc.get("asset_rotation_disable_loss_streak", 4)):
        return True, f"loss_streak_{ls}"
    min_tr = int(rc.get("asset_rotation_disable_min_trades", 8))
    if n >= min_tr and wr < float(rc.get("asset_rotation_disable_min_wr", 0.28)) and float(stats.get("pnl_sum", 0.0)) < 0:
        return True, f"low_wr_{wr:.2f}"
    if n >= 5 and recent < float(rc.get("asset_rotation_disable_recent_pnl", -80.0)):
        return True, f"poor_recent_pnl_{recent:.1f}"
    if score_norm < float(rc.get("asset_rotation_disable_score_below", 0.12)) and n >= min_tr:
        return True, f"low_score_{score_norm:.2f}"
    return False, ""


def _pick_exploration(
    ranked: list[tuple[str, float, dict]],
    active_core: list[str],
    vol_by_sym: dict[str, float],
    stats_by: dict[str, dict[str, Any]],
    rc: dict[str, Any],
) -> str | None:
    """One slot: prefer inactive / few trades / higher vol among non-core."""
    core_set = set(active_core)
    candidates: list[tuple[str, float, int]] = []
    for sym, _sc, _det in ranked:
        if sym in core_set:
            continue
        st = stats_by.get(sym) or {}
        n = int(st.get("n", 0))
        vol = float(vol_by_sym.get(sym, 0.0))
        explore = float(vol) * float(rc.get("asset_rotation_exploration_vol_weight", 1.0)) + max(0, 12 - n) * 0.02
        candidates.append((sym, explore, n))
    if not candidates:
        return None
    candidates.sort(key=lambda x: (-x[1], x[2]))
    return str(candidates[0][0])


@traced("asset_rotation_refresh")
def refresh_asset_rotation_snapshot(
    runtime_config: dict[str, Any],
    *,
    universe_symbols: list[str],
    volatility_snapshot: dict[str, Any],
    trend_by_symbol: dict[str, float],
    trades: list[dict],
    now_ts: float | None = None,
    scan_assets_fn: Callable[[int], list[dict]] | None = None,
) -> dict[str, Any]:
    """
    Full recompute. Persists cooldown disables and returns snapshot for runtime_config['asset_rotation'].
    """
    rc = dict(runtime_config)
    now_ts = float(now_ts if now_ts is not None else time.time())
    lookback = int(rc.get("asset_rotation_trade_lookback", 400))
    stats_by = _per_symbol_trade_stats(trades, lookback)

    prev = rc.get("asset_rotation") if isinstance(rc.get("asset_rotation"), dict) else {}
    disabled: dict[str, dict[str, Any]] = {}
    if isinstance(prev.get("disabled"), dict):
        for k, v in prev["disabled"].items():
            if not isinstance(v, dict):
                continue
            until = float(v.get("until") or 0)
            if until > now_ts:
                disabled[_norm_sym(k)] = dict(v)

    universe = {_norm_sym(s) for s in universe_symbols if s}
    scan_n = int(rc.get("asset_rotation_scan_universe", 0))
    if scan_n > 0 and scan_assets_fn is not None:
        try:
            ranked_rows = scan_assets_fn(scan_n) or []
            for r in ranked_rows:
                sym = _norm_sym(str(r.get("symbol", "")))
                if sym:
                    universe.add(sym)
        except Exception:
            pass

    sticky = float(rc.get("asset_rotation_sticky_bonus", 0.04))
    prev_active = {_norm_sym(x) for x in (prev.get("active_symbols") or []) if x}

    raw_scores: dict[str, float] = {}
    details_map: dict[str, dict[str, float]] = {}
    vol_by_sym: dict[str, float] = {}

    for sym in sorted(universe):
        vs = volatility_snapshot.get(sym) or {}
        vol = float(vs.get("value", 0.0) or 0.0)
        vol_by_sym[sym] = vol
        tr = float(trend_by_symbol.get(sym, 0.0))
        st = stats_by.get(sym)
        raw, det = _raw_asset_score(
            sym,
            st,
            vol,
            tr,
            rc,
            sticky_bonus=sticky,
            currently_active=sym in prev_active,
        )
        raw_scores[sym] = raw
        details_map[sym] = det

    norm_scores = _minmax_norm(raw_scores)

    # Update disables from rules
    cd_sec = max(60.0, float(rc.get("asset_rotation_disable_cooldown_sec", 3600)))
    for sym in universe:
        st = stats_by.get(sym)
        scn = norm_scores.get(sym, 0.5)
        dis, reason = _should_disable(sym, st, scn, rc)
        if dis:
            disabled[sym] = {"until": now_ts + cd_sec, "reason": reason, "updated_at": now_ts}

    ranked_tuples: list[tuple[str, float, dict]] = sorted(
        ((s, norm_scores.get(s, 0.0), {**details_map.get(s, {}), "normalized": norm_scores.get(s, 0.0)}) for s in universe),
        key=lambda x: -x[1],
    )

    max_k = int(min(max(3, rc.get("asset_rotation_max_active", 5)), 5))
    min_k = int(min(max_k, max(1, rc.get("asset_rotation_min_active", 3))))
    explore_on = bool(rc.get("asset_rotation_exploration_enabled", True))
    if explore_on and max_k > 1:
        min_k = min(min_k, max_k - 1)
    _default_core = (max_k - 1) if explore_on else max_k
    core_target = int(rc.get("asset_rotation_core_slots", _default_core))
    if explore_on:
        core_target = min(core_target, max(1, max_k - 1))
    core_target = max(min_k, min(core_target, max_k))

    eligible: list[tuple[str, float, dict]] = []
    for sym, sc, det in ranked_tuples:
        d = disabled.get(sym)
        if d and float(d.get("until") or 0) > now_ts:
            continue
        eligible.append((sym, sc, det))

    core: list[str] = []
    for sym, sc, det in eligible:
        if len(core) >= core_target:
            break
        core.append(sym)

    exploration: str | None = None
    if bool(rc.get("asset_rotation_exploration_enabled", True)) and len(eligible) > len(core):
        exploration = _pick_exploration(eligible, core, vol_by_sym, stats_by, rc)
        if exploration and exploration in core:
            exploration = None

    active: list[str] = list(core)
    if exploration and exploration not in active:
        if len(active) >= max_k:
            active = active[: max_k - 1]
        active.append(exploration)

    active = active[:max_k]

    if not active and ranked_tuples:
        for sym, _sc, _det in ranked_tuples:
            d = disabled.get(sym)
            if d and float(d.get("until") or 0) > now_ts:
                continue
            active.append(sym)
            if len(active) >= min_k:
                break
    if not active and ranked_tuples:
        active = [ranked_tuples[0][0]]
    active = active[:max_k]

    interval = max(60.0, float(rc.get("asset_rotation_interval_sec", 900)))
    ranked_out = [
        {
            "symbol": sym,
            "score": round(float(norm_scores.get(sym, 0.0)), 4),
            "raw": round(float(raw_scores.get(sym, 0.0)), 4),
            "volatility": round(float(vol_by_sym.get(sym, 0.0)), 6),
            "trend_strength": round(float(trend_by_symbol.get(sym, 0.0)), 4),
            "trades": int((stats_by.get(sym) or {}).get("n", 0)),
            "win_rate": round(float((stats_by.get(sym) or {}).get("win_rate", 0.0)), 4),
            "disabled": sym in disabled and float(disabled[sym].get("until") or 0) > now_ts,
            "details": {k: round(float(v), 4) if isinstance(v, (int, float)) else v for k, v in details_map.get(sym, {}).items()},
        }
        for sym, _, _ in ranked_tuples
    ]

    snap = {
        "enabled": True,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "updated_unix": now_ts,
        "active_symbols": active,
        "core_symbols": core,
        "exploration_symbol": exploration,
        "ranked": ranked_out,
        "disabled": {
            k: {
                "until": float(v.get("until", 0)),
                "until_iso": datetime.fromtimestamp(float(v.get("until", 0)), tz=timezone.utc).isoformat()
                if float(v.get("until", 0)) > 0
                else "",
                "reason": str(v.get("reason", "")),
            }
            for k, v in disabled.items()
        },
        "next_refresh_ts": now_ts + interval,
        "interval_sec": interval,
        "universe_size": len(universe),
    }
    return snap


def maybe_refresh_asset_rotation(
    runtime_config: dict[str, Any],
    *,
    universe_symbols: list[str],
    volatility_snapshot: dict[str, Any],
    trend_by_symbol: dict[str, float],
    trades: list[dict],
    now_ts: float | None = None,
    scan_assets_fn: Callable[[int], list[dict]] | None = None,
) -> tuple[dict[str, Any], set[str] | None]:
    """
    Returns (updated_runtime_config, active_set or None).
    If rotation disabled, active_set is None (caller should not filter).
    """
    rc = dict(runtime_config)
    now_ts = float(now_ts if now_ts is not None else time.time())
    if not bool(rc.get("asset_rotation_enabled", False)):
        return rc, None

    prev = rc.get("asset_rotation") if isinstance(rc.get("asset_rotation"), dict) else {}
    interval = max(60.0, float(rc.get("asset_rotation_interval_sec", 900)))
    next_t = float(prev.get("next_refresh_ts") or 0)
    if prev.get("active_symbols") and now_ts < next_t:
        act = {_norm_sym(x) for x in prev["active_symbols"] if x}
        return rc, act

    snap = refresh_asset_rotation_snapshot(
        rc,
        universe_symbols=universe_symbols,
        volatility_snapshot=volatility_snapshot,
        trend_by_symbol=trend_by_symbol,
        trades=trades,
        now_ts=now_ts,
        scan_assets_fn=scan_assets_fn,
    )
    rc["asset_rotation"] = snap
    return rc, {_norm_sym(x) for x in snap.get("active_symbols") or [] if x}


def rotation_allows_entry(symbol: str, runtime_config: dict[str, Any]) -> bool:
    """If rotation off or no snapshot, allow. Otherwise symbol must be in active set."""
    if not bool(runtime_config.get("asset_rotation_enabled", False)):
        return True
    ar = runtime_config.get("asset_rotation")
    if not isinstance(ar, dict):
        return True
    act = ar.get("active_symbols") or []
    if not act:
        return True
    return _norm_sym(symbol) in {_norm_sym(x) for x in act}
