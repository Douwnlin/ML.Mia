"""
Expectancy-driven auto-configuration (offline replay on recent trades).

Optimises expectancy per regime bucket (TREND / RANGE / VOLATILE), applies soft limits
(±max step, EMA smooth, walk-forward check), safety revert, and writes `agent_config_table`
plus live `runtime_config` keys via sync.
"""

from __future__ import annotations

import logging
import math
import random
from datetime import datetime, timezone
from typing import Any, Callable

from core.config_runtime import clamp_runtime_config, default_runtime_config
from core.persistence import load_sim_state, load_sim_trades

logger = logging.getLogger(__name__)

REGIMES = ("TREND", "RANGE", "VOLATILE")


def _meta_block(conf: float) -> dict[str, Any]:
    return {
        "meta": {
            "source": "auto-config",
            "confidence": conf,
            "lastUpdated": datetime.now(timezone.utc).isoformat(),
        }
    }

# Logical param → runtime key, (min, max)
PARAM_MAP: dict[str, tuple[str, float, float]] = {
    "takeProfitPct": ("take_profit_pct", 0.0, 0.5),
    "stopLossPct": ("stop_loss_pct", 0.001, 0.35),
    "minConfidenceThreshold": ("confidence_threshold", 0.5, 0.95),
    "maxPositionSize": ("sizing_max_base_trade_pct", 0.05, 0.35),
    "tradeCooldown": ("cooldown", 60.0, 1800.0),
    "assetSelectionSensitivity": ("asset_selection_sensitivity", 0.6, 1.6),
}


def normalize_regime_bucket(raw: str | None) -> str:
    u = str(raw or "TREND").upper()
    if "RANGE" in u or u in ("MR", "CHOP"):
        return "RANGE"
    if "HIGH" in u or "VOL" in u or u == "HIGH_VOL":
        return "VOLATILE"
    return "TREND"


def _trade_return_fraction(t: dict[str, Any]) -> float:
    entry = float(t.get("entry") or 0.0)
    ex = float(t.get("exit") or 0.0)
    if entry <= 1e-12:
        return 0.0
    side = str(t.get("side") or "long").lower()
    if side in ("buy", "long"):
        return (ex - entry) / entry
    return (entry - ex) / entry


def counterfactual_return_frac(t: dict[str, Any], tp: float, sl: float) -> float:
    """
    Approximate return fraction if exits were governed by TP/SL only, using MFE/MAE.
    MFE/MAE are positive magnitudes (see position_management.excursion_metrics_at_close).
    """
    r = _trade_return_fraction(t)
    mfe = float(t.get("mfe_pct") or 0.0)
    mae = float(t.get("mae_pct") or 0.0)
    tp = max(tp, 1e-9)
    sl = max(sl, 1e-9)
    side = str(t.get("side") or "long").lower()
    is_long = side in ("buy", "long")

    def long_hyp() -> float:
        hit_tp = mfe >= tp
        hit_sl = mae >= sl
        if hit_tp and hit_sl:
            if (mfe / tp) >= (mae / sl):
                return min(tp, mfe)
            return -sl
        if hit_tp:
            return tp
        if hit_sl:
            return -sl
        return r

    def short_hyp() -> float:
        hit_tp = mfe >= tp
        hit_sl = mae >= sl
        if hit_tp and hit_sl:
            if (mfe / tp) >= (mae / sl):
                return tp
            return -sl
        if hit_tp:
            return tp
        if hit_sl:
            return -sl
        return r

    return long_hyp() if is_long else short_hyp()


def expectancy_from_returns(xs: list[float]) -> float:
    if not xs:
        return 0.0
    return float(sum(xs) / len(xs))


def _expectancy_decomposed(xs: list[float]) -> tuple[float, float, float, float]:
    wins = [x for x in xs if x > 1e-12]
    losses = [x for x in xs if x < -1e-12]
    n = len(xs)
    if n == 0:
        return 0.0, 0.0, 0.0, 0.0
    wr = len(wins) / n
    lr = len(losses) / n
    aw = sum(wins) / len(wins) if wins else 0.0
    al = -sum(losses) / len(losses) if losses else 0.0
    return (wr * aw) - (lr * al), wr, aw, al


def _clamp_param(logical: str, val: float) -> float:
    _, lo, hi = PARAM_MAP[logical]
    return float(max(lo, min(hi, val)))


def _get_logical_from_rc(rc: dict[str, Any], logical: str) -> float:
    key, lo, hi = PARAM_MAP[logical]
    try:
        v = float(rc.get(key, default_runtime_config().get(key, (lo + hi) / 2)))
    except (TypeError, ValueError):
        v = (lo + hi) / 2
    return float(max(lo, min(hi, v)))


def _row_from_runtime(rc: dict[str, Any]) -> dict[str, Any]:
    return {
        "takeProfitPct": _get_logical_from_rc(rc, "takeProfitPct"),
        "stopLossPct": _get_logical_from_rc(rc, "stopLossPct"),
        "minConfidenceThreshold": _get_logical_from_rc(rc, "minConfidenceThreshold"),
        "maxPositionSize": _get_logical_from_rc(rc, "maxPositionSize"),
        "tradeCooldown": _get_logical_from_rc(rc, "tradeCooldown"),
        "assetSelectionSensitivity": _get_logical_from_rc(rc, "assetSelectionSensitivity"),
    }


def _apply_row_to_runtime(rc: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    out = dict(rc)
    for logical, val in row.items():
        if logical == "meta":
            continue
        if logical not in PARAM_MAP:
            continue
        key, _, _ = PARAM_MAP[logical]
        v = float(val)
        _, lo, hi = PARAM_MAP[logical]
        v = float(max(lo, min(hi, v)))
        if key == "cooldown":
            out[key] = int(round(v))
        else:
            out[key] = v
    # Derive rotation weights from sensitivity (center 1.0)
    sens = float(row.get("assetSelectionSensitivity", out.get("asset_selection_sensitivity", 1.0)) or 1.0)
    sens = float(max(0.6, min(1.6, sens)))
    out["asset_selection_sensitivity"] = sens
    bp = float(default_runtime_config().get("asset_rotation_w_performance", 0.42))
    bt = float(default_runtime_config().get("asset_rotation_w_trend", 0.28))
    bs = float(default_runtime_config().get("asset_rotation_sticky_bonus", 0.04))
    out["asset_rotation_w_performance"] = float(max(0.15, min(0.55, bp * sens)))
    out["asset_rotation_w_trend"] = float(max(0.1, min(0.45, bt * (2.0 - sens))))
    out["asset_rotation_sticky_bonus"] = float(max(0.02, min(0.12, bs * (1.4 - 0.4 * sens))))
    return clamp_runtime_config(out)


def _ema(old: float, new: float, alpha: float) -> float:
    return float(old * (1.0 - alpha) + new * alpha)


def _smooth_row(prev: dict[str, Any] | None, nxt: dict[str, Any], alpha: float) -> dict[str, Any]:
    if not prev:
        return dict(nxt)
    out: dict[str, Any] = {}
    for k, v in nxt.items():
        if k == "meta":
            continue
        try:
            ov = float(prev.get(k, v))
            nv = float(v)
            out[k] = round(_ema(ov, nv, alpha), 6)
        except (TypeError, ValueError):
            out[k] = v
    return out


def _max_step_row(
    base: dict[str, Any],
    prop: dict[str, Any],
    max_step_pct: float,
) -> dict[str, Any]:
    out = dict(prop)
    for logical in PARAM_MAP:
        if logical not in base or logical not in out:
            continue
        try:
            b = float(base[logical])
            p = float(out[logical])
        except (TypeError, ValueError):
            continue
        _k, lo, hi = PARAM_MAP[logical]
        span = hi - lo
        max_delta = max(abs(b) * max_step_pct, span * max_step_pct * 0.5)
        p = float(max(b - max_delta, min(b + max_delta, p)))
        out[logical] = _clamp_param(logical, p)
    return out


def _evaluate(
    trades: list[dict[str, Any]],
    row: dict[str, Any],
    ret_fn: Callable[[dict[str, Any], float, float], float] = counterfactual_return_frac,
) -> float:
    tp = float(row["takeProfitPct"])
    sl = float(row["stopLossPct"])
    xs = [ret_fn(t, tp, sl) for t in trades]
    return expectancy_from_returns(xs)


def _ttest_rough(a: list[float], b: list[float]) -> float:
    """Return approximate two-sample t statistic (higher => b better)."""
    if len(a) < 3 or len(b) < 3:
        return 0.0
    ma = sum(a) / len(a)
    mb = sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a) / max(len(a) - 1, 1)
    vb = sum((x - mb) ** 2 for x in b) / max(len(b) - 1, 1)
    se = math.sqrt(va / len(a) + vb / len(b))
    if se < 1e-12:
        return 0.0
    return (mb - ma) / se


def _candidate_grid(base_row: dict[str, Any], max_step_pct: float, rng: random.Random) -> list[dict[str, Any]]:
    keys = list(PARAM_MAP.keys())
    rng.shuffle(keys)
    keys = keys[: min(5, len(keys))]
    out: list[dict[str, Any]] = []
    br = dict(base_row)
    out.append(dict(br))
    for logical in keys:
        for sign in (-1.0, 1.0):
            prop = dict(br)
            v = float(prop[logical])
            prop[logical] = v * (1.0 + sign * max_step_pct)
            prop[logical] = _clamp_param(logical, float(prop[logical]))
            prop = _max_step_row(br, prop, max_step_pct)
            out.append(prop)
    # de-dup crude
    seen: set[tuple[float, ...]] = set()
    uniq: list[dict[str, Any]] = []
    for p in out:
        tup = tuple(float(p[k]) for k in sorted(PARAM_MAP.keys()))
        if tup in seen:
            continue
        seen.add(tup)
        uniq.append(p)
    return uniq[:12]


def sync_agent_auto_config_to_runtime_keys(rc: dict[str, Any], regime_hint: str) -> dict[str, Any]:
    """Merge agent_config_table row for regime into flat runtime keys (each sim tick)."""
    out = dict(rc or {})
    table = out.get("agent_config_table")
    if not isinstance(table, dict):
        return clamp_runtime_config(out)
    bucket = normalize_regime_bucket(regime_hint)
    row = table.get(bucket)
    if not isinstance(row, dict):
        return clamp_runtime_config(out)
    flat = {k: v for k, v in row.items() if k != "meta"}
    if not flat:
        return clamp_runtime_config(out)
    return _apply_row_to_runtime(out, flat)


def maybe_run_auto_configuration(
    runtime_config: dict[str, Any],
    *,
    equity: float,
    drawdown: float,
    max_vol: float,
) -> dict[str, Any]:
    """
    Run optimisation every N closes (caller increments counter). Updates agent_config_table + metrics.
    """
    rc = dict(runtime_config or {})
    if not bool(rc.get("auto_config_enabled", False)):
        return rc

    every_n = max(5, int(rc.get("auto_config_every_n_trades", 50)))
    pending = int(rc.get("auto_config_pending_trades", 0))
    if pending < every_n:
        return rc
    rc["auto_config_pending_trades"] = 0

    lookback = max(80, int(rc.get("auto_config_lookback_trades", 250)))
    min_per_regime = max(12, int(rc.get("auto_config_min_trades_per_regime", 25)))
    max_step = float(max(0.02, min(float(rc.get("auto_config_max_step_pct", 0.10)), 0.25)))
    wf = float(max(0.1, min(float(rc.get("auto_config_walk_forward_frac", 0.25)), 0.4)))
    ema_alpha = float(max(0.1, min(float(rc.get("auto_config_ema_alpha", 0.35)), 0.9)))
    min_exp_delta = float(max(1e-6, float(rc.get("auto_config_min_expectancy_delta", 0.00005))))
    t_stat_min = float(rc.get("auto_config_t_stat_min", 0.8))

    trades = [t for t in load_sim_trades(limit=lookback) if t.get("pnl") is not None]
    if len(trades) < min_per_regime * 3:
        logger.info("auto_config: skip — insufficient trades (%s)", len(trades))
        return rc

    trades_chrono = list(reversed(trades))
    split = int(len(trades_chrono) * (1.0 - wf))
    split = max(min_per_regime, min(split, len(trades_chrono) - min_per_regime))

    safety = rc.get("auto_config_safety_snapshot")
    if not isinstance(safety, dict) or "drawdown" not in safety:
        safety = {
            "drawdown": float(drawdown),
            "vol": float(max_vol),
            "expectancy_global": 0.0,
        }

    if float(drawdown) > float(safety.get("drawdown", 0.0)) + 0.02:
        logger.warning("auto_config: safety — drawdown rose; revert snapshot if present")
        rev = rc.get("auto_config_revert_snapshot")
        if isinstance(rev, dict):
            rc = dict(rev)
            rc["auto_config_enabled"] = bool(runtime_config.get("auto_config_enabled", False))
            logger.info("auto_config: reverted to previous config snapshot")
            return clamp_runtime_config(rc)

    if max_vol > float(safety.get("vol", 0.0)) * 1.35 and float(safety.get("vol", 0.0)) > 1e-9:
        logger.warning("auto_config: safety — volatility spike; revert snapshot if present")
        rev = rc.get("auto_config_revert_snapshot")
        if isinstance(rev, dict):
            rc = dict(rev)
            rc["auto_config_enabled"] = bool(runtime_config.get("auto_config_enabled", False))
            return clamp_runtime_config(rc)

    table: dict[str, Any] = dict(rc.get("agent_config_table") or {})
    if not table:
        base_row = _row_from_runtime(rc)
        for reg in REGIMES:
            table[reg] = {**base_row, **_meta_block(0.0)}

    rng = random.Random(int(rc.get("auto_config_rng_seed", 42)))

    for regime in REGIMES:
        bucket_trades = [t for t in trades_chrono if normalize_regime_bucket(t.get("market_regime")) == regime]
        if len(bucket_trades) < min_per_regime:
            continue
        train = bucket_trades[:split]
        test = bucket_trades[split:]

        prev_row = table.get(regime)
        if not isinstance(prev_row, dict):
            prev_row = _row_from_runtime(rc)
        base_row = {k: float(prev_row[k]) for k in PARAM_MAP.keys() if k in prev_row}
        if len(base_row) < len(PARAM_MAP):
            base_row = _row_from_runtime(rc)

        base_train = _evaluate(train, base_row)
        base_test = _evaluate(test, base_row)

        best_row = dict(base_row)
        best_train = base_train
        for cand in _candidate_grid(base_row, max_step, rng):
            et = _evaluate(train, cand)
            if et > best_train + min_exp_delta * 0.5:
                best_train = et
                best_row = dict(cand)

        test_old = [counterfactual_return_frac(t, float(base_row["takeProfitPct"]), float(base_row["stopLossPct"])) for t in test]
        test_new = [counterfactual_return_frac(t, float(best_row["takeProfitPct"]), float(best_row["stopLossPct"])) for t in test]

        if expectancy_from_returns(test_new) < base_test + min_exp_delta:
            logger.info("auto_config: regime=%s walk-forward rejected (no lift on holdout)", regime)
            continue

        t_stat = _ttest_rough(test_old, test_new)
        if t_stat < t_stat_min:
            logger.info("auto_config: regime=%s t-stat %.3f < %.3f — skip", regime, t_stat, t_stat_min)
            continue

        smoothed = _smooth_row(prev_row, best_row, ema_alpha)
        smoothed = _max_step_row(base_row, smoothed, max_step)
        exp_new, wr, aw, al = _expectancy_decomposed(
            [counterfactual_return_frac(t, float(smoothed["takeProfitPct"]), float(smoothed["stopLossPct"])) for t in train + test]
        )
        conf = float(max(0.0, min(1.0, 0.5 + 0.15 * t_stat + 0.5 * (exp_new - base_train) / (abs(base_train) + 0.01))))
        smoothed["meta"] = {
            "source": "auto-config",
            "confidence": round(conf, 4),
            "lastUpdated": datetime.now(timezone.utc).isoformat(),
            "expectancyTrain": round(best_train, 6),
            "expectancyTest": round(expectancy_from_returns(test_new), 6),
            "tStat": round(t_stat, 4),
            "winRate": round(wr, 4),
            "avgWin": round(aw, 6),
            "avgLoss": round(al, 6),
        }
        logger.info(
            "auto_config: regime=%s applied train_exp=%.6f→%.6f test=%.6f→%.6f row=%s",
            regime,
            base_train,
            best_train,
            base_test,
            expectancy_from_returns(test_new),
            {k: smoothed[k] for k in PARAM_MAP.keys()},
        )
        table[regime] = smoothed

    _snap = {k: v for k, v in dict(runtime_config).items() if k != "auto_config_revert_snapshot"}
    rc["auto_config_revert_snapshot"] = clamp_runtime_config(_snap)
    rc["agent_config_table"] = table
    _row_probe = _row_from_runtime(rc)
    _new_glob = float(
        expectancy_from_returns(
            [
                counterfactual_return_frac(
                    t,
                    float(_row_probe["takeProfitPct"]),
                    float(_row_probe["stopLossPct"]),
                )
                for t in trades_chrono[-min(100, len(trades_chrono)) :]
            ]
        )
    )
    _old_glob = float(safety.get("expectancy_global", 0.0))
    if _old_glob > 1e-9 and _new_glob < _old_glob - 3.0 * min_exp_delta:
        logger.warning(
            "auto_config: global replay expectancy degraded %.6f → %.6f — reverting",
            _old_glob,
            _new_glob,
        )
        rev = rc.get("auto_config_revert_snapshot")
        if isinstance(rev, dict):
            rc = dict(rev)
            rc["auto_config_enabled"] = bool(runtime_config.get("auto_config_enabled", False))
            return clamp_runtime_config(rc)

    rc["auto_config_safety_snapshot"] = {
        "drawdown": float(drawdown),
        "vol": float(max_vol),
        "expectancy_global": _new_glob,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }
    rc["auto_config_metrics"] = {
        "lastRunAt": datetime.now(timezone.utc).isoformat(),
        "tradesUsed": len(trades_chrono),
    }
    return clamp_runtime_config(rc)


def on_trade_closed_bump_auto_config_counter(runtime_config: dict[str, Any]) -> dict[str, Any]:
    """Call after each full position close when auto_config_enabled."""
    rc = dict(runtime_config or {})
    if not bool(rc.get("auto_config_enabled", False)):
        return rc
    rc["auto_config_pending_trades"] = int(rc.get("auto_config_pending_trades", 0)) + 1
    return rc


def force_run_auto_configuration_now() -> dict[str, Any]:
    """POST /api/config/auto-config/run — bump pending counter and run one optimisation pass."""
    from core.persistence import load_sim_state, save_sim_state

    st = load_sim_state() or {}
    rc = dict(st.get("runtime_config") or {})
    if not bool(rc.get("auto_config_enabled", False)):
        return {"ok": False, "message": "auto_config_enabled is False", "metrics": None}
    every_n = max(5, int(rc.get("auto_config_every_n_trades", 50)))
    rc["auto_config_pending_trades"] = every_n
    vs = st.get("volatility_snapshot") if isinstance(st.get("volatility_snapshot"), dict) else {}
    max_vol = float(vs.get("max_vol") or vs.get("max_volatility") or 0.02)
    new_rc = maybe_run_auto_configuration(
        rc,
        equity=float(st.get("equity", 0.0) or 0.0),
        drawdown=float(st.get("drawdown", 0.0) or 0.0),
        max_vol=max_vol,
    )
    save_sim_state(
        runtime_config=new_rc,
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    try:
        from core.learning_visibility import record_auto_config_run

        record_auto_config_run()
    except Exception:
        pass
    return {
        "ok": True,
        "message": "auto-config step finished (may skip if too few trades)",
        "metrics": new_rc.get("auto_config_metrics"),
    }


def clear_auto_config_overrides() -> dict[str, Any]:
    """POST /api/config/auto-config/clear-overrides — drop table + revert snapshot + metrics."""
    from core.persistence import load_sim_state, save_sim_state

    st = load_sim_state() or {}
    rc = dict(st.get("runtime_config") or {})
    rc.pop("auto_config_revert_snapshot", None)
    rc.pop("agent_config_table", None)
    rc["auto_config_metrics"] = {}
    rc = clamp_runtime_config(rc)
    save_sim_state(
        runtime_config=rc,
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    return {"ok": True, "message": "cleared agent_config_table, revert snapshot, metrics"}


def get_auto_config_snapshot() -> dict[str, Any]:
    """GET /api/config/auto-config — live runtime view for UI."""
    st = load_sim_state() or {}
    rc = dict(st.get("runtime_config") or {})
    metrics = rc.get("auto_config_metrics") if isinstance(rc.get("auto_config_metrics"), dict) else {}
    return {
        "enabled": bool(rc.get("auto_config_enabled", False)),
        "aggressiveness": float(rc.get("auto_config_max_step_pct", 0.10)),
        "lastRun": metrics.get("lastRunAt"),
        "changes": rc.get("agent_config_table") or {},
        "metrics": metrics,
    }
