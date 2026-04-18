from datetime import datetime, timezone
import math

def _to_dt(ts):
    if isinstance(ts, datetime):
        return ts
    # accept isoformat strings
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))

def decayed_regime_stats(trades, half_life_days=7.0):
    """
    Returns decayed stats per regime using exponential decay.
    half_life_days: smaller = forget faster
    """
    if not trades:
        return {}

    now = datetime.now(timezone.utc)
    lam = math.log(2) / (half_life_days * 24 * 3600)

    stats = {}
    for t in trades:
        regime = t.get("scenario", "UNKNOWN")
        pnl = float(t.get("pnl", 0.0))
        ts = _to_dt(t.get("timestamp"))
        age_s = max(0.0, (now - ts).total_seconds())
        w = math.exp(-lam * age_s)

        if regime not in stats:
            stats[regime] = {"w_pnl": 0.0, "w_abs": 0.0, "w_wins": 0.0, "w_count": 0.0}

        stats[regime]["w_pnl"] += w * pnl
        stats[regime]["w_abs"] += w * abs(pnl)
        stats[regime]["w_wins"] += w * (1.0 if pnl > 0 else 0.0)
        stats[regime]["w_count"] += w

    # convert to readable metrics
    out = {}
    for r, s in stats.items():
        denom = max(s["w_count"], 1e-9)
        out[r] = {
            "avg_pnl": s["w_pnl"] / denom,
            "win_rate": s["w_wins"] / denom,
            "activity": denom,  # decayed trade count
            "pnl": s["w_pnl"],
        }
    return out
