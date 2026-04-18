"""
Trade-outcome-driven feature importance (0..1) for meta / ensemble weighting.
"""

from __future__ import annotations

import math
from collections import deque
from statistics import mean, pstdev
from typing import Any

from core.meta_learner import FEATURE_KEYS, default_meta_weights
from core.runtime_health import traced

MAX_EVENTS = 2500
_events: deque[dict[str, Any]] = deque(maxlen=MAX_EVENTS)

# Optional extended keys (logged when present)
EXTRA_KEYS = ("z_score",)


def record_trade_outcome(features: dict[str, float], pnl: float) -> None:
    """Call on trade close with entry-time feature snapshot."""
    row = {k: float(features.get(k, 0.0)) for k in FEATURE_KEYS}
    for ek in EXTRA_KEYS:
        if ek in features:
            row[ek] = float(features[ek])
    row["_pnl"] = float(pnl)
    row["_won"] = 1.0 if float(pnl) > 0.0 else 0.0
    _events.append(row)


def _corr(xs: list[float], ys: list[float]) -> float:
    if len(xs) < 5 or len(xs) != len(ys):
        return 0.0
    mx = mean(xs)
    my = mean(ys)
    vx = pstdev(xs) if len(xs) > 1 else 0.0
    vy = pstdev(ys) if len(ys) > 1 else 0.0
    if vx < 1e-12 or vy < 1e-12:
        return 0.0
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / len(xs)
    return _clamp(cov / (vx * vy), -1.0, 1.0)


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


def _normalize_dict(d: dict[str, float]) -> dict[str, float]:
    vals = [abs(v) for v in d.values()]
    hi = max(vals) if vals else 1.0
    if hi < 1e-12:
        return {k: 0.5 for k in d}
    return {k: abs(float(v)) / hi for k, v in d.items()}


@traced("feature_importance.ranked")
def ranked_features() -> list[dict[str, Any]]:
    """
    Per feature:
      importance 0..1, win_rate_contribution, pnl_contribution (raw scale, for diagnostics).
    """
    rows = list(_events)
    if len(rows) < 8:
        keys = list(FEATURE_KEYS) + [k for k in EXTRA_KEYS if any(k in r for r in rows)]
        return [{"feature": k, "importance": 0.5, "win_rate_contribution": 0.0, "pnl_contribution": 0.0} for k in keys]

    keys = list(FEATURE_KEYS)
    for ek in EXTRA_KEYS:
        if any(ek in r for r in rows):
            keys.append(ek)

    wins = [float(r["_won"]) for r in rows]
    pnls = [float(r["_pnl"]) for r in rows]

    corr_out: dict[str, float] = {}
    pnl_corr: dict[str, float] = {}
    freq_out: dict[str, float] = {}

    for k in keys:
        xs = [float(r.get(k, 0.0)) for r in rows]
        c_win = abs(_corr(xs, wins))
        c_pnl = abs(_corr(xs, pnls))
        med = mean(xs) if xs else 0.0
        hi_mask = [i for i, v in enumerate(xs) if v >= med]
        lo_mask = [i for i, v in enumerate(xs) if v < med]
        if len(hi_mask) >= 3 and len(lo_mask) >= 3:
            wr_hi = mean(float(rows[i]["_won"]) for i in hi_mask)
            wr_lo = mean(float(rows[i]["_won"]) for i in lo_mask)
            freq_out[k] = abs(wr_hi - wr_lo)
        else:
            freq_out[k] = 0.0
        corr_out[k] = c_win
        pnl_corr[k] = c_pnl

    n_corr = _normalize_dict(corr_out)
    n_pnl = _normalize_dict(pnl_corr)
    n_freq = _normalize_dict(freq_out)

    w1, w2, w3 = 0.38, 0.38, 0.24
    imp_raw: dict[str, float] = {}
    for k in keys:
        imp_raw[k] = w1 * n_corr[k] + w2 * n_pnl[k] + w3 * n_freq[k]

    imp_n = _normalize_dict(imp_raw)
    ranked = sorted(imp_n.items(), key=lambda kv: kv[1], reverse=True)
    out: list[dict[str, Any]] = []
    for feat, im in ranked:
        out.append(
            {
                "feature": feat,
                "importance": round(float(im), 4),
                "win_rate_contribution": round(float(corr_out.get(feat, 0.0)), 4),
                "pnl_contribution": round(float(pnl_corr.get(feat, 0.0)), 4),
            }
        )
    return out


def blend_meta_weights(
    base: dict[str, float] | None,
    *,
    floor: float = 0.35,
    ceiling: float = 1.35,
) -> dict[str, float]:
    """Scale meta_learner weights by relative feature importance."""
    b = dict(base) if isinstance(base, dict) else default_meta_weights()
    ranks = ranked_features()
    imp_by = {str(r["feature"]): float(r["importance"]) for r in ranks}
    if not imp_by:
        return {k: float(b.get(k, default_meta_weights()[k])) for k in FEATURE_KEYS}
    avg_imp = mean(imp_by.values()) if imp_by else 0.5
    if avg_imp < 1e-9:
        avg_imp = 0.5
    adjusted: dict[str, float] = {}
    for k in FEATURE_KEYS:
        rel = float(imp_by.get(k, avg_imp)) / avg_imp
        mult = _clamp(math.sqrt(rel), floor, ceiling)
        adjusted[k] = float(b.get(k, default_meta_weights()[k])) * mult
    s = sum(abs(v) for v in adjusted.values()) or 1.0
    return {k: adjusted[k] / s for k in FEATURE_KEYS}


def snapshot() -> dict[str, Any]:
    return {"trades_recorded": len(_events), "ranked": ranked_features()}


def clear_memory() -> None:
    _events.clear()
